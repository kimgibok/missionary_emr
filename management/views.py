import re
from datetime import date
from io import BytesIO
from urllib.parse import quote
from zoneinfo import ZoneInfo, available_timezones

from django.db import transaction
from django.db.models import Case, Count, F, IntegerField, Q, Sum, Value, When
from django.db.models.deletion import ProtectedError
from django.db.models.functions import Coalesce
from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone
from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, Side
from rest_framework import generics, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts import lockout
from accounts.models import LoginLock, User
from clinic.drug_excel import INVALID_SHEET_CHARS, DrugImporter, export_workbook
from clinic.middleware import get_site_time_zone
from clinic.models import (
    Drug, DrugCategory1, DrugCategory2, DrugBatch, Mission, MissionMembership, MissionStock,
    Prescription, PrescriptionDrug, SiteConfig, StockAdjustment, SurgeryRecord, Visit,
)
from clinic.permissions import DOCTOR_ROLES

from . import mfds
from .accounts import MissionEditSerializer
from .permissions import IsStaffOrSuperUser, IsSuperUser
from .serializers import (
    DrugCategory1Serializer, DrugCategory2Serializer, DrugSerializer, DrugBatchSerializer,
    MissionSerializer, MissionStockSerializer, StockAdjustmentSerializer, return_to_warehouse,
)


# =====================================================
# 공용 도우미
# =====================================================

def get_mission_param(request):
    """?mission=<id> 로 고른 미션 (없거나 숫자가 아니면 400, 없는 미션이면 404)"""
    mission_id = request.query_params.get('mission', '')
    if not mission_id.isdigit():
        raise ValidationError({'detail': 'mission 쿼리 파라미터(미션 번호)가 필요합니다.'})
    return get_object_or_404(Mission, pk=mission_id)


def parse_count(value, label):
    """0 이상의 정수만 받는다 (문자·음수·소수·True/False는 400)"""
    if isinstance(value, bool):
        raise ValidationError({'detail': f'{label}은(는) 0 이상의 정수여야 합니다.'})
    try:
        number = int(value)
    except (TypeError, ValueError):
        raise ValidationError({'detail': f'{label}은(는) 0 이상의 정수여야 합니다.'})
    if number < 0 or str(number) != str(value).strip():
        raise ValidationError({'detail': f'{label}은(는) 0 이상의 정수여야 합니다.'})
    return number


def parse_adjustment(request):
    """보정 요청 body {remaining_qty, reason} 확인"""
    qty = parse_count(request.data.get('remaining_qty'), '보정할 잔량')
    reason = str(request.data.get('reason') or '').strip()
    if not reason:
        raise ValidationError({'detail': '보정 사유를 입력해주세요. (예: 파손 2개, 실사 결과)'})
    if len(reason) > 200:
        raise ValidationError({'detail': '보정 사유는 200자까지 입력할 수 있습니다.'})
    return qty, reason


def settle_stock(stock, donated):
    """
    미션 재고 하나 정산 - transaction.atomic() 안에서 부른다. 창고로 돌려준 양을 반환.
    오류 메시지에 약 이름을 넣어 한꺼번에 정산할 때도 어느 약인지 알 수 있게 한다.
    """
    name = f'{stock.drugbatch.drug.name} (유통기한 {stock.drugbatch.expiry_date})'
    if stock.is_settled:
        raise ValidationError({'detail': f'{name}: 이미 정산한 재고입니다.'})
    if donated > stock.remaining_qty:
        raise ValidationError({'detail': f'{name}: 기부량이 현장 잔량({stock.remaining_qty})보다 많습니다.'})
    # 조회한 뒤 다른 요청이 잔량·정산 상태를 바꿨으면 정산하지 않는다
    ok = MissionStock.objects.filter(
        id=stock.id, is_settled=False, remaining_qty=stock.remaining_qty,
    ).update(is_settled=True, donated_qty=donated)
    if not ok:
        raise ValidationError({'detail': f'{name}: 그 사이 재고가 바뀌었습니다. 새로고침 후 다시 정산하세요.'})
    returned = stock.remaining_qty - donated
    return_to_warehouse(stock.drugbatch_id, returned)
    return returned


