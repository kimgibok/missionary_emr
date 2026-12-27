const ROLE_PAGE_MAP = {
    '안내팀': '/info/',
    '접수팀': '/reception/',
    '진료팀': '/clinical/',
    '수술팀': '/surgery/',
    '약국팀': '/pharmacy/',
};

document.getElementById('login-form').addEventListener('submit', async (e) => {
    e.preventDefault();

    const username = document.getElementById('username').value;
    const password = document.getElementById('password').value;
    const errorEl = document.getElementById('error-message');
    const submitBtn = e.target.querySelector('button[type="submit"]');

    errorEl.textContent = '';
    submitBtn.disabled = true;
    clearToken();   // 로그인 시도 전에 기존 토큰 제거

    try {
        const data = await apiFetch('/auth/login/', {
            method: 'POST',
            body: JSON.stringify({ username, password }),
        });

        setToken(data.token);
        localStorage.setItem('token_expires_at', String(Date.now() + data.expires_in * 1000));
        localStorage.setItem('user_name', data.name);
        localStorage.setItem('username', username);     // [계정] 탭에서 '내 계정' 알아보기
        localStorage.setItem('is_superuser', data.is_superuser);
        localStorage.setItem('is_staff', data.is_staff);    // 스태프 = 관리자 화면 통계·재고·약품 (nav에 '관리자')
        try {
            sessionStorage.removeItem(AUTH_EXPIRED_KEY);
        } catch {
            // 무시
        }

        routeAfterLogin(data);
    } catch (err) {
        errorEl.textContent = err.message;
        submitBtn.disabled = false;
    }
});

// 최상위 → 관리자 화면 / 스태프 → 현장 역할이 있으면 현장 화면(nav에 '관리자'), 없으면 관리자 화면 / 그 밖 → 현장 화면
function routeAfterLogin(data) {
    const missions = data.current_missions;
    localStorage.setItem('mission_count', String(missions.length));     // 2개 이상이면(관리자는 늘) 계정 창에 [미션 바꾸기]
    if (missions.length === 1) {
        localStorage.setItem('field_role', missions[0].role);
        localStorage.setItem('mission_label', `${missions[0].country} · ${missions[0].role}`);
    }

    if (data.is_superuser) {
        window.location.href = '/manage/';
        return;
    }

    if (missions.length === 0) {
        window.location.href = data.is_staff ? '/manage/' : '/no-mission/';
    } else if (missions.length === 1) {
        localStorage.setItem('current_mission_id', missions[0].mission_id);
        window.location.href = ROLE_PAGE_MAP[missions[0].role] || '/no-mission/';
    } else {
        window.location.href = '/select-mission/';     // 목록은 그 화면이 서버에서 받는다
    }
}

// 토큰 만료로 왔으면 크게 알린다 (api.js의 goLoginExpired가 표시를 남긴다)
try {
    document.getElementById('login-expired').hidden = sessionStorage.getItem(AUTH_EXPIRED_KEY) !== '1';
} catch {
    // 저장이 막힌 브라우저면 안내 없이 로그인 화면만
}
