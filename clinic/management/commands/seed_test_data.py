"""
테스트 서버용 가짜 데이터 만들기 (2026-12-27) - 처음 들어온 테스터가 바로 눌러 볼 것이 있게.

    python manage.py migrate
    python manage.py seed_test_data          # 빈 DB에서만 된다 (미션·환자가 하나라도 있으면 멈춤)
    python manage.py createsuperuser         # 최상위 관리자는 따로 (비밀번호를 직접 정하도록)

만드는 것 (전부 가짜 - 실제 환자·약 데이터 없음):
- 역할 5 · 진료과 15 · 약품 분류 · 흔한 약 30종 + 창고 배치(유통기한 지난 배치·잔량 적은 배치 포함)
- '테스트 미션'(3일 전 시작, 3개월) + 미션 재고 배분
- 테스터 계정: 안내·접수·수술·약국·스태프 2개씩, 진료 3개 - 비밀번호는 무작위로 만들어 마지막에 표로 한 번만 보여 준다
- 가짜 환자 40명, 지난 3일 진료 기록(접수 → 배정 → 처방 → 완료 → 약 수령, 어제 수술 → 오늘 드레싱 예정)
- 오늘: 접수 대기 5 · 진료 대기 4(드레싱 1) · 조제 대기 2(1명은 '재고 확인')

매일 아침 그날 대기 환자만 더 넣기 (현장 화면은 '오늘' 기준이라 다음 날이면 대기 목록이 빈다):

    python manage.py seed_test_data --today  # 이미 있는 '테스트 미션'에 오늘 대기 환자만. 계정·테스터 기록은 그대로
                                             # 같은 날 두 번 돌려도 한 번만 들어간다 (PythonAnywhere Tasks로 매일 자동 실행)

테스트 서버 local_settings.py에 TEST_DAILY_SEED = True면 그날 첫 로그인 때 --today와 같은 일을 한다
(seed_today_on_login - accounts/views.py LoginView. PythonAnywhere 무료 계정은 예약 작업을 못 써서).

'오늘'은 관리자 [설정] 탭의 현장 시간대 기준이다. 자동으로 넣은 방문은 병력 '기타'에 MARKER가 적혀 있다.
"""
import io
import random
import secrets
from datetime import datetime, time, timedelta

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from accounts.models import User
from clinic.middleware import get_site_time_zone
from clinic.models import (
    Department, Drug, DrugBatch, DrugCategory1, DrugCategory2, Mission, MissionMembership, MissionStock,
    Patient, Prescription, PrescriptionDrug, Role, SurgeryRecord, Visit, VisitDepartment,
)

MISSION_NAME = '테스트 미션'
MARKER = '테스트용 자동 생성'   # 자동으로 넣은 방문의 병력 '기타' - 테스터가 알아보고, 같은 날 두 번 넣지 않는 데 쓴다

ROLES = ['안내팀', '접수팀', '진료팀', '수술팀', '약국팀']
DEPARTMENTS = ['CV', 'DM', 'DNT', 'ENDO(ED)', 'ENT', 'FM', 'GI', 'GS', 'NR(NU)', 'OBGY', 'OPH', 'OS', 'PED', 'PM', 'UR']

# 분류(cat1): 처방할 때 1회량·횟수·일수로 입력하는지
CATEGORIES = {'경구': True, '비타민': True, '소아': False, '외용': False, '주사제': False, '약속처방 - OS': False}

