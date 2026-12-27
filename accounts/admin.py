from django.contrib import admin
from django.contrib.auth.admin import UserAdmin
from .models import LoginLock, User


class CustomUserAdmin(UserAdmin):
    fieldsets = UserAdmin.fieldsets + (
        ('추가 정보', {'fields': ('name', 'age', 'primary_department')}),
    )
    list_display = ('username', 'name', 'primary_department', 'is_staff', 'is_superuser')


# Django admin은 최상위 사용자(superuser)만 들어간다. 스태프(is_staff)는 우리 관리자 화면(/manage/)의 통계·재고·약품만.
# (Django 기본은 is_staff면 admin 로그인이 됨 - 2026-12-27 권한 분리)
admin.site.has_permission = lambda request: request.user.is_active and request.user.is_superuser

admin.site.register(User, CustomUserAdmin)


@admin.register(LoginLock)
class LoginLockAdmin(admin.ModelAdmin):
    list_display = ('username', 'failed_count', 'last_failed_at', 'locked_until')
    search_fields = ('username',)