def excel_response(content, ascii_name, filename):
    """엑셀 파일 응답 - 한글 파일명은 filename*(RFC 5987)로, 옛 브라우저용 filename은 영문으로 (화면은 apiDownload가 받는다)"""
    response = HttpResponse(content, content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
    response['Content-Disposition'] = f'attachment; filename="{ascii_name}"; filename*=UTF-8\'\'{quote(filename)}'
    return response


class ProtectedDeleteMixin:
    """다른 데이터가 쓰고 있어(PROTECT) 못 지우면 500 대신 400으로 알려준다"""
    protected_message = '다른 데이터에서 쓰고 있어 삭제할 수 없습니다.'

    def perform_destroy(self, instance):
        try:
            with transaction.atomic():
                instance.delete()
        except ProtectedError:
            raise ValidationError({'detail': self.protected_message})


# =====================================================
# 미션 탭
# =====================================================

class MissionListView(generics.ListCreateAPIView):
    """
    GET 관리자 화면 미션 칩 목록(스태프 이상) - 진행중인 미션 먼저, 이후 최신순
    POST 미션 추가(최상위만, [계정] 탭) - 수정·삭제는 accounts.MissionDetailView
    """

    def get_serializer_class(self):
        return MissionEditSerializer if self.request.method == 'POST' else MissionSerializer

    def get_permissions(self):
        return [IsSuperUser()] if self.request.method == 'POST' else [IsStaffOrSuperUser()]

    def get_queryset(self):
        today = timezone.localdate()
        return Mission.objects.annotate(
            active_order=Case(
                When(start_date__lte=today, end_date__gte=today, then=Value(0)),
                default=Value(1),
                output_field=IntegerField(),
            )
        ).order_by('active_order', '-start_date')


# =====================================================
# 약품 · 분류 CRUD
# =====================================================

class DrugCategory1ViewSet(ProtectedDeleteMixin, viewsets.ModelViewSet):
    queryset = DrugCategory1.objects.order_by('name')
    serializer_class = DrugCategory1Serializer
    permission_classes = [IsStaffOrSuperUser]
    protected_message = '이 분류를 쓰는 약품이 있어 삭제할 수 없습니다. 약품의 분류를 먼저 바꾸세요.'


class DrugCategory2ViewSet(ProtectedDeleteMixin, viewsets.ModelViewSet):
    queryset = DrugCategory2.objects.order_by('name')
    serializer_class = DrugCategory2Serializer
    permission_classes = [IsStaffOrSuperUser]
    protected_message = '이 세부 분류를 쓰는 약품이 있어 삭제할 수 없습니다. 약품의 분류를 먼저 바꾸세요.'


class DrugViewSet(ProtectedDeleteMixin, viewsets.ModelViewSet):
    """약품 (?search= 이름·성분, ?cat1=, ?cat2=)"""
    serializer_class = DrugSerializer
    permission_classes = [IsStaffOrSuperUser]
    protected_message = '입고 배치나 처방에 쓰인 약품이라 삭제할 수 없습니다.'

    def get_queryset(self):
        qs = Drug.objects.select_related('cat1', 'cat2').order_by('name')
        params = self.request.query_params
        if params.get('search'):
            qs = qs.filter(Q(name__icontains=params['search']) | Q(ingredient__icontains=params['search']))
        if params.get('cat1'):
            qs = qs.filter(cat1_id=params['cat1'])
        if params.get('cat2'):
            qs = qs.filter(cat2_id=params['cat2'])
        return qs

    @action(detail=False, methods=['get'], url_path='export')
    def export_excel(self, request):
        """약품 + 창고 배치 → 표준 양식 엑셀 (다시 고쳐서 [엑셀 올리기]로 올릴 수 있다)"""
        today = timezone.localdate()
        return excel_response(export_workbook(), f'drugs_{today}.xlsx', f'약품_창고재고_{today}.xlsx')

    @action(detail=False, methods=['post'], url_path='import')
    def import_excel(self, request):
        """
        약품 엑셀 올리기 (multipart: file, commit=1이면 실제로 넣기, 없으면 미리보기).
        표준 양식·옛 약품 리스트 양식 둘 다. 응답 {committed, format, summary, lines, errors}
        오류가 하나라도 있으면 아무것도 넣지 않는다 - 미리보기는 200으로 오류 목록을 보여주고, commit이면 400.
        """
        upload = request.FILES.get('file')
        if upload is None:
            raise ValidationError({'detail': '엑셀 파일을 골라주세요.'})
        if not upload.name.lower().endswith('.xlsx'):
            raise ValidationError({'detail': '.xlsx 엑셀 파일만 올릴 수 있습니다. (엑셀에서 "다른 이름으로 저장" → Excel 통합 문서)'})
        commit = str(request.data.get('commit', '')).lower() in ('1', 'true')
        # 식약처에서 비어 있는 성분·용법 채우기 (인터넷 필요) - 이름이 딱 맞는 품목만
        use_mfds = str(request.data.get('mfds', '')).lower() in ('1', 'true') and mfds.is_enabled()

        result = DrugImporter(lookup=mfds.auto_fill_values if use_mfds else None).run(upload, commit=commit)
        if commit and result['errors']:
            return Response({**result, 'detail': f'오류 {len(result["errors"])}개 - 아무것도 넣지 않았습니다.'}, status=400)
        return Response(result)

    @action(detail=False, methods=['get'], url_path='category-tree')
    def category_tree(self, request):
        """
        약품 탭 필터 선택지 - 약품이 있는 분류와 그 안의 세부 분류, 각각 약품 수.
        [{id, name, count, cat2: [{id, name, count}, ...]}, ...] 이름순
        """
        rows = (
            Drug.objects.values('cat1_id', 'cat1__name', 'cat2_id', 'cat2__name')
            .annotate(count=Count('id'))
        )
        tree = {}
        for r in rows:
            cat1 = tree.setdefault(r['cat1_id'], {'id': r['cat1_id'], 'name': r['cat1__name'], 'count': 0, 'cat2': []})
            cat1['count'] += r['count']
            cat1['cat2'].append({'id': r['cat2_id'], 'name': r['cat2__name'], 'count': r['count']})
        result = sorted(tree.values(), key=lambda c: c['name'])
        for cat1 in result:
            cat1['cat2'].sort(key=lambda c: c['name'])
        return Response(result)


# =====================================================
# 창고 재고 (DrugBatch) - 잔량은 배분·정산으로 자동, 실사 차이는 adjust로 직접 보정
# =====================================================

class DrugBatchViewSet(ProtectedDeleteMixin, viewsets.ModelViewSet):
    """창고 배치 (?drug=, ?search= 약 이름·성분), 약 이름·유통기한 순"""
    serializer_class = DrugBatchSerializer
    permission_classes = [IsStaffOrSuperUser]
    protected_message = '미션에 배분된 배치라 삭제할 수 없습니다. 미션 재고에서 배분을 먼저 지우세요.'

    def perform_destroy(self, instance):
        # 보정 이력은 숫자가 안 맞는 이유의 유일한 기록이라(지우면 CASCADE로 같이 사라진다) 남긴다
        if instance.adjustments.exists():
            raise ValidationError({
                'detail': '보정 이력이 있는 배치라 삭제할 수 없습니다. 잘못 입력한 거라면 [수정]으로 고치세요.'
            })
        super().perform_destroy(instance)

    def get_queryset(self):
        qs = DrugBatch.objects.select_related('drug__cat1', 'drug__cat2').order_by('drug__name', 'expiry_date', 'id')
        params = self.request.query_params
        if params.get('drug'):
            qs = qs.filter(drug_id=params['drug'])
        if params.get('search'):
            qs = qs.filter(Q(drug__name__icontains=params['search']) | Q(drug__ingredient__icontains=params['search']))
        return qs

    @action(detail=True, methods=['post'])
    def adjust(self, request, pk=None):
        """창고 잔량 직접 보정 {remaining_qty, reason} - 보정 이력이 남는다"""
        qty, reason = parse_adjustment(request)
        with transaction.atomic():
            batch = self.get_object()
            before = batch.remaining_qty
            DrugBatch.objects.filter(id=batch.id).update(remaining_qty=qty)
            StockAdjustment.objects.create(
                drugbatch=batch, before_qty=before, after_qty=qty, reason=reason, adjusted_by=request.user,
            )
        batch.refresh_from_db()
        return Response(self.get_serializer(batch).data)


# =====================================================
# 미션 재고 (MissionStock) - 배분·배분량 수정·삭제·정산·보정
# =====================================================

class MissionStockViewSet(viewsets.ModelViewSet):
    """미션 재고 (?mission= 필수에 가깝게 씀, ?search=), 약 이름·유통기한 순. used_qty = 실제로 수령된 양"""
    serializer_class = MissionStockSerializer
    permission_classes = [IsStaffOrSuperUser]

    def get_queryset(self):
        qs = (
            MissionStock.objects.select_related('drugbatch__drug__cat1', 'drugbatch__drug__cat2')
            .annotate(used_qty=Coalesce(Sum('dispensed_items__quantity'), 0))
            .order_by('drugbatch__drug__name', 'drugbatch__expiry_date', 'id')
        )
        params = self.request.query_params
        if params.get('mission'):
            qs = qs.filter(mission_id=params['mission'])
        if params.get('search'):
            qs = qs.filter(
                Q(drugbatch__drug__name__icontains=params['search']) |
                Q(drugbatch__drug__ingredient__icontains=params['search'])
            )
        return qs

    def perform_destroy(self, instance):
        """
        배분 취소 - 현장 잔량을 창고로 돌려준다. 조제에 쓰였거나, 정산이 끝났거나, 보정 이력이 있으면 못 지운다.
        보정 이력은 숫자가 안 맞는 이유의 유일한 기록이라(지우면 CASCADE로 같이 사라진다) 남긴다 - 정리하려면 기부량 0으로 정산.
        """
        if instance.is_settled:
            raise ValidationError({'detail': '정산이 끝난 재고는 삭제할 수 없습니다.'})
        if instance.dispensed_items.exists():
            raise ValidationError({'detail': '조제에 쓰인 재고라 삭제할 수 없습니다. 남은 만큼 배분량을 줄이세요.'})
        if instance.adjustments.exists():
            raise ValidationError({
                'detail': '보정 이력이 있는 재고라 삭제할 수 없습니다. 남은 양을 창고로 돌리려면 기부량 0으로 정산하세요.'
            })
        try:
            with transaction.atomic():
                return_to_warehouse(instance.drugbatch_id, instance.remaining_qty)
                instance.delete()
        except ProtectedError:   # 확인과 삭제 사이에 조제가 들어온 경우
            raise ValidationError({'detail': '조제에 쓰인 재고라 삭제할 수 없습니다. 남은 만큼 배분량을 줄이세요.'})

    @action(detail=True, methods=['post'])
    def adjust(self, request, pk=None):
        """현장 잔량 직접 보정 {remaining_qty, reason} - 정산 전만, 보정 이력이 남는다"""
        qty, reason = parse_adjustment(request)
        with transaction.atomic():
            stock = self.get_object()
            if stock.is_settled:
                raise ValidationError({'detail': '정산이 끝난 재고는 보정할 수 없습니다.'})
            before = stock.remaining_qty
            MissionStock.objects.filter(id=stock.id).update(remaining_qty=qty)
            StockAdjustment.objects.create(
                mission_stock=stock, before_qty=before, after_qty=qty, reason=reason, adjusted_by=request.user,
            )
        return Response(self.get_serializer(self.get_object()).data)

    @action(detail=True, methods=['post'])
    def settle(self, request, pk=None):
        """
        정산 {donated_qty} - 현장 잔량 중 기부량을 뺀 나머지를 창고로 돌려주고 정산 완료.
        현장 잔량은 '정산 때 남아 있던 양' 기록으로 그대로 둔다. 두 번 정산할 수 없다.
        """
        donated = parse_count(request.data.get('donated_qty', 0), '기부량')
        with transaction.atomic():
            stock = self.get_object()
            returned = settle_stock(stock, donated)

        warehouse_left = DrugBatch.objects.get(id=stock.drugbatch_id).remaining_qty
        return Response({
            'donated_qty': donated,
            'returned_qty': returned,
            'drugbatch_remaining_qty': warehouse_left,
        })

    @action(detail=False, methods=['post'], url_path='settle-bulk')
    def settle_bulk(self, request):
        """
        한꺼번에 정산 {items: [{id, donated_qty}, ...]} - 하나라도 안 되면 전부 취소(모두 정산 전 그대로).
        donated_qty를 빼면 0(기부 없음)으로 본다.
        """
        items = request.data.get('items')
        if not isinstance(items, list) or not items:
            raise ValidationError({'detail': '정산할 재고를 하나 이상 골라주세요.'})

        parsed = []
        for entry in items:
            if not isinstance(entry, dict):
                raise ValidationError({'detail': '정산 항목 형식이 올바르지 않습니다.'})
            stock_id = parse_count(entry.get('id'), '재고 번호')
            parsed.append((stock_id, parse_count(entry.get('donated_qty', 0), '기부량')))
        if len({stock_id for stock_id, _ in parsed}) != len(parsed):
            raise ValidationError({'detail': '같은 재고가 두 번 들어 있습니다.'})

        stocks = MissionStock.objects.select_related('drugbatch__drug').in_bulk([stock_id for stock_id, _ in parsed])
        returned_total = 0
        with transaction.atomic():
            for stock_id, donated in parsed:
                stock = stocks.get(stock_id)
                if stock is None:
                    raise ValidationError({'detail': f'없는 재고입니다. (번호 {stock_id}) 새로고침 후 다시 시도하세요.'})
                returned_total += settle_stock(stock, donated)

        return Response({'settled': len(parsed), 'returned_qty': returned_total})


class StockAdjustmentListView(generics.ListAPIView):
    """보정 이력 (?drugbatch= 또는 ?mission_stock=), 최신순"""
    serializer_class = StockAdjustmentSerializer
    permission_classes = [IsStaffOrSuperUser]

    def get_queryset(self):
        params = self.request.query_params
        qs = StockAdjustment.objects.select_related('adjusted_by').order_by('-adjusted_at', '-id')
        if params.get('drugbatch'):
            return qs.filter(drugbatch_id=params['drugbatch'])
        if params.get('mission_stock'):
            return qs.filter(mission_stock_id=params['mission_stock'])
        raise ValidationError({'detail': 'drugbatch 또는 mission_stock 쿼리 파라미터가 필요합니다.'})


# =====================================================
# 약 정보 찾기 - 식약처 의약품 제품 허가정보 API (준비할 때만 쓰는 인터넷 기능, management/mfds.py)
# =====================================================

class DrugInfoStatusView(APIView):
    """[약 정보 찾기]를 쓸 수 있는지 - 인증키가 설정됐는지만 본다(인터넷 연결은 찾을 때 확인)"""
    permission_classes = [IsStaffOrSuperUser]

    def get(self, request):
        return Response({'enabled': mfds.is_enabled()})


class DrugInfoSearchView(APIView):
    """품목명으로 식약처 허가 품목 찾기 (?q=) → 최대 20개. 인터넷이 없으면 503 + 안내 문구"""
    permission_classes = [IsStaffOrSuperUser]

    def get(self, request):
        query = request.query_params.get('q', '').strip()
        if len(query) < 2:
            raise ValidationError({'detail': '약 이름을 두 글자 이상 입력해 주세요.'})
        try:
            return Response({'results': mfds.search(query)})
        except mfds.MfdsError as err:
            return Response({'detail': str(err)}, status=err.status)


class DrugInfoMatchView(APIView):
    """
    우리 약 하나(?drug=<id>)에 맞는 식약처 품목 후보 - [식약처에서 한꺼번에 찾기]가 약마다 부른다.
    {drug_id, query, status: exact|likely|multiple|none, candidates, best}
    """
    permission_classes = [IsStaffOrSuperUser]

    def get(self, request):
        drug = get_object_or_404(Drug, pk=request.query_params.get('drug') or 0)
        try:
            return Response({'drug_id': drug.id, **mfds.match(drug.name)})
        except mfds.MfdsError as err:
            return Response({'detail': str(err)}, status=err.status)


class DrugInfoDetailView(APIView):
    """식약처 품목 하나의 상세 → 성분·용법·주성분 코드 등 약품 칸에 넣을 값 + 참고 정보"""
    permission_classes = [IsStaffOrSuperUser]

    def get(self, request, item_seq):
        try:
            return Response(mfds.detail(item_seq))
        except mfds.MfdsError as err:
            return Response({'detail': str(err)}, status=err.status)


# =====================================================
# 설정 - 잠긴 계정 (로그인 5번 틀림 → 15분 잠금, accounts/lockout.py)
# =====================================================

class LoginLockListView(APIView):
    """지금 잠겨 있는 아이디 목록 (풀리는 시각 순) - [설정] 탭 '잠긴 계정'"""
    permission_classes = [IsSuperUser]

    def get(self, request):
        now = timezone.now()
        locks = list(LoginLock.objects.filter(locked_until__gt=now).order_by('locked_until'))
        names = dict(User.objects.filter(username__in=[l.username for l in locks]).values_list('username', 'name'))

        def wall(dt):
            return timezone.localtime(dt).strftime('%m/%d %H:%M')

        return Response({
            'fails': lockout.lock_fails(),
            'minutes': lockout.lock_minutes(),
            'results': [
                {
                    'id': l.id,
                    'username': l.username,
                    'name': names.get(l.username, ''),      # 없는 아이디면 '' (누가 아이디를 맞혀 보는 중일 수 있음)
                    'is_user': l.username in names,
                    'failed_count': l.failed_count,
                    'locked_at': wall(l.locked_at) if l.locked_at else '',
                    'locked_until': wall(l.locked_until),
                    'remaining_minutes': max(1, -(-int((l.locked_until - now).total_seconds()) // 60)),
                }
                for l in locks
            ],
        })


class LoginLockUnlockView(APIView):
    """잠금 풀기 - 그 아이디의 기록을 지운다(틀린 횟수도 0)"""
    permission_classes = [IsSuperUser]

    def post(self, request, pk):
        lock = get_object_or_404(LoginLock, pk=pk)
        lockout.clear(lock.username)
        return Response({'username': lock.username})


# =====================================================
# 설정 - 현장 시간대
# =====================================================

class SiteConfigView(APIView):
    """
    GET: 현장 시간대 + 서버 기준 오늘 날짜·지금 시각 (설정 실수를 바로 알아보게)
    PATCH {time_zone}: 시간대 변경 (IANA 이름, 예: 'Asia/Phnom_Penh'). 다음 요청부터 모든 기기에 적용된다.
    시각 글자(server_time 등)는 서버가 현장 시간대로 만들어 준다 - 기기 시간대가 달라도 서버 기준으로 보이게.
    """
    permission_classes = [IsSuperUser]

    def get(self, request):
        return Response(self.site_config_data())

    def patch(self, request):
        name = str(request.data.get('time_zone') or '').strip()
        if name not in available_timezones():
            raise ValidationError({'detail': f'알 수 없는 시간대입니다: {name or "(빈 값)"}. 예: Asia/Phnom_Penh'})
        with transaction.atomic():
            config = SiteConfig.load()
            config.time_zone = name
            config.updated_by = request.user
            config.updated_at = timezone.now()
            config.save()
        # 이 요청은 바꾸기 전 시간대로 시작했으므로 새 시간대로 다시 켜서 응답한다
        timezone.activate(ZoneInfo(name))
        return Response(self.site_config_data())

    @staticmethod
    def site_config_data():
        config = SiteConfig.objects.filter(pk=1).select_related('updated_by').first()
        now = timezone.localtime()
        updated_by = config.updated_by if config else None
        return {
            'time_zone': get_site_time_zone(),
            'is_default': not (config and config.time_zone),    # 관리자 화면에서 아직 안 골랐으면 True
            'server_today': timezone.localdate(),
            'server_time': now.strftime('%H:%M'),
            'server_wall': now.strftime('%Y-%m-%dT%H:%M:%S'),   # 기기 시계와 비교용 (현장 벽시계 시각)
            'utc_offset': now.strftime('%z'),                    # '+0700'
            'updated_by_name': (updated_by.name or updated_by.username) if updated_by else '',
            'updated_at': timezone.localtime(config.updated_at).strftime('%Y-%m-%d %H:%M') if config and config.updated_at else '',
        }


# =====================================================
# 통계 - 화면(API)과 엑셀이 같은 계산을 쓴다
# =====================================================

AGE_SEX_COLUMNS = [('소아', 'M'), ('소아', 'F'), ('성인', 'M'), ('성인', 'F')]


def age_group(visit_date, birth_year):
    """소아 = 19세 이하, 성인 = 20세 이상 (나이 = 방문연도 − 출생연도)"""
    return '소아' if visit_date.year - birth_year <= 19 else '성인'


def compute_visit_stats(mission, visit_date=None):
    """
    진료과별 환자 수 - 진료 완료된 배정의 처방 기준.
    같은 과 처방이 여러 건이어도 그 방문은 1명, 두 과를 본 방문은 각 과에 1명씩.
    visit_date를 주면 그날 방문만 (날짜별 진료과 표)
    """
    base = Prescription.objects.filter(visit_department__visit__mission=mission, visit_department__is_done=True)
    if visit_date is not None:
        base = base.filter(visit_department__visit__visit_date=visit_date)
    rows = (
        base
        .values(
            'department__name',
            visit_id=F('visit_department__visit_id'),
            visit_date=F('visit_department__visit__visit_date'),
            patient_id=F('visit_department__visit__patient_id'),
            sex=F('visit_department__visit__patient__sex'),
            birth_year=F('visit_department__visit__patient__birth_year'),
        )
        .distinct()
    )

    visits = {}         # 방문 id → (소아/성인, 성별)
    patients = set()
    dept_counts = {}    # (진료과, 소아/성인, 성별) → 방문 수
    seen = set()        # (방문, 진료과) 중복 방지
    for r in rows:
        key = (r['visit_id'], r['department__name'])
        if key in seen:
            continue
        seen.add(key)
        group = (age_group(r['visit_date'], r['birth_year']), r['sex'])
        visits[r['visit_id']] = group
        patients.add(r['patient_id'])
        dept_key = (r['department__name'],) + group
        dept_counts[dept_key] = dept_counts.get(dept_key, 0) + 1

    by_age_sex = {col: 0 for col in AGE_SEX_COLUMNS}
    for group in visits.values():
        by_age_sex[group] += 1

    return {
        'total_visits': len(visits),
        'total_patients': len(patients),
        'by_age_sex': [{'age_group': a, 'sex': s, 'count': by_age_sex[(a, s)]} for a, s in AGE_SEX_COLUMNS],
        'rows': [
            {'department': d, 'age_group': a, 'sex': s, 'count': c}
            for (d, a, s), c in sorted(dept_counts.items(), key=lambda x: (x[0][0], x[0][1] != '소아', x[0][2]))
        ],
    }


def compute_drug_stats(mission):
    """
    약 통계 - 수령 처리된 약만 센다.
    by_cat1·by_cat2: 분류별 사용량 / by_department: 진료과별 사용량·약 종수·환자 수 / department_drugs: 진료과 × 약
    prep: 다음 미션 준비표 - 약마다 챙겨 간 양·쓴 양·남은 양·기부량·하루 평균(수령 처리가 있던 날 평균)
    """
    items = PrescriptionDrug.objects.filter(
        prescription__visit_department__visit__mission=mission, prescription__is_dispensed=True,
    )

    def by(field):
        return [
            {'name': r[field] or '(없음)', 'total_quantity': r['total'], 'drug_kinds': r['kinds']}
            for r in items.values(field).annotate(total=Sum('quantity'), kinds=Count('drug', distinct=True))
            .order_by('-total', field)
        ]

    by_department = [
        {
            'name': r['prescription__department__name'], 'total_quantity': r['total'],
            'drug_kinds': r['kinds'], 'patients': r['patients'],
        }
        for r in items.values('prescription__department__name')
        .annotate(
            total=Sum('quantity'), kinds=Count('drug', distinct=True),
            patients=Count('prescription__visit_department__visit', distinct=True),
        )
        .order_by('-total', 'prescription__department__name')
    ]
    department_drugs = [
        {'department': r['prescription__department__name'], 'drug_name': r['drug__name'], 'total_quantity': r['total']}
        for r in items.values('prescription__department__name', 'drug__name')
        .annotate(total=Sum('quantity'))
        .order_by('prescription__department__name', '-total', 'drug__name')
    ]

    # ----- 다음 미션 준비표 -----
    days_worked = (
        Prescription.objects.filter(visit_department__visit__mission=mission, is_dispensed=True)
        .values('visit_department__visit__visit_date').distinct().count()
    )
    used = {r['drug_id']: r['total'] for r in items.values('drug_id').annotate(total=Sum('quantity'))}
    prep = {}
    for r in (
        MissionStock.objects.filter(mission=mission)
        .values('drugbatch__drug_id', 'drugbatch__drug__name', 'drugbatch__drug__cat1__name')
        .annotate(allocated=Sum('allocated_qty'), remaining=Sum('remaining_qty'), donated=Sum('donated_qty'))
    ):
        prep[r['drugbatch__drug_id']] = {
            'drug_name': r['drugbatch__drug__name'], 'cat1_name': r['drugbatch__drug__cat1__name'],
            'allocated_qty': r['allocated'], 'remaining_qty': r['remaining'], 'donated_qty': r['donated'],
        }
    # 미션 재고 없이 쓰인 약(예전 데이터)도 표에 넣는다
    for drug in Drug.objects.filter(id__in=set(used) - set(prep)).select_related('cat1'):
        prep[drug.id] = {
            'drug_name': drug.name, 'cat1_name': drug.cat1.name,
            'allocated_qty': 0, 'remaining_qty': 0, 'donated_qty': 0,
        }
    prep_rows = []
    for drug_id, row in prep.items():
        used_qty = used.get(drug_id, 0)
        prep_rows.append({
            'drug_id': drug_id, **row, 'used_qty': used_qty,
            'daily_avg': round(used_qty / days_worked, 1) if days_worked else 0,
        })
    prep_rows.sort(key=lambda r: (r['cat1_name'], r['drug_name']))

    return {
        'by_cat1': by('drug__cat1__name'),
        'by_cat2': by('drug__cat2__name'),
        'by_department': by_department,
        'department_drugs': department_drugs,
        'days_worked': days_worked,
        'prep': prep_rows,
    }


def compute_daily_stats(mission):
    """
    날짜별 환자 수 - registered: 안내팀 방문 등록 / done: 진료 완료(compute_visit_stats와 같은 기준 - 진료 완료된 배정의 처방이 있는 방문)
    / dispensed: 약 수령 처리된 방문. 소아·성인·성별은 진료 완료 기준. 등록만 있고 진료가 없던 날도 나온다.
    """
    days = {}

    def day(date):
        return days.setdefault(date, {
            'date': date, 'registered': 0, 'done': 0, 'dispensed': 0, 'child': 0, 'adult': 0, 'male': 0, 'female': 0,
        })

    for r in Visit.objects.filter(mission=mission).values('visit_date').annotate(c=Count('id')):
        day(r['visit_date'])['registered'] = r['c']

    done = (
        Prescription.objects.filter(visit_department__visit__mission=mission, visit_department__is_done=True)
        .values(
            visit_id=F('visit_department__visit_id'),
            visit_date=F('visit_department__visit__visit_date'),
            sex=F('visit_department__visit__patient__sex'),
            birth_year=F('visit_department__visit__patient__birth_year'),
        )
        .distinct()
    )
    for r in done:
        row = day(r['visit_date'])
        row['done'] += 1
        row['child' if age_group(r['visit_date'], r['birth_year']) == '소아' else 'adult'] += 1
        row['male' if r['sex'] == 'M' else 'female'] += 1

    dispensed = (
        Prescription.objects.filter(visit_department__visit__mission=mission, is_dispensed=True)
        .values('visit_department__visit__visit_date')
        .annotate(c=Count('visit_department__visit', distinct=True))
    )
    for r in dispensed:
        day(r['visit_department__visit__visit_date'])['dispensed'] = r['c']

    rows = [days[d] for d in sorted(days)]
    # 날짜마다 진료과 × 소아/성인 × 성별 (진료 날짜가 많지 않아 한 번에 담는다 - 화면은 드롭다운으로 고르기만)
    for r in rows:
        day_stats = compute_visit_stats(mission, r['date'])
        r['by_department'] = day_stats['rows']
        r['by_age_sex'] = day_stats['by_age_sex']
    keys = ('registered', 'done', 'dispensed', 'child', 'adult', 'male', 'female')
    return {'rows': rows, 'total': {k: sum(r[k] for r in rows) for k in keys}}


def compute_doctor_stats(mission):
    """
    의사별 진료 수 - 진료 완료된 배정의 처방 기준(환자 통계와 같은 기준).
    patients: 진료한 환자(방문) 수, prescriptions: 처방 건수, departments: 그 의사가 처방한 진료과별 환자 수.
    doctors = 이번 미션 진료팀·수술팀 멤버만(0명 포함). 진료팀·수술팀이 아닌 계정(관리자 테스트 등)이 쓴 처방은
    others에 건수만 모은다 - 환자 통계에는 들어가므로, 숫자가 안 맞을 때 이유를 알 수 있게.
    수술팀은 is_surgeon과 surgeries·dressings(집도의 기준 수술·드레싱 기록 수)를 같이 준다.
    """
    base = Prescription.objects.filter(visit_department__visit__mission=mission, visit_department__is_done=True)
    doctors = {}
    others = {'prescriptions': 0, 'visits': set(), 'names': set()}

    def doctor(user, is_surgeon):
        return doctors.setdefault(user.id, {
            'doctor_id': user.id,
            'name': user.name or user.username,
            'department_code': user.primary_department.name if user.primary_department else None,
            'is_surgeon': is_surgeon,
            'patients': 0, 'prescriptions': 0, 'child': 0, 'adult': 0, 'departments': {},
            'surgeries': 0, 'dressings': 0,
        })

    for m in (
        MissionMembership.objects.filter(mission=mission, role__name__in=DOCTOR_ROLES)
        .select_related('user__primary_department', 'role')
    ):
        doctor(m.user, m.role.name == '수술팀')

    for r in (
        SurgeryRecord.objects.filter(visit_department__visit__mission=mission, surgeon_id__in=list(doctors))
        .values('surgeon_id', 'kind').annotate(c=Count('id'))
    ):
        doctors[r['surgeon_id']]['surgeries' if r['kind'] == SurgeryRecord.Kind.SURGERY else 'dressings'] = r['c']

    seen_visits = set()
    for p in base.select_related(
        'department', 'visit_department__user__primary_department', 'visit_department__visit__patient',
    ):
        vd = p.visit_department
        if vd.user_id not in doctors:   # 이번 미션 진료팀·수술팀이 아님
            others['prescriptions'] += 1
            others['visits'].add(vd.visit_id)
            others['names'].add(vd.user.name or vd.user.username)
            continue
        d = doctors[vd.user_id]
        d['prescriptions'] += 1
        visit = vd.visit
        if (vd.user_id, visit.id) not in seen_visits:
            seen_visits.add((vd.user_id, visit.id))
            d['patients'] += 1
            d['child' if age_group(visit.visit_date, visit.patient.birth_year) == '소아' else 'adult'] += 1
        # 같은 의사·같은 방문·같은 과 처방이 여러 건이어도 그 과에 1명
        d['departments'].setdefault(p.department.name, set()).add(visit.id)

    result = []
    for d in doctors.values():
        d['departments'] = sorted(
            ({'name': name, 'count': len(ids)} for name, ids in d['departments'].items()),
            key=lambda x: (-x['count'], x['name']),
        )
        result.append(d)
    result.sort(key=lambda d: (-d['patients'], d['name']))
    return {
        'doctors': result,
        'others': {
            'prescriptions': others['prescriptions'], 'patients': len(others['visits']),
            'names': sorted(others['names']),
        },
    }


def compute_surgery_stats(mission):
    """
    수술 통계 - 수술 기록(SurgeryRecord) 기준. 완료 전 기록도 넣는다(수술은 이미 한 것이므로 - 완료를 깜빡해도 리스트에서 빠지지 않게).
    surgeries: 예전 종이 양식(OP list)과 같은 칸 - 전체 연번·일자·일자별 연번·등록번호·이름·성별·나이·진단명·수술명·집도의·비고
              (날짜순, 같은 날은 기록한 순서). 드레싱은 리스트에 넣지 않고 건수만 센다.
    daily: 날짜마다 수술·드레싱 건수 / by_procedure: 수술명별(대소문자·앞뒤 공백 무시) / by_surgeon: 집도의별 수술·드레싱
    """
    records = (
        SurgeryRecord.objects.filter(visit_department__visit__mission=mission)
        .select_related('visit_department__visit__patient', 'surgeon')
        .order_by('visit_department__visit__visit_date', 'id')
    )
    surgeries, daily, by_procedure, by_surgeon = [], {}, {}, {}
    day_seq = {}
    patients = set()
    for r in records:
        visit = r.visit_department.visit
        day = daily.setdefault(visit.visit_date, {'date': visit.visit_date, 'surgeries': 0, 'dressings': 0})
        surgeon = (r.surgeon.name or r.surgeon.username) if r.surgeon else '(없음)'
        per_surgeon = by_surgeon.setdefault(surgeon, {'name': surgeon, 'surgeries': 0, 'dressings': 0})
        if r.kind == SurgeryRecord.Kind.DRESSING:
            day['dressings'] += 1
            per_surgeon['dressings'] += 1
            continue
        day['surgeries'] += 1
        per_surgeon['surgeries'] += 1
        patients.add(visit.patient_id)
        key = r.procedure.strip().lower()
        by_procedure.setdefault(key, {'name': r.procedure.strip(), 'count': 0})['count'] += 1
        day_seq[visit.visit_date] = day_seq.get(visit.visit_date, 0) + 1
        surgeries.append({
            'id': r.id,
            'seq': len(surgeries) + 1,
            'date': visit.visit_date,
            'day_seq': day_seq[visit.visit_date],
            'reg_no': visit.reg_no,
            'name': visit.patient.name_kr,
            'sex': visit.patient.sex,
            'age': visit.visit_date.year - visit.patient.birth_year,
            'diagnosis': r.diagnosis,
            'procedure': r.procedure,
            'surgeon': '' if r.surgeon is None else surgeon,
            'note': r.note,
        })
    days = [daily[d] for d in sorted(daily)]
    return {
        'surgeries': surgeries,
        'daily': days,
        'by_procedure': sorted(by_procedure.values(), key=lambda x: (-x['count'], x['name'].lower())),
        'by_surgeon': sorted(by_surgeon.values(), key=lambda x: (-x['surgeries'], -x['dressings'], x['name'])),
        'total': {
            'surgeries': len(surgeries),
            'dressings': sum(d['dressings'] for d in days),
            'patients': len(patients),
            'days': sum(1 for d in days if d['surgeries'] > 0),
        },
    }


# ----- 한 장 보고서 (통계 탭) -----

# 보고서 연령 구간: 소아 0–19 / 성인 20–64 / 노년 65+ (나이 = 방문연도 − 출생연도)
REPORT_AGE_GROUPS = [
    {'key': 'child', 'label': '소아', 'range': '0–19세'},
    {'key': 'adult', 'label': '성인', 'range': '20–64세'},
    {'key': 'elder', 'label': '노년', 'range': '65세 이상'},
]


def report_age_group(visit_date, birth_year):
    age = visit_date.year - birth_year
    if age <= 19:
        return 'child'
    return 'adult' if age <= 64 else 'elder'


def parse_report_date(request):
    """?date=YYYY-MM-DD (없으면 None = 미션 전체)"""
    value = request.query_params.get('date', '')
    if not value:
        return None
    try:
        return date.fromisoformat(value)
    except ValueError:
        raise ValidationError({'detail': 'date는 YYYY-MM-DD 형식이어야 합니다.'})


def compute_report(mission, visit_date=None):
    """
    통계 탭 한 장 보고서 - 전부 **진료 완료** 기준(진료 완료된 배정의 처방이 있는 방문).
    연인원 = 진료한 방문 수(같은 사람이 이틀 오면 2), 실인원 = 중복을 뺀 환자 수.
    visit_date를 주면 숫자·연령·진료과·의사·수술이 그날 기준. daily(날짜별)는 늘 미션 전체(고른 날은 화면에서 표시).
    """
    group_keys = [g['key'] for g in REPORT_AGE_GROUPS]

    def empty_groups():
        return {k: 0 for k in group_keys}

    rows = (
        Prescription.objects.filter(visit_department__visit__mission=mission, visit_department__is_done=True)
        .values(
            visit_id=F('visit_department__visit_id'),
            visit_date=F('visit_department__visit__visit_date'),
            patient_id=F('visit_department__visit__patient_id'),
            sex=F('visit_department__visit__patient__sex'),
            birth_year=F('visit_department__visit__patient__birth_year'),
            dept_name=F('department__name'),
            doctor_id=F('visit_department__user_id'),
        )
        .distinct()
    )

    visits = {}         # 방문 id → {date, patient, group, sex} (미션 전체)
    dept_visits = {}    # 진료과 → {방문 id} (고른 범위)
    doctor_visits = {}  # 의사 id → {'visits': {방문 id}, 'departments': {과: {방문 id}}} (고른 범위)
    for r in rows:
        visits.setdefault(r['visit_id'], {
            'date': r['visit_date'], 'patient': r['patient_id'], 'sex': r['sex'],
            'group': report_age_group(r['visit_date'], r['birth_year']),
        })
        if visit_date is not None and r['visit_date'] != visit_date:
            continue
        dept_visits.setdefault(r['dept_name'], set()).add(r['visit_id'])
        doc = doctor_visits.setdefault(r['doctor_id'], {'visits': set(), 'departments': {}})
        doc['visits'].add(r['visit_id'])
        doc['departments'].setdefault(r['dept_name'], set()).add(r['visit_id'])

    # ----- 날짜별 (미션 전체) -----
    daily = {}
    for v in visits.values():
        day = daily.setdefault(v['date'], {'date': v['date'], 'visits': 0, 'male': 0, 'female': 0, **empty_groups()})
        day['visits'] += 1
        day[v['group']] += 1
        day['male' if v['sex'] == 'M' else 'female'] += 1
    daily_rows = [daily[d] for d in sorted(daily)]

    scope = {vid: v for vid, v in visits.items() if visit_date is None or v['date'] == visit_date}

    # ----- 핵심 숫자 -----
    prev_visits = None
    if visit_date is not None:
        earlier = [d for d in daily_rows if d['date'] < visit_date]
        prev_visits = earlier[-1]['visits'] if earlier else None
    days_worked = len(daily_rows)
    totals = {
        'visits': len(scope),
        'patients': len({v['patient'] for v in scope.values()}),
        'daily_avg': round(len(visits) / days_worked, 1) if days_worked else 0,
        'prev_visits': prev_visits,     # 고른 날의 전 진료일 연인원 (전체 기간이면 None)
    }

    # ----- 연령 · 성별 -----
    age_sex = {k: {'M': 0, 'F': 0} for k in group_keys}
    for v in scope.values():
        age_sex[v['group']][v['sex']] += 1
    age_sex_rows = [
        {**g, 'male': age_sex[g['key']]['M'], 'female': age_sex[g['key']]['F'],
         'total': age_sex[g['key']]['M'] + age_sex[g['key']]['F']}
        for g in REPORT_AGE_GROUPS
    ]

    # ----- 진료과별 (두 과를 본 방문은 각 과에 1명) -----
    departments = []
    for name, ids in dept_visits.items():
        row = {'name': name, 'total': len(ids), **empty_groups()}
        for vid in ids:
            row[visits[vid]['group']] += 1
        departments.append(row)
    departments.sort(key=lambda r: (-r['total'], r['name']))

    # ----- 의사별 (이번 미션 진료팀·수술팀, 0명 포함) -----
    doctors = {}
    for m in (
        MissionMembership.objects.filter(mission=mission, role__name__in=DOCTOR_ROLES)
        .select_related('user__primary_department', 'role')
    ):
        doctors[m.user_id] = {
            'doctor_id': m.user_id,
            'name': m.user.name or m.user.username,
            'department_code': m.user.primary_department.name if m.user.primary_department else None,
            'is_surgeon': m.role.name == '수술팀',
            'patients': 0, 'departments': [], 'surgeries': 0, 'dressings': 0, **empty_groups(),
        }
    others = set()      # 진료팀·수술팀이 아닌 계정(관리자 테스트 등)이 본 방문
    for doctor_id, doc in doctor_visits.items():
        if doctor_id not in doctors:
            others |= doc['visits']
            continue
        d = doctors[doctor_id]
        d['patients'] = len(doc['visits'])
        for vid in doc['visits']:
            d[visits[vid]['group']] += 1
        d['departments'] = sorted(
            ({'name': name, 'count': len(ids)} for name, ids in doc['departments'].items()),
            key=lambda x: (-x['count'], x['name']),
        )

    # ----- 수술 (수술 기록 기준 - 완료 전 기록도 넣는다, 수술 통계와 같음) -----
    records = SurgeryRecord.objects.filter(visit_department__visit__mission=mission)
    if visit_date is not None:
        records = records.filter(visit_department__visit__visit_date=visit_date)
    surgery = {'surgeries': 0, 'dressings': 0, 'patients': 0, 'by_procedure': []}
    by_procedure, surgery_patients = {}, set()
    for r in records.values('kind', 'procedure', 'surgeon_id', patient_id=F('visit_department__visit__patient_id')):
        is_surgery = r['kind'] == SurgeryRecord.Kind.SURGERY
        if r['surgeon_id'] in doctors:
            doctors[r['surgeon_id']]['surgeries' if is_surgery else 'dressings'] += 1
        if not is_surgery:
            surgery['dressings'] += 1
            continue
        surgery['surgeries'] += 1
        surgery_patients.add(r['patient_id'])
        key = r['procedure'].strip().lower()
        by_procedure.setdefault(key, {'name': r['procedure'].strip(), 'count': 0})['count'] += 1
    surgery['patients'] = len(surgery_patients)
    surgery['by_procedure'] = sorted(by_procedure.values(), key=lambda x: (-x['count'], x['name'].lower()))

    # ----- 개요: 참여 인원 (역할별) -----
    roles = (
        MissionMembership.objects.filter(mission=mission)
        .values('role__name').annotate(c=Count('id')).order_by('-c', 'role__name')
    )
    staff = [{'role': r['role__name'], 'count': r['c']} for r in roles]

    return {
        'mission': {
            'id': mission.id, 'country': mission.country,
            'start_date': mission.start_date, 'end_date': mission.end_date,
        },
        'date': visit_date,
        'days_worked': days_worked,
        'staff': {
            'total': sum(s['count'] for s in staff),
            'medical': sum(s['count'] for s in staff if s['role'] in DOCTOR_ROLES),
            'roles': staff,
        },
        'age_groups': REPORT_AGE_GROUPS,
        'totals': totals,
        'daily': daily_rows,
        'age_sex': age_sex_rows,
        'departments': departments,
        'doctors': sorted(doctors.values(), key=lambda d: (d['is_surgeon'], -d['patients'], d['name'])),
        'doctors_others': len(others),
        'surgery': surgery,
    }


class ReportView(APIView):
    """통계 탭 한 장 보고서 (?mission=&date=) - date 없으면 미션 전체, 있으면 그날 기준 (전부 진료 완료 기준)"""
    permission_classes = [IsStaffOrSuperUser]

    def get(self, request):
        return Response(compute_report(get_mission_param(request), parse_report_date(request)))


class SurgeryStatsView(APIView):
    """수술 통계 (?mission=) - 수술 리스트(예전 OP list 양식 칸) · 날짜별 · 수술명별 · 집도의별"""
    permission_classes = [IsStaffOrSuperUser]

    def get(self, request):
        return Response(compute_surgery_stats(get_mission_param(request)))


class VisitStatsView(APIView):
    """
    환자 통계 (?mission=) - 소아/성인 × 성별 × 진료과별 환자 수, 전체 방문 수·실제 환자 수
    + daily(날짜별 등록·진료 완료·약 수령) + doctors(의사별 진료 수·진료과별)
    """
    permission_classes = [IsStaffOrSuperUser]

    def get(self, request):
        mission = get_mission_param(request)
        doctor_stats = compute_doctor_stats(mission)
        return Response({
            **compute_visit_stats(mission),
            'daily': compute_daily_stats(mission),
            'doctors': doctor_stats['doctors'],
            'doctors_others': doctor_stats['others'],   # 진료팀이 아닌 계정이 쓴 처방 (의사별에서 뺀 것)
        })


class DrugStatsView(APIView):
    """약 통계 (?mission=) - 분류별·진료과별 사용량, 다음 미션 준비표"""
    permission_classes = [IsStaffOrSuperUser]

    def get(self, request):
        return Response(compute_drug_stats(get_mission_param(request)))


# =====================================================
# 엑셀 export - 통계 시트 4개 + 분류(cat1)별 미션 재고 시트
# =====================================================

SEX_LABEL = {'M': '남', 'F': '여'}


def add_visit_stats_sheet(wb, stats):
    ws = wb.create_sheet('환자 통계')
    ws.append(['전체 방문 수', stats['total_visits'], '실제 환자 수', stats['total_patients']])
    ws.append([])
    headers = [f'{a} {SEX_LABEL[s]}' for a, s in AGE_SEX_COLUMNS]
    ws.append(['진료과', *headers, '합계'])
    table = {}
    for r in stats['rows']:
        table.setdefault(r['department'], {})[(r['age_group'], r['sex'])] = r['count']
    for dept, counts in table.items():
        values = [counts.get(col, 0) for col in AGE_SEX_COLUMNS]
        ws.append([dept, *values, sum(values)])
    by_age_sex = {(r['age_group'], r['sex']): r['count'] for r in stats['by_age_sex']}
    values = [by_age_sex[col] for col in AGE_SEX_COLUMNS]
    ws.append(['전체 (방문 기준)', *values, sum(values)])


def add_daily_doctor_sheets(wb, daily, doctor_stats):
    doctors = doctor_stats['doctors']
    ws = wb.create_sheet('날짜별')
    ws.append(['날짜', '등록', '진료 완료', '약 수령', '소아', '성인', '남', '여'])
    keys = ('registered', 'done', 'dispensed', 'child', 'adult', 'male', 'female')
    for r in daily['rows']:
        ws.append([str(r['date']), *[r[k] for k in keys]])
    ws.append(['합계', *[daily['total'][k] for k in keys]])

    ws = wb.create_sheet('날짜별 진료과')
    headers = [f'{a} {SEX_LABEL[s]}' for a, s in AGE_SEX_COLUMNS]
    ws.append(['날짜', '진료과', *headers, '합계'])
    for r in daily['rows']:
        table = {}
        for x in r['by_department']:
            table.setdefault(x['department'], {})[(x['age_group'], x['sex'])] = x['count']
        for dept, counts in table.items():
            values = [counts.get(col, 0) for col in AGE_SEX_COLUMNS]
            ws.append([str(r['date']), dept, *values, sum(values)])

    ws = wb.create_sheet('의사별')
    ws.append(['의사', '팀', '전문과', '진료 환자 수', '처방 건수', '소아', '성인', '수술', '드레싱'])
    for d in doctors:
        ws.append([
            d['name'], '수술팀' if d['is_surgeon'] else '진료팀', d['department_code'] or '',
            d['patients'], d['prescriptions'], d['child'], d['adult'], d['surgeries'], d['dressings'],
        ])
    others = doctor_stats['others']
    if others['prescriptions']:
        ws.append([])
        ws.append([f"진료팀·수술팀이 아닌 계정({', '.join(others['names'])})이 쓴 처방 {others['prescriptions']}건"
                   f"(환자 {others['patients']}명)은 의사별에 넣지 않았습니다."])

    ws = wb.create_sheet('의사×진료과')
    ws.append(['의사', '진료과', '환자 수'])
    for d in doctors:
        for dept in d['departments']:
            ws.append([d['name'], dept['name'], dept['count']])


def add_drug_stats_sheets(wb, stats):
    ws = wb.create_sheet('약 분류별')
    ws.append(['분류', '사용량', '약 종수'])
    for r in stats['by_cat1']:
        ws.append([r['name'], r['total_quantity'], r['drug_kinds']])
    ws.append([])
    ws.append(['세부 분류', '사용량', '약 종수'])
    for r in stats['by_cat2']:
        ws.append([r['name'], r['total_quantity'], r['drug_kinds']])

    ws = wb.create_sheet('진료과별')
    ws.append(['진료과', '사용량', '약 종수', '환자 수'])
    for r in stats['by_department']:
        ws.append([r['name'], r['total_quantity'], r['drug_kinds'], r['patients']])
    ws.append([])
    ws.append(['진료과', '약', '사용량'])
    for r in stats['department_drugs']:
        ws.append([r['department'], r['drug_name'], r['total_quantity']])

    ws = wb.create_sheet('다음 미션 준비표')
    ws.append([f"진료한 날 {stats['days_worked']}일 기준"])
    ws.append(['분류', '약', '챙겨 간 양', '쓴 양', '남은 양', '기부량', '하루 평균'])
    for r in stats['prep']:
        ws.append([
            r['cat1_name'], r['drug_name'], r['allocated_qty'], r['used_qty'],
            r['remaining_qty'], r['donated_qty'], r['daily_avg'],
        ])


def korean_date(d):
    return f'{d.year}년 {d.month}월 {d.day}일'


OP_HEADERS = ['연번', '등록번호', '이름', '성별', '나이', '진단명', '수술명', '집도의', '비고']
OP_WIDTHS = [6, 9, 16, 6, 6, 30, 24, 12, 20]
THIN = Side(style='thin', color='999999')
CELL_BORDER = Border(left=THIN, right=THIN, top=THIN, bottom=THIN)


def op_row(ws, values, bold=False):
    """표 한 줄 - 테두리 + (머리줄이면 굵게·가운데)"""
    ws.append(values)
    for cell in ws[ws.max_row]:
        cell.border = CELL_BORDER
        if bold:
            cell.font = Font(bold=True)
            cell.alignment = Alignment(horizontal='center')


def op_title(ws, title, width):
    ws.append([title])
    ws.merge_cells(start_row=ws.max_row, start_column=1, end_row=ws.max_row, end_column=width)
    cell = ws.cell(row=ws.max_row, column=1)
    cell.font = Font(bold=True, size=14)
    cell.alignment = Alignment(horizontal='center')
    ws.append([])


def add_surgery_sheets(wb, mission, stats):
    """
    예전 종이 양식(db/OP list_서식) 그대로:
    '수술 일자별' = 날짜마다 제목·장소·일자 + 표(연번·등록번호·이름·성별·나이·진단명·수술명·집도의·비고)
    '수술 전체' = 전체 연번·일자·일자별 연번 + 같은 칸 / '수술 통계' = 날짜별 수술·드레싱, 수술명별, 집도의별
    """
    surgeries = stats['surgeries']

    ws = wb.create_sheet('수술 일자별')
    for i, width in enumerate(OP_WIDTHS):
        ws.column_dimensions[chr(65 + i)].width = width
    if not surgeries:
        ws.append(['이 미션에는 수술 기록이 없습니다.'])
    by_date = {}
    for row in surgeries:
        by_date.setdefault(row['date'], []).append(row)
    for date, rows in by_date.items():
        op_title(ws, '수술환자 리스트 (일자별 기록용)', len(OP_HEADERS))
        ws.append([f'* 장소: {mission.country}'])
        ws.append([f'* 일자: {korean_date(date)}'])
        ws.append([])
        op_row(ws, OP_HEADERS, bold=True)
        for r in rows:
            op_row(ws, [r['day_seq'], r['reg_no'], r['name'], r['sex'], r['age'],
                        r['diagnosis'], r['procedure'], r['surgeon'], r['note']])
        ws.append([])
        ws.append([])

    ws = wb.create_sheet('수술 전체')
    headers = ['전체 연번', '일자', '일자별 연번'] + OP_HEADERS[1:]
    for i, width in enumerate([8, 12, 9] + OP_WIDTHS[1:]):
        ws.column_dimensions[chr(65 + i)].width = width
    op_title(ws, '수술환자 리스트', len(headers))
    ws.append([f'* 장소: {mission.country}'])
    ws.append([f'* 기간: {korean_date(mission.start_date)} ~ {korean_date(mission.end_date)}'])
    ws.append([])
    op_row(ws, headers, bold=True)
    for r in surgeries:
        op_row(ws, [r['seq'], str(r['date']), r['day_seq'], r['reg_no'], r['name'], r['sex'], r['age'],
                    r['diagnosis'], r['procedure'], r['surgeon'], r['note']])

    ws = wb.create_sheet('수술 통계')
    total = stats['total']
    ws.append(['수술', total['surgeries'], '드레싱', total['dressings'], '수술 환자', total['patients']])
    ws.append([])
    ws.append(['날짜', '수술', '드레싱'])
    for d in stats['daily']:
        ws.append([str(d['date']), d['surgeries'], d['dressings']])
    ws.append([])
    ws.append(['수술명', '건수'])
    for p in stats['by_procedure']:
        ws.append([p['name'], p['count']])
    ws.append([])
    ws.append(['집도의', '수술', '드레싱'])
    for d in stats['by_surgeon']:
        ws.append([d['name'], d['surgeries'], d['dressings']])


class SurgeryListExportView(APIView):
    """수술 리스트만 엑셀로 (?mission=) - 예전 종이 양식 그대로 '수술 일자별'·'수술 전체'·'수술 통계' 시트"""
    permission_classes = [IsStaffOrSuperUser]

    def get(self, request):
        mission = get_mission_param(request)
        wb = Workbook()
        wb.remove(wb.active)
        add_surgery_sheets(wb, mission, compute_surgery_stats(mission))
        buffer = BytesIO()
        wb.save(buffer)
        return excel_response(
            buffer.getvalue(), f'mission_{mission.id}_surgery.xlsx', f'{mission.country}_{mission.start_date}_수술리스트.xlsx',
        )


class MissionStockExportView(APIView):
    """미션 엑셀 (?mission=) - 환자 통계·약 분류별·진료과별·다음 미션 준비표·(수술이 있으면) 수술 시트 + 분류별 미션 재고"""
    permission_classes = [IsStaffOrSuperUser]

    def get(self, request):
        mission = get_mission_param(request)

        wb = Workbook()
        wb.remove(wb.active)  # 기본으로 딸려오는 빈 시트 제거
        add_visit_stats_sheet(wb, compute_visit_stats(mission))
        add_daily_doctor_sheets(wb, compute_daily_stats(mission), compute_doctor_stats(mission))
        add_drug_stats_sheets(wb, compute_drug_stats(mission))
        surgery_stats = compute_surgery_stats(mission)
        if surgery_stats['surgeries'] or surgery_stats['total']['dressings']:   # 수술이 없던 미션은 시트를 안 만든다
            add_surgery_sheets(wb, mission, surgery_stats)

        used = dict(
            MissionStock.objects.filter(mission=mission)
            .annotate(used=Coalesce(Sum('dispensed_items__quantity'), 0))
            .values_list('id', 'used')
        )
        taken = {ws.title for ws in wb.worksheets}
        for cat1 in DrugCategory1.objects.order_by('name'):
            stocks = (
                MissionStock.objects.filter(mission=mission, drugbatch__drug__cat1=cat1)
                .select_related('drugbatch__drug')
                .order_by('drugbatch__drug__name', 'drugbatch__expiry_date')
            )
            if not stocks.exists():
                continue
            # 엑셀 시트 이름은 31자까지, \ / ? * [ ] : 는 못 쓴다(쓰면 오류). 통계 시트와 겹치지 않게 '재고-'를 붙인다
            title = f'재고-{INVALID_SHEET_CHARS.sub("·", cat1.name)}'[:31]
            if title in taken:
                continue
            taken.add(title)
            ws = wb.create_sheet(title=title)
            ws.append(['약품명', '성분', '유통기한', '출처', '배분량', '쓴 양', '현장 잔량', '기부량', '정산'])
            for s in stocks:
                ws.append([
                    s.drugbatch.drug.name,
                    s.drugbatch.drug.ingredient,
                    str(s.drugbatch.expiry_date),
                    s.drugbatch.get_source_display(),
                    s.allocated_qty,
                    used.get(s.id, 0),
                    s.remaining_qty,
                    s.donated_qty,
                    '완료' if s.is_settled else '',
                ])

        buffer = BytesIO()
        wb.save(buffer)
        return excel_response(
            buffer.getvalue(), f'mission_{mission.id}_stats.xlsx', f'{mission.country}_{mission.start_date}_미션통계.xlsx',
        )
