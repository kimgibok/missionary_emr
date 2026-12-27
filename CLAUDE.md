# CLAUDE.md — 의료선교 EMR (missionary_emr)

## 1. 프로젝트 목적

해외 의료선교(현재 캄보디아) 현장에서 종이 차트·번호표로 하던 진료 업무를 대체하는 **오프라인 EMR**.

- 인터넷이 없는 현장에서 노트북 1대를 서버로 두고, 같은 Wi-Fi(핫스팟)에 붙은 폰·노트북 여러 대가 브라우저로 접속하는 **인트라넷 앱**이다.
- 외부 CDN, 외부 API, 클라우드 서비스에 의존하면 안 된다. 폰트·라이브러리는 전부 로컬에 번들한다.
  **유일한 예외**: 관리자 [약 정보 찾기](식약처 API) - 출발 전 준비할 때만 쓰고, 인터넷이 없으면 그 버튼만 안 되고 나머지는 그대로 동작한다.
- 목표: 환자 추적, 처방 관리, 약품 재고 관리, 미션별 통계. 이전 미션은 수기로 기록해서 통계를 낼 수 없었다.
- 역할 6개: 안내팀 / 접수팀 / 진료팀 / 수술팀 / 약국팀 / 관리자(superuser). 수술팀은 진료 화면을 같이 쓰고 수술 기록(예전 OP list 양식)을 더한다(§10 '수술팀 페이지').
- 개발자(사용자)가 혼자 유지보수한다. 코드는 읽고 이해할 수 있는 단순한 구조를 유지한다.

## 2. 기술 스택 / 개발 환경

| 항목 | 내용 |
|---|---|
| 백엔드 | Django 5.2 + Django REST Framework (Python 3.11), 버전은 `requirements.txt`에 고정(영문만 - 한글 주석이 있으면 Windows pip가 못 읽음) |
| 인증 | DRF Token 기반, **8시간 만료**(`accounts/authentication.py`의 `ExpiringTokenAuthentication`) |
| DB | SQLite, `db/emr.db` (`.gitignore` 대상) |
| 프론트 | 순수 HTML / CSS / JavaScript (프레임워크·빌드 도구 없음), Django 템플릿으로 서빙 |
| 폰트 | Pretendard `.woff2`를 `static/fonts/`에 로컬 번들 |
| 엑셀 | `openpyxl` (관리자 export) |
| 환경 | Windows, Miniforge conda 환경 `missionary_emr`, VS Code, DBeaver |
| 버전관리 | GitHub, 기능 단위 브랜치 + PR |

실행:

```bash
conda activate missionary_emr
python manage.py runserver                # PC에서만 접속
python manage.py runserver 0.0.0.0:8000   # 같은 Wi-Fi의 폰에서 http://<PC IP>:8000 로 접속
python manage.py test accounts clinic management   # 권한·잠금 자동 테스트 (보안 관련을 고치면 꼭 돌린다)
```

## 3. 폴더 구조

```
missionary_emr/
├─ manage.py
├─ config/                  settings.py, urls.py (페이지 라우트 + API include),
│                           local_settings.example.py (현장별 설정 견본 → local_settings.py로 복사, git 제외)
├─ accounts/                커스텀 User, 로그인/로그아웃, 토큰 만료 인증
│   ├─ models.py            User(AbstractUser): name, age, primary_department
│   ├─ authentication.py    ExpiringTokenAuthentication
│   ├─ serializers.py / views.py / urls.py / admin.py
├─ clinic/                  현장 4팀(안내·접수·진료·약국)의 모델과 API
│   ├─ models.py            모든 도메인 모델
│   ├─ permissions.py       role_permission() 팩토리, get_active_memberships(), 본인 배정·처방 확인용 클래스/함수
│   ├─ pagination.py        FlexiblePagination (기본 20, ?page_size= 최대 500)
│   ├─ middleware.py        SiteTimezoneMiddleware - 요청마다 현장 시간대(SiteConfig)를 timezone.activate()
│   ├─ drug_excel.py        약품 엑셀 가져오기(DrugImporter - 표준 양식·옛 약품 리스트 양식)·내보내기(export_workbook) - 관리자 API와 커맨드 공용
│   ├─ management/commands/import_drugs.py   drug_excel을 부르는 커맨드 (기본 미리보기, --commit)
│   ├─ management/commands/seed_test_data.py 테스트 서버용 가짜 데이터(빈 DB에서만) - 약 30종·테스트 미션·테스터 계정 13개(비밀번호는 실행 때 무작위로 한 번만 표시)·환자 40명·지난 3일 기록·오늘 대기,
│                                            `--today` = 이미 있는 '테스트 미션'에 그날 대기 환자만(하루 한 번, 병력 '기타'에 '테스트용 자동 생성') - 테스트 서버는 `TEST_DAILY_SEED = True`(local_settings)로 그날 첫 로그인 때 자동(PythonAnywhere 무료는 예약 작업 불가). '오늘'은 [설정] 탭 시간대
│   ├─ templatetags/static_version.py   {% static_v %} - 정적 파일 주소에 ?v=수정시각 (캐시 자동 갱신)
│   ├─ serializers.py / views.py / urls.py / admin.py
├─ management/              관리자 전용 API (모델 없음, clinic 모델을 import해서 사용)
│   ├─ permissions.py       IsStaffOrSuperUser(통계·재고·약품) / IsSuperUser(계정·설정) - DRF IsAdminUser 아님
│   ├─ accounts.py          [계정] 탭 API - 계정·미션·팀원(MissionMembership) 관리 (최상위만)
│   ├─ mfds.py              식약처 의약품 제품 허가정보 API 호출·정리 ([약 정보 찾기], 유일한 인터넷 기능)
│   ├─ serializers.py / views.py / urls.py
├─ templates/
│   ├─ login.html, select_mission.html, no_mission.html
│   ├─ roles/               info.html, reception.html, clinical.html, pharmacy.html, admin.html
│   └─ partials/            nav.html, modal.html, patient_intake_modal.html
├─ static/
│   ├─ css/                 base.css(토큰·공통 컴포넌트), login, nav, page, modal, info, reception, clinical, pharmacy(조제지 인쇄 포함), admin
│   ├─ js/                  api.js(apiFetch·apiDownload·apiUpload·clearAuth), common.js(escapeHtml·showToast·patientMeta·doctorLabel·byId·todayStr·dateTimeLabel·expiryText·폼 도우미·statTileHtml·openPatientEditModal),
│   │                       nav.js, modal.js, login.js, select_mission.js,
│   │                       patient-intake.js, info.js, reception.js, clinical.js(진료·수술 공용), surgery.js(수술 기록 - clinical.js 다음), pharmacy.js, admin.js
│   └─ fonts/               Pretendard-{Regular,Medium,SemiBold,Bold}.woff2
└─ db/emr.db                (gitignore)
```

페이지 URL(`config/urls.py`의 `TemplateView`): `/`(로그인), `/select-mission/`, `/no-mission/`, `/info/`, `/reception/`, `/clinical/`, `/pharmacy/`, `/manage/`.
API는 전부 `/api/v1/` 아래: `auth/`, (clinic) 루트, `manage/`.

## 4. 역할별 주요 기능과 업무 흐름

**로그인 라우팅** (`login.js`): superuser → `/manage/` / 일반 계정·스태프는 `current_missions`(오늘 날짜가 start~end 사이인 미션) 개수로 분기 — 0개 `/no-mission/`(스태프는 `/manage/`), 1개 해당 역할 페이지, 2개 이상 `/select-mission/`.
superuser는 백엔드 권한을 전부 통과하므로 nav에서 모든 역할 페이지로 이동해 테스트할 수 있다. 스태프는 nav에 자기 현장 화면(`field_role`) + '관리자'만, 일반 계정은 nav 메뉴가 숨겨진다.

**관리자 권한 두 단계 (2026-12-27 `feature/admin-accounts`)**: 스태프(`is_staff`) = 관리자 화면의 통계·미션 재고·창고 재고·약품(`IsStaffOrSuperUser`) /
최상위(`is_superuser`) = 전부 + [계정]·[설정] 탭 + Django admin(`accounts/admin.py`에서 admin 입구를 superuser만으로 바꿈, Django 기본은 is_staff면 들어감). [계정] 탭에서 권한 단계를 '현장만/스태프/최상위'로 고른다.
모든 계정은 계정 창(PC = 위쪽 이름, 폰 = 계정 버튼)에서 [비밀번호 바꾸기] - 바꾸면 토큰이 지워져 다시 로그인한다.

| 역할 | 하는 일 |
|---|---|
| 안내팀 `/info/` | 환자 검색(이번 미션 내) / 신규 등록 / 방문 등록(등록번호 자동 발급, 체중은 선택) / 의사별 대기 인원 확인(번호표 줄 때 참고) |
| 접수팀 `/reception/` | 접수 대기(등록번호 오름차순) / 오늘 접수 완료(등록번호 내림차순, 다시 열어 수정 가능) / 활력징후·병력·주호소 입력 / 의사 배정(다중, 진료 전이면 취소 가능) / 환자정보 수정 / 환자 검색·신규 등록(버튼 → 모달) |
| 진료팀 `/clinical/` | 진료 대기(오늘, 등록번호순) / 오늘 진료 완료(완료 시각 최신순) / 진료 상세(환자·vitals·병력 수정, 다른 의사 배정 현황) / 다른 의사 처방 보기(진료 완료분, 중복 처방 확인용) / 처방 작성(진료과 확정, 약 검색·장바구니)·수정·삭제 / 전과(다른 의사 추가 배정, 내가 한 배정은 진료 전이면 취소) / 진료 완료(처방 1건 이상 필요) · 완료 취소(약국 수령 전까지) |
| 수술팀 `/surgery/` | 진료팀 화면과 같음(처방·완료·전과) + 수술 기록(수술: 진단명·수술명·집도의·비고 / 드레싱: 원래 수술 + 비고, 완료 후 수정은 사유+이력) / 드레싱 환자(전날까지 수술)가 대기 맨 위 |
| 약국팀 `/pharmacy/` | 환자 단위 처방 대기 / 처방약마다 배치(MissionStock) 선택해 조제·재고 차감 / 재고 조회 / 일별 약품 사용 통계 / 처방약 수량 수정 |
| 관리자 `/manage/` | 미션 탭별 통계(소아/성인 × 성별 × 진료과) / 약품·카테고리·창고배치·미션재고 CRUD / 미션 재고 정산 / 엑셀 export / [계정](최상위만): 계정 추가·수정·비밀번호·사용 중지, 미션 추가·기간 수정·삭제, 미션별 팀원 역할 |

