// 공용: 환자 검색 + 신규 등록 + 방문 등록 (안내팀·접수팀)
// escapeHtml, sexLabel, showToast는 common.js - common.js 다음에 불러온다
// 페이지에 #search-input, #search-btn, #search-results,
// #new-patient-form(name_kr, name_local, sex, birth_year, weight)이 있어야 함
// 사용법: const intake = initPatientIntake({ onVisitCreated(visit) })
//         intake.openVisitModal(patient) - 체중 입력 후 방문 등록 (드레싱 예정 목록에서도 씀)
// 드레싱 예정: initDressingDue({ intake }) - 페이지에 #dressing-due-btn(안의 #dressing-due-count) + partials/dressing_due_modal.html

function initPatientIntake({ onVisitCreated }) {
    const searchInput = document.getElementById('search-input');
    const searchBtn = document.getElementById('search-btn');
    const resultsEl = document.getElementById('search-results');
    const form = document.getElementById('new-patient-form');

    async function registerVisit(patientId, weight) {
        try {
            const body = { patient: patientId };
            if (weight) body.weight = parseFloat(weight);

            const visit = await apiFetch('/visits/', {
                method: 'POST',
                body: JSON.stringify(body),
            });

            onVisitCreated(visit);
        } catch (err) {
            showToast(err.message, true);
        }
    }

    // 체중(선택) 입력 → 방문 등록
    function openVisitModal(patient) {
        openModal({
            title: '방문 등록',
            bodyHtml: `
                <p class="modal-note">${escapeHtml(patient.name_kr)}님 (${sexLabel(patient.sex)} · ${patient.birth_year}년생)</p>
                <label class="field-label">체중 (kg, 선택)</label>
                <input class="field-input" type="number" step="0.1" id="modal-weight-input">
            `,
            confirmLabel: '등록',
            onConfirm: () => {
                registerVisit(patient.id, document.getElementById('modal-weight-input').value);
            },
        });
        // 체중 칸에 바로 입력하고 Enter로 등록
        const weightInput = document.getElementById('modal-weight-input');
        weightInput.focus();
        weightInput.addEventListener('keydown', (e) => {
            if (e.key === 'Enter') {
                e.preventDefault();
                document.getElementById('modal-confirm').click();
            }
        });
    }

    async function doSearch() {
        const search = searchInput.value.trim();
        if (!search) return;

        try {
            const data = await apiFetch(`/patients/?search=${encodeURIComponent(search)}&scope=current_mission`);

            if (data.results.length === 0) {
                resultsEl.innerHTML = '<p class="empty-text">검색 결과가 없습니다. 아래에서 신규 등록해주세요.</p>';
                return;
            }

            resultsEl.innerHTML = data.results.map(p => `
                <div class="patient-item">
                    <div>
                        <div class="patient-item-name">${escapeHtml(p.name_kr)}</div>
                        <div class="patient-item-meta">${sexLabel(p.sex)} · ${p.birth_year}년생</div>
                    </div>
                    <button class="btn-primary btn-inline" type="button" data-patient-id="${p.id}">방문 등록</button>
                </div>
            `).join('');

            resultsEl.querySelectorAll('button[data-patient-id]').forEach(btn => {
                const patient = data.results.find((p) => p.id === Number(btn.dataset.patientId));
                btn.addEventListener('click', () => openVisitModal(patient));
            });
        } catch (err) {
            showToast(err.message, true);
        }
    }

    searchBtn.addEventListener('click', doSearch);
    searchInput.addEventListener('keydown', (e) => {
        if (e.key === 'Enter') {
            e.preventDefault();
            doSearch();
        }
    });

    form.addEventListener('submit', async (e) => {
        e.preventDefault();

        try {
            const patient = await apiFetch('/patients/', {
                method: 'POST',
                body: JSON.stringify({
                    name_kr: document.getElementById('name_kr').value,
                    name_local: document.getElementById('name_local').value,
                    sex: document.getElementById('sex').value,
                    birth_year: parseInt(document.getElementById('birth_year').value, 10),
                }),
            });

            await registerVisit(patient.id, document.getElementById('weight').value);
            form.reset();
        } catch (err) {
            showToast(err.message, true);
        }
    });

    return { openVisitModal };
}


