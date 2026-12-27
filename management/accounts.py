"""
관리자 [계정] 탭 API - 계정·미션·팀원(MissionMembership) 관리 (2026-12-27, 최상위 사용자만)

Django admin에서만 하던 일을 관리자 화면으로 옮긴 것이다.
- 계정: 목록·추가·수정·비밀번호 바꾸기·사용 중지(삭제는 없음 - 진료 기록이 계정을 PROTECT로 물고 있다)
- 권한 단계(level): 'none'(현장만) / 'staff'(관리자 화면 통계·재고·약품) / 'superuser'(전부 + 계정·설정·Django admin)
- 자기 자신은 권한을 내리거나 사용 중지할 수 없고, 사용 중인 최상위 사용자는 늘 한 명 이상 남긴다.
- 미션: 추가·기간 수정, 방문·재고가 있으면 삭제 불가.
- 팀원: 미션마다 역할 하나. 그 미션에서 의사로 배정받은 기록이 있으면 역할을 바꾸거나 뺄 수 없다.
"""
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import generics, serializers
from rest_framework.authtoken.models import Token
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts import lockout
from accounts.models import User
from clinic.models import Department, Mission, MissionMembership, Role, SurgeryRecord, VisitDepartment

from .permissions import IsSuperUser

LEVELS = ('none', 'staff', 'superuser')


def user_level(user):
    if user.is_superuser:
        return 'superuser'
    return 'staff' if user.is_staff else 'none'


def check_password_rules(password, user):
    """Django 비밀번호 규칙(8자 이상, 너무 흔한 것·숫자만·아이디와 비슷한 것 금지) - 어기면 400"""
    try:
        validate_password(password, user=user)
    except DjangoValidationError as e:
        raise ValidationError({'password': list(e.messages)})


def logout_everywhere(user):
    """비밀번호를 바꾸거나 사용 중지하면 그 계정의 로그인(토큰)을 끊는다"""
    Token.objects.filter(user=user).delete()


# =====================================================
# 계정
# =====================================================

class AccountSerializer(serializers.ModelSerializer):
    level = serializers.ChoiceField(choices=LEVELS, required=False)
    password = serializers.CharField(write_only=True, required=False, trim_whitespace=False)
    department_code = serializers.CharField(source='primary_department.name', read_only=True, default='')
    last_login = serializers.SerializerMethodField()
    missions = serializers.SerializerMethodField()

    class Meta:
        model = User
        fields = ['id', 'username', 'name', 'age', 'primary_department', 'department_code',
                  'level', 'is_active', 'password', 'last_login', 'missions']

    def get_last_login(self, obj):
        return timezone.localtime(obj.last_login).strftime('%Y-%m-%d %H:%M') if obj.last_login else ''

    def get_missions(self, obj):
        """이 계정이 들어간 미션(최근 것 먼저) - 목록에 '캄보디아 · 진료팀'처럼 보여 준다"""
        return [
            {'mission_id': m.mission_id, 'country': m.mission.country, 'role': m.role.name,
             'start_date': m.mission.start_date, 'end_date': m.mission.end_date}
            for m in sorted(obj.missionmembership_set.all(), key=lambda m: m.mission.start_date, reverse=True)
        ]

    def to_representation(self, instance):
        data = super().to_representation(instance)
        data['level'] = user_level(instance)
        return data

    def validate_name(self, value):
        value = value.strip()
        if not value:
            raise ValidationError('이름을 입력하세요.')
        return value

    def validate(self, attrs):
        request = self.context['request']
        user = self.instance
        if user is None:     # 추가
            if not attrs.get('password'):
                raise ValidationError({'password': '처음 비밀번호를 입력하세요.'})
            check_password_rules(attrs['password'], User(username=attrs.get('username', ''), name=attrs.get('name', '')))
            return attrs

        attrs.pop('password', None)      # 수정 때 비밀번호는 set-password로만
        attrs.pop('username', None)      # 아이디는 바꾸지 않는다(잠금 기록·로그인 기억이 아이디로 되어 있음)
        new_level = attrs.get('level', user_level(user))
        new_active = attrs.get('is_active', user.is_active)
        if user.pk == request.user.pk and (new_level != 'superuser' or not new_active):
            raise ValidationError({'detail': '자기 자신의 최상위 권한을 내리거나 사용 중지할 수 없습니다.'})
        if user.is_superuser and user.is_active and (new_level != 'superuser' or not new_active):
            others = User.objects.filter(is_superuser=True, is_active=True).exclude(pk=user.pk)
            if not others.exists():
                raise ValidationError({'detail': '사용 중인 최상위 사용자가 한 명은 있어야 합니다.'})
        return attrs

    @staticmethod
    def apply_level(user, level):
        user.is_superuser = level == 'superuser'
        user.is_staff = level in ('staff', 'superuser')

    def create(self, validated_data):
        level = validated_data.pop('level', 'none')
        password = validated_data.pop('password')
        user = User(**validated_data)
        self.apply_level(user, level)
        user.set_password(password)
        user.save()
        return user

    def update(self, instance, validated_data):
        level = validated_data.pop('level', None)
        was_active = instance.is_active
        for field, value in validated_data.items():
            setattr(instance, field, value)
        if level is not None:
            self.apply_level(instance, level)
        instance.save()
        if was_active and not instance.is_active:
            logout_everywhere(instance)
        return instance