**공통 UX 규칙**
- 다른 팀이 입력한 값을 고칠 때는 확인 팝업(모달)을 띄운다.
- 안내팀이 입력한 내용은 접수·진료팀이, 접수팀이 입력한 내용은 진료팀이 볼 수 있고 수정할 수 있다.
- 필수 입력은 **주호소와 의사 배정뿐**이다. 맥박 등 vitals는 전부 선택이다.
- 목록 화면은 10초마다 자동 갱신한다(입력 중에는 갱신을 미룬다).
- 폰에서도 쓴다. 반응형은 필수이고, 터치 영역은 최소 44px로 한다.
- 폰에서는 위쪽이 두꺼워져 정보까지 한참 내려야 하는 모양을 피한다: 메뉴 바는 한 줄(이름·로그아웃은 계정 버튼 → 작은 창), 날짜가 많은 칩은 드롭다운으로.

## 5. 데이터 모델 핵심 (`clinic/models.py`, `accounts/models.py`)

- `User`: 역할 필드가 **없다**. 역할은 미션마다 달라지므로 `MissionMembership(user, mission, role)`로 관리하고, 한 미션에서 한 사람은 역할 하나(`unique_together=(user, mission)`).
  `primary_department`는 의사의 전문과 표시용 참고 정보일 뿐 배정·처방 로직과 무관하다.
- `Role`, `Department`(진료과 약어: FM, GI, OS, PED …), `DrugCategory1`, `DrugCategory2`는 마스터 테이블이다. admin에서 추가한다(`choices`로 하드코딩하지 않는다).
  `DrugCategory1.uses_dosage_schedule`가 True인 분류만 처방 시 1회량/1일횟수/일수 방식으로 입력한다.
- `Patient`: name_kr, name_local, sex(M/F), `birth_year`. 나이는 `방문연도 − birth_year`로 계산한다. **소아 = 19세 이하, 성인 = 20세 이상.**
- `Visit`: `unique_together=(mission, visit_date, reg_no)`. 등록번호는 미션+날짜 안에서만 유일하고 날짜마다 1부터 시작한다. 체중·vitals·병력 체크박스·주호소를 가진다.
- `VisitDepartment`: **의사 배정 기록**이다(visit, user=의사, assigned_by=배정한 사람, assigned_at, is_done, done_at). department 필드가 없다 — 의사 전공과 실제 담당 과가 다를 수 있기 때문이다.
  `assigned_by`는 POST 시 서버가 요청자로 채운다(진료팀 배정 취소 권한 판단용, 0006 이전 기록은 비어 있음). `done_at`은 완료 시 지금 시각, 완료 취소 시 비움(완료 목록 정렬용).
- `Prescription`: department는 **여기서 확정**된다(visit_department, department, clinical_note, is_dispensed). 한 배정에 처방이 여러 건일 수 있고, 약 없이 처방만 있어도 유효하다(기도만 하는 경우도 약국으로 보낸다).
- `PrescriptionDrug`: dose_per_intake × frequency_per_day × duration_days로 `quantity`를 `save()`에서 자동 계산한다. 세 값이 없으면 quantity를 직접 입력한 값 그대로 쓴다.
- `DrugBatch`는 창고 전체 재고(미션과 무관, source = 후원/현지/구매/현지구매/기타 + source_detail), `MissionStock`은 미션에 챙겨간 몫이다. **처방 시 재고 차감은 `MissionStock.remaining_qty`에서** 일어난다.
  정산: `donated_qty`를 입력하면 `remaining_qty − donated_qty`를 `DrugBatch.remaining_qty`에 합산하고 `is_settled=True`.
  **재고 규칙(관리자 API)**: 배치 입고 = 창고 잔량 = 입고량(입고량 수정 시 잔량도 같은 만큼) / 미션 배분 = 창고 − 배분량, 현장 = 배분량 /
  배분량 수정 = 차이만큼 창고↔현장(정산 전, 현장 잔량 안에서) / 배분 삭제 = 현장 잔량을 창고로(조제에 쓰였거나 정산했거나 보정 이력이 있으면 불가 - 보정한 배분은 기부량 0으로 정산해서 정리) /
  정산 = 창고 + (현장 잔량 − 기부량), 두 번 정산 불가. 같은 미션에 같은 배치는 한 번만 배분(더 챙기면 배분량 수정).
  창고 잔량은 일반 PATCH로 못 바꾸고, 실사 차이는 `adjust`(사유 필수)로만 고친다 → `StockAdjustment`(전→후·사유·누가·언제)에 이력이 남는다. 현장 잔량도 정산 전이면 같은 방식.
- `StockAdjustment`: 재고 직접 보정 이력. `drugbatch` 또는 `mission_stock` 중 하나. 배분·정산 같은 자동 이동은 남기지 않는다.
  FK가 CASCADE라 대상을 지우면 이력도 사라지므로, 보정 이력이 있는 창고 배치·미션 재고는 삭제를 막는다(API 400).
- `Drug.mfds_item_seq`(식약처 품목기준코드)·`ingredient_codes`(주성분 코드 'M222857,…'): [약 정보 찾기]로 식약처 품목에 연결했을 때만 채워진다. 나중에 대체약 후보를 성분 코드로 찾는 데 쓴다.
- `SiteConfig`: 현장 설정, 행 하나(pk=1, `SiteConfig.load()`). `time_zone`(IANA 이름, 비면 `settings.TIME_ZONE`), `updated_by`, `updated_at`.

**주요 업무 규칙**
- "접수 대기" = 오늘 방문 중 `chief_complaint=''`, "접수 완료" = 주호소가 입력된 방문.
- 접수 기록은 배정된 모든 진료가 끝나면 읽기 전용이다.
- 의사 배정 취소는 그 배정의 `is_done=False`이고 처방이 없을 때만 가능하다. 접수팀은 모든 배정, 진료팀은 **본인이 한 배정(`assigned_by`)만** 취소한다.
- 같은 방문에 같은 의사를 두 번 배정할 수 없다(서버 400).
- 진료팀은 **본인 배정만** 조회·처리하고, 처방 작성·수정·삭제도 본인 배정의 처방만 한다(superuser는 전부).
- 전과(진료팀의 추가 배정)는 그 환자에게 **본인의 미완료 배정**이 있을 때만 된다. 전과해도 내 배정은 자동 완료되지 않는다.
- 진료 완료는 처방이 **1건 이상** 있어야 한다(약이 없으면 '처방약 없이' 처방을 저장). 처방이 없으면 약국 대기에 안 나타나기 때문이다.
- 완료된 배정의 처방은 서버에서도 작성·수정·삭제를 막는다. 고치려면 [완료 취소] → 수정. 완료 취소는 약국 수령(`is_dispensed`) 전까지만 된다.
  vitals는 다른 의사가 아직 진료 중일 수 있어 완료 후에도 서버는 막지 않고 화면에서만 잠근다.
- 같은 환자를 본 다른 의사의 처방은 **진료 완료된 것만** 읽기 전용으로 보여준다(한 환자를 동시에 진료할 일은 없다).
- 처방할 때 고를 수 있는 약은 이번 미션에 **정산 전이고 현장 잔량이 남은** 배치가 있는 약뿐이다(`prescribable_drugs()`). 분류·세부 분류 선택지도 그 약들에 있는 것만 나오고, 분류를 고르면 그 안의 세부 분류만 보인다.
  서버도 처방약 추가·약 변경 때 같은 조건을 확인한다(`check_drug_prescribable()`, 그 방문의 미션 기준, 400). 이미 담긴 약의 수량·복용법 수정은 재고와 상관없이 된다.
  화면은 저장 직전에 장바구니 약을 다시 확인해, 그 사이 정산·소진된 약이 있으면 처방을 만들지 않고 알린다(`findUnavailableCartDrugs`).
- 약국 대기 목록은 **환자(visit) 단위**다. 오늘 방문 중 배정된 모든 `VisitDepartment`가 완료되고 미수령 처방이 있는 방문만 나오며, 수령 처리는 그 환자의 모든 처방을 한 번에 `is_dispensed=True`, `dispensed_at=지금`으로 만든다.
- 조제할 때 같은 약의 배치가 여러 개면 약국팀이 직접 고른다(자동 FIFO 아님). 화면은 처방 수량만큼 남은 배치가 하나뿐일 때만 미리 고르고,
  잔량이 모자란 배치는 못 고르게 막는다. 유통기한이 지난 배치는 "(지남)" 표시만 하고 고를 수 있다(현장 판단에 맡김). 고른 배치는 `PrescriptionDrug.dispensed_stock`(PROTECT)에 남는다.
  모든 처방약에 배치가 필요하고 수량 0인 약이 있으면 수령을 막는다. 약 없는 처방(기도)은 배치 없이 수령된다.
  재고가 없어 약을 바꾸거나 빼야 하면 0으로 처리하지 않고, 의사가 [완료 취소] → 처방 수정 → 다시 완료한다(그동안 조제 대기에서 빠진다).