# (분류, 세부 분류, 약품명, 성분, 용법, 포장 단위 수량, 단위, 입고량)
DRUGS = [
    ('경구', '해열, 진통, 소염제', '타이레놀정 500mg', 'Acetaminophen 500mg', '1일 3회 식후', 100, '정', 2000),
    ('경구', '해열, 진통, 소염제', '이부프로펜정 400mg', 'Ibuprofen 400mg', '1일 3회 식후', 100, '정', 1500),
    ('경구', '항생제', '아목시실린캡슐 500mg', 'Amoxicillin 500mg', '1일 3회 식후', 100, '캡슐', 1000),
    ('경구', '항생제', '세파클러캡슐 250mg', 'Cefaclor 250mg', '1일 3회 식후', 100, '캡슐', 600),
    ('경구', '소화성궤양용제', '오메프라졸캡슐 20mg', 'Omeprazole 20mg', '1일 1회 아침 식전', 30, '캡슐', 600),
    ('경구', '소화성궤양용제', '파모티딘정 20mg', 'Famotidine 20mg', '1일 2회', 100, '정', 800),
    ('경구', '위장관운동', '돔페리돈정 10mg', 'Domperidone 10mg', '1일 3회 식전', 100, '정', 800),
    ('경구', '제산제', '알마겔정', 'Almagate 500mg', '1일 3회 식후', 100, '정', 1000),
    ('경구', '진경제', '부스코판정 10mg', 'Hyoscine butylbromide 10mg', '1일 3회', 100, '정', 600),
    ('경구', '지사제', '로페라미드캡슐 2mg', 'Loperamide 2mg', '설사할 때 1캡슐', 100, '캡슐', 300),
    ('경구', '변비약', '비사코딜정 5mg', 'Bisacodyl 5mg', '1일 1회 자기 전', 100, '정', 300),
    ('경구', '항히스타민제', '세티리진정 10mg', 'Cetirizine 10mg', '1일 1회 자기 전', 100, '정', 500),
    ('경구', '항히스타민제', '클로르페니라민정 4mg', 'Chlorpheniramine 4mg', '1일 3회', 100, '정', 400),
    ('경구', '진해거담제', '암브록솔정 30mg', 'Ambroxol 30mg', '1일 3회 식후', 100, '정', 1000),
    ('경구', '진해거담제', '덱스트로메토르판정 15mg', 'Dextromethorphan 15mg', '1일 3회', 100, '정', 600),
    ('경구', '구충제', '알벤다졸정 400mg', 'Albendazole 400mg', '1회 1정 (씹어서)', 10, '정', 300),
    ('경구', '혈압약', '암로디핀정 5mg', 'Amlodipine 5mg', '1일 1회 아침', 30, '정', 900),
    ('경구', '당뇨', '메트포르민정 500mg', 'Metformin 500mg', '1일 2회 식후', 100, '정', 1200),
    ('경구', '근이완제', '에페리손정 50mg', 'Eperisone 50mg', '1일 3회 식후', 100, '정', 900),
    ('경구', '부신피질호르몬제', '프레드니솔론정 5mg', 'Prednisolone 5mg', '의사 지시대로', 100, '정', 500),
    ('비타민', '비타민', '종합비타민정', 'Multivitamin', '1일 1회', 100, '정', 3000),
    ('비타민', '비타민', '비타민C정 500mg', 'Ascorbic acid 500mg', '1일 1회', 100, '정', 2000),
    ('소아', '해열, 진통, 소염제', '소아 해열시럽 100mL', 'Acetaminophen 32mg/mL', '체중에 맞춰 1일 3~4회', 1, '병', 120),
    ('소아', '항생제', '소아 항생제시럽 60mL', 'Amoxicillin 250mg/5mL', '1일 3회', 1, '병', 80),
    ('소아', '진해거담제', '소아 기침시럽 100mL', 'Ambroxol 15mg/5mL', '1일 3회', 1, '병', 80),
    ('외용', '상처+항생연고', '후시딘연고 10g', 'Fusidic acid 2%', '1일 2~3회 바름', 1, '개', 150),
    ('외용', '항진균제(무좀)', '케토코나졸크림 15g', 'Ketoconazole 2%', '1일 1~2회 바름', 1, '개', 100),
    ('외용', '파스(외용소염진통제)', '케토프로펜 파스', 'Ketoprofen 30mg', '1일 1~2매 붙임', 7, '매', 700),
    ('주사제', '국소마취제', '리도카인주 2% 20mL', 'Lidocaine HCl 2%', '수술 국소마취', 10, '병', 50),
    ('약속처방 - OS', 'OS(약속처방)', '약속처방(OS)', '에페리손 + 이부프로펜 + 위장약 3일분', '1일 3회 식후 1포', 1, '포', 300),
]

