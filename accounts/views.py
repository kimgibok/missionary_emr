from django.contrib.auth import authenticate
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as DjangoValidationError
from django.contrib.auth.models import update_last_login
from django.utils import timezone
from rest_framework.authtoken.models import Token
from rest_framework.exceptions import Throttled
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import AnonRateThrottle, UserRateThrottle
from rest_framework.views import APIView

from clinic.models import MissionMembership

from . import lockout
from .authentication import TOKEN_EXPIRE_HOURS
from .serializers import LoginSerializer


class LoginRateThrottle(AnonRateThrottle):
    """같은 기기(IP)에서 로그인 시도가 너무 많으면 잠시 막는다 - settings DEFAULT_THROTTLE_RATES['login']"""
    scope = 'login'


class PasswordChangeThrottle(UserRateThrottle):
    """내 비밀번호 바꾸기 - 계정마다 1분 20번까지 (AnonRateThrottle은 로그인한 요청을 세지 않아서 따로)"""
    scope = 'login'


class LoginView(APIView):
    """
    로그인 - 아이디마다 5번 연속 틀리면 15분 잠금(accounts/lockout.py, 비밀번호 확인은 LockoutModelBackend)
    + 같은 기기에서 1분에 20번 넘게 시도하면 잠시 막음(LoginRateThrottle)
    """
    permission_classes = [AllowAny]
    throttle_classes = [LoginRateThrottle]

    def throttled(self, request, wait):
        seconds = int(wait or 60)
        raise Throttled(wait=seconds, detail=f'로그인 시도가 너무 많습니다. {seconds}초 뒤에 다시 시도하세요.')

    def post(self, request):
        serializer = LoginSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        username = serializer.validated_data['username']

        # 잠겨 있으면 비밀번호를 확인하지 않고 남은 시간만 알려 준다
        wait = lockout.locked_seconds(username)
        if wait:
            return Response({'detail': lockout.locked_message(wait), 'locked': True}, status=429)

        user = authenticate(request, username=username, password=serializer.validated_data['password'])
        if user is None:
            wait = lockout.locked_seconds(username)
            if wait:    # 방금 틀려서 잠겼다
                return Response({'detail': lockout.locked_message(wait), 'locked': True}, status=429)
            message = '아이디 또는 비밀번호가 올바르지 않습니다.'
            lock = lockout.LoginLock.objects.filter(username=lockout.clean_username(username)).first()
            left = lockout.lock_fails() - (lock.failed_count if lock else 0)
            if 0 < left <= 2:
                message += f' ({left}번 더 틀리면 {lockout.lock_minutes()}분 동안 잠깁니다)'
            return Response({'detail': message}, status=401)

        # 로그인할 때마다 토큰을 새로 발급해서 만료 타이머를 리셋함
        Token.objects.filter(user=user).delete()
        token = Token.objects.create(user=user)
        update_last_login(None, user)   # [계정] 탭의 '마지막 로그인'

        today = timezone.localdate()
        memberships = MissionMembership.objects.filter(
            user=user,
            mission__start_date__lte=today,
            mission__end_date__gte=today,
        ).select_related('mission', 'role')

        current_missions = [
            {
                'mission_id': m.mission_id,
                'country': m.mission.country,
                'role': m.role.name,
            }
            for m in memberships
        ]

        return Response({
            'token': token.key,
            'name': user.name,
            'is_superuser': user.is_superuser,
            'is_staff': user.is_staff,      # 스태프 = 관리자 화면 통계·재고·약품 (현장 역할이 없으면 /manage/로)
            'current_missions': current_missions,
            'expires_in': TOKEN_EXPIRE_HOURS * 3600,    # 토큰 유효 시간(초) - 화면이 만료 전에 미리 알려주는 데 쓴다
        })


class LogoutView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        request.user.auth_token.delete()
        return Response(status=204)


class PasswordChangeView(APIView):
    """
    내 비밀번호 바꾸기 (모든 계정, 계정 버튼 창) - POST {old_password, new_password}
    바꾸면 로그인(토큰)이 끊겨서 새 비밀번호로 다시 로그인한다.
    지금 비밀번호를 맞혀 보는 데 쓰이지 않게 로그인과 같은 기기별 횟수 제한을 건다.
    """
    permission_classes = [IsAuthenticated]
    throttle_classes = [PasswordChangeThrottle]

    def post(self, request):
        user = request.user
        old = request.data.get('old_password') or ''
        new = request.data.get('new_password') or ''
        if not user.check_password(old):
            return Response({'detail': '지금 비밀번호가 맞지 않습니다.'}, status=400)
        if not new:
            return Response({'detail': '새 비밀번호를 입력하세요.'}, status=400)
        if new == old:
            return Response({'detail': '지금과 다른 비밀번호를 입력하세요.'}, status=400)
        try:
            validate_password(new, user=user)
        except DjangoValidationError as e:
            return Response({'detail': ' '.join(e.messages)}, status=400)
        user.set_password(new)
        user.save(update_fields=['password'])
        Token.objects.filter(user=user).delete()
        return Response({'detail': '비밀번호를 바꿨습니다. 새 비밀번호로 다시 로그인하세요.'})
