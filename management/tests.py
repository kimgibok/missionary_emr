"""
관리자 API 권한·[계정] 탭 테스트 (2026-12-27 스태프/최상위 분리)

실행: python manage.py test management
- 스태프(is_staff): 통계·미션 재고·창고 재고·약품 API만, 계정·설정·잠금 풀기·Django admin은 못 들어간다
- 최상위(is_superuser): 전부
- [계정] 탭: 자기 자신·마지막 최상위는 못 내림, 비밀번호 규칙, 비밀번호를 바꾸면 로그인이 끊김
- 미션·팀원: 방문 있는 미션은 못 지움, 진료 기록이 있는 팀원은 역할을 못 바꾸고 못 뺌
"""
from datetime import timedelta

from django.test import TestCase
from django.utils import timezone
from rest_framework.authtoken.models import Token
from rest_framework.test import APIClient

from accounts.models import User
from clinic.models import Mission, MissionMembership, Patient, Role, Visit, VisitDepartment

GOOD_PASSWORD = 'Mada-gascar-2027'

STAFF_PATHS = [       # 스태프도 들어가는 관리자 API (GET)
    'manage/missions/',
    'manage/report/?mission={m}',
    'manage/visits/stats/?mission={m}',
    'manage/drug-stats/?mission={m}',
    'manage/surgery-stats/?mission={m}',
    'manage/drugs/',
    'manage/drug-categories1/',
    'manage/drug-batches/',
    'manage/mission-stocks/?mission={m}',
    'manage/drug-info/',
]
SUPERUSER_PATHS = [   # 최상위만
    'manage/accounts/',
    'manage/accounts/options/',
    'manage/memberships/?mission={m}',
    'manage/site-config/',
    'manage/login-locks/',
]


class Fixture(TestCase):
    @classmethod
    def setUpTestData(cls):
        today = timezone.localdate()
        cls.role_doctor = Role.objects.create(name='진료팀')
        cls.role_reception = Role.objects.create(name='접수팀')
        cls.mission = Mission.objects.create(country='A국', start_date=today - timedelta(days=2), end_date=today + timedelta(days=2))
        cls.empty_mission = Mission.objects.create(country='빈 미션', start_date=today + timedelta(days=30), end_date=today + timedelta(days=35))
        cls.admin = User.objects.create_superuser('admin', password='x', name='관리자')
        cls.staff = User.objects.create_user('staff', password='x', name='약국팀장', is_staff=True)
        cls.plain = User.objects.create_user('plain', password='x', name='일반')
        cls.doctor = User.objects.create_user('doctor', password='x', name='의사')
        cls.member_doctor = MissionMembership.objects.create(user=cls.doctor, mission=cls.mission, role=cls.role_doctor)
        cls.member_plain = MissionMembership.objects.create(user=cls.plain, mission=cls.mission, role=cls.role_reception)
        patient = Patient.objects.create(name_kr='환자', sex='M', birth_year=1980)
        visit = Visit.objects.create(patient=patient, mission=cls.mission, visit_date=today, reg_no=1, chief_complaint='두통')
        VisitDepartment.objects.create(visit=visit, user=cls.doctor)

    def client_for(self, user):
        client = APIClient()
        token, _ = Token.objects.get_or_create(user=user)
        client.credentials(HTTP_AUTHORIZATION=f'Token {token.key}')
        return client

    def url(self, path):
        return '/api/v1/' + path.format(m=self.mission.id)