def account_queryset():
    return (User.objects.select_related('primary_department')
            .prefetch_related('missionmembership_set__mission', 'missionmembership_set__role'))


class AccountListCreateView(generics.ListCreateAPIView):
    """GET 계정 목록(사용 중 먼저, 이름순) / POST 계정 추가 {username, name, password, primary_department, level}"""
    serializer_class = AccountSerializer
    permission_classes = [IsSuperUser]
    pagination_class = None

    def get_queryset(self):
        return account_queryset().order_by('-is_active', 'name', 'username')


class AccountDetailView(generics.RetrieveUpdateAPIView):
    """PATCH 이름·나이·전문과·권한 단계(level)·사용 여부(is_active) - 삭제는 없음(사용 중지)"""
    serializer_class = AccountSerializer
    permission_classes = [IsSuperUser]
    http_method_names = ['get', 'patch']

    def get_queryset(self):
        return account_queryset()

    def update(self, request, *args, **kwargs):
        # '최상위가 한 명은 남는다' 확인과 저장을 한 번에 - 두 관리자가 서로를 동시에 내려도 둘 다 내려가지 않게
        with transaction.atomic():
            return super().update(request, *args, **kwargs)


class AccountSetPasswordView(APIView):
    """POST {password} - 관리자가 비밀번호를 새로 정해 준다. 그 계정의 로그인은 끊기고 잠금도 풀린다."""
    permission_classes = [IsSuperUser]

    def post(self, request, pk):
        user = get_object_or_404(User, pk=pk)
        password = request.data.get('password') or ''
        if not password:
            raise ValidationError({'password': '새 비밀번호를 입력하세요.'})
        check_password_rules(password, user)
        user.set_password(password)
        user.save(update_fields=['password'])
        logout_everywhere(user)
        lockout.clear(user.username)
        return Response({'id': user.id})


class AccountOptionsView(APIView):
    """계정·팀원 화면 선택지 - 역할 목록, 진료과(전문과) 목록"""
    permission_classes = [IsSuperUser]

    def get(self, request):
        return Response({
            'roles': list(Role.objects.order_by('id').values('id', 'name')),
            'departments': list(Department.objects.order_by('name').values('id', 'name')),
        })


# =====================================================
# 미션
# =====================================================

class MissionEditSerializer(serializers.ModelSerializer):
    class Meta:
        model = Mission
        fields = ['id', 'country', 'start_date', 'end_date']

    def validate_country(self, value):
        value = value.strip()
        if not value:
            raise ValidationError('장소(나라)를 입력하세요.')
        return value

    def validate(self, attrs):
        start = attrs.get('start_date', self.instance.start_date if self.instance else None)
        end = attrs.get('end_date', self.instance.end_date if self.instance else None)
        if start and end and start > end:
            raise ValidationError({'detail': '끝나는 날이 시작하는 날보다 빠릅니다.'})
        if self.instance:
            # 이미 진료한 날짜가 기간 밖으로 밀려나면 그날 기록이 통계·화면에서 어긋난다
            dates = self.instance.visits.values_list('visit_date', flat=True)
            first, last = min(dates, default=None), max(dates, default=None)
            if first and (start > first or end < last):
                raise ValidationError({'detail': f'이 미션은 {first} ~ {last}에 방문 기록이 있어 그 날짜들을 기간 안에 둬야 합니다.'})
        return attrs