- 수령 취소(`undispense`)는 오늘 방문만, 그 환자의 수령된 처방 전부를 대기로 되돌리고 `dispensed_stock`으로 재고를 돌려준다. 수령 후에는 의사의 [완료 취소]가 막히므로, 처방을 고치려면 약국 수령 취소 → 의사 완료 취소 순서다.
- **조제지 자동 출력**: 약국 화면의 [자동 출력] 스위치를 켠 기기(프린터 PC, 설정은 기기별 `localStorage`)만, 조제 대기에 새로 올라온 환자의 조제지(환자당 한 장)를 인쇄한다.
  용지는 기기마다 고른다: 영수증(기본, 감열지 80mm·58mm - `@page size:auto`로 프린터 드라이버 기본 용지를 따름, 약마다 두 줄) / A4(표). `@page`는 pharmacy.js가 `#page-style`에 넣는다.
  `Visit.slip_printed_at`과 `POST visits/print-claim/`(아직 안 찍은 것만 '출력함'으로 바꾸고 그 id만 돌려줌)으로 기기가 둘이어도 한 장만 나온다.
  의사가 [완료 취소]하면 `slip_printed_at`을 비워서 고친 처방이 다시 완료되면 자동으로 다시 나온다. 패널의 [조제지 출력]은 수동/재출력.
  재고 문제(`stock_issues`: 미션 재고에 없음 / 처방 수량만큼 남은 배치 없음 / 수량 0)는 조제지에 찍히고, 출력 PC에 경고창 + 경고음([확인]까지 10초마다 반복), 모든 기기 목록에 '재고 확인' 태그.
  확인창 없이 인쇄하려면 출력 PC의 크롬 바로가기에 `--kiosk-printing`을 붙인다. 브라우저는 클릭 전에는 소리를 막으므로 새로고침 후 화면을 한 번 눌러야 경고음이 난다.
- 약국팀 처방약 수정은 **수량만(1 이상)**, 진료 완료·수령 전·오늘 방문만 된다. 약을 바꾸려면 의사가 [완료 취소] 후 수정한다.
- SQLite는 `select_for_update()`를 무시한다. 수령·수령 취소는 조건부 UPDATE(`is_dispensed=False`인 것만, `remaining_qty__gte=필요량`) 후 바뀐 행 수를 확인해 동시 클릭을 막는다.
- 의사별 대기 인원(`wait-counts`)은 이번 미션의 진료팀 멤버 전원을 보여주고(대기 0명 포함), **오늘 날짜** 미완료 배정만 센다.

## 6. API 요약

모든 요청 헤더: `Authorization: Token <키>`. 로그인 응답: `token`, `name`, `is_superuser`, `is_staff`, `current_missions`, `expires_in`(토큰 유효 초, 화면이 `token_expires_at`으로 저장해 만료 전 알림에 쓴다).
로그인할 때마다 이전 토큰은 삭제되고 새로 발급된다.

| 구분 | 엔드포인트 |
|---|---|
| 인증 | `POST auth/login/`, `POST auth/logout/`, `POST auth/password/` `{old_password, new_password}`(내 비밀번호 바꾸기, 토큰 삭제, 1분 20번 제한), `GET auth/missions/`(고를 수 있는 미션 + `selected`), `POST auth/select-mission/` `{mission}`(진행 중·내가 팀원인 미션만 - 최상위는 진행 중 전부, 아니면 400) |
| 환자 | `GET/POST patients/` (`?search=&scope=current_mission`), `GET/PATCH patients/<pk>/` |
| 방문 | `GET/POST visits/` (`?status=waiting_vitals\|intake_done`), `GET/PATCH visits/<pk>/` |
| 배정 | `GET/POST visit-departments/` (`?is_done=false\|true`), `GET visit-departments/wait-counts/`(안내·접수·진료팀), `GET/PATCH/DELETE visit-departments/<pk>/` (PATCH `{is_done: true\|false}` = 진료 완료/완료 취소) |
| 처방 | `GET/POST prescriptions/` (`?visit_department=` 내 처방, `?visit=` 다른 의사 완료 처방), `PATCH/DELETE prescriptions/<pk>/` (진료과·진료내용 수정 / 처방 삭제), `POST prescription-drugs/` |
| 처방약 수정 | `PATCH prescription-drugs/<pk>/` = 약국팀용(수량만 믿고 재계산 안 함), `PATCH/DELETE prescription-drugs/<pk>/clinical/` = 진료팀용(재계산됨) |
| 조회용 | `GET departments/`, `drug-categories1/`, `drug-categories2/`, `drugs/` (진료팀 약 검색 - 정산 전·잔량 있는 이번 미션 재고가 있는 약만, 약 하나에 한 줄·잔량은 배치 합계, `?search=&cat1=&cat2=`), `drugs/categories/` (그 약들에 있는 분류 → 세부 분류 트리, 처방 화면 선택지) |
| 약국 | `GET mission-stocks/`, `GET prescription-drugs/stats/?period=day&date= \| ?period=mission`(수령된 약만: summary·drugs + 미션 기준 runway), `GET visits/pharmacy-queue/`(오늘, 등록번호순), `GET visits/pharmacy-done/`(오늘 수령, 최신순), `GET visits/<id>/dispense-options/`, `POST visits/<id>/dispense/` `{items:[{prescription_drug, mission_stock}]}`, `POST visits/<id>/undispense/`, `POST visits/print-claim/` `{ids}` → `{claimed}` (조제 대기·조제 화면 응답에 `slip_printed_at`, `stock_issues`) |
| 관리자 `manage/` | (최상위만, `management/accounts.py`) `GET/POST accounts/`(`level` none·staff·superuser, 아이디는 수정 불가, 삭제 없음 - 사용 중지), `PATCH accounts/<id>/`(자기 자신·마지막 최상위는 못 내림, 사용 중지 = 토큰 삭제), `POST accounts/<id>/set-password/`(토큰 삭제 + 잠금 풀기), `GET accounts/options/`(역할·진료과), `POST missions/`·`PATCH/DELETE missions/<id>/`(방문 날짜는 기간 안에 둬야 함, 방문·재고 배분이 있으면 삭제 불가), `GET/POST memberships/?mission=`·`PATCH/DELETE memberships/<id>/`(그 미션 진료 배정·집도 기록이 있으면 역할 변경·빼기 불가, 사용 중지 계정은 못 넣음) / (스태프 이상) `GET missions/`(`is_active`), `GET report/?mission=&date=`(통계 탭 한 장 보고서 - 진료 완료 기준 개요·참여 인원·연인원/실인원·하루 평균·날짜별·연령(소아 0–19/성인 20–64/노년 65+)×성별·진료과별·의사별·수술, `date`면 그날 기준), `GET visits/stats/?mission=`(진료과별 환자 수·전체 방문·실제 환자, 진료 완료 기준 + `daily` 날짜별 등록·진료 완료·약 수령·소아·성인·성별·그날 진료과별(`by_department`) + `doctors` 진료팀 멤버별 환자·처방 수·진료과별 + `doctors_others` 진료팀이 아닌 계정의 처방 건수), `GET drug-stats/?mission=`(분류별·진료과별 사용량, 다음 미션 준비표, 수령 기준), `GET mission-stocks/export/?mission=`(환자 통계·날짜별·날짜별 진료과·의사별·의사×진료과·약 분류별·진료과별·다음 미션 준비표 + `재고-분류` 시트), `GET stock-adjustments/?drugbatch=\|mission_stock=`, `GET drugs/category-tree/`(약품이 있는 분류 → 세부 분류, 개수), `GET drug-info/`(`{enabled}` 인증키 있는지) · `GET drug-info/search/?q=`(식약처 품목 찾기, 최대 20) · `GET drug-info/match/?drug=`(우리 약에 맞는 후보, `status` exact·likely·multiple·none) · `GET drug-info/<item_seq>/`(성분·용법·주성분 코드 + 참고 정보) - 인터넷이 없으면 503 + 안내, `GET drugs/export/`(약품+창고 배치 표준 양식 엑셀), `POST drugs/import/`(multipart `file`, `commit=1`이면 넣기 / 없으면 미리보기, `mfds=1`이면 식약처에서 빈 성분·용법 채우기 → `{committed, format, summary, lines, errors}`, commit인데 오류면 400), `GET/PATCH site-config/` `{time_zone}`(서버 기준 `server_today`·`server_time`·`server_wall`·`utc_offset`, 시각 글자는 서버가 현장 시간대로 만든다), 그리고 라우터 CRUD: `drug-categories1`, `drug-categories2`, `drugs`(`?search=&cat1=&cat2=`), `drug-batches`(`?drug=&search=`, `POST <id>/adjust/`), `mission-stocks`(`?mission=&search=`, `POST <id>/adjust/`, `POST <id>/settle/`, `POST settle-bulk/` `{items:[{id, donated_qty}]}` 하나라도 틀리면 전부 취소). 사용 중인 항목 삭제는 400 |

권한 클래스(`clinic/permissions.py`): `IsInfoTeam`, `IsReceptionTeam`, `IsClinicalTeam`, `IsPharmacyTeam`와 조합용(`IsInfoOrReceptionTeam` 등).
모두 `role_permission(*역할이름)` 팩토리로 만들며, **superuser는 항상 통과**한다. 역할 이름 문자열('안내팀', '접수팀', '진료팀', '약국팀')은 DB의 `Role.name`과 정확히 같아야 한다.
객체 단위 확인(역할 클래스와 함께 씀): `IsAssignedDoctor`(본인 배정), `IsPrescriptionOwner`(본인 처방·처방약), `CanCancelAssignment`(배정 취소).
POST처럼 대상 객체가 없는 요청은 뷰의 `perform_create`에서 `owns_visit_department()`, `can_add_assignment()`, `is_assigned_to_visit()`로 확인한다.

**미션 범위 (보안 1차, 2026-12-27)**: 번호(pk)만 알면 다른 미션 데이터가 열리지 않게, 범위 밖이면 **404**(있는지조차 안 알려 줌).
- 환자(`scope_patients`): 안내·접수팀 = 이번 미션에 온 환자 + 아직 방문이 없는 환자(신규 등록 후 체중 창을 닫은 경우) / 진료·수술팀 = 이번 미션에서 **본인에게 배정된** 환자만. 환자 검색은 `scope` 파라미터와 상관없이 늘 이 범위.
- 접수 기록(`scope_visits`): 접수팀 = 이번 미션 / 진료·수술팀 = 본인 배정 방문만.
- `owns_visit_department()`·`is_assigned_to_visit()`·`can_add_assignment()`·`CanCancelAssignment`도 **이번 미션**인지 본다(지난 미션의 내 배정·처방은 못 연다, 다른 미션 배정은 못 지운다).
- 배정받는 사람은 그 미션의 진료팀·수술팀 멤버만(`is_mission_doctor`, 아니면 400). superuser는 범위 제한 없음.
- 권한 표와 테스트: `clinic/tests.py`의 `ROLE_MATRIX`(역할 × API) + 미션 A·B(같은 시기)·C(지난 미션) 범위 테스트. API를 추가하면 표에도 넣는다.