class StaffPermissionTests(Fixture):
    def test_staff_sees_stats_stock_drugs(self):
        client = self.client_for(self.staff)
        for path in STAFF_PATHS:
            with self.subTest(path=path):
                self.assertEqual(client.get(self.url(path)).status_code, 200)

    def test_staff_blocked_from_accounts_and_settings(self):
        client = self.client_for(self.staff)
        for path in SUPERUSER_PATHS:
            with self.subTest(path=path):
                self.assertEqual(client.get(self.url(path)).status_code, 403)
        self.assertEqual(client.post('/api/v1/manage/missions/', {'country': 'X', 'start_date': '2027-01-01', 'end_date': '2027-01-02'}).status_code, 403)

    def test_plain_user_blocked_everywhere(self):
        client = self.client_for(self.plain)
        for path in STAFF_PATHS + SUPERUSER_PATHS:
            with self.subTest(path=path):
                self.assertEqual(client.get(self.url(path)).status_code, 403)

    def test_superuser_sees_all(self):
        client = self.client_for(self.admin)
        for path in STAFF_PATHS + SUPERUSER_PATHS:
            with self.subTest(path=path):
                self.assertEqual(client.get(self.url(path)).status_code, 200)

    def test_django_admin_superuser_only(self):
        """스태프는 Django admin에 로그인해도 못 들어간다"""
        self.client.force_login(self.staff)
        self.assertNotEqual(self.client.get('/admin/').status_code, 200)
        self.client.force_login(self.admin)
        self.assertEqual(self.client.get('/admin/').status_code, 200)

    def test_login_response_has_is_staff(self):
        self.staff.set_password(GOOD_PASSWORD)
        self.staff.save()
        res = APIClient().post('/api/v1/auth/login/', {'username': 'staff', 'password': GOOD_PASSWORD})
        self.assertEqual(res.status_code, 200)
        self.assertTrue(res.json()['is_staff'])
        self.assertFalse(res.json()['is_superuser'])


class AccountTests(Fixture):
    def test_create_account(self):
        client = self.client_for(self.admin)
        res = client.post('/api/v1/manage/accounts/', {'username': 'newdoc', 'name': '새의사', 'password': GOOD_PASSWORD, 'level': 'staff'})
        self.assertEqual(res.status_code, 201, res.content)
        user = User.objects.get(username='newdoc')
        self.assertTrue(user.is_staff and not user.is_superuser)
        self.assertTrue(user.check_password(GOOD_PASSWORD))
        self.assertNotIn('password', res.json())

    def test_weak_password_rejected(self):
        client = self.client_for(self.admin)
        for password in ['1234', '12345678', 'password']:
            with self.subTest(password=password):
                res = client.post('/api/v1/manage/accounts/', {'username': 'weak', 'name': '약함', 'password': password})
                self.assertEqual(res.status_code, 400)
        self.assertFalse(User.objects.filter(username='weak').exists())

    def test_duplicate_username(self):
        res = self.client_for(self.admin).post('/api/v1/manage/accounts/', {'username': 'staff', 'name': '중복', 'password': GOOD_PASSWORD})
        self.assertEqual(res.status_code, 400)

    def test_cannot_demote_or_disable_self(self):
        client = self.client_for(self.admin)
        url = f'/api/v1/manage/accounts/{self.admin.id}/'
        self.assertEqual(client.patch(url, {'level': 'staff'}).status_code, 400)
        self.assertEqual(client.patch(url, {'is_active': False}).status_code, 400)
        self.admin.refresh_from_db()
        self.assertTrue(self.admin.is_superuser and self.admin.is_active)

    def test_last_superuser_kept(self):
        """다른 최상위가 내 권한을 내리면 마지막 한 명은 남아야 한다"""
        other = User.objects.create_superuser('admin2', password='x', name='관리자2')
        client = self.client_for(other)
        self.assertEqual(client.patch(f'/api/v1/manage/accounts/{self.admin.id}/', {'level': 'none'}).status_code, 200)
        # 이제 사용 중인 최상위는 other 하나 → other 자신은 못 내리고, admin이 다시 올라와야 내릴 수 있다
        self.assertEqual(client.patch(f'/api/v1/manage/accounts/{other.id}/', {'level': 'none'}).status_code, 400)

    def test_disable_logs_out(self):
        client = self.client_for(self.admin)
        Token.objects.get_or_create(user=self.staff)
        self.assertEqual(client.patch(f'/api/v1/manage/accounts/{self.staff.id}/', {'is_active': False}).status_code, 200)
        self.assertFalse(Token.objects.filter(user=self.staff).exists())
        res = APIClient().post('/api/v1/auth/login/', {'username': 'staff', 'password': 'x'})
        self.assertEqual(res.status_code, 401)

    def test_set_password_logs_out(self):
        client = self.client_for(self.admin)
        Token.objects.get_or_create(user=self.staff)
        res = client.post(f'/api/v1/manage/accounts/{self.staff.id}/set-password/', {'password': GOOD_PASSWORD})
        self.assertEqual(res.status_code, 200)
        self.staff.refresh_from_db()
        self.assertTrue(self.staff.check_password(GOOD_PASSWORD))
        self.assertFalse(Token.objects.filter(user=self.staff).exists())
        self.assertEqual(client.post(f'/api/v1/manage/accounts/{self.staff.id}/set-password/', {'password': '1111'}).status_code, 400)

    def test_username_not_changed(self):
        self.client_for(self.admin).patch(f'/api/v1/manage/accounts/{self.staff.id}/', {'username': 'hacked', 'name': '이름만'})
        self.staff.refresh_from_db()
        self.assertEqual((self.staff.username, self.staff.name), ('staff', '이름만'))


