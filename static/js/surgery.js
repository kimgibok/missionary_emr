// =====================================================
// 수술팀 페이지 - 진료 화면(clinical.js)에 '수술 기록' 카드를 더한다
//   clinical.js의 pageHooks(onOpen·onReadOnly·completeBlocker·completeNotes)에 아래 함수를 끼운다
//   1. 기록 목록 (카드) - 수정·삭제·수정 이력
//   2. 새 기록 (수술 / 드레싱) - [+ 기록 추가] 모달
//   3. 수정 모달 (완료 후에는 사유 필수 → 서버가 이력을 남김)
// 칸은 예전 종이 양식 그대로: 진단명 · 수술명 · 집도의 · 비고. 드레싱은 원래 수술을 고르고 비고만 적는다.
// clinical.js 다음에 불러온다 (currentAssignment, isBusy, isDirty, IS_SURGERY_PAGE 등을 같이 쓴다)
// =====================================================

let surgeryRecords = [];    // 지금 열린 배정의 수술·드레싱 기록
let recordsFor = null;      // surgeryRecords가 어느 배정 것인지 (다른 환자 기록이 잠깐 보이지 않게)
let priorSurgeries = [];    // 이 환자의 이번 미션 '수술' 중 이 방문 전 날짜 것 (드레싱의 원래 수술 후보)
let surgeons = [];          // 이번 미션 수술팀 의사 [{doctor_id, doctor_name}] - 집도의 선택지

function isAssignmentDone() {
    return Boolean(currentAssignment && currentAssignment.is_done);
}

// 이 배정을 받은 의사 = 집도의 기본값
function myDoctorId() {
    return currentAssignment.visit.assignments.find((x) => x.id === currentAssignment.id)?.doctor_id;
}

function surgeonOptionsHtml(selectedId) {
    const list = [...surgeons];
    // 지금 값이 목록에 없으면(수술팀이 아닌 계정 등) 그 값도 남겨 둔다
    if (selectedId && !list.some((s) => s.doctor_id === selectedId)) {
        list.unshift({ doctor_id: selectedId, doctor_name: '(지금 집도의)' });
    }
    return list
        .map((s) => `<option value="${s.doctor_id}"${s.doctor_id === selectedId ? ' selected' : ''}>${escapeHtml(s.doctor_name)}</option>`)
        .join('');
}

function surgeryLabel(s) {
    // 원래 수술 고르기용 한 줄: "12/05 · mass removal (back mass) · 김의사"
    const date = s.visit_date.slice(5).replace('-', '/');
    const dx = s.diagnosis ? ` (${s.diagnosis})` : '';
    return `${date} · ${s.procedure}${dx}${s.surgeon_name ? ` · ${s.surgeon_name}` : ''}`;
}

function originalOptionsHtml(selectedId) {
    const none = `<option value="">연결 안 함 (이번 미션 수술 기록이 없을 때)</option>`;
    return none + priorSurgeries
        .map((s) => `<option value="${s.id}"${s.id === selectedId ? ' selected' : ''}>${escapeHtml(surgeryLabel(s))}</option>`)
        .join('');
}


// =====================================================
// 1. 기록 목록
// =====================================================

function recordCardHtml(r) {
    const done = isAssignmentDone();
    let body;
    if (r.kind === 'dressing') {
        const o = r.original_info;
        body = o
            ? `<div class="surgery-line"><span class="surgery-key">원래 수술</span>${escapeHtml(surgeryLabel({ ...o }))}</div>`
            : '<div class="surgery-line"><span class="surgery-key">원래 수술</span>연결 안 함</div>';
    } else {
        body = `
            <div class="surgery-line"><span class="surgery-key">진단명</span>${escapeHtml(r.diagnosis) || '-'}</div>
            <div class="surgery-line"><span class="surgery-key">수술명</span>${escapeHtml(r.procedure)}</div>
            <div class="surgery-line"><span class="surgery-key">집도의</span>${escapeHtml(r.surgeon_name) || '-'}</div>`;
    }
    const note = r.note ? `<div class="surgery-line"><span class="surgery-key">비고</span>${escapeHtml(r.note)}</div>` : '';
    const historyBtn = r.edit_count > 0
        ? `<button type="button" class="doctor-tag waiting surgery-edited" data-action="history">수정됨 ${r.edit_count}</button>`
        : '';
    const deleteBtn = done ? '' : '<button type="button" class="rx-cart-remove" data-action="delete">삭제</button>';
    return `
        <div class="prescription-card" data-record-id="${r.id}">
            <div class="prescription-card-head">
                <span class="prescription-card-dept">${r.kind === 'dressing' ? '드레싱' : '수술'} ${historyBtn}</span>
                <span class="surgery-card-actions">
                    ${deleteBtn}
                    <button type="button" class="btn-secondary btn-small" data-action="edit">수정</button>
                </span>
            </div>
            ${body}
            ${note}
        </div>`;
}

