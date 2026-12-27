"""
현장 API 권한 테스트 (보안 1차, 2026-12-27)

실행: python manage.py test clinic
- 역할 × API 권한 표 (ROLE_MATRIX): 역할마다 들어갈 수 있는 화면 API만 200, 나머지는 403
- 미션 범위: 같은 시기에 진행 중인 다른 미션(B)의 환자·방문·배정은 보이지도 고쳐지지도 않는다
- 진료팀·수술팀: 본인에게 배정된 환자만, 지난 미션의 내 배정도 이제는 못 연다
"""
from datetime import timedelta

from django.test import TestCase
from django.utils import timezone
from rest_framework.authtoken.models import Token
from rest_framework.test import APIClient

from accounts.models import User
from clinic.models import Mission, MissionMembership, Patient, Role, Visit, VisitDepartment

ROLE_NAMES = ['안내팀', '접수팀', '진료팀', '수술팀', '약국팀']


class Fixture(TestCase):
    """
    미션 A·B: 둘 다 오늘 진행 중 (같은 시기 다른 팀) / 미션 C: 지난 미션
    A: 안내·접수·진료(doctor, doctor2)·수술·약국 / B: 접수·진료 / C: doctor(지난 미션에도 있었음)
    """

    @classmethod
    def setUpTestData(cls):
        today = timezone.localdate()
        cls.today = today
        cls.roles = {name: Role.objects.create(name=name) for name in ROLE_NAMES}
        cls.mission_a = Mission.objects.create(country='A국', start_date=today - timedelta(days=3), end_date=today + timedelta(days=3))
        cls.mission_b = Mission.objects.create(country='B국', start_date=today - timedelta(days=3), end_date=today + timedelta(days=3))
        cls.mission_c = Mission.objects.create(country='C국', start_date=today - timedelta(days=400), end_date=today - timedelta(days=390))

        def member(username, mission, role):
            user = User.objects.filter(username=username).first() or User.objects.create_user(username, password='x', name=username)
            MissionMembership.objects.create(user=user, mission=mission, role=cls.roles[role])
            return user

        cls.info = member('info', cls.mission_a, '안내팀')
        cls.reception = member('reception', cls.mission_a, '접수팀')
        cls.doctor = member('doctor', cls.mission_a, '진료팀')
        cls.doctor2 = member('doctor2', cls.mission_a, '진료팀')
        cls.surgeon = member('surgeon', cls.mission_a, '수술팀')
        cls.pharmacy = member('pharmacy', cls.mission_a, '약국팀')
        cls.reception_b = member('reception_b', cls.mission_b, '접수팀')
        cls.doctor_b = member('doctor_b', cls.mission_b, '진료팀')
        member('doctor', cls.mission_c, '진료팀')   # doctor는 지난 미션 C에도 있었다
        cls.no_mission = User.objects.create_user('nomission', password='x', name='미션없음')
        cls.admin = User.objects.create_superuser('admin', password='x', name='관리자')

        def visit(name, mission, visit_date, reg_no):
            patient = Patient.objects.create(name_kr=name, sex='M', birth_year=1980)
            return Visit.objects.create(patient=patient, mission=mission, visit_date=visit_date, reg_no=reg_no, chief_complaint='두통')

        cls.visit_a = visit('환자A', cls.mission_a, today, 1)          # doctor 배정
        cls.visit_a2 = visit('환자A2', cls.mission_a, today, 2)        # 배정 없음
        cls.visit_b = visit('환자B', cls.mission_b, today, 1)          # doctor_b 배정
        cls.visit_c = visit('환자C', cls.mission_c, cls.mission_c.start_date, 1)   # 지난 미션, doctor 배정
        cls.patient_a, cls.patient_b, cls.patient_c = cls.visit_a.patient, cls.visit_b.patient, cls.visit_c.patient
        cls.orphan = Patient.objects.create(name_kr='등록만', sex='F', birth_year=1990)   # 방문 등록 전(체중 창을 닫은 경우)

        cls.vd_a = VisitDepartment.objects.create(visit=cls.visit_a, user=cls.doctor, assigned_by=cls.reception)
        cls.vd_b = VisitDepartment.objects.create(visit=cls.visit_b, user=cls.doctor_b, assigned_by=cls.reception_b)
        cls.vd_c = VisitDepartment.objects.create(visit=cls.visit_c, user=cls.doctor)

    def client_for(self, user):
        client = APIClient()
        if user is not None:
            token, _ = Token.objects.get_or_create(user=user)
            client.credentials(HTTP_AUTHORIZATION=f'Token {token.key}')
        return client

    def get(self, user, path):
        return self.client_for(user).get(f'/api/v1/{path}')


