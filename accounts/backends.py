from django.contrib.auth import get_user_model
from django.contrib.auth.backends import ModelBackend

from . import lockout


class LockoutModelBackend(ModelBackend):
    """
    Django 기본 로그인(ModelBackend) + 로그인 잠금 (accounts/lockout.py).
    잠긴 아이디는 비밀번호가 맞아도 통과시키지 않고, 틀리면 횟수를 센다. 성공하면 기록을 지운다.
    화면 로그인(accounts.views.LoginView)과 Django admin 로그인이 둘 다 여기를 거친다.
    """

    def authenticate(self, request, username=None, password=None, **kwargs):
        if username is None:
            username = kwargs.get(get_user_model().USERNAME_FIELD)
        if username is None or password is None:
            return None
        if lockout.locked_seconds(username) > 0:
            return None
        user = super().authenticate(request, username=username, password=password, **kwargs)
        if user is None:
            lockout.record_failure(username)
        else:
            lockout.clear(username)
        return user