function renderRecords() {
    byId('sg-records').innerHTML = surgeryRecords.length === 0
        ? '<p class="empty-text">아직 수술 기록이 없습니다.</p>'
        : surgeryRecords.map(recordCardHtml).join('');
}

async function loadRecords() {
    const data = await apiFetch(`/surgery-records/?visit_department=${currentAssignment.id}&page_size=100`);
    surgeryRecords = data.results;
    recordsFor = currentAssignment.id;
    renderRecords();
}

async function loadPriorSurgeries() {
    const visit = currentAssignment.visit;
    const data = await apiFetch(`/surgery-records/?patient=${visit.patient.id}&page_size=100`);
    // 이 방문보다 앞 날짜 수술만 (서버가 날짜 최신순으로 준다)
    priorSurgeries = data.results.filter((s) => s.visit_date < visit.visit_date);
}

byId('sg-records').addEventListener('click', (e) => {
    const card = e.target.closest('[data-record-id]');
    const action = e.target.closest('[data-action]')?.dataset.action;
    if (!card || !action) return;
    const record = surgeryRecords.find((r) => r.id === Number(card.dataset.recordId));
    if (!record) return;
    if (action === 'edit') openEditModal(record);
    else if (action === 'delete') requestDelete(record);
    else if (action === 'history') openHistoryModal(record);
});


// =====================================================
// 2. 새 기록 (수술 / 드레싱)
// =====================================================

function selectedKind() {
    return document.querySelector('input[name="sg-kind"]:checked').value;
}

function updateKindFields() {
    const dressing = selectedKind() === 'dressing';
    byId('sg-surgery-fields').hidden = dressing;
    byId('sg-dressing-fields').hidden = !dressing;
}

// 새 기록 폼 초기화 - 전날까지 수술한 환자면 '드레싱'을 기본으로, 가장 최근 수술을 미리 고른다
function resetSurgeryForm() {
    const kind = priorSurgeries.length > 0 ? 'dressing' : 'surgery';
    document.querySelector(`input[name="sg-kind"][value="${kind}"]`).checked = true;
    byId('sg-diagnosis').value = '';
    byId('sg-procedure').value = '';
    byId('sg-note').value = '';
    byId('sg-error').textContent = '';
    byId('sg-surgeon').innerHTML = surgeonOptionsHtml(myDoctorId());
    byId('sg-original').innerHTML = originalOptionsHtml(priorSurgeries[0]?.id);
    updateKindFields();
}

async function saveNewRecord() {
    if (!currentAssignment || isBusy) return;
    const errorEl = byId('sg-error');
    errorEl.textContent = '';

    const kind = selectedKind();
    const body = { visit_department: currentAssignment.id, kind, note: byId('sg-note').value.trim() };
    if (kind === 'surgery') {
        body.diagnosis = byId('sg-diagnosis').value.trim();
        body.procedure = byId('sg-procedure').value.trim();
        body.surgeon = Number(byId('sg-surgeon').value) || null;
        if (!body.procedure) {
            errorEl.textContent = '수술명을 입력해주세요.';
            byId('sg-procedure').focus();
            return;
        }
    } else {
        body.original = Number(byId('sg-original').value) || null;
    }

    isBusy = true;
    const btn = byId('sg-save-btn');
    btn.disabled = true;
    try {
        await apiFetch('/surgery-records/', { method: 'POST', body: JSON.stringify(body) });
        showToast(kind === 'dressing' ? '드레싱 기록을 저장했습니다.' : '수술 기록을 저장했습니다.');
        isDirty = false;
        closeSurgeryModal();
        await loadRecords();
        resetSurgeryForm();
    } catch (err) {
        errorEl.textContent = err.message;
    } finally {
        isBusy = false;
        btn.disabled = false;
    }
}

