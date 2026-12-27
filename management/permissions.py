from rest_framework.permissions import BasePermission


class IsStaffOrSuperUser(BasePermission):
    """
    스태프(is_staff) 이상 - 관리자 화면의 통계·미션 재고·창고 재고·약품 (2026-12-27 권한 분리).
    계정·설정·Django admin은 IsSuperUser만.
    """

    def has_permission(self, request, view):
        user = request.user
        return bool(user and user.is_authenticated and user.is_active and (user.is_staff or user.is_superuser))


class IsSuperUser(BasePermission):
    """관리자 전용 - DRF 기본 IsAdminUser는 is_staff를 보는데,
    우리는 정확히 is_superuser 기준으로 관리자를 구분하고 싶어서 직접 정의"""

    def has_permission(self, request, view):
        return bool(request.user and request.user.is_superuser)