SURNAMES = '김이박최정강조윤장임한오서신권황안송류홍'
GIVEN = ['민준', '서연', '도윤', '지우', '하준', '서윤', '은우', '지아', '시우', '하윤', '주원', '수아', '예준', '지민', '유진', '현우']
LOCAL_FIRST = ['Rakoto', 'Rasoa', 'Andry', 'Hery', 'Fara', 'Noro', 'Tiana', 'Mamy', 'Lova', 'Haja', 'Voahangy', 'Feno', 'Toky', 'Nirina']
LOCAL_LAST = ['Rabe', 'Randria', 'Rasolo', 'Razafy', 'Ravelo', 'Rakotomalala', 'Andrianina', 'Rasoanaivo']

# (주호소, 진료과, 처방 약 이름들)
COMPLAINTS = [
    ('두통', 'FM', ['타이레놀정 500mg']),
    ('발열, 기침', 'FM', ['타이레놀정 500mg', '암브록솔정 30mg']),
    ('콧물, 재채기', 'ENT', ['세티리진정 10mg']),
    ('속쓰림', 'GI', ['오메프라졸캡슐 20mg', '알마겔정']),
    ('복통, 설사', 'GI', ['부스코판정 10mg', '로페라미드캡슐 2mg']),
    ('소화불량', 'GI', ['돔페리돈정 10mg', '파모티딘정 20mg']),
    ('허리 통증', 'OS', ['약속처방(OS)', '케토프로펜 파스']),
    ('무릎 통증', 'OS', ['이부프로펜정 400mg', '에페리손정 50mg', '케토프로펜 파스']),
    ('피부 가려움', 'FM', ['세티리진정 10mg', '케토코나졸크림 15g']),   # 클로르페니라민은 오늘 '재고 확인' 환자용으로 아껴 둔다
    ('상처', 'GS', ['후시딘연고 10g', '세파클러캡슐 250mg']),
    ('혈압 약 필요', 'CV', ['암로디핀정 5mg']),
    ('당뇨 약 필요', 'DM', ['메트포르민정 500mg']),
    ('기운이 없음', 'FM', ['종합비타민정', '비타민C정 500mg']),
    ('배에 벌레', 'FM', ['알벤다졸정 400mg']),
]
CHILD_COMPLAINTS = [
    ('열이 남', 'PED', ['소아 해열시럽 100mL']),
    ('기침', 'PED', ['소아 기침시럽 100mL']),
    ('귀가 아픔', 'PED', ['소아 항생제시럽 60mL', '소아 해열시럽 100mL']),
]
SURGERIES = [('Lipoma', 'mass removal'), ('Sebaceous cyst', 'cyst removal'), ('Abscess', 'I&D'), ('Ganglion', 'mass removal')]

# 테스터 계정: (아이디, 이름, 역할, 전문과, 스태프)
TESTERS = [
    ('t_info1', '안내 테스터1', '안내팀', None, False),
    ('t_info2', '안내 테스터2', '안내팀', None, False),
    ('t_recep1', '접수 테스터1', '접수팀', None, False),
    ('t_recep2', '접수 테스터2', '접수팀', None, False),
    ('t_doc1', '진료 테스터1', '진료팀', 'FM', False),
    ('t_doc2', '진료 테스터2', '진료팀', 'GI', False),
    ('t_doc3', '진료 테스터3', '진료팀', 'PED', False),
    ('t_surg1', '수술 테스터1', '수술팀', 'GS', False),
    ('t_surg2', '수술 테스터2', '수술팀', 'OS', False),
    ('t_pharm1', '약국 테스터1', '약국팀', None, False),
    ('t_pharm2', '약국 테스터2', '약국팀', None, False),
    ('t_staff1', '스태프 테스터1', None, None, True),
    ('t_staff2', '스태프 테스터2', None, None, True),
]