**로그인 잠금 (보안 1차)**: 같은 아이디로 `LOGIN_LOCK_FAILS`(5)번 연속 틀리면 `LOGIN_LOCK_MINUTES`(15)분 잠금, 맞는 비밀번호도 막힘, 시간이 지나면 저절로 풀림.
`accounts/lockout.py`(규칙) + `accounts/backends.py`(`LockoutModelBackend` - 화면 로그인과 Django admin 로그인이 같이 씀) + `LoginLock` 모델(0003).
없는 아이디도 센다. 3·4번째 실패에 "N번 더 틀리면" 안내, 잠기면 429 + 남은 분. 같은 기기(IP) 1분 20번 제한(`LoginRateThrottle`, DRF 캐시).
관리자 [설정] 탭 '잠긴 계정'에서 [잠금 풀기](`GET manage/login-locks/`, `POST manage/login-locks/<id>/unlock/`). 테스트: `accounts/tests.py`.

"현재 미션" 판단은 `clinic/permissions.py`의 `get_current_mission(user)` 하나다(역할 확인 `has_role`·범위 함수·오늘 목록 전부).
`User.selected_mission`(미션 선택 화면에서 고른 것, accounts 0004)이 오늘 진행 중이고 내가 팀원이면 그 미션(최상위는 팀원이 아니어도 됨), 아니면 진행 중인 멤버십 중 **첫 번째**.
**역할도 그 미션 하나에서만 본다** - 미션 A 접수팀 + B 진료팀이어도 섞이지 않는다. 로그인할 때마다 다시 정한다(진행 중 미션 1개면 자동, 여러 개면 비움 → `/select-mission/`).
계정 창에 지금 미션 + [미션 바꾸기](진행 중 미션 2개 이상 또는 최상위). 최상위도 팀 화면의 환자·접수 기록은 고른 미션만(안 골랐으면 전부), 관리자 화면은 미션 칩으로 따로 고른다.
`mission_id`를 요청마다 넘기지 않고 서버가 스코프를 정한다. 관리자 통계·export만 `?mission=`을 받는다.

## 7. 코딩 규칙

**공통**
- 주석, docstring, 사용자에게 보이는 문구는 한국어로 쓴다.
- 새 기능은 `feature/기능이름` 브랜치에서 작업하고 PR로 합친다. 커밋 메시지는 한국어로 "무엇을 했는지" 한 줄로 쓴다.
- 모델·API를 바꿀 때는 `makemigrations <앱>` → `migrate` → `curl` 또는 브라우저로 직접 확인한다.
- 외부 CDN, 외부 패키지(프론트), 인터넷이 필요한 기능은 쓰지 않는다(예외: `management/mfds.py` 하나 - 준비할 때만 쓰는 [약 정보 찾기]).

**백엔드**
- 역할 확인은 `permissions.py`의 클래스로만 한다. 뷰 안에서 `if role == ...`를 직접 쓰지 않는다. 역할에 따라 범위가 달라지는 조회는 `permissions.py`의 범위 함수(`scope_patients` 등)를 만든다.
- 현장 API의 `get_queryset`은 반드시 이번 미션(`get_current_mission`)이나 범위 함수로 거른다. `Model.objects.all()`을 그대로 상세 API에 쓰지 않는다.
- 같은 URL에서 메서드별로 serializer·권한이 다르면 `get_serializer_class()`, `get_permissions()`를 오버라이드한다.
- 표준 CRUD가 반복되는 관리자 API는 `ModelViewSet` + `DefaultRouter`를 쓴다. 현장 4팀 API는 `generics.*View`로 명시적으로 쓴다.
- URL 순서: 고정 경로(`wait-counts/`, `export/`, `pharmacy-queue/`)를 `<int:pk>/`와 라우터 URL보다 **먼저** 둔다.
- 번호 발급·재고 차감처럼 동시 요청이 몰리는 곳은 `transaction.atomic()` + `select_for_update()`를 쓴다.
- 모델 필드: CharField/TextField는 `blank=True`, 그 외 타입에서 "값 없음"을 허용하려면 `null=True, blank=True`.
  이미 쓰이는 마스터/약품 FK는 `on_delete=PROTECT`, 표시용 참고 FK는 `SET_NULL`.
- 날짜 기준 필터는 "오늘"(`timezone.localdate()`)을 쓴다. 지난 날짜의 미처리 건이 현장 화면에 남지 않게 한다.
  `date.today()`는 서버 PC 시간대를 따라 `settings.TIME_ZONE`과 어긋날 수 있으니 쓰지 않는다.

**프론트엔드**
- API 호출은 반드시 `static/js/api.js`의 `apiFetch()`를 거친다(토큰 부착, 401이면 로그인 화면으로, 오류 메시지 가공).
  엑셀처럼 파일을 받을 때는 `apiDownload(path, 기본파일명)`을 쓴다(파일명은 서버의 `filename*=UTF-8''…`). 파일을 올릴 때는 `apiUpload(path, formData)`(Content-Type은 브라우저가 정함).
- 로그아웃·토큰 만료 때는 `clearAuth()`(api.js, 로그인 키만)로 지운다. `localStorage.clear()`는 쓰지 않는다 - 약국 출력 PC의 [자동 출력]·용지, 마지막 탭 같은 기기 설정까지 지워진다.
  401이면 `goLoginExpired()`가 로그인 화면으로 보내고, 로그인 화면이 "로그인이 만료되었습니다"를 크게 보여준다(sessionStorage `auth_expired`).
- 요약 숫자 칸(`.stats-summary` / `.stat-tile`)과 통계 표(`.stats-table`, 숫자 칸 `.stats-qty`, 열이 많으면 `.table-scroll`로 감싸 폰에서 가로 스크롤)는 `base.css` 공용이다.
- 사람이 입력한 문자열을 `innerHTML`에 넣을 때는 `escapeHtml()`을 거친다.
- 여러 페이지가 쓰는 화면 도우미(`escapeHtml`, `showToast`, `patientMeta`, `doctorLabel`, `byId`, `todayStr`, `dateTimeLabel`, `PLACEHOLDER_EXPIRY`·`expiryText` - 임시 유통기한 2099-12-31을 '미확인'으로,
  폼 도우미 `setVal`·`setChk`·`getChk`·`getText`·`getNum`(접수·진료), 요약 칸 `statTileHtml`(관리자·약국), 환자정보 수정 모달 `openPatientEditModal(patient, {note, onSaved, onBusy})`(접수·진료))는 `common.js`에만 둔다. 페이지 js에 다시 정의하지 않는다 — 일반 `<script>`끼리는 `const`·`let` 이름을 공유해서, `const byId`가 두 번 있으면 페이지 전체가 멈춘다.
- 탭(`.tab-bar` / `.tab-button` / `.active`, 애플 세그먼트 모양)은 `base.css` 공용이다(약국·관리자). 페이지 js에서 탭 버튼을 찾을 때는 `#main-tabs` 안에서만 찾는다(기간 선택처럼 같은 모양의 다른 버튼과 섞이지 않게).
- 디자인 토큰(색·반경·그림자)은 `base.css`의 `:root` 변수만 쓴다. 공통 컴포넌트(`.card`, `.field-input`, `.btn-primary`, `.toggle`, `.queue-item` 등)는 `base.css` 또는 공용 css에서 재사용하고 페이지마다 복제하지 않는다.
- 디자인 톤: **애플 스타일** — 여백 넉넉, 은은한 그림자, 둥근 모서리, 깔끔한 타이포. 등록번호만 점선 테두리 + `tabular-nums`로 "번호표" 느낌을 낸다. 못생기게 만들지 않는다.
- 확인·입력용 팝업은 브라우저 기본 `alert/prompt/confirm` 대신 `openModal()` / `closeModal()`과 `showToast()`를 쓴다. 보기만 하는 모달은 `openModal({..., hideCancel: true})`.
- 목록을 폴링으로 갱신할 때: 응답을 JSON 문자열로 비교해 바뀐 경우에만 다시 그리고, 입력창에 포커스가 있으면 갱신을 미룬다.
- 목록 안에 펼쳐지는 패널(접수/진료)은 `#panel-dock`을 "집"으로 둔다. 목록을 `innerHTML`로 다시 그리기 전에 패널을 dock으로 옮겨 두지 않으면 패널이 사라진다.
- `hidden` 속성이 `display:flex` 클래스에 덮이지 않도록 `base.css`에 `[hidden] { display: none !important; }`가 있다. 지우지 않는다.
- 같은 specificity에서는 나중에 정의된 규칙이 이긴다. `.btn-primary`(width:100%)와 `.btn-inline`이 충돌했던 전례가 있어 `.btn-primary.btn-inline`처럼 더 구체적인 선택자를 쓴다.
- `<script>` 순서: 함수를 정의하는 파일이 호출하는 파일보다 **먼저**. 예: `api.js` → `common.js` → `patient-intake.js` → `nav.js` → `modal.js` → 페이지 js.
- 템플릿에서 CSS·JS는 `{% load static_version %}` + `{% static_v 'js/x.js' %}`로 불러온다(`{% static %}` 대신). 파일이 바뀌면 주소의 `?v=`가 바뀌어 모든 기기가 새 파일을 받는다. 새 페이지를 만들 때도 지킨다.
- 인라인 `style="..."`을 JS 문자열에 넣지 않고 css 클래스를 만든다(예: `.rx-cart-toggle`, `.empty-text.is-error`).

## 8. 작업 방식 (Claude에게)