document.querySelectorAll('input[name="sg-kind"]').forEach((radio) => {
    radio.addEventListener('change', updateKindFields);
});
['input', 'change'].forEach((eventName) => {
    byId('sg-new').addEventListener(eventName, () => { isDirty = true; });
});
byId('sg-save-btn').addEventListener('click', saveNewRecord);

// 새 기록은 모달에서 쓴다 - [닫기]는 입력을 지우지 않는다 (다른 환자를 열면 비워짐)
const surgeryModal = byId('sg-modal-overlay');

function openSurgeryModal() {
    if (!currentAssignment || isAssignmentDone()) return;
    surgeryModal.classList.add('open');
}

function closeSurgeryModal() {
    surgeryModal.classList.remove('open');
}

byId('sg-new-btn').addEventListener('click', openSurgeryModal);
byId('sg-modal-close').addEventListener('click', closeSurgeryModal);


// =====================================================
// 3. 수정 모달 · 삭제 · 수정 이력
//    완료 전 = 자유롭게 / 완료 후 = 수정 사유 필수 (서버가 바뀐 칸과 사유를 이력으로 남긴다)
// =====================================================

function openEditModal(record) {
    const done = isAssignmentDone();
    const fields = record.kind === 'dressing'
        ? `
            <label class="field-label" for="sg-edit-original">원래 수술</label>
            <select class="field-input" id="sg-edit-original">${originalOptionsHtml(record.original)}</select>`
        : `
            <label class="field-label" for="sg-edit-diagnosis">진단명</label>
            <input class="field-input" type="text" id="sg-edit-diagnosis" maxlength="200" value="${escapeHtml(record.diagnosis)}">
            <label class="field-label" for="sg-edit-procedure">수술명 *</label>
            <input class="field-input" type="text" id="sg-edit-procedure" maxlength="200" value="${escapeHtml(record.procedure)}">
            <label class="field-label" for="sg-edit-surgeon">집도의</label>
            <select class="field-input" id="sg-edit-surgeon">${surgeonOptionsHtml(record.surgeon)}</select>`;
    const reason = done
        ? `
            <p class="modal-note">완료된 기록이라 고친 내용과 사유가 수정 이력으로 남습니다.</p>
            <label class="field-label" for="sg-edit-reason">수정 사유 *</label>
            <input class="field-input" type="text" id="sg-edit-reason" maxlength="200" placeholder="예: 수술명 오타, 집도의 잘못 선택">`
        : '';

    openModal({
        title: record.kind === 'dressing' ? '드레싱 기록 수정' : '수술 기록 수정',
        bodyHtml: `
            ${fields}
            <label class="field-label" for="sg-edit-note">비고</label>
            <input class="field-input" type="text" id="sg-edit-note" maxlength="300" value="${escapeHtml(record.note)}">
            ${reason}
            <p class="error-message" id="sg-edit-error"></p>`,
        confirmLabel: '저장',
        onConfirm: () => { saveEdit(record); return false; },
    });
}

