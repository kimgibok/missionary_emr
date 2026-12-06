from django.db import models
from django.conf import settings


class Mission(models.Model):
    country = models.CharField(max_length=100)
    start_date = models.DateField()
    end_date = models.DateField()

    def __str__(self):
        return f"{self.country} ({self.start_date} ~ {self.end_date})"


class Role(models.Model):
    """
    안내팀/접수팀/약국팀/진료팀/수술팀 등 역할 마스터.
    새 역할이 생기면 코드 수정 없이 admin에서 row 추가.
    """
    name = models.CharField(max_length=50, unique=True)

    def __str__(self):
        return self.name


class MissionMembership(models.Model):
    """
    같은 사람이 미션마다 다른 역할로 참여할 수 있어서
    User에 role을 고정하지 않고 이 테이블로 관리.
    한 미션 안에서 한 사람은 역할 하나만 가능.
    """
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    mission = models.ForeignKey(Mission, on_delete=models.CASCADE)
    role = models.ForeignKey(Role, on_delete=models.PROTECT)

    class Meta:
        unique_together = ("user", "mission")

    def __str__(self):
        return f"{self.user} - {self.mission} - {self.role}"


class Department(models.Model):
    """15개 진료과 마스터"""
    name = models.CharField(max_length=50, unique=True)

    def __str__(self):
        return self.name


class DrugCategory1(models.Model):
    """경구/외용/비타민/주사제/소아/추가 - 엑셀 시트 탭 기준"""
    name = models.CharField(max_length=50, unique=True)
    uses_dosage_schedule = models.BooleanField(
        default=False,
        help_text="체크하면 처방 시 1회량/1일횟수/일수로 입력, 해제하면 수량만 직접 입력",
    )

    def __str__(self):
        return self.name


class DrugCategory2(models.Model):
    """세부 약리분류 (구충제, 항생제 등) - cat1과 독립적"""
    name = models.CharField(max_length=50, unique=True)

    def __str__(self):
        return self.name
    
    
class Patient(models.Model):
    class Sex(models.TextChoices):
        MALE = "M", "남"
        FEMALE = "F", "여"

    name_kr = models.CharField(max_length=50)
    name_local = models.CharField(max_length=100, blank=True)
    sex = models.CharField(max_length=1, choices=Sex.choices)
    birth_year = models.PositiveIntegerField()

    def __str__(self):
        return f"{self.name_kr} ({self.birth_year})"
    

class Visit(models.Model):
    patient = models.ForeignKey(Patient, on_delete=models.CASCADE, related_name="visits")
    mission = models.ForeignKey(Mission, on_delete=models.CASCADE, related_name="visits")
    visit_date = models.DateField()
    reg_no = models.PositiveIntegerField()

    # 체중 - 나이 제한 없이 선택 입력 (보통 안내팀이 소아만 입력)
    weight = models.FloatField(null=True, blank=True)

    # vitals - 접수팀 입력(혈압, 맥박, 체온, 혈당, 임신여부)
    bp = models.CharField(max_length=20, blank=True)          # "120/80" 형태 문자열 
    pr = models.PositiveIntegerField(null=True, blank=True)
    bt = models.FloatField(null=True, blank=True)
    bst = models.FloatField(null=True, blank=True)
    is_preg = models.BooleanField(default=False)

    # 병력 체크박스
    has_htn = models.BooleanField(default=False)    # 고혈압
    has_dm = models.BooleanField(default=False)     # 당뇨
    has_tbc = models.BooleanField(default=False)    # 결핵
    has_hepatitis = models.BooleanField(default=False)    # 간염
    has_allergy = models.BooleanField(default=False)
    allergy_detail = models.CharField(max_length=200, blank=True)
    has_operation = models.BooleanField(default=False)
    operation_detail = models.CharField(max_length=200, blank=True)
    history_etc = models.CharField(max_length=200, blank=True)

    # 주호소
    chief_complaint = models.CharField(max_length=200, blank=True)
    symptom_duration = models.CharField(max_length=100, blank=True)

    # 약국 조제지 자동 출력 시각 (출력 PC가 두 대여도 한 장만 나오게, 의사가 완료 취소하면 비워서 다시 출력)
    slip_printed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        unique_together = ("mission", "visit_date", "reg_no")

    def __str__(self):
        return f"{self.patient.name_kr} - {self.mission} - {self.visit_date} #{self.reg_no}"
    