- 사용자는 한 번에 크게 바꾸는 것보다 **단계별로 확인하면서** 진행하길 원하고, 직접 이해하고 유지보수할 수 있어야 한다. 변경 이유를 짧게 설명하고, 한 번에 여러 파일을 손댈 때는 어떤 파일의 어느 부분인지 분명히 알려준다.
- 큰 요구가 들어오면 먼저 화면 흐름과 DB·API 영향을 정리해서 확인받고 코드를 작성한다. 불확실한 업무 규칙(예: "진료 전"의 기준, 자동 취소 여부)은 추측하지 말고 묻는다.
- 기능을 만든 뒤에는 사용자가 따라 할 수 있는 확인 절차(curl 명령, 브라우저에서 눌러볼 순서)를 같이 준다.
- 사용자가 파일을 통째로 교체하길 원하는 경우가 많다. 수정이 여러 군데면 패치 조각 대신 최신 전체 파일을 준다.
- 문서(DB 설계·API 명세 등)는 Notion에 옮겨 쓴다. 큰 설계 변경이 생기면 문서도 같이 갱신한다.

## 9. 지금까지 완성한 부분

**백엔드 (전부 curl로 테스트 완료)**
- 모델 전체와 admin 등록, 커스텀 User, 토큰 8시간 만료 로그인/로그아웃(`is_superuser`, `current_missions` 포함)
- 안내·접수·진료·약국 4팀 API 전체, 역할 권한 클래스
- `management` 앱: 약품·카테고리·창고배치·미션재고 CRUD, 미션 탭 목록, 환자 통계, 미션 재고 정산, 엑셀 export(cat1별 시트)
- 페이지네이션 `page_size`, 의사 전문과 표시(`department_code`), 배정 취소, 접수 대기 기준 = 주호소
- 진료팀: 처방 수정·삭제, 전과·배정 취소(`assigned_by`), 진료 완료·완료 취소(`done_at`), 다른 의사 완료 처방 조회, 본인 배정·처방만 다루도록 객체 권한

**프론트엔드**
- 공통: 디자인 토큰, Pretendard 로컬 폰트, nav(관리자는 전체 메뉴), 범용 모달, 토스트, 반응형, 로그인·미션 선택·미션 없음 화면, 로그인 라우팅
- 안내팀 페이지 완료 (폰 실기기 테스트 완료)
- 접수팀 페이지 완료 (대기/완료 목록, 접수 폼, 의사 배정·취소, 읽기 전용, 환자 검색·신규 등록 모달, 환자정보 수정)
- 진료팀 페이지 완료: 진료 대기/오늘 진료 완료 목록, 진료 상세, vitals·병력·환자정보 수정, 다른 의사 배정 현황,
  새 처방 작성(진료과 선택, 분류·검색으로 약 탐색, 장바구니, 복용스케줄/수량 입력 전환, 약 없이 저장 가능),
  작성된 처방 수정·삭제(카드 편집 모드, 약 변경은 빼고 새 처방에서 다시 담기), 다른 의사 완료 처방 보기,
  전과 모달·배정 취소, 진료 완료(확인 모달 → 패널 닫힘)·완료 후 읽기 전용·완료 취소
- 약국팀 페이지 완료: 탭(조제 | 재고 | 통계, 마지막 탭 기억).
  조제 탭 = 조제 대기(알레르기·재고 확인 태그) → 조제 패널(복용법, 배치 선택, 수량 수정, 수령 완료) / 오늘 수령 완료(꺼낸 배치 보기, 수령 취소),
  조제지 자동 출력(기기별 [자동 출력]·용지 영수증/A4, 재고 문제 경고창·경고음) + 패널의 수동 출력.
  재고 탭 = 이번 미션 배치를 약별로 묶어 잔량/챙겨 온 양, 부족(20% 이하)·소진·정산됨·유통기한 지남 표시, 검색. 통계 탭 = 하루/미션 전체 요약 숫자 4개·약별 사용량 + 재고 소진 예상(미션 기준, 미션 중 소진 경고).

## 10. 앞으로 할 일

**다음 세션 시작할 때 (2026-12-27에 멈춘 곳)**
- 상태: PR #22~#40 머지(#38 보안 1차, #39 계정·권한, #40 미션 선택). 12-27에 **2차 수정 보안 점검**(`security/pass-2`) - 이 PR이 머지됐는지 먼저 본다. 원격 브랜치는 정리하지 않고 남겨 둔다(사용자 결정).
- **진행 방식 (사용자 결정 12-27)**: 이미 만든 기능의 보안 수정(보안 1차 ✅) → **2차 수정**(아래 ①② ✅) → 2차 수정에 대한 보안 점검 → 테스트 배포. 배포와 2차 수정의 순서는 시작할 때 다시 확인한다.
  ① ✅ `feature/admin-accounts` (12-27): 스태프(`is_staff` - 관리자 화면 통계·미션 재고·창고 재고·약품만, Django admin 못 들어감) / 최상위(`is_superuser` - 전부 + [계정]·[설정] 탭 + Django admin) 분리,
     [계정] 탭(계정 추가·수정·비밀번호 바꾸기·사용 중지, 자기 자신·마지막 최상위는 못 내림 + 미션 추가·기간 수정 + 미션별 팀원 역할 배정), 모든 계정 '내 비밀번호 바꾸기'(계정 버튼 창),
     스태프가 현장 역할도 있으면 로그인 → 현장 화면 + nav에 '관리자'. 테스트 계정 권한 정리는 사용자가 [계정] 탭에서 한다. 테스트 `management/tests.py`. `LANGUAGE_CODE = 'ko-kr'`(비밀번호 규칙 안내·Django admin 한국어).
  ② ✅ `feature/mission-select` (12-27): 미션 선택을 서버에 반영(§6 '현재 미션'). 관리자는 로그인하면 늘 `/manage/`, 팀 화면 미션은 계정 창 [미션 바꾸기].
  - ✅ 2차 수정 보안 점검(`security/pass-2`, 12-27): [비밀번호 바꾸기]에서 지금 비밀번호를 틀리면 로그인 잠금과 같이 셈(5번 → 잠금 + 로그아웃, 응답 `locked`),
    사용 중지된 의사는 대기 인원·배정에서 빠짐(`is_mission_doctor`), 비밀번호가 아이디·이름(`name`)과 비슷하면 거절, 마지막 최상위 확인·미션 삭제를 `transaction.atomic()` 안에서.
  - **다음**: 테스트 배포(PythonAnywhere). 시작할 때 순서를 다시 확인한다.
- 실제 DB(`db/emr.db`)는 테스트용. **약 데이터는 운영 전에 새로 넣는다**(사용자 결정 2026-12-27 - 지금 약 데이터 다듬기는 안 함). 식약처 인증키는 `config/local_settings.py`(git 제외, 대화에 적지 않는다).
- **다음 순서 (2026-12 결정)**: 테스트 배포 먼저 → 피드백 하나씩 고치기. 테스트는 B(원격 테스트 서버, 테스터 5명 이상) → A(노트북+핫스팟 리허설). 피드백은 구글폼.
  1. ✅ **보안 1차** (12-27): 미션 범위·본인 배정(위 §6), 로그인 잠금 + [잠금 풀기], `ADMIN_URL`, 배포 설정(`USE_HTTPS`·개발용 키 차단), `requirements.txt`,
     `pip-audit`(Django 5.2.17→5.2.20, DRF 3.18.0→3.18.2로 올려 알려진 취약점 18개 해결), `innerHTML` 점검(미션 선택 화면 하나 고침).
  2. **PythonAnywhere 무료로 테스트 배포**(12-27 진행 중: 가입·가상환경(`/usr/local/bin/python3.11` - `/usr/bin/python3.11`로 만들면 pip가 깨짐)·local_settings·Web 탭까지 함) -
     서버 DB는 `migrate` → `seed_test_data` → `createsuperuser`로 만든다(이 PC의 DB는 올리지 않는다). 테스트 미션·가짜 데이터·테스터 계정, **실제 환자 정보 넣지 말라고 안내**. 구글폼(이름·화면·종류·무엇을 했고 어떻게 됐나·스크린샷·급한 정도·기기).
  3. 피드백 고치기(하나에 브랜치·PR 하나, 버전 태그 `v0.1-test` 등).
  4. 현장 실행 준비(waitress + whitenoise, `.bat` 실행, 자동 백업) → 리허설 A(노트북·핫스팟·영수증 프린터 `--kiosk-printing`).
  5. 보안 2차(전체 점검 + 운영 체크리스트: 핫스팟 비밀번호·BitLocker·백업 보관·미션 후 데이터 처리·감사 로그) → **DB 새로 시작**(백업 후 마스터만, 약은 새로) → 2월 마다가스카르.
  - 미룬 것: 품절 대체약(선생님 기준 답 필요), Django admin 재고 잠금 결정, 통계 엑셀 첫 시트를 보고서 구성으로(원하면), 수술 피드백([드레싱 끝]·부위/마취/실밥 제거일).
  - 테스트 후 정리: 테스트 수술팀 계정·미션 기간, `db/emr_backup_before_surgery_20261206.db`.

**수술팀 페이지 (2026-12-06 설계, `feature/surgery-team`에서 진행)**
- 지금까지 수술 기록은 종이·엑셀로 했다: `db/OP list_서식_2023 캄보디아.xlsx`(시트 '일자별 차트' = 날짜마다 표, 'OP 전체 리스트' = 전체 연번·일자·일자별 연번 + 같은 열),
  `db/2025 캄보디아 수술환자 리스트 양식.hwp`(같은 열 + 비고). 열: 연번 · 등록번호(그날 방문 등록번호) · 이름 · 성별 · 나이 · 진단명 · 수술명 · 집도의 · 비고.
  수술명은 대부분 mass removal, 그 밖에 aspiration·cyst removal·wet dressing(새 상처 치료). 수술 다음 날 드레싱은 리스트에 없었다.
- 사용자 답(2026-12-06):
  1. 수술팀 의사는 진료팀과 **다른 사람**이다(한 미션 한 역할 규칙 그대로, 역할 `수술팀`).
  2. 수술 환자는 **접수팀이 바로 수술팀에 배정**하기도 하고, **진료팀 의사가 보고 전과**하기도 한다(둘 다).
  3. 드레싱 환자도 vitals를 재고 **약국에 반드시 들른다**(보통 '처방약 없이' 처방).
  4. 수술 기록 칸은 **양식대로만**: 진단명 · 수술명 · 집도의 · 비고. 부위·마취·실밥 제거일 같은 것은 현장 피드백이 오면 그때 추가한다.
  5. 진료과에 **GS(일반외과)를 추가**한다.