async function saveEdit(record) {
    if (isBusy) return;
    const errorEl = byId('sg-edit-error');
    errorEl.textContent = '';

    const body = { note: byId('sg-edit-note').value.trim() };
    if (record.kind === 'dressing') {
        body.original = Number(byId('sg-edit-original').value) || null;
    } else {
        body.diagnosis = byId('sg-edit-diagnosis').value.trim();
        body.procedure = byId('sg-edit-procedure').value.trim();
        body.surgeon = Number(byId('sg-edit-surgeon').value) || null;
        if (!body.procedure) {
            errorEl.textContent = '수술명을 입력해주세요.';
            return;
        }
    }
    if (isAssignmentDone()) {
        body.reason = byId('sg-edit-reason').value.trim();
        if (!body.reason) {
            errorEl.textContent = '수정 사유를 적어주세요.';
            byId('sg-edit-reason').focus();
            return;
        }
    }

    isBusy = true;
    try {
        await apiFetch(`/surgery-records/${record.id}/`, { method: 'PATCH', body: JSON.stringify(body) });
        closeModal();
        showToast('기록을 수정했습니다.');
        await loadRecords();
    } catch (err) {
        errorEl.textContent = err.message;
    } finally {
        isBusy = false;
    }
}

function requestDelete(record) {
    openModal({
        title: '기록 삭제',
        bodyHtml: `<p>${record.kind === 'dressing' ? '드레싱' : `수술(${escapeHtml(record.procedure)})`} 기록을 지울까요?</p>`,
        confirmLabel: '삭제',
        onConfirm: () => { deleteRecord(record); },
    });
}

async function deleteRecord(record) {
    if (isBusy) return;
    isBusy = true;
    try {
        await apiFetch(`/surgery-records/${record.id}/`, { method: 'DELETE' });
        showToast('기록을 지웠습니다.');
        await loadRecords();
    } catch (err) {
        showToast(err.message, true);
    } finally {
        isBusy = false;
    }
}

async function openHistoryModal(record) {
    let history;
    try {
        history = await apiFetch(`/surgery-records/${record.id}/history/`);
    } catch (err) {
        showToast(err.message, true);
        return;
    }
    const rows = history.map((h) => `
        <div class="surgery-history">
            <div class="surgery-history-head">${escapeHtml(dateTimeLabel(h.edited_at))} · ${escapeHtml(h.edited_by_name || '-')}</div>
            ${h.changes.map((c) => `
                <div class="surgery-line"><span class="surgery-key">${escapeHtml(c.label)}</span>
                    <span class="surgery-before">${escapeHtml(c.before) || '(빈 칸)'}</span> → ${escapeHtml(c.after) || '(빈 칸)'}</div>`).join('')}
            <div class="surgery-line"><span class="surgery-key">사유</span>${escapeHtml(h.reason)}</div>
        </div>`).join('');
    openModal({
        title: '수정 이력',
        bodyHtml: rows || '<p class="empty-text">수정 이력이 없습니다.</p>',
        confirmLabel: '닫기',
        hideCancel: true,
        onConfirm: () => {},
    });
}


// =====================================================
// clinical.js에 끼우기
// =====================================================

pageHooks.onOpen = async () => {
    closeSurgeryModal();
    surgeryRecords = [];
    priorSurgeries = [];
    recordsFor = null;
    renderRecords();
    await Promise.all([loadRecords(), loadPriorSurgeries(), surgeons.length === 0 ? loadSurgeons() : null]);
    resetSurgeryForm();
};

// 완료되면 [+ 기록 추가]·삭제는 숨김 ([수정]은 남음 - 사유를 받고 고친다)
pageHooks.onReadOnly = (done) => {
    byId('sg-new-btn').hidden = done;
    if (done) closeSurgeryModal();
    if (recordsFor === currentAssignment?.id) renderRecords();  // 삭제 버튼 보이기/숨기기
};

pageHooks.completeBlocker = () => (surgeryRecords.length === 0
    ? '수술 기록(수술 또는 드레싱)을 하나 이상 저장해야 완료할 수 있습니다.'
    : null);

pageHooks.completeNotes = () => [
    `<p class="modal-note">수술 기록 ${surgeryRecords.length}건이 수술 리스트에 들어갑니다. 완료한 뒤에도 기록은 [수정]에서 사유를 적고 고칠 수 있어요.</p>`,
];

async function loadSurgeons() {
    try {
        const doctors = await apiFetch('/visit-departments/wait-counts/');
        surgeons = doctors.filter((d) => d.is_surgeon);
    } catch (err) {
        console.error(err);
    }
}

loadSurgeons();
