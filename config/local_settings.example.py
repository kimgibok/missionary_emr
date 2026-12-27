# 현장별 설정 견본.
# 이 파일을 같은 폴더에 local_settings.py로 복사해서 현장에 맞게 고친다.
# local_settings.py는 git에 올라가지 않는다. 키·주소·비밀번호는 대화·문서·커밋에 적지 않는다.

# 현장 시간대 (IANA 이름). 예: 캄보디아 'Asia/Phnom_Penh', 마다가스카르 'Indian/Antananarivo'
# (관리자 [설정] 탭에서 고른 값이 있으면 그쪽이 우선)
TIME_ZONE = 'Asia/Phnom_Penh'

# 식약처 의약품 제품 허가정보 API 인증키 (공공데이터포털 마이페이지 → 일반 인증키 'Decoding')
# 관리자 [약품] 모달의 [약 정보 찾기]에 쓴다. 비워 두면 그 버튼만 꺼진다.
# MFDS_API_KEY = '여기에 인증키'


# ===== 배포할 때 (테스트 서버·현장 노트북 공통) =====
# 새 SECRET_KEY 만들기:
#   python -c "from django.core.management.utils import get_random_secret_key; print(get_random_secret_key())"
# DEBUG = False
# SECRET_KEY = '위 명령으로 만든 긴 무작위 문자열'

# ----- 인터넷 테스트 서버 (예: PythonAnywhere) -----
# ALLOWED_HOSTS = ['아이디.pythonanywhere.com']
# USE_HTTPS = True                       # HTTPS 강제·보안 쿠키·HSTS
# TEST_DAILY_SEED = True                 # 가짜 데이터 테스트 서버만 - 그날 첫 로그인 때 대기 환자 넣기 (현장에서는 절대 켜지 않는다)
# ADMIN_URL = 'emr-admin-무작위글자/'      # Django admin 주소 - 남이 짐작하기 어렵게, 끝에 '/'

# ----- 현장 노트북 (핫스팟, 인터넷 없음, http) -----
# ALLOWED_HOSTS = ['192.168.0.10', 'localhost', '127.0.0.1']   # 노트북 IP (핫스팟마다 다를 수 있음)
# USE_HTTPS = False