# 역할 × 화면 API (GET) - 들어갈 수 있는 역할. superuser는 항상 통과
ROLE_MATRIX = {
    'patients/': ['안내팀', '접수팀'],
    'visits/': ['접수팀'],
    'visit-departments/wait-counts/': ['안내팀', '접수팀', '진료팀', '수술팀'],
    'visit-departments/': ['진료팀', '수술팀'],
    'departments/': ['진료팀', '수술팀'],
    'drugs/': ['진료팀', '수술팀'],
    'drug-categories1/': ['진료팀', '수술팀', '약국팀'],
    'surgery-records/dressing-due/': ['안내팀', '접수팀', '수술팀'],
    'mission-stocks/': ['약국팀'],
    'visits/pharmacy-queue/': ['약국팀'],
    'visits/pharmacy-done/': ['약국팀'],
    'prescription-drugs/stats/': ['약국팀'],
    'manage/missions/': [],
    'manage/report/?mission=1': [],
}


class RoleMatrixTests(Fixture):
    def test_role_matrix(self):
        users = {'안내팀': self.info, '접수팀': self.reception, '진료팀': self.doctor, '수술팀': self.surgeon, '약국팀': self.pharmacy}
        for path, allowed in ROLE_MATRIX.items():
            for role, user in users.items():
                expected = 200 if role in allowed else 403
                with self.subTest(path=path, role=role):
                    self.assertEqual(self.get(user, path).status_code, expected)

    def test_superuser_passes_all(self):
        """권한에서는 막히지 않는다 (미션 멤버가 아니라 '진행 중인 미션 없음' 400이 나오는 API는 있음)"""
        for path in ROLE_MATRIX:
            path = path.replace('mission=1', f'mission={self.mission_a.id}')
            with self.subTest(path=path):
                self.assertIn(self.get(self.admin, path).status_code, (200, 400))

    def test_not_logged_in(self):
        for path in ROLE_MATRIX:
            with self.subTest(path=path):
                self.assertEqual(self.get(None, path).status_code, 401)

    def test_no_current_mission(self):
        """진행 중인 미션에 배정이 없으면(지난 미션만 있어도) 어디에도 못 들어간다"""
        for path in ROLE_MATRIX:
            with self.subTest(path=path):
                self.assertEqual(self.get(self.no_mission, path).status_code, 403)


class PatientScopeTests(Fixture):
    def names(self, user, query=''):
        data = self.get(user, f'patients/?page_size=500{query}').json()
        return {p['name_kr'] for p in data['results']}

    def test_search_only_current_mission(self):
        """scope를 안 보내도 이번 미션 환자(+ 아직 방문이 없는 환자)만"""
        for query in ('', '&scope=current_mission', '&search=환자'):
            with self.subTest(query=query):
                names = self.names(self.info, query)
                self.assertIn('환자A', names)
                self.assertNotIn('환자B', names)
                self.assertNotIn('환자C', names)
        self.assertIn('등록만', self.names(self.reception))

    def test_detail_other_mission(self):
        for user in (self.info, self.reception):
            with self.subTest(user=user.username):
                self.assertEqual(self.get(user, f'patients/{self.patient_b.id}/').status_code, 404)
                self.assertEqual(self.get(user, f'patients/{self.patient_c.id}/').status_code, 404)
                res = self.client_for(user).patch(f'/api/v1/patients/{self.patient_b.id}/', {'name_kr': '바꿈'}, format='json')
                self.assertEqual(res.status_code, 404)
                self.assertEqual(self.get(user, f'patients/{self.patient_a.id}/').status_code, 200)
        self.patient_b.refresh_from_db()
        self.assertEqual(self.patient_b.name_kr, '환자B')

    def test_detail_doctor_only_assigned(self):
        self.assertEqual(self.get(self.doctor, f'patients/{self.patient_a.id}/').status_code, 200)
        self.assertEqual(self.get(self.doctor2, f'patients/{self.patient_a.id}/').status_code, 404)
        self.assertEqual(self.get(self.doctor, f'patients/{self.patient_c.id}/').status_code, 404)   # 지난 미션의 내 환자