class VisitDepartment(models.Model):
    """
    이름과 달리 '진료과 배정'이 아니라 '의사 배정' 기록.
    의료봉사 특성상 의사 전공과 실제 담당 과가 다를 수 있어서
    배정 시점엔 과가 정해지지 않고, department는 Prescription에서 확정됨.
    """
    visit = models.ForeignKey(Visit, on_delete=models.CASCADE, related_name="visit_departments")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="assigned_visits")    # 배정의사
    assigned_by = models.ForeignKey(    # 배정한 사람(접수팀 또는 전과한 의사) - 진료팀은 본인이 한 배정만 취소 가능
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="assignments_made",
    )
    assigned_at = models.DateTimeField(auto_now_add=True)
    is_done = models.BooleanField(default=False)    # 진료완료
    done_at = models.DateTimeField(null=True, blank=True)   # 진료완료 시각 (완료 목록 최신순 정렬용, 완료 취소하면 비움)

    def __str__(self):
        return f"{self.visit} → {self.user}"
    
    
class Drug(models.Model):
    cat1 = models.ForeignKey(DrugCategory1, on_delete=models.PROTECT, related_name="drugs")
    cat2 = models.ForeignKey(DrugCategory2, on_delete=models.PROTECT, related_name="drugs")
    name = models.CharField(max_length=100)
    ingredient = models.CharField(max_length=200, blank=True)
    usage = models.CharField(max_length=200, blank=True)
    # 식약처 의약품 제품 허가정보에서 찾아 연결한 경우 (관리자 [약 정보 찾기]) - 없으면 빈 칸
    mfds_item_seq = models.CharField(max_length=20, blank=True)       # 식약처 품목기준코드
    ingredient_codes = models.CharField(max_length=200, blank=True)   # 식약처 주성분 코드 'M222857,M040624' (대체약 후보를 성분 코드로 찾는 데 쓸 예정)

    def __str__(self):
        return self.name
    

class DrugBatch(models.Model):
    class Source(models.TextChoices):
        DONATION = "donation", "후원"
        LOCAL = "local", "현지"
        PURCHASE = "purchase", "구매"
        LOCAL_PURCHASE = "local_purchase", "현지구매"
        ETC = "etc", "기타"

    drug = models.ForeignKey(Drug, on_delete=models.PROTECT, related_name="batches")
    source = models.CharField(max_length=20, choices=Source.choices)
    source_detail = models.CharField(max_length=100, blank=True)  # "기타" 선택 시 상세 내용
    received_date = models.DateField()  # 입고일
    expiry_date = models.DateField()
    unit_qty = models.PositiveIntegerField()
    unit_label = models.CharField(max_length=20)
    total_qty = models.PositiveIntegerField()   # 입고량
    remaining_qty = models.PositiveIntegerField()   # 창고 잔량

    def __str__(self):
        return f"{self.drug} - {self.expiry_date} (잔량 {self.remaining_qty})"
    
    
class MissionStock(models.Model):
    """
    창고 재고(DrugBatch) 중 이번 미션에 챙겨간 몫.
    처방 시 재고 차감은 여기서 이뤄짐 (DrugBatch가 아님).
    """
    drugbatch = models.ForeignKey(DrugBatch, on_delete=models.PROTECT, related_name="mission_stocks")
    mission = models.ForeignKey(Mission, on_delete=models.CASCADE, related_name="mission_stocks")
    allocated_qty = models.PositiveIntegerField()   # 이번 미션에 챙겨갼 양
    remaining_qty = models.PositiveIntegerField()   # 현장 잔량(처방 시 차감)
    donated_qty = models.PositiveIntegerField(default=0) # 현지 기부량(정산 시 입력)
    is_settled = models.BooleanField(default=False)     # 정산 완료 여부

    def __str__(self):
        return f"{self.drugbatch.drug} - {self.mission} (현장잔량 {self.remaining_qty})"
    
    
class Prescription(models.Model):
    """
    department는 여기서 확정됨 (VisitDepartment 배정 시점이 아니라
    의사가 실제 진료/처방하는 순간에 결정).
    """
    visit_department = models.ForeignKey(VisitDepartment, on_delete=models.CASCADE, related_name="prescriptions")
    department = models.ForeignKey(Department, on_delete=models.PROTECT, related_name="prescriptions")  # 진료 시점에 확정
    clinical_note = models.TextField(blank=True)
    is_dispensed = models.BooleanField(default=False)   # 약 수령 완료
    dispensed_at = models.DateTimeField(null=True, blank=True)  # 수령 시각 (수령 완료 목록 최신순 정렬용, 수령 취소하면 비움)

    def __str__(self):
        return f"{self.visit_department} - {self.department}"
    

