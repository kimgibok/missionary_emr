"""
로그인 잠금 (보안 1차 2026-12-27)

- 같은 아이디로 LOGIN_LOCK_FAILS번(기본 5) 연속 틀리면 LOGIN_LOCK_MINUTES분(기본 15) 잠근다.
- 마지막으로 틀린 뒤 LOGIN_LOCK_MINUTES분이 지나면 틀린 횟수는 0부터 다시 센다.
- 화면 로그인(API)과 Django admin 로그인이 같은 규칙을 쓴다 - 둘 다 accounts.backends.LockoutModelBackend를 거친다.
"""
from datetime import timedelta

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from .models import LoginLock


def lock_fails():
    return getattr(settings, 'LOGIN_LOCK_FAILS', 5)


def lock_minutes():
    return getattr(settings, 'LOGIN_LOCK_MINUTES', 15)


def clean_username(username):
    return (username or '').strip()[:150]


def locked_seconds(username):
    """지금 잠겨 있으면 풀릴 때까지 남은 초, 아니면 0"""
    lock = LoginLock.objects.filter(username=clean_username(username)).first()
    if lock is None or lock.locked_until is None:
        return 0
    return max(0, int((lock.locked_until - timezone.now()).total_seconds()))


def record_failure(username):
    """틀린 횟수를 하나 늘리고, 기준을 넘으면 잠근다. 바뀐 LoginLock을 돌려준다."""
    now = timezone.now()
    window = timedelta(minutes=lock_minutes())
    with transaction.atomic():
        lock, _ = LoginLock.objects.select_for_update().get_or_create(username=clean_username(username))
        if lock.locked_until and lock.locked_until <= now:
            # 잠금이 끝났다 → 처음부터 다시 센다
            lock.failed_count = 0
            lock.locked_at = lock.locked_until = None
        elif lock.last_failed_at and now - lock.last_failed_at > window:
            # 오래전에 틀린 것은 잊는다
            lock.failed_count = 0
        lock.failed_count += 1
        lock.last_failed_at = now
        if lock.failed_count >= lock_fails() and lock.locked_until is None:
            lock.locked_at = now
            lock.locked_until = now + window
        lock.save()
    return lock


def clear(username):
    """로그인 성공 / 관리자 잠금 풀기 - 기록을 지운다"""
    LoginLock.objects.filter(username=clean_username(username)).delete()


def locked_message(seconds):
    minutes = max(1, -(-seconds // 60))   # 올림 (30초 남아도 '1분 뒤')
    return (f'비밀번호를 {lock_fails()}번 틀려 로그인이 잠겼습니다. '
            f'{minutes}분 뒤에 다시 시도하거나, 급하면 관리자에게 [잠금 풀기]를 부탁하세요.')
