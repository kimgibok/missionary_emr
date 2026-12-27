from django.contrib import admin
from django.contrib.auth.admin import UserAdmin
from .models import LoginLock, User


class CustomUserAdmin(UserAdmin):
    fieldsets = UserAdmin.fieldsets + (
        ('추가 정보', {'fields': ('name', 'age', 'primary_department')}),
    )
    list_display = ('username', 'name', 'primary_department', 'is_staff', 'is_superuser')


admin.site.register(User, CustomUserAdmin)


@admin.register(LoginLock)
class LoginLockAdmin(admin.ModelAdmin):
    list_display = ('username', 'failed_count', 'last_failed_at', 'locked_until')
    search_fields = ('username',)