class MissionDetailView(generics.UpdateAPIView, generics.DestroyAPIView):
    """PATCH 장소·기간 / DELETE 방문·재고 배분이 없을 때만 (팀원 배정은 같이 지워짐)"""
    serializer_class = MissionEditSerializer
    permission_classes = [IsSuperUser]
    queryset = Mission.objects.all()
    http_method_names = ['patch', 'delete']

    def perform_destroy(self, instance):
        # Visit·MissionStock은 미션을 CASCADE로 물고 있어서, 막지 않으면 진료·재고 기록이 통째로 사라진다
        with transaction.atomic():
            if instance.visits.exists() or instance.mission_stocks.exists():
                raise ValidationError({'detail': '방문 기록이나 재고 배분이 있는 미션은 지울 수 없습니다.'})
            instance.delete()


# =====================================================
# 팀원 (미션 × 계정 × 역할)
# =====================================================

def has_records_in_mission(user_id, mission_id):
    """그 미션에서 의사로 배정받았거나 수술 집도의로 남은 기록이 있는지 - 있으면 역할을 바꾸거나 뺄 수 없다"""
    return (VisitDepartment.objects.filter(user_id=user_id, visit__mission_id=mission_id).exists()
            or SurgeryRecord.objects.filter(surgeon_id=user_id,
                                            visit_department__visit__mission_id=mission_id).exists())


RECORDS_MESSAGE = '이 미션에서 진료(배정) 기록이 있는 팀원이라 역할을 바꾸거나 뺄 수 없습니다.'


class MembershipSerializer(serializers.ModelSerializer):
    user_name = serializers.CharField(source='user.name', read_only=True)
    username = serializers.CharField(source='user.username', read_only=True)
    user_active = serializers.BooleanField(source='user.is_active', read_only=True)
    role_name = serializers.CharField(source='role.name', read_only=True)
    has_records = serializers.SerializerMethodField()

    class Meta:
        model = MissionMembership
        fields = ['id', 'mission', 'user', 'user_name', 'username', 'user_active', 'role', 'role_name', 'has_records']
        validators = []     # unique_together 안내를 한국어로 직접

    def get_has_records(self, obj):
        return has_records_in_mission(obj.user_id, obj.mission_id)

    def validate(self, attrs):
        if self.instance is None:
            if MissionMembership.objects.filter(user=attrs['user'], mission=attrs['mission']).exists():
                raise ValidationError({'detail': '이미 이 미션의 팀원입니다. 역할을 바꾸려면 목록에서 고르세요.'})
            if not attrs['user'].is_active:
                raise ValidationError({'detail': '사용 중지된 계정은 팀원으로 넣을 수 없습니다.'})
        else:
            attrs.pop('user', None)
            attrs.pop('mission', None)
            if ('role' in attrs and attrs['role'] != self.instance.role
                    and has_records_in_mission(self.instance.user_id, self.instance.mission_id)):
                raise ValidationError({'detail': RECORDS_MESSAGE})
        return attrs


class MembershipListCreateView(generics.ListCreateAPIView):
    """GET ?mission= 그 미션의 팀원(역할 → 이름순) / POST {mission, user, role}"""
    serializer_class = MembershipSerializer
    permission_classes = [IsSuperUser]
    pagination_class = None

    def get_queryset(self):
        mission_id = self.request.query_params.get('mission')
        if not mission_id or not mission_id.isdigit():
            raise ValidationError({'detail': 'mission을 지정하세요.'})
        return (MissionMembership.objects.filter(mission_id=mission_id)
                .select_related('user', 'role').order_by('role_id', 'user__name'))


class MembershipDetailView(generics.UpdateAPIView, generics.DestroyAPIView):
    """PATCH {role} 역할 바꾸기 / DELETE 미션에서 빼기 - 둘 다 그 미션 진료 기록이 없을 때만"""
    serializer_class = MembershipSerializer
    permission_classes = [IsSuperUser]
    queryset = MissionMembership.objects.select_related('user', 'role')
    http_method_names = ['patch', 'delete']

    def perform_destroy(self, instance):
        with transaction.atomic():
            if has_records_in_mission(instance.user_id, instance.mission_id):
                raise ValidationError({'detail': RECORDS_MESSAGE})
            instance.delete()