class MyPasswordTests(Fixture):
    def test_change_own_password(self):
        client = self.client_for(self.plain)
        self.assertEqual(client.post('/api/v1/auth/password/', {'old_password': 'wrong', 'new_password': GOOD_PASSWORD}).status_code, 400)
        self.assertEqual(client.post('/api/v1/auth/password/', {'old_password': 'x', 'new_password': '1234'}).status_code, 400)
        self.assertEqual(client.post('/api/v1/auth/password/', {'old_password': 'x', 'new_password': GOOD_PASSWORD}).status_code, 200)
        self.plain.refresh_from_db()
        self.assertTrue(self.plain.check_password(GOOD_PASSWORD))
        self.assertFalse(Token.objects.filter(user=self.plain).exists())

    def test_needs_login(self):
        self.assertEqual(APIClient().post('/api/v1/auth/password/', {}).status_code, 401)


class MissionMemberTests(Fixture):
    def test_create_and_edit_mission(self):
        client = self.client_for(self.admin)
        res = client.post('/api/v1/manage/missions/', {'country': '마다가스카르', 'start_date': '2027-02-01', 'end_date': '2027-02-10'})
        self.assertEqual(res.status_code, 201, res.content)
        mid = res.json()['id']
        self.assertEqual(client.patch(f'/api/v1/manage/missions/{mid}/', {'end_date': '2027-01-01'}).status_code, 400)   # 시작보다 빠름
        self.assertEqual(client.patch(f'/api/v1/manage/missions/{mid}/', {'end_date': '2027-02-12'}).status_code, 200)

    def test_period_must_cover_visits(self):
        today = timezone.localdate()
        res = self.client_for(self.admin).patch(f'/api/v1/manage/missions/{self.mission.id}/', {'end_date': str(today - timedelta(days=1))})
        self.assertEqual(res.status_code, 400)

    def test_delete_mission(self):
        client = self.client_for(self.admin)
        self.assertEqual(client.delete(f'/api/v1/manage/missions/{self.mission.id}/').status_code, 400)     # 방문 있음
        self.assertTrue(Visit.objects.filter(mission=self.mission).exists())
        self.assertEqual(client.delete(f'/api/v1/manage/missions/{self.empty_mission.id}/').status_code, 204)

    def test_add_member(self):
        client = self.client_for(self.admin)
        res = client.post('/api/v1/manage/memberships/', {'mission': self.mission.id, 'user': self.staff.id, 'role': self.role_reception.id})
        self.assertEqual(res.status_code, 201, res.content)
        again = client.post('/api/v1/manage/memberships/', {'mission': self.mission.id, 'user': self.staff.id, 'role': self.role_doctor.id})
        self.assertEqual(again.status_code, 400)    # 한 미션 한 역할

    def test_member_with_records_locked(self):
        client = self.client_for(self.admin)
        url = f'/api/v1/manage/memberships/{self.member_doctor.id}/'
        self.assertEqual(client.patch(url, {'role': self.role_reception.id}).status_code, 400)
        self.assertEqual(client.delete(url).status_code, 400)
        self.assertTrue(MissionMembership.objects.filter(pk=self.member_doctor.pk).exists())

    def test_member_without_records(self):
        client = self.client_for(self.admin)
        url = f'/api/v1/manage/memberships/{self.member_plain.id}/'
        self.assertEqual(client.patch(url, {'role': self.role_doctor.id}).status_code, 200)
        self.assertEqual(client.delete(url).status_code, 204)

    def test_inactive_user_not_added(self):
        self.staff.is_active = False
        self.staff.save()
        res = self.client_for(self.admin).post('/api/v1/manage/memberships/', {'mission': self.empty_mission.id, 'user': self.staff.id, 'role': self.role_reception.id})
        self.assertEqual(res.status_code, 400)


