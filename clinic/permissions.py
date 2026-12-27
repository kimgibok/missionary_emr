from django.db.models import Q
from django.utils import timezone
from rest_framework.permissions import BasePermission

from .models import MissionMembership, VisitDepartment


def get_active_memberships(user):
    """로그인한 유저의 '현재 진행중인 미션'에서의 멤버십들"""
    today = timezone.localdate()
    return MissionMembership.objects.filter(
        user=user,
        mission__start_date__lte=today,
        mission__end_date__gte=today,
    ).select_related('mission', 'role')


def get_current_mission(user):
    """
    지금 일하는 미션 - 서버의 모든 '이번 미션' 판단(역할·범위·오늘 목록)이 이 하나를 쓴다.
    미션 선택 화면에서 고른 미션(User.selected_mission)이 오늘 진행 중이고 내가 팀원이면 그 미션
    (최상위 사용자는 팀원이 아니어도 진행 중이면 고를 수 있다). 안 골랐거나 끝났으면 진행 중인 첫 번째 미션, 없으면 None.
    """
    if not user.is_authenticated:
        return None
    memberships = get_active_memberships(user)
    selected = user.selected_mission
    if selected is not None:
        today = timezone.localdate()
        if selected.start_date <= today <= selected.end_date and (
                user.is_superuser or memberships.filter(mission_id=selected.id).exists()):
            return selected
    first = memberships.first()
    return first.mission if first else None


def current_mission_id(user):
    mission = get_current_mission(user)
    return mission.id if mission else None


def current_membership(user):
    """지금 미션에서의 내 멤버십(역할) - 없으면 None"""
    mission_id = current_mission_id(user)
    if mission_id is None:
        return None
    return MissionMembership.objects.filter(user=user, mission_id=mission_id).select_related('role').first()


def has_role(user, role_names):
    """지금 미션에서의 내 역할이 이 중 하나인지 - 다른 진행 중 미션의 역할은 보지 않는다(미션 A 접수팀 + B 진료팀이어도 섞이지 않게)"""
    membership = current_membership(user)
    return membership is not None and membership.role.name in role_names


def role_permission(*role_names):
    """
    주어진 역할 이름들 중 하나라도 가지고 있으면 통과시키는 permission 클래스를 만들어주는 팩토리.
    superuser는 항상 통과.
    """
    class _RolePermission(BasePermission):
        def has_permission(self, request, view):
            user = request.user
            if not user.is_authenticated:
                return False
            if user.is_superuser:
                return True
            return has_role(user, role_names)
    return _RolePermission


# 환자를 배정받아 진료·처방하는 팀. 수술팀도 배정·처방·진료 완료 흐름은 진료팀과 같다(수술 기록만 더 있음).
# 그래서 아래 'Clinical'이 들어간 권한은 진료팀과 수술팀을 둘 다 통과시킨다.
DOCTOR_ROLES = ('진료팀', '수술팀')

IsInfoTeam = role_permission('안내팀')
IsReceptionTeam = role_permission('접수팀')
IsClinicalTeam = role_permission(*DOCTOR_ROLES)
IsSurgeryTeam = role_permission('수술팀')
IsPharmacyTeam = role_permission('약국팀')

# 여러 팀이 같이 쓰는 API용 조합
IsInfoOrReceptionTeam = role_permission('안내팀', '접수팀')
IsReceptionOrClinicalTeam = role_permission('접수팀', *DOCTOR_ROLES)
IsInfoOrReceptionOrClinicalTeam = role_permission('안내팀', '접수팀', *DOCTOR_ROLES)
IsClinicalOrPharmacyTeam = role_permission('약국팀', *DOCTOR_ROLES)
IsInfoOrReceptionOrSurgeryTeam = role_permission('안내팀', '접수팀', '수술팀')   # 드레싱 예정 목록


def is_surgeon(user, mission):
    """그 미션의 수술팀 멤버인지 (수술팀은 수술 기록이 있어야 진료 완료)"""
    return MissionMembership.objects.filter(user=user, mission=mission, role__name='수술팀').exists()


# ----- 객체 단위 확인 (본인 배정·본인 처방 등) -----
# 역할 클래스(IsClinicalTeam 등)와 함께 쓴다. 아래 함수·클래스는 역할 자체는 확인하지 않는다.

def can_add_assignment(user, visit):
    """
    이 방문에 의사를 배정(추가)할 수 있는지.
    superuser는 어느 방문이든, 접수팀은 이번 미션의 방문이면 가능,
    진료팀·수술팀은 그 방문에 '본인의 미완료 배정'이 있을 때만(전과).
    """
    if user.is_superuser:
        return True
    if visit.mission_id != current_mission_id(user):    # 다른 미션의 방문
        return False
    if has_role(user, ['접수팀']):
        return True
    return visit.visit_departments.filter(user=user, is_done=False).exists()


