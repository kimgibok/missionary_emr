const ROLE_NAV_ITEMS = [
    { href: '/info/', label: '안내팀' },
    { href: '/reception/', label: '접수팀' },
    { href: '/clinical/', label: '진료팀' },
    { href: '/surgery/', label: '수술팀' },
    { href: '/pharmacy/', label: '약국팀' },
    { href: '/manage/', label: '관리자' },
];

// 스태프(최상위 아님)는 자기 현장 화면 + 관리자만
function staffNavItems() {
    const fieldRole = localStorage.getItem('field_role');
    const items = ROLE_NAV_ITEMS.filter((item) => item.label === fieldRole);
    return [...items, ROLE_NAV_ITEMS[ROLE_NAV_ITEMS.length - 1]];
}

function renderNav() {
    const isSuperuser = localStorage.getItem('is_superuser') === 'true';
    const isStaff = localStorage.getItem('is_staff') === 'true';
    const navLinks = document.getElementById('nav-links');
    const name = localStorage.getItem('user_name') || '';

    // PC는 이름 글자, 폰은 계정 버튼(첫 글자) + 펼치는 창의 이름
    document.getElementById('nav-user').textContent = name;
    document.getElementById('nav-account-name').textContent = name;
    document.getElementById('nav-account-initial').textContent = name.trim().charAt(0) || '나';

    // 지금 미션 + [미션 바꾸기] (진행 중인 미션이 2개 이상이거나 관리자일 때)
    const missionLabel = localStorage.getItem('mission_label') || '';
    const missionEl = document.getElementById('nav-account-mission');
    missionEl.textContent = missionLabel;
    missionEl.hidden = !missionLabel;
    document.getElementById('nav-account-name').classList.toggle('has-mission', Boolean(missionLabel));
    document.getElementById('nav-mission-btn').hidden =
        !isSuperuser && Number(localStorage.getItem('mission_count') || 0) < 2;

    if (!isSuperuser && !isStaff) {
        navLinks.innerHTML = '';
        return;
    }

    navLinks.innerHTML = (isSuperuser ? ROLE_NAV_ITEMS : staffNavItems()).map(item => {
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

// ----- 계정 창 (폰 = 계정 버튼, PC = 이름) → 이름 + 비밀번호 바꾸기 + 로그아웃 (바깥을 누르거나 Esc면 닫힘) -----

function setAccountMenu(open) {
    document.getElementById('nav-account-menu').hidden = !open;
    document.getElementById('nav-account-btn').setAttribute('aria-expanded', String(open));
    document.getElementById('nav-user').setAttribute('aria-expanded', String(open));
}

// ----- 내 비밀번호 바꾸기 - 바꾸면 로그인이 끊겨서 새 비밀번호로 다시 로그인 -----

function openPasswordModal() {
    setAccountMenu(false);
    openModal({
        title: '비밀번호 바꾸기',
        bodyHtml: `
            <label class="field-label" for="pw-old">지금 비밀번호</label>
            <input class="field-input" type="password" id="pw-old" autocomplete="current-password">
            <label class="field-label" for="pw-new">새 비밀번호</label>
            <input class="field-input" type="password" id="pw-new" autocomplete="new-password">
            <label class="field-label" for="pw-new2">새 비밀번호 한 번 더</label>
            <input class="field-input" type="password" id="pw-new2" autocomplete="new-password">
            <p class="modal-note">8자 이상, 숫자만이거나 너무 흔한 비밀번호는 안 됩니다. 바꾸면 새 비밀번호로 다시 로그인합니다.</p>
            <p class="error-message" id="pw-error"></p>`,
        confirmLabel: '바꾸기',
        onConfirm: () => { savePassword(); return false; },
    });
    document.getElementById('pw-old').focus();
}

let passwordSaving = false;

async function savePassword() {
    if (passwordSaving) return;
    const errorEl = document.getElementById('pw-error');
    const oldPassword = document.getElementById('pw-old').value;
    const newPassword = document.getElementById('pw-new').value;
    errorEl.textContent = '';
    if (!oldPassword || !newPassword) {
        errorEl.textContent = '지금 비밀번호와 새 비밀번호를 입력하세요.';
        return;
    }
    if (newPassword !== document.getElementById('pw-new2').value) {
        errorEl.textContent = '새 비밀번호 두 칸이 다릅니다.';
        return;
    }
    passwordSaving = true;
    try {
        const data = await apiFetch('/auth/password/', {
            method: 'POST',
            body: JSON.stringify({ old_password: oldPassword, new_password: newPassword }),
        });
        closeModal();
        showToast(data.detail);
        setTimeout(() => {
            clearAuth();
            window.location.href = '/';
        }, 1500);
    } catch (err) {
        if (err.data && err.data.locked) {
            // 지금 비밀번호를 여러 번 틀려 계정이 잠기고 로그인도 끊겼다 → 로그인 화면으로
            closeModal();
            showToast(err.message, true);
            setTimeout(() => {
                clearAuth();
                window.location.href = '/';
            }, 2500);
            return;
        }
        errorEl.textContent = err.message;
    } finally {
        passwordSaving = false;
    }
}

document.addEventListener('DOMContentLoaded', () => {
    renderNav();
    document.getElementById('nav-logout-btn').addEventListener('click', logout);
    document.getElementById('nav-menu-logout-btn').addEventListener('click', logout);

    document.getElementById('nav-password-btn').addEventListener('click', openPasswordModal);

    ['nav-account-btn', 'nav-user'].forEach((id) => {
        document.getElementById(id).addEventListener('click', (e) => {
            e.stopPropagation();
            setAccountMenu(document.getElementById('nav-account-menu').hidden);
        });
    });
    document.addEventListener('click', (e) => {
        if (!e.target.closest('#nav-account-menu')) setAccountMenu(false);
    });
    document.addEventListener('keydown', (e) => {
        if (e.key === 'Escape') setAccountMenu(false);
    });
});