class SecurityPass2Tests(Fixture):
    """보안 점검 (2차 수정분, 2026-12-27)"""

    def test_password_change_counts_toward_lock(self):
        """지금 비밀번호를 5번 틀리면 계정이 잠기고 그 로그인도 끊긴다 (훔친 토큰으로 비밀번호 맞혀 보기 막기)"""
        client = self.client_for(self.plain)
        for _ in range(4):
            self.assertEqual(client.post('/api/v1/auth/password/', {'old_password': 'wrong', 'new_password': GOOD_PASSWORD}).status_code, 400)
        res = client.post('/api/v1/auth/password/', {'old_password': 'wrong', 'new_password': GOOD_PASSWORD})
        self.assertEqual(res.status_code, 429)
        self.assertTrue(res.json()['locked'])
        self.assertFalse(Token.objects.filter(user=self.plain).exists())
        # 맞는 비밀번호로도 로그인 안 됨 (잠김)
        self.assertEqual(APIClient().post('/api/v1/auth/login/', {'username': 'plain', 'password': 'x'}).status_code, 429)

    def test_password_similar_to_name_rejected(self):
        res = self.client_for(self.admin).post('/api/v1/manage/accounts/',
                                               {'username': 'kimdoctor', 'name': 'kimdoctor2027', 'password': 'kimdoctor2027'})
        self.assertEqual(res.status_code, 400)

    def test_inactive_doctor_not_assignable(self):
        """사용 중지된 의사는 대기 인원 목록에 없고 배정받지 않는다"""
        self.doctor.is_active = False
        self.doctor.save()
        reception = User.objects.create_user('recep', password='x', name='접수')
        MissionMembership.objects.create(user=reception, mission=self.mission, role=self.role_reception)
        client = self.client_for(reception)
        ids = [d['id'] for d in client.get('/api/v1/visit-departments/wait-counts/').json()]
        self.assertNotIn(self.doctor.id, ids)
        visit = Visit.objects.get(mission=self.mission, reg_no=1)
        VisitDepartment.objects.filter(visit=visit).delete()
        res = client.post('/api/v1/visit-departments/', {'visit': visit.id, 'user': self.doctor.id})
        self.assertEqual(res.status_code, 400)

    def test_staff_cannot_select_unrelated_mission(self):
        """스태프는 최상위가 아니라 팀원인 미션만 고른다"""
        res = self.client_for(self.staff).post('/api/v1/auth/select-mission/', {'mission': self.mission.id})
        self.assertEqual(res.status_code, 400)

    def test_staff_cannot_escalate(self):
        """스태프는 계정 API로 자기 권한을 올릴 수 없다"""
        res = self.client_for(self.staff).patch(f'/api/v1/manage/accounts/{self.staff.id}/', {'level': 'superuser'})
        self.assertEqual(res.status_code, 403)
        self.staff.refresh_from_db()
        self.assertFalse(self.staff.is_superuser)