class Command(BaseCommand):
    help = '테스트 서버용 가짜 데이터(미션·테스터 계정·환자·진료 기록)를 빈 DB에 만든다'

    def add_arguments(self, parser):
        parser.add_argument('--seed', type=int, default=2027, help='무작위 값의 씨앗 (같은 값이면 같은 데이터)')
        parser.add_argument('--today', action='store_true',
                            help="이미 있는 '테스트 미션'에 오늘 대기 환자만 더 넣는다 (매일 아침 자동 실행용)")

    def handle(self, *args, **options):
        if options['today']:
            self.run_today(options['seed'])
            return
        # 현장 화면과 같은 '오늘' - 관리자 [설정] 탭의 시간대 (명령은 미들웨어를 거치지 않아서 직접 켠다)
        timezone.activate(get_site_time_zone())
        self.today = timezone.localdate()
        if Mission.objects.exists() or Patient.objects.exists():
            raise CommandError('이미 미션이나 환자가 있는 DB입니다. 테스트 데이터는 빈 DB(migrate 직후)에서만 만듭니다. '
                               '(실제 DB를 덮어쓰지 않으려고 멈췄습니다)')
        self.rng = random.Random(options['seed'])
        with transaction.atomic():
            self.make_masters()
            self.make_mission()
            passwords = self.make_testers()
            self.make_patients()
            for days_ago in (3, 2, 1):
                self.make_past_day(self.today - timedelta(days=days_ago))
            self.make_today()
        self.report(passwords)

    # ----- 도우미 -----

    def at(self, day, hour, minute=0):
        """그날 현장 시각 → 저장용 시각"""
        return timezone.make_aware(datetime.combine(day, time(hour, minute)))

    def birth_year(self, group):
        age = {'child': self.rng.randint(1, 15), 'adult': self.rng.randint(20, 64), 'old': self.rng.randint(65, 85)}[group]
        return self.today.year - age

    # ----- 기본 데이터 -----

    def make_masters(self):
        self.roles = {name: Role.objects.get_or_create(name=name)[0] for name in ROLES}
        self.depts = {name: Department.objects.get_or_create(name=name)[0] for name in DEPARTMENTS}
        cat1 = {}
        for name, schedule in CATEGORIES.items():
            obj, _ = DrugCategory1.objects.get_or_create(name=name)
            obj.uses_dosage_schedule = schedule
            obj.save()
            cat1[name] = obj
        self.drugs = {}
        self.batches = {}   # 약 이름 → [창고 배치]
        for c1, c2, name, ingredient, usage, unit_qty, unit, total in DRUGS:
            cat2, _ = DrugCategory2.objects.get_or_create(name=c2)
            drug = Drug.objects.create(cat1=cat1[c1], cat2=cat2, name=name, ingredient=ingredient, usage=usage)
            self.drugs[name] = drug
            expiry = self.today + timedelta(days=self.rng.randint(200, 900))
            batch = DrugBatch.objects.create(
                drug=drug, source='donation', source_detail='테스트 후원', received_date=self.today - timedelta(days=30),
                expiry_date=expiry, unit_qty=unit_qty, unit_label=unit, total_qty=total, remaining_qty=total)
            self.batches[name] = [batch]
        # 같은 약 두 번째 배치 - 유통기한이 이미 지난 것(약국 '(지남)' 표시), 현지 구매 배치
        extra = [('타이레놀정 500mg', -20, 'local_purchase', '현지 약국', 300),
                 ('아목시실린캡슐 500mg', 400, 'purchase', '', 300)]
        for name, expiry_days, source, detail, qty in extra:
            first = self.batches[name][0]
            self.batches[name].append(DrugBatch.objects.create(
                drug=first.drug, source=source, source_detail=detail, received_date=self.today - timedelta(days=10),
                expiry_date=self.today + timedelta(days=expiry_days), unit_qty=first.unit_qty, unit_label=first.unit_label,
                total_qty=qty, remaining_qty=qty))

    def make_mission(self):
        self.mission = Mission.objects.create(
            country='테스트 미션', start_date=self.today - timedelta(days=3), end_date=self.today + timedelta(days=90))
        # 창고의 60%쯤을 미션에 배분 (창고 = 입고 - 배분, 현장 = 배분)
        self.stocks = {}
        for name, batches in self.batches.items():
            for batch in batches:
                qty = max(1, int(batch.total_qty * 0.6))
                if name == '클로르페니라민정 4mg':
                    qty = 40    # 오늘 '재고 확인' 환자용 - 금방 모자라는 약
                batch.remaining_qty -= qty
                batch.save()
                stock = MissionStock.objects.create(drugbatch=batch, mission=self.mission, allocated_qty=qty, remaining_qty=qty)
                self.stocks.setdefault(name, []).append(stock)

    def make_testers(self):
        passwords = []
        self.team = {}
        for username, name, role, dept, staff in TESTERS:
            password = secrets.token_urlsafe(9)
            user = User.objects.create_user(username, password=password, name=name, is_staff=staff,
                                            primary_department=self.depts.get(dept))
            if role:
                MissionMembership.objects.create(user=user, mission=self.mission, role=self.roles[role])
                self.team.setdefault(role, []).append(user)
            passwords.append((username, name, role or '스태프(관리자 화면)', password))
        return passwords

    def make_patients(self):
        self.patients = {'child': [], 'adult': [], 'old': []}
        groups = ['child'] * 10 + ['adult'] * 22 + ['old'] * 8
        for group in groups:
            local = f'{self.rng.choice(LOCAL_FIRST)} {self.rng.choice(LOCAL_LAST)}'
            patient = Patient.objects.create(
                name_kr=self.rng.choice(SURNAMES) + self.rng.choice(GIVEN), name_local=local,
                sex=self.rng.choice('MF'), birth_year=self.birth_year(group))
            self.patients[group].append(patient)

    # ----- 진료 기록 -----

    def new_visit(self, day, reg_no, patient, intake=True, complaint=''):
        visit = Visit(patient=patient, mission=self.mission, visit_date=day, reg_no=reg_no, history_etc=MARKER)
        if patient.birth_year > self.today.year - 20:
            visit.weight = round(self.rng.uniform(8, 45), 1)
        if intake:
            visit.chief_complaint = complaint
            visit.symptom_duration = self.rng.choice(['1일', '3일', '1주', '한 달', '오래됨'])
            visit.pr = self.rng.randint(60, 100)
            visit.bt = round(self.rng.uniform(36.2, 38.4), 1)
            if patient.birth_year <= self.today.year - 20:
                visit.bp = f'{self.rng.randint(100, 160)}/{self.rng.randint(60, 100)}'
            visit.has_htn = '혈압' in complaint or self.rng.random() < 0.1
            visit.has_dm = '당뇨' in complaint
            if self.rng.random() < 0.08:
                visit.has_allergy = True
                visit.allergy_detail = '페니실린'
        visit.save()
        return visit

    def assign(self, visit, doctor, when, done=False):
        vd = VisitDepartment.objects.create(visit=visit, user=doctor, assigned_by=self.rng.choice(self.team['접수팀']),
                                            is_done=done, done_at=when + timedelta(minutes=30) if done else None)
        VisitDepartment.objects.filter(pk=vd.pk).update(assigned_at=when)
        return vd

    def prescribe(self, vd, dept, drug_names, note=''):
        rx = Prescription.objects.create(visit_department=vd, department=self.depts[dept], clinical_note=note)
        days = self.rng.choice([3, 5, 7])
        items = []
        for name in drug_names:
            drug = self.drugs[name]
            if drug.cat1.uses_dosage_schedule:
                item = PrescriptionDrug(prescription=rx, drug=drug, dose_per_intake=1,
                                        frequency_per_day=1 if '1일 1회' in drug.usage else 3, duration_days=days)
            else:
                item = PrescriptionDrug(prescription=rx, drug=drug, quantity=1 if drug.batches.first().unit_qty == 1 else 7)
            item.save()
            items.append(item)
        return rx, items

    def dispense(self, rx, items, when):
        """약 수령 - 처방 수량만큼 남은 배치(유통기한 안 지난 것 먼저)에서 뺀다"""
        for item in items:
            stocks = sorted(self.stocks[item.drug.name], key=lambda s: s.drugbatch.expiry_date < self.today)
            stock = next(s for s in stocks if s.remaining_qty >= item.quantity)
            stock.remaining_qty -= item.quantity
            stock.save()
            item.dispensed_stock = stock
            item.save(skip_recalculate=True)
        rx.is_dispensed = True
        rx.dispensed_at = when
        rx.save()

    def pick_case(self, patient):
        if patient.birth_year > self.today.year - 20:
            return self.rng.choice(CHILD_COMPLAINTS)
        return self.rng.choice(COMPLAINTS)

    def make_past_day(self, day):
        """지난 날 - 전부 접수 → 배정 → 처방 → 완료 → 약 수령까지 끝남. 어제·그제는 수술도"""
        # 수술 환자(성인 0·1·5·6·7번)는 일반 진료 표본에서 뺀다 - 같은 날 두 번 오지 않게
        surgery = {self.patients['adult'][i].id for i in (0, 1, 5, 6, 7)}
        everyone = [p for p in self.patients['child'] + self.patients['adult'] + self.patients['old'] if p.id not in surgery]
        today_patients = self.rng.sample(everyone, self.rng.randint(9, 12))
        doctors = self.team['진료팀']
        reg_no = 0
        for i, patient in enumerate(today_patients):
            reg_no += 1
            complaint, dept, drug_names = self.pick_case(patient)
            when = self.at(day, 9 + i // 2, (i % 2) * 30)
            visit = self.new_visit(day, reg_no, patient, complaint=complaint)
            doctor = doctors[2] if dept == 'PED' else self.rng.choice(doctors[:2])
            vd = self.assign(visit, doctor, when, done=True)
            rx, items = self.prescribe(vd, dept, drug_names)
            if i == 0:  # 전과 - 두 번째 의사도 보고 처방
                other = next(d for d in doctors if d != doctor)
                vd2 = self.assign(visit, other, when + timedelta(minutes=20), done=True)
                rx2, items2 = self.prescribe(vd2, 'FM', ['종합비타민정'], note='전과 후 추가 처방')
                self.dispense(rx2, items2, when + timedelta(hours=1))
            self.dispense(rx, items, when + timedelta(hours=1))

        # 수술 (그제·어제) - 어제 수술한 환자는 오늘 안내·접수 화면 '드레싱 예정'에 나온다
        if day >= self.today - timedelta(days=2):
            for k in range(2 if day == self.today - timedelta(days=2) else 3):
                reg_no += 1
                patient = self.patients['adult'][k + (0 if day < self.today - timedelta(days=1) else 5)]
                diagnosis, procedure = SURGERIES[(k + day.day) % len(SURGERIES)]
                surgeon = self.team['수술팀'][k % 2]
                when = self.at(day, 14 + k)
                visit = self.new_visit(day, reg_no, patient, complaint=f'혹 ({diagnosis})')
                vd = self.assign(visit, surgeon, when, done=True)
                record = SurgeryRecord.objects.create(visit_department=vd, kind='surgery', diagnosis=diagnosis,
                                                      procedure=procedure, surgeon=surgeon, note='테스트 수술')
                SurgeryRecord.objects.filter(pk=record.pk).update(created_at=when)
                rx, items = self.prescribe(vd, 'GS', ['세파클러캡슐 250mg', '타이레놀정 500mg'], note='수술 후 처방')
                self.dispense(rx, items, when + timedelta(hours=1))
            if day == self.today - timedelta(days=1):
                # 그제 수술한 환자 한 명이 어제 드레싱하러 옴
                patient = self.patients['adult'][0]
                original = SurgeryRecord.objects.filter(visit_department__visit__patient=patient, kind='surgery').first()
                reg_no += 1
                visit = self.new_visit(day, reg_no, patient, complaint='드레싱')
                vd = self.assign(visit, original.surgeon, self.at(day, 8, 30), done=True)
                SurgeryRecord.objects.create(visit_department=vd, kind='dressing', original=original,
                                             surgeon=original.surgeon, note='상처 깨끗함')
                rx, _ = self.prescribe(vd, 'GS', [], note='처방약 없이 (드레싱)')
                rx.is_dispensed = True
                rx.dispensed_at = self.at(day, 9)
                rx.save()

    def run_today(self, seed=2027):
        """--today / 그날 첫 로그인 - 넣은 방문 수를 돌려준다(이미 넣었으면 0)"""
        with timezone.override(get_site_time_zone()):
            self.today = timezone.localdate()
            self.rng = random.Random(f'{seed}-{self.today}')   # 날마다 다른 환자·주호소
            return self.handle_today()

    def handle_today(self):
        """--today: 이미 있는 테스트 미션에 오늘 대기 환자만 (계정·테스터가 넣은 기록은 건드리지 않음)"""
        self.mission = (Mission.objects.filter(country=MISSION_NAME, start_date__lte=self.today, end_date__gte=self.today)
                        .order_by('-start_date').first())
        if self.mission is None:
            raise CommandError(f"오늘 진행 중인 '{MISSION_NAME}'이 없습니다. 먼저 빈 DB에서 seed_test_data를 실행하세요.")
        self.team = {}
        for m in (MissionMembership.objects.filter(mission=self.mission, user__is_active=True)
                  .select_related('user', 'role').order_by('id')):
            self.team.setdefault(m.role.name, []).append(m.user)
        missing = [r for r in ('접수팀', '진료팀') if not self.team.get(r)]
        if missing:
            raise CommandError(f"테스트 미션에 {', '.join(missing)} 팀원이 없습니다. [계정] 탭에서 넣으세요.")
        self.depts = {d.name: d for d in Department.objects.all()}
        self.drugs = {d.name: d for d in Drug.objects.select_related('cat1')}
        self.stocks = {}
        for s in MissionStock.objects.filter(mission=self.mission, is_settled=False).select_related('drugbatch__drug'):
            self.stocks.setdefault(s.drugbatch.drug.name, []).append(s)
        patients = list(Patient.objects.filter(visits__mission=self.mission).distinct())
        self.patients = {'child': [p for p in patients if p.birth_year > self.today.year - 20],
                         'adult': [p for p in patients if p.birth_year <= self.today.year - 20], 'old': []}
        # 확인과 넣기를 한 트랜잭션에서 - SQLite IMMEDIATE라 두 사람이 동시에 로그인해도 한 번만 들어간다
        with transaction.atomic():
            if Visit.objects.filter(mission=self.mission, visit_date=self.today, history_etc=MARKER).exists():
                self.stdout.write(f'{self.today} 테스트 대기 환자는 이미 넣었습니다. 건너뜁니다.')
                return 0
            added = self.make_today()
        self.stdout.write(self.style.SUCCESS(
            f'{self.today} 테스트 대기 환자 {added}명을 넣었습니다 (접수 대기·진료 대기·조제 대기).'))
        return added

    def make_today(self):
        """
        오늘 - 조제 대기 2(1명은 재고 확인) · 진료 대기 3 + 드레싱 1(전에 수술한 환자가 있으면) · 접수 대기 5.
        등록번호는 오늘 이미 있는 번호 다음부터. 돌려주는 값 = 넣은 방문 수
        """
        now = timezone.now()
        today_ids = set(Visit.objects.filter(mission=self.mission, visit_date=self.today).values_list('patient_id', flat=True))
        surgery_patients = set(SurgeryRecord.objects.filter(
            kind='surgery', visit_department__visit__mission=self.mission).values_list('visit_department__visit__patient_id', flat=True))
        pool = [p for p in self.patients['child'] + self.patients['adult'] + self.patients['old']
                if p.id not in today_ids and p.id not in surgery_patients]
        self.rng.shuffle(pool)

        def take():
            """다시 온 환자 → 모자라면 새 환자"""
            if pool:
                patient = pool.pop()
            else:
                group = self.rng.choice(['child', 'adult', 'adult', 'old'])
                patient = Patient.objects.create(
                    name_kr=self.rng.choice(SURNAMES) + self.rng.choice(GIVEN),
                    name_local=f'{self.rng.choice(LOCAL_FIRST)} {self.rng.choice(LOCAL_LAST)}',
                    sex=self.rng.choice('MF'), birth_year=self.birth_year(group))
            today_ids.add(patient.id)
            return patient

        last = Visit.objects.filter(mission=self.mission, visit_date=self.today).order_by('-reg_no').first()
        reg_no = last.reg_no if last else 0
        added = 0
        doctors = self.team['진료팀']
        fm = self.depts.get('FM') or Department.objects.first()

        # 조제 대기 2 - 한 명은 보통, 한 명은 미션 재고보다 많이 처방해서 '재고 확인'
        for k in range(2):
            reg_no += 1
            added += 1
            visit = self.new_visit(self.today, reg_no, take(), complaint='피부 가려움' if k else '두통')
            vd = self.assign(visit, doctors[k % len(doctors)], now - timedelta(hours=2), done=True)
            rx = Prescription.objects.create(visit_department=vd, department=fm)
            if k:
                drug = self.drugs.get('클로르페니라민정 4mg') or next(iter(self.drugs.values()))
                most = max((s.remaining_qty for s in self.stocks.get(drug.name, [])), default=0)
                PrescriptionDrug(prescription=rx, drug=drug, quantity=most + 30).save(skip_recalculate=True)
            else:
                drug = self.drugs.get('타이레놀정 500mg')
                if drug and self.stocks.get(drug.name):
                    PrescriptionDrug(prescription=rx, drug=drug, dose_per_intake=1, frequency_per_day=3, duration_days=3).save()

        # 진료 대기 3
        for k in range(3):
            reg_no += 1
            added += 1
            patient = take()
            complaint, dept, _ = self.pick_case(patient)
            visit = self.new_visit(self.today, reg_no, patient, complaint=complaint)
            doctor = doctors[2] if dept == 'PED' and len(doctors) > 2 else doctors[k % min(2, len(doctors))]
            self.assign(visit, doctor, now - timedelta(minutes=40 - k * 10))

        # 드레싱 1 - 오늘 전에 수술했고 오늘 아직 안 온 환자 (집도의가 이 미션 수술팀이면)
        surgeons = set(u.id for u in self.team.get('수술팀', []))
        surgery = (SurgeryRecord.objects.filter(kind='surgery', visit_department__visit__mission=self.mission,
                                                visit_department__visit__visit_date__lt=self.today, surgeon_id__in=surgeons)
                   .exclude(visit_department__visit__patient_id__in=today_ids)
                   .select_related('visit_department__visit__patient', 'surgeon')
                   .order_by('-visit_department__visit__visit_date').first())
        if surgery:
            reg_no += 1
            added += 1
            patient = surgery.visit_department.visit.patient
            today_ids.add(patient.id)
            visit = self.new_visit(self.today, reg_no, patient, complaint='드레싱')
            self.assign(visit, surgery.surgeon, now - timedelta(minutes=15))

        # 접수 대기 5 (안내팀이 등록만 함 - 주호소 없음)
        for _ in range(5):
            reg_no += 1
            added += 1
            self.new_visit(self.today, reg_no, take(), intake=False)
        return added

    # ----- 결과 -----

    def report(self, passwords):
        out = self.stdout
        out.write(self.style.SUCCESS('\n테스트 데이터를 만들었습니다.'))
        out.write(f'  미션: {self.mission.country} ({self.mission.start_date} ~ {self.mission.end_date})')
        out.write(f'  약품 {Drug.objects.count()}종 · 환자 {Patient.objects.count()}명 · 방문 {Visit.objects.count()}건 '
                  f'(오늘 {Visit.objects.filter(visit_date=self.today).count()}건)')
        out.write('\n테스터 계정 - 이 표는 지금 한 번만 보입니다. 테스터에게 나눠 줄 곳에 옮겨 두세요.')
        out.write(f'  {"아이디":<10} {"이름":<10} {"역할":<14} 비밀번호')
        for username, name, role, password in passwords:
            out.write(f'  {username:<12} {name:<10} {role:<14} {password}')
        out.write('\n다음: python manage.py createsuperuser (최상위 관리자)')


def seed_today_on_login():
    """
    테스트 서버(settings.TEST_DAILY_SEED)에서 로그인할 때 부른다 - 그날 테스트 대기 환자를 아직 안 넣었으면 넣는다.
    이미 넣었으면 짧은 조회 한 번으로 끝난다. 테스트 미션이 없으면 CommandError (부르는 쪽이 로그만 남긴다).
    """
    with timezone.override(get_site_time_zone()):
        today = timezone.localdate()
    if Visit.objects.filter(mission__country=MISSION_NAME, visit_date=today, history_etc=MARKER).exists():
        return 0
    return Command(stdout=io.StringIO()).run_today()
