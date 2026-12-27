from django.contrib.auth.models import AbstractUser
from django.db import models


class User(AbstractUser):
    name = models.CharField(max_length=50)
    age = models.PositiveIntegerField(null=True, blank=True)
    primary_department = models.ForeignKey(
        'clinic.Department', on_delete=models.SET_NULL, null=True, blank=True,
        related_name='doctors',
    )
    # 지금 일하는 미션 (2026-12-27) - 진행 중인 미션이 여러 개인 사람이 미션 선택 화면에서 고른 것.
    # 로그인할 때마다 다시 정한다(하나면 자동). 서버는 이 미션 하나의 역할·데이터만 쓴다(clinic.permissions.get_current_mission).
    selected_mission = models.ForeignKey(
        'clinic.Mission', on_delete=models.SET_NULL, null=True, blank=True, related_name='+',
    )

    def __str__(self):
        return f"{self.username} ({self.name})"

class LoginLock(models.Model):
    """
    로그인 잠금 (보안 1차 2026-12-27) - 아이디마다 연속으로 틀린 횟수와 잠긴 시각.
    settings.LOGIN_LOCK_FAILS번 틀리면 LOGIN_LOCK_MINUTES분 동안 잠기고, 시간이 지나면 저절로 풀린다.
    관리자는 [설정] 탭 '잠긴 계정'에서 바로 풀 수 있다(이 행을 지움). 로그인에 성공해도 지운다.
    없는 아이디도 똑같이 센다(아이디가 있는지 없는지 알려 주지 않으려고).
    """
    username = models.CharField(max_length=150, unique=True)
    failed_count = models.PositiveIntegerField(default=0)
    last_failed_at = models.DateTimeField(null=True, blank=True)
    locked_at = models.DateTimeField(null=True, blank=True)
    locked_until = models.DateTimeField(null=True, blank=True)

    def __str__(self):
        return f"{self.username} ({self.failed_count}번 틀림)"
