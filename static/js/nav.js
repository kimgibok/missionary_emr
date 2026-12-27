const ROLE_NAV_ITEMS = [
    { href: '/info/', label: '안내팀' },
    { href: '/reception/', label: '접수팀' },
    { href: '/clinical/', label: '진료팀' },
    { href: '/surgery/', label: '수술팀' },
    { href: '/pharmacy/', label: '약국팀' },
    { href: '/manage/', label: '관리자' },
];

function renderNav() {
    const isSuperuser = localStorage.getItem('is_superuser') === 'true';
    const navLinks = document.getElementById('nav-links');
    const name = localStorage.getItem('user_name') || '';

    // PC는 이름 글자, 폰은 계정 버튼(첫 글자) + 펼치는 창의 이름
    document.getElementById('nav-user').textContent = name;
    document.getElementById('nav-account-name').textContent = name;
    document.getElementById('nav-account-initial').textContent = name.trim().charAt(0) || '나';

    if (!isSuperuser) {
        navLinks.innerHTML = '';
        return;
    }

    navLinks.innerHTML = ROLE_NAV_ITEMS.map(item => {
        const isActive = window.location.pathname === item.href;
        return `<a class="nav-link${isActive ? ' active' : ''}" href="${item.href}">${item.label}</a>`;
    }).join('');

    // 폰에서 팀 메뉴가 가로로 넘어갈 때 지금 페이지(예: 맨 끝 '관리자')가 보이게
    const active = navLinks.querySelector('.nav-link.active');
    if (active) active.scrollIntoView({ inline: 'nearest', block: 'nearest' });
}

function logout() {
    apiFetch('/auth/logout/', { method: 'POST' }).finally(() => {
        clearAuth();    // 로그인 키만 지운다 (기기 설정은 남긴다)
        window.location.href = '/';
    });
}

// ----- 폰: 계정 버튼 → 이름 + 로그아웃 창 (바깥을 누르거나 Esc면 닫힘) -----

function setAccountMenu(open) {
    document.getElementById('nav-account-menu').hidden = !open;
    document.getElementById('nav-account-btn').setAttribute('aria-expanded', String(open));
}

document.addEventListener('DOMContentLoaded', () => {
    renderNav();
    document.getElementById('nav-logout-btn').addEventListener('click', logout);
    document.getElementById('nav-menu-logout-btn').addEventListener('click', logout);

    document.getElementById('nav-account-btn').addEventListener('click', (e) => {
        e.stopPropagation();
        setAccountMenu(document.getElementById('nav-account-menu').hidden);
    });
    document.addEventListener('click', (e) => {
        if (!e.target.closest('#nav-account-menu')) setAccountMenu(false);
    });
    document.addEventListener('keydown', (e) => {
        if (e.key === 'Escape') setAccountMenu(false);
    });
});
