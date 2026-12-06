// =====================================================
// 여러 페이지가 같이 쓰는 화면 도우미 (접수팀·진료팀·약국팀·관리자)
// api.js 다음, 페이지 js보다 먼저 불러온다.
// =====================================================

const byId = (id) => document.getElementById(id);

// 사람이 입력한 문자열을 innerHTML에 넣기 전에 반드시 거친다
function escapeHtml(value) {
    return String(value ?? '')
        .replace(/&/g, '&amp;')
        .replace(/</g, '&lt;')
        .replace(/>/g, '&gt;')
        .replace(/"/g, '&quot;')
        .replace(/'/g, '&#39;');
}

function sexLabel(sex) {
    return sex === 'F' ? '여' : '남';
}

// 나이 = 방문연도 − 출생연도
function calcAge(visitDate, birthYear) {
    return Number(visitDate.slice(0, 4)) - birthYear;
}

// "여 · 1990년생 (36세) · 현지 이름" - 목록·상세 머리말에 쓰는 환자 요약 (escape 전 문자열)
function patientMeta(visit) {
    const p = visit.patient;
    const parts = [
        sexLabel(p.sex),
        `${p.birth_year}년생 (${calcAge(visit.visit_date, p.birth_year)}세)`,
    ];
    if (p.name_local) parts.push(p.name_local);
    return parts.join(' · ');
}

// "FM · 김의사" - 의사 표시 (escape된 HTML 반환)
function doctorLabel(name, deptCode) {
    return deptCode ? `${escapeHtml(deptCode)} · ${escapeHtml(name)}` : escapeHtml(name);
}

// 화면 아래 잠깐 뜨는 알림 - 페이지에 <div class="toast" id="toast">가 있어야 한다
let toastTimer = null;
function showToast(message, isError = false) {
    const el = byId('toast');
    el.textContent = message;
    el.classList.toggle('error', isError);
    el.classList.add('show');
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => el.classList.remove('show'), 2800);
}

// 이 기기 날짜 "2026-10-15" (약국 통계 기본 날짜·유통기한 비교, 관리자 입고일 기본값)
function todayStr() {
    const d = new Date();
    return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
}

// 유통기한을 모르는 약에 import_drugs가 넣는 임시 날짜 - 화면에는 날짜 대신 '미확인'으로 보인다
const PLACEHOLDER_EXPIRY = '2099-12-31';

// 유통기한 글자 "2028-10-29" / 임시 날짜면 "미확인" (escape 전 문자열)
function expiryText(date) {
    return date === PLACEHOLDER_EXPIRY ? '미확인' : date;
}

// 서버 시각(ISO) → "2026-10-15 14:35" (이 기기 시간대)
function dateTimeLabel(iso) {
    const d = new Date(iso);
    const pad = (n) => String(n).padStart(2, '0');
    return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}`;
}

// ----- 폼 입력 도우미 (접수·진료) -----
function setVal(id, value) { byId(id).value = value ?? ''; }
function setChk(id, value) { byId(id).checked = Boolean(value); }
function getChk(id) { return byId(id).checked; }
function getText(id) { return byId(id).value.trim(); }
function getNum(id, parse) {
    const raw = byId(id).value.trim();
    return raw === '' ? null : parse(raw);
}

// ----- 요약 숫자 칸 한 개 (관리자·약국 통계) - base.css의 .stat-tile -----
function statTileHtml(label, value, unit) {
    return `
        <div class="stat-tile">
            <span class="stat-tile-label">${label}</span>
            <span class="stat-tile-value">${value}<small>${unit}</small></span>
        </div>`;
}

// ----- 환자 기본정보 수정 모달 (접수·진료 공용) -----
// patient: 지금 환자 객체, note: 맨 위 안내 문구(없으면 생략)
// onSaved(updated): 저장 뒤 페이지가 자기 상태를 고치고 다시 그린다 / onBusy(true|false): 저장 중 자동 새로고침을 멈추게
// openModal·closeModal은 modal.js에 있다 - 버튼을 누를 때 부르므로 common.js가 먼저 불러와져도 괜찮다
function openPatientEditModal(patient, { note = '', onSaved, onBusy = () => {} }) {
    openModal({
        title: '환자 정보 수정',
        bodyHtml: `
            ${note ? `<p class="modal-note">${escapeHtml(note)}</p>` : ''}
            <label class="field-label" for="pe-name-kr">이름(한글)</label>
            <input class="field-input" type="text" id="pe-name-kr" maxlength="50" value="${escapeHtml(patient.name_kr)}">
            <label class="field-label" for="pe-name-local">이름(현지어)</label>
            <input class="field-input" type="text" id="pe-name-local" maxlength="100" value="${escapeHtml(patient.name_local)}">
            <label class="field-label" for="pe-sex">성별</label>
            <select class="field-input" id="pe-sex">
                <option value="M"${patient.sex === 'M' ? ' selected' : ''}>남</option>
                <option value="F"${patient.sex === 'F' ? ' selected' : ''}>여</option>
            </select>
            <label class="field-label" for="pe-birth-year">출생연도</label>
            <input class="field-input" type="number" id="pe-birth-year" inputmode="numeric" value="${patient.birth_year}">
            <p class="error-message" id="pe-error"></p>`,
        confirmLabel: '수정하기',
        onConfirm: () => { savePatientEdit(patient.id, onSaved, onBusy); return false; },
    });
}

let patientEditBusy = false;    // 저장 요청 중 [수정하기]를 또 누르지 않게

async function savePatientEdit(patientId, onSaved, onBusy) {
    if (patientEditBusy) return;
    const errorEl = byId('pe-error');
    errorEl.textContent = '';

    const nameKr = byId('pe-name-kr').value.trim();
    const birthYear = parseInt(byId('pe-birth-year').value, 10);
    if (!nameKr) { errorEl.textContent = '이름(한글)을 입력해주세요.'; return; }
    if (!birthYear || birthYear < 1900 || birthYear > new Date().getFullYear()) {
        errorEl.textContent = '출생연도를 확인해주세요.';
        return;
    }

    let updated = null;
    patientEditBusy = true;
    onBusy(true);
    try {
        updated = await apiFetch(`/patients/${patientId}/`, {
            method: 'PATCH',
            body: JSON.stringify({
                name_kr: nameKr,
                name_local: byId('pe-name-local').value.trim(),
                sex: byId('pe-sex').value,
                birth_year: birthYear,
            }),
        });
    } catch (err) {
        errorEl.textContent = err.message;
    } finally {
        patientEditBusy = false;
        onBusy(false);
    }
    if (!updated) return;
    closeModal();
    showToast('환자 정보를 수정했습니다.');
    onSaved(updated);
}