- 드레싱 흐름: 보통 다음 날 진료 시작 전에 전날까지 수술한 환자가 먼저 와서 드레싱을 한다(항상은 아니고 중간에 오기도 한다).
  가장 먼저 받는 건 안내팀이므로 **"드레싱 예정" 목록을 안내·접수 화면 둘 다에** 보여준다.
  드레싱 예정은 수술 후 **미션이 끝날 때까지**(여러 날 드레싱), 오늘 이미 방문 등록한 환자는 뺀다. 드레싱 기록은 원래 수술의 진단명·수술명을 보여주고 **비고만** 적는다.
- 진행: 1단계 백엔드 ✅(PR #34) / 2단계 수술팀 페이지 + 3단계 안내·접수 드레싱 ✅(PR #35, 드레싱 흐름을 처음부터 확인하려고 같이 함) / 4단계 관리자 ✅(`feature/surgery-admin`)
- 1단계에서 만든 것:
  - `SurgeryRecord`(0013): 배정 · 구분(surgery/dressing) · 진단명 · 수술명 · 집도의(비우면 배정 의사) · 비고 · `original`(드레싱의 원래 수술) · 시각. 한 배정에 여러 건. 수술은 수술명 필수.
  - 진료과 `GS`(0014, 데이터 마이그레이션).
  - 권한: `DOCTOR_ROLES = ('진료팀', '수술팀')` - `IsClinicalTeam` 등 'Clinical'이 들어간 권한은 수술팀도 통과(배정·처방·완료 흐름이 같음). `IsSurgeryTeam`, `IsInfoOrReceptionOrSurgeryTeam`, `IsSurgeryRecordOwner`.
  - 완료 규칙: 수술팀 멤버의 배정은 처방 1건 + **수술 기록 1건 이상**이어야 완료(`is_surgeon()`).
  - **완료 후 수정 = 사유 필수 + 이력**(사용자 결정 2026-12-06, 보통 EMR처럼): 수술 기록은 재고와 상관없고 약 수령 뒤엔 [완료 취소]도 안 되므로, 처방과 달리 완료 후에도 고칠 수 있다.
    완료 전(작성 중) = 자유 수정·삭제, 이력 없음 / 완료 후 = `reason` 필수, 바뀐 칸만 `SurgeryRecordHistory`(0015 - 칸·전→후 글자·사유·누가·언제)에 남김, 바뀐 게 없으면 400.
    완료 후 새 기록 추가·삭제는 [완료 취소] 후. 이력이 있는 기록은 삭제 불가(CASCADE라 이력도 사라짐), 수술 기록이 있는 배정은 배정 취소 불가. 처방은 그대로 완료 후 수정 막음.
  - `wait-counts`: 진료팀 + 수술팀(뒤쪽), `is_surgeon`.
  - API: `GET/POST surgery-records/`(`?visit_department=` 내 배정 기록 / `?patient=` 그 환자의 이번 미션 수술 - 드레싱 연결용, 수술팀), `PATCH/DELETE surgery-records/<pk>/`(본인 - PATCH는 완료 후면 `reason` 필수, DELETE는 완료 전·이력 없을 때만, 응답에 `edit_count`), `GET surgery-records/<pk>/history/`(수정 이력 최신순, 본인),
    `GET surgery-records/dressing-due/`(안내·접수·수술팀 - 환자·최근 수술(`surgeon_id`·`days_ago`)·수술 건수·마지막 드레싱 날짜, 최근 수술일 늦은 순).
- 2단계 수술팀 페이지 `/surgery/`:
  - `clinical.html`을 같이 쓴다(`config/urls.py`의 `extra_context={'page': 'surgery'}` → `<body data-page="surgery">`, 제목·안내 문구·수술 기록 카드·`surgery.js`만 `{% if page == 'surgery' %}`).
  - `clinical.js`는 `IS_SURGERY_PAGE`와 `pageHooks`(onOpen·onReadOnly·completeBlocker·completeNotes)만 두고, 수술 기록 기능은 `surgery.js`가 그 자리에 끼운다. 진료 기능을 고치면 수술팀 화면도 같이 바뀐다.
  - 대기 목록: `visit-departments/` 응답의 `post_op`(이번 미션에서 이 방문 전 날짜에 수술한 환자) → '드레싱' 태그 + 맨 위(그다음 등록번호순, 정렬은 화면에서 - 진료팀 화면은 그대로).
  - **작성 폼은 모달**(사용자 요청 2026-12-06, 진료팀도 같이): 패널에는 저장된 수술 기록·처방만 보이고 [+ 기록 추가]·[+ 처방 작성]으로 `#sg-modal-overlay`·`#rx-modal-overlay`를 연다.
    폼 HTML·id는 그대로 모달 틀로만 감쌌다(약 검색·장바구니 코드 그대로). 저장하면 닫히고, [닫기]는 입력을 남긴다(다른 환자를 열면 비워짐). 완료된 배정은 버튼을 숨긴다.
  - 수술 기록: 구분(수술/드레싱) - 수술한 적 있으면 드레싱이 기본이고 가장 최근 수술을 미리 고름. 집도의 기본 = 나(선택지는 `wait-counts`의 수술팀). 처방 진료과 기본 = GS.
    카드마다 [수정](완료 후엔 모달에 수정 사유 칸)·[삭제](완료 전만)·'수정됨 N'(눌러서 이력). 완료하려면 기록 1건 이상(화면에서도 미리 안내).
  - 로그인 라우팅·미션 선택: 수술팀 → `/surgery/`, 관리자 nav에 수술팀. 전과 모달의 수술팀 의사에 '수술' 표시.
- 3단계 안내·접수 드레싱:
  - '드레싱 예정'은 **버튼 → 모달**(사용자 요청 - 수술 환자가 많아지면 목록이 길어서): 안내는 '환자 검색' 카드 머리, 접수는 [+ 환자 검색 / 신규 등록] 옆에 [드레싱 예정 N명].
    모달(`partials/dressing_due_modal.html`) = 이름 찾기 + 최근 수술 날짜별 묶음('어제 수술 (12/05)'이 위). 오늘 전 수술 환자 전부를 미션 끝까지 보여준다(여러 날 드레싱).
    10초마다 갱신(안내 화면도 이제 10초 갱신). [방문 등록] = 모달 닫고 체중 모달 → 방문 등록.
    나중에 고려: 수술팀이 [드레싱 끝]을 표시하면 목록에서 빼기(DB 칸 필요) - 현장 피드백 보고 정한다.
    공용 코드는 `patient-intake.js`: `initPatientIntake()`가 `{ openVisitModal(patient) }`를 돌려주고, `initDressingDue({ intake })`가 목록을 그린다.
  - 접수: `post_op_annotations()`(views.py)로 방문 목록·상세에 `post_op`, 상세에 `post_op_surgeon`(최근 수술 집도의) → 목록 '드레싱' 태그, 접수 폼 안내 문구,
    주호소 [드레싱] 빠른 버튼, 아직 배정이 없으면 집도의를 미리 체크(저장 전이라 바꿀 수 있음). 의사 목록의 수술팀에 '수술' 표시.
    새로 등록한 방문은 POST 응답에 post_op이 없어 `/visits/<id>/`를 다시 받아 접수 폼을 연다.
- 4단계 관리자:
  - `compute_surgery_stats()` → `GET manage/surgery-stats/?mission=`: 수술 리스트(전체 연번·일자·일자별 연번·등록번호·이름·성별 M/F·나이·진단명·수술명·집도의·비고, 날짜 → 기록 순),
    날짜별 수술·드레싱, 수술명별(대소문자·앞뒤 공백 무시), 집도의별, 합계. **완료 전 기록도 넣는다**(수술은 이미 한 것 - 완료를 깜빡해도 빠지지 않게). 드레싱은 리스트에 안 넣고 건수만.
  - 엑셀 `add_surgery_sheets()`: '수술 일자별'(날짜마다 제목·장소·일자 + 표 - 예전 양식 그대로) · '수술 전체'(장소·기간 + 전체 연번…) · '수술 통계'.
    `GET manage/surgery-stats/export/` = 이 세 시트만, 미션 [엑셀 다운로드]에도 수술 기록이 있으면 붙는다.
  - 통계 화면 '수술' 카드(12-27 한 장 보고서): 건수·수술명별 + 접힌 수술 리스트(고른 날짜 / 전체 기간이면 전체 연번·일자), [수술 리스트 엑셀]. 리스트 데이터는 `surgery-stats/`.
  - 의사별 통계: 진료팀 + 수술팀(`is_surgeon`, '수술' 표시, 집도의 기준 `surgeries`·`dressings`), 엑셀 '의사별' 시트에 팀·수술·드레싱 열.
1. 통계 PDF + 날짜별(날짜별 진료과)·의사별 통계 + 통계 종류 드롭다운 → `feature/admin-stats-tabs`
2. 약 엑셀 import·export를 관리자 화면에서(비개발자용) → `feature/drug-excel-io`. [약품] 탭 [엑셀 내려받기] / [엑셀 올리기](미리보기 → 가져오기).
   표준 양식 = '사용법' 시트 + **분류 = 시트**('약속처방 - OS'처럼 ' - '가 있는 분류는 '약속처방' 한 시트로 묶고 그 시트에만 맨 앞 '분류' 열).
   열: 세부 분류·약품명·성분·용법·포장 단위 수량·단위·창고 잔량·입고량·유통기한·입고일·출처·출처 상세·배치 번호(**숨긴 열** - 기존 배치를 알아보는 데 씀).
   열은 머리줄 글자로 찾는다(순서 바꿔도 됨). 시트 이름이 없는 분류면 새 분류가 된다.
   임시 유통기한은 빈 칸으로 내보낸다. 배치 번호가 있는 줄 = 기존 배치: 미확인이면 유통기한만 채우고, 입고량·잔량·출처 등이 다르면 **고치지 않고 '다름'으로 알려만 준다**(재고 숫자는 [잔량 보정]으로만).
   배치 번호 없는 줄 = 새 입고(같은 배치면 건너뜀, 같은 약품·출처·포장·입고량의 미확인 배치가 있으면 유통기한만 채움). 엑셀 유통기한이 비면 유통기한은 빼고 같은 배치인지 본다(날짜를 채운 배치를 옛 엑셀로 다시 넣어도 두 번 안 들어감).
   오류는 줄마다 전부 모아 한 번에 보여주고, 하나라도 있으면 아무것도 넣지 않는다. 옛 '약품 리스트' 양식도 그대로 받는다(같은 코드).
3. 약 정보 자동 채우기 → `feature/drug-info-lookup`. [약품] 모달 [약 정보 찾기 (식약처)] → 이름으로 찾기 → 품목 고르기 → 성분·용법·세부 분류 [넣기]/[모두 넣기] → 사람이 [저장](품목코드·주성분 코드도 같이 저장).
   API: `https://apis.data.go.kr/1471000/DrugPrdtPrmsnInfoService08` 목록 `getDrugPrdtPrmsnInq08`·상세 `getDrugPrdtPrmsnDtlInq08`(2026-11 실제 호출로 확인, 문서엔 기능별 주소가 없음). 키는 `config/local_settings.py`의 `MFDS_API_KEY`(Encoding 키여도 됨 - 디코딩해서 씀), 서버에서만 쓴다.
   성분은 **영어로만**: 하나면 영문 + 분량('~로서 60mg' 표기가 있으면 그것), 복합제는 영문 이름만 넣고 분량은 사람이 적는다(식약처가 영문·분량을 서로 다른 순서로 줘서 붙이면 시너젯 분량이 뒤바뀜). 화면에 한글 원료+분량(`material_kr`)을 참고로 보여준다.
   용법은 200자까지(넘으면 앞부분 + 줄여 달라는 안내), 효능효과·용법 전문·포장·저장방법은 참고로만 보여준다. 세부 분류는 식약처 분류 이름과 같은 것이 있으면 골라 준다.
   이름 맞추기(`mfds.match`): 검색어 = 괄호·뒤쪽 함량을 뗀 이름(띄어쓰기가 있으면 앞 단어), 비교 = 띄어쓰기 무시·mg=밀리그램.
   같은 이름 하나 = 맞음(exact), 없고 앞부분이 같은 정상 품목 하나 = 아마 맞음(likely), 그 밖 = 후보 여러 개 / 못 찾음. 2026-11 실제 약 73개: 맞음 35·아마 맞음 12·여러 개 18·못 찾음 8.
   - [약품] 탭 [식약처에서 한꺼번에 찾기]: 연결 안 된 약(약속처방 제외)을 하나씩 찾아 후보를 보여주고 맞음·아마 맞음은 미리 체크 → 체크한 것만 채움.
     기본은 빈 성분·용법만(선택: 있어도 바꾸기 / 세부 분류도 맞추기), 약품명은 안 바꿈.
   - [엑셀 올리기] '식약처에서 비어 있는 성분·용법 채우기': 맞음·아마 맞음만 빈 칸 채움(약품명·세부 분류 그대로), 나머지는 미리보기에 '약품 탭에서 고르기'로 알림.
     `clinic/drug_excel.py`는 management를 직접 부르지 않고 `DrugImporter(lookup=mfds.auto_fill_values)`로 받는다. 식약처 응답은 10분 캐시(미리보기 뒤 가져오기가 다시 오래 걸리지 않게).

**다음 미션**: 2027년 2월 마다가스카르(시간대 `Indian/Antananarivo`). 준비는 1월부터 하므로 DB의 미션 기간은 1월로 잡아 두었다. 지금은 테스트 기간이다.

**다음 작업**
- 임시 유통기한(2099-12-31) 배치 실제 날짜로 채우기: 관리자 [창고 재고] → 잔량 필터 '유통기한 미확인만' → 유통기한 칸을 눌러 입력, Enter로 다음 줄. (기능은 PR #26으로 완성, 남은 건 데이터 입력)
- **운영 시작 전 DB 새로 시작** (결정: 테스트가 다 끝나면 싹 새로): 테스트 환자·방문·처방·테스트 분류·테스트 배치를 지우고 시작한다.
  방법(새 DB에 마스터·약품만 남기기 / 테스트 데이터만 지우기)은 그때 정한다. 지우기 전에 `db/emr.db`를 복사해 둔다.
- 현장 배포 준비: `config/local_settings.py`(`DEBUG = False`, 새 `SECRET_KEY`, `ALLOWED_HOSTS`), 현장 도착 후 [설정] 탭에서 시간대 확인
- 약국 통계 탭의 재고 소진 예상: 약을 정해진 만큼만 가져가 현지에서 더 구하기 어려워, 미션 중에는 쓸모가 적을 수 있다.
  현장 피드백을 받아 필요 없으면 뺀다(다음 미션 계획용 정보는 관리자 '다음 미션 준비표'로).
- 조제지 실제 프린터 출력 확인: 아직 못 해 봤다(영수증 프린터 예정, 80mm·58mm·A4는 크롬 PDF로만 확인). 현장 프린터가 정해지면 `--kiosk-printing`과 드라이버 용지·자르기 설정을 같이 확인한다.
- 관리자 프론트엔드 완료 (PR #22, #25) — 1단계 백엔드 정리 완료(재고 규칙·보정 이력·통계·엑셀)
  - 2단계 화면 골격 완료: 탭 [통계 | 미션 재고 | 창고 재고 | 약품 | 설정], 미션 칩(통계·미션 재고 탭에서만, 진행중 먼저, 고른 미션 기억)
  - 3단계 통계 탭 완료: 요약 4칸, 진료과 × 소아/성인 × 성별 표, 약 분류(분류/세부 분류)·진료과별(펼치면 약 목록) 사용량, 다음 미션 준비표, 엑셀 다운로드(`apiDownload`)
    **2026-12-27 한 장 보고서로 바꿈**(`feature/stats-report`, 예전 통계 종류 드롭다운은 없앰). 전부 **진료 완료** 기준, `GET manage/report/?mission=&date=`(`compute_report()`) 하나로 그린다.
    위에서부터: 개요 한 줄(장소·기간·진료 N일·참여 N명(의료진)) → 기간 칩(전체 기간 | 날짜마다, **폰은 드롭다운** `#report-date-select`) →
    숫자 4칸(연인원·실인원·하루 평균·수술 / 하루면 진료 인원(전 진료일 대비)·소아·성인·노년·수술) → 일자별 진료 인원(막대, 누르면 그날) →
    연령·성별 | 진료과별 → 의사별(한 표, 진료과는 줄 안 글자, 진료팀·수술팀이 아닌 계정은 빼고 인원만 안내) → 수술(건수·수술명별, OP list는 접힘, 기록 없으면 카드 숨김) →
    접힘: 약 사용·다음 미션 준비(미션 전체, `drug-stats/`). 날짜별 막대는 늘 미션 전체이고, 나머지가 고른 날 기준.
    **연령 구간(보고서) = 소아 0–19 / 성인 20–64 / 노년 65+**(`REPORT_AGE_GROUPS`, 사용자 결정). 다른 화면·엑셀의 소아/성인(19/20)은 그대로.
    긴 설명 문구는 넣지 않는다(카드 제목 옆 회색 한 줄 `.card-note`만 - 사용자 요청). 막대 길이만 인라인 `style="width:N%"`(값마다 달라서 예외).
    [PDF로 저장] = 브라우저 인쇄(admin.css `@media print`) - **화면에 보이는 그대로**(고른 기간, 펼친 것만), 머리말에 기간. 라이브러리 없음(오프라인 OK).
    엑셀([엑셀 다운로드])은 아직 예전 시트 구성 그대로다.
  - 4단계 약품 탭 완료: 약품 검색·분류 필터·추가·수정·삭제(모달), 분류·세부 분류 추가·수정·삭제(분류는 복용스케줄 입력 여부). 목록 한 줄은 `.admin-row`, 삭제 확인은 `confirmDelete()`
    약품 필터는 `manage/drugs/category-tree/`로 약품이 있는 분류만 개수와 함께 보이고, 분류를 고르면 그 안의 세부 분류만 나온다(추가·수정 모달의 세부 분류는 전부 - 새 약은 아직 안 쓰인 조합도 필요).
  - 5-1단계 창고 재고 탭 완료: 입고 추가·수정·삭제(약품 분류별 선택), 출처·잔량 필터, 잔량 보정(`openAdjustModal`)·보정 이력(`openHistoryModal`) - 두 모달은 미션 재고와 공용
  - 5-2단계 미션 재고 탭 완료: 배분 추가(창고에 남은·이 미션에 없는 배치), 배분량 수정, 현장 잔량 보정·이력, 정산(한 줄 / 한꺼번에 - 기부량만 입력, 진행 중 미션이면 경고), 정산·상태·분류 필터
  - 6단계 설정 탭 완료: 현장 시간대 선택(한국·캄보디아·마다가스카르·태국·몽골 + 기타 직접 입력), 서버 기준 오늘·지금 시각·UTC 차이, 이 기기 시계와 비교(2분 넘게 다르면 경고), 변경은 확인 모달(진행 중 미션이면 경고)
  - 미션 생성과 계정 역할 배정(`MissionMembership`)은 [계정] 탭에서 한다(2026-12-27, 예전엔 Django admin).
  - 창고·미션 재고 탭은 분류 칩 + 표: 칩(전체·분류별 개수, ' - ' 앞부분으로 묶음 - '약속처방 - OS' → 약속처방, 고른 칩 기억) → 세부 분류 머리줄로 나눈 표(`stockTableHtml`), 버튼은 줄 끝. 유통기한 2099-12-31은 '미확인' 표시(`expiryCellHtml`, 약국 화면은 `expiryText`).
    창고 재고 표의 유통기한 칸은 눌러서 바로 고친다(`openExpiryEditor` - Enter = 저장하고 다음 줄, 다른 곳 누르기 = 저장, Esc = 취소).
    칩 줄 오른쪽 [성분 보기]를 켜면 약품명 아래에 성분이 보인다(두 탭 공용 설정, localStorage `admin_show_ingredient`).
  - 약 통계(미션 선택 가능, 엑셀 포함): 분류(cat1·cat2)별·진료과별 사용량, 그리고 다음 미션 준비표(약마다 챙겨 간 양·쓴 양·남은 양·하루 평균).
    약국 화면은 "오늘 일하는 화면", 관리자는 "돌아보고 다음 미션을 계획하는 화면"으로 나눈다. 약국팀장도 필요하면 같은 API를 약국 탭에 붙인다.
- 약품 가져오기 `import_drugs` 완료(PR #24, 실제 DB에 넣음 - 약품 77종·배치 86개, 읽기·넣기는 `clinic/drug_excel.py`로 옮김): `python manage.py import_drugs "db/약품_리스트_아가페_2026_약품분류용1.xlsx"`(미리보기) → `--commit`.
  시트 '2026-경구' → 분류 '경구', '분류' 열 → 세부 분류(띄어쓰기 무시하고 기존 이름 사용, '외용약'→'외용'), 한 줄 = 창고 배치. 같은 배치는 다시 넣지 않아 두 번 돌려도 안전하다.
  출처 기본 후원·입고일 기본 오늘(`--source`, `--received-date`). 약속처방 세트 = 약 하나('약속처방(OS)', 단위 포). 소아 시럽은 수량이 없어 1병씩.
  복용스케줄: 경구·비타민 켬, 소아(시럽, 병 단위)·외용·주사제·추가약 끔 - 커맨드가 기존 분류 값도 맞춘다.
  - 유통기한이 없는 경구·비타민·소아·약속처방은 **임시 2099-12-31**로 들어간다 → 위 '다음 작업'대로 창고 재고 표에서 채운다. 엑셀의 코푸정은 '근이완제'로 잘못 분류돼 있어 DB에서 진해거담제로 고쳤다(엑셀로 다시 넣어도 이미 있는 약품이라 분류는 그대로 유지된다).
- 진료 차트 양식(`고객등록카드(캄보디아) - 2025.hwp`)에 있는 치과 차트(Primary/Permanent teeth) 모델과 화면
- 환자용 그림 복용지도(아침/점심/저녁, 식전/식후 그림). 지금 처방에는 1회량·1일 횟수·일수와 약의 `usage` 글자뿐이라, 복용 시점을 처방 입력에 먼저 추가해야 한다.
- 약국 조제 화면의 [의사에게 돌려보내기] 버튼(재고가 없어 처방을 바꿔야 할 때). 지금은 약국팀이 의사에게 말로 전하고 의사가 [완료 취소]한다.
- (아이디어, 아직 안 함) 품절 대체약 안내: 조제할 약이 이번 미션 재고에 없거나 모자라면 **같은 성분·같은 세부 분류**의 다른 약을 "이런 약이 남아 있어요"로 보여준다(자동으로 바꾸지 않음 - 약국은 약을 못 바꾸므로 의사에게 전하는 참고 정보, [의사에게 돌려보내기]와 같이 하면 좋다).
  문제: 성분 글자가 제각각이다(`Eperisone` / `Eperisone Hydrochloride 50mg`, `AAP 650mg` / `Acetaminophen 325mg`, 함량 차이).
  결정: **(c) 둘 다** - 글자 비교로 자동 후보를 띄우고, 관리자가 확인해 '대체 가능' 묶음으로 확정한다. 함량이 달라도 후보로 볼지 등 기준은 의사·약사에게 먼저 묻는다.

**보류 중인 개선**
- Django admin의 재고(`DrugBatch`·`MissionStock`) 수정 규칙 정하기 - 선택지: 그대로 / 수량 칸만 읽기 전용 / 재고는 보기만 (자세한 배경은 개발자 메모).
- 접수 기록 읽기 전용 규칙을 서버(`VisitVitalsUpdateView`)에도 넣기.
- 누가 언제 무엇을 수정했는지 남기는 감사 로그(audit log).
- 어제 이전의 미처리 배정을 자동으로 정리할지(현재는 오늘 날짜만 화면에 보여주고 DB에는 남긴다).
- `Prescription`에 작성자 필드가 없어 "그 처방이 달린 배정의 의사"를 작성자로 본다. superuser가 대신 쓴 처방도 배정 의사 것으로 잡힌다.

## 11. 주의사항 (알려진 함정)

- **코드가 기준이다.** Notion에 옮긴 설계 문서(`EMR_DB_설계`, `EMR_페이지_기능명세`, `EMR_API_공통구조`, `EMR_API_명세`)는 일부 오래됐다. 문서에 없고 코드에만 있는 것: `MissionStock`/`DrugBatch` 분리와 `source_detail`, `uses_dosage_schedule`, `User.primary_department`, 접수 대기 기준(맥박 → 주호소), 배정 취소 DELETE, 진료팀용 처방약 수정 URL,
  `VisitDepartment.assigned_by`/`done_at`, 처방 수정·삭제 API, 진료 완료 규칙, 진료팀 본인 배정 권한.
- **시간대**: 현장 시간대는 관리자 [설정] 탭에서 고른다(`SiteConfig.time_zone`, `SiteTimezoneMiddleware`가 요청마다 켠다). 이 값이 `settings.TIME_ZONE`보다 우선한다.
  관리자 화면에서 아직 안 골랐을 때만 `settings.TIME_ZONE`(기본 `Asia/Seoul`, 또는 `config/local_settings.py`)을 쓴다. 현장에 도착하면 설정 탭에서 "서버 기준 오늘·지금 시각"부터 확인한다.
  깜빡하면 한국 시간으로 돌아가서 시각 표시가 어긋나고 밤늦게 날짜가 넘어간다. 시각은 DB에 UTC로 저장되므로 시간대를 바꿔도 지난 기록은 틀어지지 않는다(`visit_date`는 등록할 때의 날짜 그대로).
  화면의 유통기한 "(지남)"·기본 날짜는 기기 날짜(`todayStr()`)를 쓰므로 기기 시계도 맞아야 한다 - 설정 탭이 기기 시계와 서버 시각의 차이를 보여준다.
- **`PrescriptionDrug.save()` 자동 계산**: PATCH로 `quantity`만 보내도 세 값(1회량·횟수·일수)이 있으면 덮어쓴다. 약국팀 수정은 `PrescriptionDrugUpdateSerializer.update()`에서 `instance.save(skip_recalculate=True)`를 직접 호출한다.
  `serializer.save(skip_recalculate=True)`처럼 kwarg로 넘기면 DRF가 데이터로 취급해서 동작하지 않는다.
- `POST /visits/` 응답에는 `assignments`가 없다. 방문을 만든 직후 그 응답을 접수 화면 상태에 넣을 때 `assignments = []`를 직접 채워야 한다.
- 접수 폼 맥박(`pr`)은 선택이다. "접수 대기" 판단에 `pr`을 쓰지 않는다(주호소 기준).
- `runserver` 자동 재시작은 여러 .py 파일을 연달아 고치면 일부 변경을 놓칠 수 있다. 백엔드를 고쳤는데 API 응답이 그대로면 `runserver`를 직접 껐다 켠다(`manage.py shell`은 디스크 코드를 새로 읽어서 정상으로 보이니 헷갈리기 쉽다).
- 브라우저 캐시: `{% static_v %}` 덕분에 고친 JS·CSS는 일반 새로고침으로 새로 받는다. 이미 열려 있던 화면은 새로고침 전까지 예전 파일을 쓴다. 그래도 안 먹힌 것처럼 보이면 `Ctrl+Shift+R`.
  (페이지 js끼리 `const` 이름이 겹치면 SyntaxError로 페이지 전체가 멈추니, 옛 파일과 새 파일이 섞인 것처럼 보이면 먼저 새로고침해 본다.) 계정을 바꿔 테스트할 때는 로그아웃 후 재로그인한다(`localStorage`에 이름·권한이 남는다).
- Windows cmd에서 curl로 한글 파라미터를 보낼 때는 `curl -G <URL> --data-urlencode "search=한글"`을 쓴다. 헤더는 `Authorization: Token <키>`(`Token` 단어와 공백 필수).
- 개발 PC 기본값은 `DEBUG = True`, `ALLOWED_HOSTS = ['*']`, git에 있는 **개발용** `SECRET_KEY`(`DEV_SECRET_KEY`)다. 배포(테스트 서버·현장 노트북)는 `config/local_settings.py`에
  `DEBUG = False` + 새 `SECRET_KEY` + `ALLOWED_HOSTS`를 넣는다(견본 `local_settings.example.py`). `DEBUG = False`인데 개발용 키면 서버가 시작하지 않는다.
  인터넷 서버는 `USE_HTTPS = True`(HTTPS 강제·보안 쿠키·HSTS 30일, `ALLOWED_HOSTS='*'`면 시작 안 함)와 짐작하기 어려운 `ADMIN_URL`(주소는 대화·커밋에 적지 않는다). 현장 노트북(http)은 `USE_HTTPS = False`.
  배포 설정 점검: 가짜 `config.local_settings` 모듈을 끼운 설정으로 `check --deploy` (HSTS 하위 도메인·preload 경고 2개는 일부러 끔).
- 패키지 취약점: 임시 가상환경에 `pip-audit`를 설치해 `pip-audit -r requirements.txt`. 올릴 때는 같은 버전 줄 안의 패치(5.2.x)로 올리고 테스트를 돌린다.
- SQLite 한 파일에 여러 기기가 동시에 쓴다. SQLite는 `select_for_update()`를 무시하므로 `settings.py`의 DB 옵션 `transaction_mode: IMMEDIATE`(+ `timeout: 20`)로
  `transaction.atomic()`이 시작할 때 쓰기 잠금을 잡게 했다. 이 옵션이 없으면 동시 방문 등록 10건 중 8건이 `database is locked` 500으로 실패했다.
  번호 발급·재고 차감처럼 겹치기 쉬운 곳은 반드시 `transaction.atomic()` 안에서 읽고 쓴다(`select_for_update()`는 다른 DB로 옮길 때를 위해 그대로 둔다).
- 테스트용 계정 비밀번호·토큰은 문서나 커밋에 적지 않는다.
- Role 이름이나 Department 약어를 admin에서 바꾸면 코드의 문자열 비교(`'진료팀'` 등)와 어긋날 수 있다. 바꾸기 전에 코드를 같이 확인한다.