class CanCancelAssignment(BasePermission):
    """
    배정 취소(DELETE) 대상 확인. superuser·접수팀은 모든 배정, 진료팀은 본인이 한 배정(assigned_by)만.
    IsReceptionOrClinicalTeam과 같이 쓴다.
    """
    message = '본인이 추가한 배정만 취소할 수 있습니다.'

    def has_object_permission(self, request, view, obj):
        user = request.user
        if user.is_superuser:
            return True
        if obj.visit.mission_id != current_mission_id(user):    # 다른 미션의 배정
            return False
        return has_role(user, ['접수팀']) or obj.assigned_by_id == user.id


def is_assigned_to_visit(user, visit_id):
    """
    이 방문(환자)에 배정된 의사인지 - 같은 환자를 본 다른 의사의 처방을 읽을 때 사용. superuser는 항상 True.
    이번 미션의 방문만 (지난 미션의 내 환자는 이제 못 연다)
    """
    if user.is_superuser:
        return True
    return VisitDepartment.objects.filter(
        visit_id=visit_id, user=user, visit__mission_id=current_mission_id(user),
    ).exists()


def owns_visit_department(user, visit_department):
    """그 배정을 받은 의사 본인 + 이번 미션의 배정이면 True. superuser는 항상 True."""
    if user.is_superuser:
        return True
    return (
        visit_department.user_id == user.id
        and visit_department.visit.mission_id == current_mission_id(user)
    )


# ----- 미션 범위 (보안 1차 2026-12-27) -----
# 번호(pk)만 알면 다른 미션의 환자·방문이 열리던 것을 막는다. 범위 밖이면 404(있는지조차 안 알려 줌).
# 안내팀·접수팀 = 이번 미션 전체 / 진료팀·수술팀 = 이번 미션에서 본인에게 배정된 환자만 / superuser = 전부

def scope_patients(user, qs):
    """
    환자 목록·상세에서 볼 수 있는 환자.
    안내·접수팀은 이번 미션에 온 환자 + 아직 방문이 하나도 없는 환자(신규 등록 후 체중 창을 닫은 경우 - 다시 찾아 방문 등록할 수 있게).
    """
    mission_id = current_mission_id(user)
    if user.is_superuser:
        # 최상위도 팀 화면에서는 지금 미션만(안내·접수처럼). 고른 미션이 없을 때만 전부
        if mission_id is None:
            return qs
        return qs.filter(Q(visits__mission_id=mission_id) | Q(visits__isnull=True)).distinct()
    if mission_id is None:
        return qs.none()
    if has_role(user, ['안내팀', '접수팀']):
        return qs.filter(Q(visits__mission_id=mission_id) | Q(visits__isnull=True)).distinct()
    return qs.filter(visits__mission_id=mission_id, visits__visit_departments__user=user).distinct()


def scope_visits(user, qs):
    """접수 기록(방문)에서 볼 수 있는 방문 - 접수팀은 이번 미션 전체, 진료·수술팀은 이번 미션의 본인 배정 방문만"""
    mission_id = current_mission_id(user)
    if user.is_superuser:
        return qs if mission_id is None else qs.filter(mission_id=mission_id)
    if mission_id is None:
        return qs.none()
    qs = qs.filter(mission_id=mission_id)
    if has_role(user, ['접수팀']):
        return qs
    return qs.filter(visit_departments__user=user).distinct()


def is_mission_doctor(user, mission_id):
    """그 미션의 진료팀·수술팀 멤버인지 (배정받을 수 있는 사람)"""
    return MissionMembership.objects.filter(user=user, user__is_active=True, mission_id=mission_id,
                                            role__name__in=DOCTOR_ROLES).exists()


class IsAssignedDoctor(BasePermission):
    """
    배정(VisitDepartment) 조회·진료 완료 처리는 그 배정의 의사 본인만. superuser는 항상 통과.
    IsClinicalTeam과 같이 쓴다.
    """
    message = '본인에게 배정된 환자만 조회·처리할 수 있습니다.'

    def has_object_permission(self, request, view, obj):
        return owns_visit_department(request.user, obj)


class IsSurgeryRecordOwner(BasePermission):
    """수술·드레싱 기록은 그 배정의 의사 본인만 고치고 지운다. superuser는 항상 통과. IsSurgeryTeam과 같이 쓴다."""
    message = '본인이 작성한 수술 기록만 수정·삭제할 수 있습니다.'

    def has_object_permission(self, request, view, obj):
        return owns_visit_department(request.user, obj.visit_department)


class IsPrescriptionOwner(BasePermission):
    """
    처방(또는 처방약)을 쓴 의사 본인만 통과. superuser는 항상 통과.
    처방에는 작성자 필드가 없으므로 '그 처방이 달린 배정의 의사'를 작성자로 본다.
    IsClinicalTeam과 같이 쓴다. 새로 만드는 요청(POST)은 대상 객체가 없어 여기서 못 막으므로 뷰의 perform_create에서
    owns_visit_department()로 확인한다.
    """
    message = '본인이 작성한 처방만 수정·삭제할 수 있습니다.'

    def has_object_permission(self, request, view, obj):
        prescription = getattr(obj, 'prescription', obj)  # 처방약이면 상위 처방으로
        return owns_visit_department(request.user, prescription.visit_department)
