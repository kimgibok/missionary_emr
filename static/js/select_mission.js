const ROLE_PAGE_MAP = {
    '안내팀': '/info/',
    '접수팀': '/reception/',
    '진료팀': '/clinical/',
    '수술팀': '/surgery/',
    '약국팀': '/pharmacy/',
};

document.addEventListener('DOMContentLoaded', () => {
    const missions = JSON.parse(localStorage.getItem('missions_to_select') || '[]');
    const listEl = document.getElementById('mission-list');

    // 나라 이름·역할은 사람이 입력한 글자라 textContent로 넣는다 (이 화면은 common.js의 escapeHtml을 안 불러옴)
    missions.forEach((m, i) => {
        const btn = document.createElement('button');
        btn.className = 'mission-option';
        btn.dataset.index = String(i);
        [['mission-option-country', m.country], ['mission-option-role', m.role]].forEach(([cls, text]) => {
            const div = document.createElement('div');
            div.className = cls;
            div.textContent = text;
            btn.appendChild(div);
        });
        listEl.appendChild(btn);
    });

    listEl.querySelectorAll('.mission-option').forEach(btn => {
        btn.addEventListener('click', () => {
            const mission = missions[btn.dataset.index];
            localStorage.setItem('current_mission_id', mission.mission_id);
            localStorage.setItem('field_role', mission.role);
            localStorage.removeItem('missions_to_select');
            window.location.href = ROLE_PAGE_MAP[mission.role] || '/no-mission/';
        });
    });
});