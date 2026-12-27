// 미션 선택 - 오늘 진행 중인 미션이 여러 개일 때(로그인 직후, 또는 계정 창의 [미션 바꾸기]).
// 고르면 서버에 저장(POST auth/select-mission/)되고, 그다음부터 모든 팀 화면이 그 미션 기준이 된다.
const ROLE_PAGE_MAP = {
    '안내팀': '/info/',
    '접수팀': '/reception/',
    '진료팀': '/clinical/',
    '수술팀': '/surgery/',
    '약국팀': '/pharmacy/',
};

function missionPeriodText(m) {
    return `${m.start_date.replaceAll('-', '.')} – ${m.end_date.slice(5).replace('-', '.')}`;
}

// 나라 이름·역할은 사람이 입력한 글자라 textContent로 넣는다 (이 화면은 common.js의 escapeHtml을 안 불러옴)
function missionButton(m, isCurrent) {
    const btn = document.createElement('button');
    btn.type = 'button';
    btn.className = `mission-option${isCurrent ? ' is-current' : ''}`;
    const lines = [
        ['mission-option-country', m.country],
        ['mission-option-role', [m.role || '역할 없음 (관리자)', missionPeriodText(m), isCurrent ? '지금 미션' : ''].filter(Boolean).join(' · ')],
    ];
    lines.forEach(([cls, text]) => {
        const div = document.createElement('div');
        div.className = cls;
        div.textContent = text;
        btn.appendChild(div);
    });
    btn.addEventListener('click', () => choose(m, btn));
    return btn;
}

async function choose(m, btn) {
    const errorEl = document.getElementById('mission-error');
    errorEl.textContent = '';
    btn.disabled = true;
    try {
        await apiFetch('/auth/select-mission/', { method: 'POST', body: JSON.stringify({ mission: m.mission_id }) });
        localStorage.setItem('current_mission_id', m.mission_id);
        localStorage.setItem('field_role', m.role);
        localStorage.setItem('mission_label', m.role ? `${m.country} · ${m.role}` : m.country);
        // 역할이 있으면 그 화면, 없으면(관리자) 관리자 화면
        window.location.href = ROLE_PAGE_MAP[m.role] || (localStorage.getItem('is_superuser') === 'true' ? '/manage/' : '/no-mission/');
    } catch (err) {
        errorEl.textContent = err.message;
        btn.disabled = false;
    }
}

document.addEventListener('DOMContentLoaded', async () => {
    const listEl = document.getElementById('mission-list');
    try {
        const data = await apiFetch('/auth/missions/');
        if (data.missions.length === 0) {
            window.location.href = '/no-mission/';
            return;
        }
        listEl.textContent = '';
        data.missions.forEach((m) => listEl.appendChild(missionButton(m, m.mission_id === data.selected)));
        // 이미 고른 미션이 있으면(미션 바꾸기로 왔으면) 그대로 돌아갈 수 있다
        const cancel = document.getElementById('mission-cancel');
        cancel.hidden = data.selected === null;
        cancel.addEventListener('click', (e) => {
            e.preventDefault();
            if (history.length > 1) history.back();
            else window.location.href = '/';
        });
    } catch (err) {
        listEl.textContent = '';
        document.getElementById('mission-error').textContent = err.message;
    }
});
