"""
로그인 잠금 테스트 (보안 1차, 2026-12-27)

실행: python manage.py test accounts
- 같은 아이디로 5번 연속 틀리면 15분 잠금 (맞는 비밀번호도 막힘), 시간이 지나면 저절로 풀림
- 관리자 [잠금 풀기] API, Django admin 로그인도 같은 잠금
"""
from datetime import timedelta

from django.conf import settings
from django.core.cache import cache
from django.test import TestCase
from django.utils import timezone
from rest_framework.authtoken.models import Token
from rest_framework.test import APIClient

from accounts.models import LoginLock, User


class LoginLockTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = User.objects.create_user('nurse', password='right-pass', name='간호사')
        cls.admin = User.objects.create_superuser('boss', password='boss-pass', name='관리자')

    def setUp(self):
        cache.clear()   # 기기(IP)별 시도 제한 기록을 테스트마다 비운다
        self.client = APIClient()

    def login(self, password, username='nurse'):
        return self.client.post('/api/v1/auth/login/', {'username': username, 'password': password}, format='json')

    def admin_client(self):
        client = APIClient()
        client.credentials(HTTP_AUTHORIZATION=f'Token {Token.objects.create(user=self.admin).key}')
        return client

    def test_success_resets_count(self):
        for _ in range(4):
            self.assertEqual(self.login('wrong').status_code, 401)
        self.assertEqual(self.login('right-pass').status_code, 200)
        self.assertFalse(LoginLock.objects.filter(username='nurse').exists())

    def test_warns_before_lock(self):
        self.assertNotIn('번 더 틀리면', self.login('wrong').json()['detail'])   # 1번째: 아직 안내 없음
        self.login('wrong')
        self.assertIn('2번 더 틀리면', self.login('wrong').json()['detail'])     # 3번째
        self.assertIn('1번 더 틀리면', self.login('wrong').json()['detail'])     # 4번째

    def test_locks_after_five(self):
        for _ in range(4):
            self.login('wrong')
        res = self.login('wrong')
        self.assertEqual(res.status_code, 429)
        self.assertTrue(res.json()['locked'])
        # 잠긴 동안은 맞는 비밀번호도 안 된다
        res = self.login('right-pass')
        self.assertEqual(res.status_code, 429)
        self.assertIn('분 뒤에', res.json()['detail'])

    def test_unknown_username_also_locks(self):
        for _ in range(5):
            self.login('x', username='nobody')
        self.assertEqual(self.login('x', username='nobody').status_code, 429)

    def test_lock_expires(self):
        for _ in range(5):
            self.login('wrong')
        LoginLock.objects.filter(username='nurse').update(locked_until=timezone.now() - timedelta(seconds=1))
        self.assertEqual(self.login('right-pass').status_code, 200)

    def test_old_failures_forgotten(self):
        for _ in range(4):
            self.login('wrong')
        old = timezone.now() - timedelta(minutes=settings.LOGIN_LOCK_MINUTES + 1)
        LoginLock.objects.filter(username='nurse').update(last_failed_at=old)
        self.assertEqual(self.login('wrong').status_code, 401)   # 1번째로 다시 센다
        self.assertEqual(LoginLock.objects.get(username='nurse').failed_count, 1)

    def test_admin_unlock(self):
        for _ in range(5):
            self.login('wrong')
        client = self.admin_client()
        locks = client.get('/api/v1/manage/login-locks/').json()['results']
        self.assertEqual([l['username'] for l in locks], ['nurse'])
        self.assertEqual(locks[0]['name'], '간호사')
        self.assertEqual(client.post(f"/api/v1/manage/login-locks/{locks[0]['id']}/unlock/").status_code, 200)
        self.assertEqual(self.login('right-pass').status_code, 200)

    def test_unlock_only_superuser(self):
        for _ in range(5):
            self.login('wrong')
        lock = LoginLock.objects.get(username='nurse')
        client = APIClient()
        client.credentials(HTTP_AUTHORIZATION=f'Token {Token.objects.create(user=self.user).key}')
        self.assertEqual(client.get('/api/v1/manage/login-locks/').status_code, 403)
        self.assertEqual(client.post(f'/api/v1/manage/login-locks/{lock.id}/unlock/').status_code, 403)
        self.assertTrue(LoginLock.objects.filter(pk=lock.pk, locked_until__isnull=False).exists())

    def test_django_admin_login_uses_same_lock(self):
        url = f'/{settings.ADMIN_URL}login/'
        for _ in range(5):
            self.client.post(url, {'username': 'boss', 'password': 'wrong'})
        self.assertIsNotNone(LoginLock.objects.get(username='boss').locked_until)
        # 맞는 비밀번호여도 admin에 못 들어가고, 화면 로그인도 잠겨 있다
        res = self.client.post(url, {'username': 'boss', 'password': 'boss-pass'})
        self.assertNotIn('_auth_user_id', self.client.session)
        self.assertEqual(res.status_code, 200)   # 로그인 폼이 다시 나옴
        self.assertEqual(self.login('boss-pass', username='boss').status_code, 429)

    def test_ip_throttle(self):
        """같은 기기에서 1분에 20번 넘게 시도하면 아이디와 상관없이 잠시 막힘"""
        codes = [self.login('x', username=f'user{i}').status_code for i in range(21)]
        self.assertEqual(codes[-1], 429)
        self.assertIn('로그인 시도가 너무 많습니다', self.login('x', username='other').json()['detail'])


class TestDailySeedTests(TestCase):
    """테스트 서버(TEST_DAILY_SEED)만 그날 첫 로그인 때 가짜 대기 환자를 넣는다"""

    @classmethod
    def setUpTestData(cls):
        from django.core.management import call_command
        from io import StringIO
        call_command('seed_test_data', stdout=StringIO())
        from clinic.models import Visit
        from django.utils import timezone
        # '다음 날'처럼 - 오늘 자동 생성 표시를 지운다
        Visit.objects.filter(visit_date=timezone.localdate()).update(history_etc='')
        cls.user = User.objects.get(username='t_recep1')
        cls.user.set_password('Mada-gascar-2027')
        cls.user.save()

    def login(self):
        return APIClient().post('/api/v1/auth/login/', {'username': 't_recep1', 'password': 'Mada-gascar-2027'})

    def today_count(self):
        from clinic.models import Visit
        from django.utils import timezone
        return Visit.objects.filter(visit_date=timezone.localdate()).count()

    def test_off_by_default(self):
        before = self.today_count()
        self.assertEqual(self.login().status_code, 200)
        self.assertEqual(self.today_count(), before)

    def test_first_login_of_day_adds_once(self):
        from django.test import override_settings
        before = self.today_count()
        with override_settings(TEST_DAILY_SEED=True):
            self.assertEqual(self.login().status_code, 200)
            after = self.today_count()
            self.assertGreater(after, before)
            self.assertEqual(self.login().status_code, 200)
            self.assertEqual(self.today_count(), after)     # 두 번째 로그인은 그대로

    def test_login_works_without_test_mission(self):
        """테스트 미션이 없어도(실수로 켜도) 로그인은 된다"""
        from django.test import override_settings
        from clinic.models import Mission
        Mission.objects.update(country='다른 미션')
        with override_settings(TEST_DAILY_SEED=True):
            self.assertEqual(self.login().status_code, 200)