class PrescriptionDrug(models.Model):
    prescription = models.ForeignKey(Prescription, on_delete=models.CASCADE, related_name="items")
    drug = models.ForeignKey(Drug, on_delete=models.PROTECT, related_name="prescription_items")

    dose_per_intake = models.FloatField(null=True, blank=True)        # 1회 복용량
    frequency_per_day = models.PositiveIntegerField(null=True, blank=True)  # 1일 복용횟수 (경구/소아약만)
    duration_days = models.PositiveIntegerField(null=True, blank=True)      # 복용일수 (경구/소아약만)
    quantity = models.PositiveIntegerField(default=0)   # 최종 수량, 재고차감 기준
    dispensed_stock = models.ForeignKey(    # 조제할 때 재고를 뺀 배치 (수령 취소 시 여기로 되돌림, 수령 전·취소 후엔 비어 있음)
        MissionStock, on_delete=models.PROTECT, null=True, blank=True, related_name="dispensed_items",
    )


    def save(self, *args, skip_recalculate=False, **kwargs):
        # 1회 복용량 × 1일 횟수 × 복용일수가 다 있으면 quantity 자동 계산
        # (외용약처럼 세 값이 없는 경우엔 quantity를 직접 입력한 값 그대로 사용)
        if not skip_recalculate and self.dose_per_intake and self.frequency_per_day and self.duration_days:
            self.quantity = round(self.dose_per_intake * self.frequency_per_day * self.duration_days)
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.prescription} - {self.drug} x{self.quantity}"

class SurgeryRecord(models.Model):
    """
    수술팀 기록 - 수술 또는 드레싱 한 건. 한 배정에 여러 건 가능(두 부위 수술 등).
    칸은 예전 종이 양식(OP list) 그대로: 진단명 · 수술명 · 집도의 · 비고. 연번은 저장하지 않고 날짜순으로 계산한다.
    드레싱은 original에 원래 수술을 연결하고, 진단명·수술명은 원래 수술의 것을 보여준다(비고만 적음).
    """
    class Kind(models.TextChoices):
        SURGERY = "surgery", "수술"
        DRESSING = "dressing", "드레싱"

    visit_department = models.ForeignKey(VisitDepartment, on_delete=models.CASCADE, related_name="surgery_records")
    kind = models.CharField(max_length=10, choices=Kind.choices, default=Kind.SURGERY)
    diagnosis = models.CharField(max_length=200, blank=True)    # 진단명
    procedure = models.CharField(max_length=200, blank=True)    # 수술명
    surgeon = models.ForeignKey(    # 집도의 - 기본은 배정받은 의사
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="surgeries",
    )
    note = models.CharField(max_length=300, blank=True)         # 비고
    original = models.ForeignKey(   # 드레싱일 때 원래 수술 (원래 수술을 지우면 비워짐)
        "self", on_delete=models.SET_NULL, null=True, blank=True, related_name="dressings",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.visit_department.visit} - {self.get_kind_display()} {self.procedure}"


class SurgeryRecordHistory(models.Model):
    """
    완료 후 수술 기록을 고친 이력 (사유 필수). 완료 전(작성 중) 수정은 남기지 않는다.
    changes = [{'field': 'procedure', 'label': '수술명', 'before': '...', 'after': '...'}, ...] - 화면에 보여줄 글자로 저장
    FK가 CASCADE라 기록을 지우면 이력도 사라지므로, 이력이 있는 기록은 삭제를 막는다.
    """
    record = models.ForeignKey(SurgeryRecord, on_delete=models.CASCADE, related_name="history")
    changes = models.JSONField()
    reason = models.CharField(max_length=200)
    edited_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True)
    edited_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.record} 수정 ({self.reason})"


class StockAdjustment(models.Model):
    """
    재고 직접 보정 이력 - 실제로 세어 본 수량이 시스템 숫자와 다를 때(파손·분실·계산 착오) 관리자가 고친 기록.
    창고 배치(drugbatch)나 미션 재고(mission_stock) 중 하나만 채운다.
    배분·정산처럼 규칙대로 자동으로 바뀌는 것은 여기에 남기지 않는다.
    """
    drugbatch = models.ForeignKey(DrugBatch, on_delete=models.CASCADE, null=True, blank=True, related_name="adjustments")
    mission_stock = models.ForeignKey(MissionStock, on_delete=models.CASCADE, null=True, blank=True, related_name="adjustments")
    before_qty = models.PositiveIntegerField()
    after_qty = models.PositiveIntegerField()
    reason = models.CharField(max_length=200)
    adjusted_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True)
    adjusted_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        target = self.drugbatch or self.mission_stock
        return f"{target}: {self.before_qty} → {self.after_qty} ({self.reason})"


class SiteConfig(models.Model):
    """
    현장 설정 - 행은 하나(pk=1)만 쓴다. SiteConfig.load()로 읽는다.
    time_zone: 현장 시간대(IANA 이름, 예: 'Asia/Phnom_Penh'). 비어 있으면 settings.TIME_ZONE.
    요청마다 clinic.middleware.SiteTimezoneMiddleware가 이 값으로 timezone.activate() 한다.
    """
    time_zone = models.CharField(max_length=64, blank=True)
    updated_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True)
    updated_at = models.DateTimeField(null=True, blank=True)

    @classmethod
    def load(cls):
        config, _ = cls.objects.get_or_create(pk=1)
        return config

    def __str__(self):
        return f"현장 설정 (시간대 {self.time_zone or '기본값'})"