class VisitScopeTests(Fixture):
    def test_reception_other_mission(self):
        self.assertEqual(self.get(self.reception, f'visits/{self.visit_a.id}/').status_code, 200)
        self.assertEqual(self.get(self.reception, f'visits/{self.visit_b.id}/').status_code, 404)
        res = self.client_for(self.reception).patch(f'/api/v1/visits/{self.visit_b.id}/', {'chief_complaint': '바꿈'}, format='json')
        self.assertEqual(res.status_code, 404)
        self.visit_b.refresh_from_db()
        self.assertEqual(self.visit_b.chief_complaint, '두통')

    def test_doctor_only_assigned(self):
        self.assertEqual(self.get(self.doctor, f'visits/{self.visit_a.id}/').status_code, 200)
        self.assertEqual(self.get(self.doctor2, f'visits/{self.visit_a.id}/').status_code, 404)
        self.assertEqual(self.get(self.doctor, f'visits/{self.visit_a2.id}/').status_code, 404)
        self.assertEqual(self.get(self.doctor, f'visits/{self.visit_c.id}/').status_code, 404)
        res = self.client_for(self.doctor2).patch(f'/api/v1/visits/{self.visit_a.id}/', {'bp': '120/80'}, format='json')
        self.assertEqual(res.status_code, 404)


class AssignmentScopeTests(Fixture):
    def post(self, user, visit, doctor):
        return self.client_for(user).post('/api/v1/visit-departments/', {'visit': visit.id, 'user': doctor.id}, format='json')

    def test_reception_assign(self):
        self.assertEqual(self.post(self.reception, self.visit_a2, self.doctor2).status_code, 201)

    def test_reception_cannot_assign_other_mission_visit(self):
        self.assertIn(self.post(self.reception, self.visit_b, self.doctor).status_code, (400, 403))
        self.assertFalse(VisitDepartment.objects.filter(visit=self.visit_b, user=self.doctor).exists())

    def test_assign_only_doctors_of_the_mission(self):
        for doctor in (self.pharmacy, self.doctor_b, self.info):
            with self.subTest(doctor=doctor.username):
                self.assertEqual(self.post(self.reception, self.visit_a2, doctor).status_code, 400)
        self.assertEqual(self.post(self.reception, self.visit_a2, self.surgeon).status_code, 201)

    def test_reception_cannot_cancel_other_mission(self):
        res = self.client_for(self.reception).delete(f'/api/v1/visit-departments/{self.vd_b.id}/')
        self.assertIn(res.status_code, (403, 404))
        self.assertTrue(VisitDepartment.objects.filter(pk=self.vd_b.pk).exists())

    def test_doctor_old_mission_assignment(self):
        """지난 미션의 내 배정·처방은 더 이상 못 연다"""
        self.assertIn(self.get(self.doctor, f'visit-departments/{self.vd_c.id}/').status_code, (403, 404))
        self.assertIn(self.get(self.doctor, f'prescriptions/?visit_department={self.vd_c.id}').status_code, (403, 404))
        self.assertIn(self.get(self.doctor, f'prescriptions/?visit={self.visit_c.id}').status_code, (403, 404))
        self.assertEqual(self.get(self.doctor, f'visit-departments/{self.vd_a.id}/').status_code, 200)

    def test_doctor_other_doctor_assignment(self):
        self.assertEqual(self.get(self.doctor2, f'visit-departments/{self.vd_a.id}/').status_code, 403)