// =====================================================
// 드레싱 예정 (안내·접수 공용) - [드레싱 예정 N명] 버튼 → 모달 (templates/partials/dressing_due_modal.html)
// 이번 미션에서 오늘 전에 수술했고 오늘 아직 방문 등록을 안 한 환자 (드레싱은 여러 날 하므로 미션 끝까지).
// 환자가 많아져도 찾기 쉽게: 최근 수술 날짜별로 묶고(어제 수술이 위), 이름으로 찾는다.
// [방문 등록] = 위의 체중 입력 → 방문 등록. 등록하면 목록에서 빠진다.
// =====================================================

function daysAgoLabel(days) {
    if (days === 1) return '어제';
    if (days === 2) return '그제';
    return `${days}일 전`;
}

function dressingDueItemHtml(e) {
    const s = e.last_surgery;
    const surgery = [s.procedure, s.diagnosis && `(${s.diagnosis})`, s.surgeon_name].filter(Boolean).join(' · ');
    const extra = [
        e.surgery_count > 1 ? `수술 ${e.surgery_count}건` : '',
        e.last_dressing_date ? `마지막 드레싱 ${e.last_dressing_date.slice(5).replace('-', '/')}` : '',
    ].filter(Boolean).join(' · ');
    return `
        <div class="patient-item">
            <div>
                <div class="patient-item-name">${escapeHtml(e.patient.name_kr)}</div>
                <div class="patient-item-meta">${sexLabel(e.patient.sex)} · ${e.patient.birth_year}년생${e.patient.name_local ? ` · ${escapeHtml(e.patient.name_local)}` : ''}</div>
                <div class="patient-item-meta">${escapeHtml(surgery)}${extra ? ` · ${escapeHtml(extra)}` : ''}</div>
            </div>
            <button class="btn-primary btn-inline" type="button" data-patient-id="${e.patient.id}">방문 등록</button>
        </div>`;
}

// 서버가 최근 수술일 늦은 순으로 주므로 순서대로 날짜 머리줄만 끼운다
function dressingDueListHtml(items) {
    let html = '';
    let lastDate = null;
    items.forEach((e) => {
        const s = e.last_surgery;
        if (s.visit_date !== lastDate) {
            lastDate = s.visit_date;
            html += `<div class="dressing-due-group">${daysAgoLabel(s.days_ago)} 수술 (${s.visit_date.slice(5).replace('-', '/')})</div>`;
        }
        html += dressingDueItemHtml(e);
    });
    return html;
}

function initDressingDue({ intake }) {
    const overlay = document.getElementById('dressing-due-overlay');
    const listEl = document.getElementById('dressing-due-list');
    const searchEl = document.getElementById('dressing-due-search');
    const badge = document.getElementById('dressing-due-count');
    let items = [];
    let signature = '';

    function render() {
        const q = searchEl.value.trim().toLowerCase();
        const shown = q
            ? items.filter((e) => `${e.patient.name_kr} ${e.patient.name_local}`.toLowerCase().includes(q))
            : items;
        if (items.length === 0) {
            listEl.innerHTML = '<p class="empty-text">드레싱 예정 환자가 없습니다.</p>';
        } else if (shown.length === 0) {
            listEl.innerHTML = '<p class="empty-text">찾는 이름이 없습니다. 이미 오늘 등록했으면 목록에서 빠져요.</p>';
        } else {
            listEl.innerHTML = dressingDueListHtml(shown);
        }
    }

    async function load() {
        try {
            const data = await apiFetch('/surgery-records/dressing-due/');
            const next = JSON.stringify(data);
            if (next === signature) return;
            signature = next;
            items = data;
            badge.textContent = `${items.length}명`;
            render();
        } catch (err) {
            console.error(err);
        }
    }

    function open() {
        searchEl.value = '';
        render();
        overlay.classList.add('open');
        load();     // 열 때 한 번 더 최신으로
    }

    function close() {
        overlay.classList.remove('open');
    }

    document.getElementById('dressing-due-btn').addEventListener('click', open);
    document.getElementById('dressing-due-close').addEventListener('click', close);
    searchEl.addEventListener('input', render);

    listEl.addEventListener('click', (e) => {
        const btn = e.target.closest('button[data-patient-id]');
        if (!btn) return;
        const entry = items.find((x) => x.patient.id === Number(btn.dataset.patientId));
        if (!entry) return;
        close();    // 체중 입력 → 등록번호(안내) / 접수 폼(접수)으로 이어지게 닫는다
        intake.openVisitModal(entry.patient);
    });

    return { load };
}