class MissionSelectTests(Fixture):
    """
    미션 선택 (2026-12-27): 진행 중인 미션이 둘 이상이면 고른 미션 하나의 역할·데이터만 쓴다.
    two_hats = 미션 A 접수팀 + 미션 B 진료팀 (B에서 visit_b에 배정됨)
    """

    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.two_hats = User.objects.create_user('twohats', password='x', name='두역할')
        MissionMembership.objects.create(user=cls.two_hats, mission=cls.mission_a, role=cls.roles['접수팀'])
        MissionMembership.objects.create(user=cls.two_hats, mission=cls.mission_b, role=cls.roles['진료팀'])
        VisitDepartment.objects.create(visit=cls.visit_b, user=cls.two_hats, assigned_by=cls.reception_b)

    def select(self, user, mission):
        return self.client_for(user).post('/api/v1/auth/select-mission/', {'mission': mission.id if mission else ''})

    def test_list_shows_both_missions(self):
        data = self.get(self.two_hats, 'auth/missions/').json()
        self.assertEqual({m['mission_id']: m['role'] for m in data['missions']},
                         {self.mission_a.id: '접수팀', self.mission_b.id: '진료팀'})
        self.assertIsNone(data['selected'])

    def test_role_follows_selected_mission(self):
        """A를 고르면 접수팀 API만, B를 고르면 진료팀 API만 (두 역할이 섞이지 않는다)"""
        self.assertEqual(self.select(self.two_hats, self.mission_a).status_code, 200)
        self.assertEqual(self.get(self.two_hats, 'visits/').status_code, 200)
        self.assertEqual(self.get(self.two_hats, 'visit-departments/').status_code, 403)

        self.assertEqual(self.select(self.two_hats, self.mission_b).status_code, 200)
        self.assertEqual(self.get(self.two_hats, 'visits/').status_code, 403)
        self.assertEqual(self.get(self.two_hats, 'visit-departments/').status_code, 200)
        self.assertEqual(self.get(self.two_hats, 'auth/missions/').json()['selected'], self.mission_b.id)

    def test_data_follows_selected_mission(self):
        self.select(self.two_hats, self.mission_a)
        names = {p['name_kr'] for p in self.get(self.two_hats, 'patients/?search=환자').json()['results']}
        self.assertIn('환자A', names)
        self.assertNotIn('환자B', names)
        self.assertEqual(self.get(self.two_hats, f'visits/{self.visit_b.id}/').status_code, 404)

        self.select(self.two_hats, self.mission_b)
        self.assertEqual(self.get(self.two_hats, f'patients/{self.patient_b.id}/').status_code, 200)
        self.assertEqual(self.get(self.two_hats, f'patients/{self.patient_a.id}/').status_code, 404)

    def test_cannot_select_other_or_past_mission(self):
        self.assertEqual(self.select(self.reception, self.mission_b).status_code, 400)   # 팀원이 아님
        self.assertEqual(self.select(self.doctor, self.mission_c).status_code, 400)      # 끝난 미션
        self.assertEqual(self.select(self.reception, None).status_code, 400)

    def test_login_resets_selection(self):
        """로그인할 때마다 다시 정한다 - 하나면 자동, 여러 개면 비움"""
        self.select(self.two_hats, self.mission_b)
        self.two_hats.set_password('Mada-gascar-2027')
        self.two_hats.save()
        from rest_framework.test import APIClient as Client
        Client().post('/api/v1/auth/login/', {'username': 'twohats', 'password': 'Mada-gascar-2027'})
        self.two_hats.refresh_from_db()
        self.assertIsNone(self.two_hats.selected_mission_id)

        self.reception.set_password('Mada-gascar-2027')
        self.reception.save()
        Client().post('/api/v1/auth/login/', {'username': 'reception', 'password': 'Mada-gascar-2027'})
        self.reception.refresh_from_db()
        self.assertEqual(self.reception.selected_mission_id, self.mission_a.id)

    def test_superuser_selects_any_active_mission(self):
        """관리자는 팀원이 아니어도 진행 중인 미션을 고를 수 있고, 팀 화면은 그 미션만 보인다"""
        ids = {m['mission_id'] for m in self.get(self.admin, 'auth/missions/').json()['missions']}
        self.assertEqual(ids, {self.mission_a.id, self.mission_b.id})
        self.assertEqual(self.select(self.admin, self.mission_c).status_code, 400)
        self.assertEqual(self.select(self.admin, self.mission_b).status_code, 200)
        names = {p['name_kr'] for p in self.get(self.admin, 'patients/?search=환자').json()['results']}
        self.assertIn('환자B', names)
        self.assertNotIn('환자A', names)
        self.assertEqual(self.get(self.admin, f'visits/{self.visit_a.id}/').status_code, 404)
