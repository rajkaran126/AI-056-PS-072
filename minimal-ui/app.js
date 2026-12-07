// Online Exam Proctoring Result Engine Minimal Vanilla JS Client
// Strictly delegates all computation to the Python backend.

const state = {
  payload: null,
  result: null,
  reevalHistory: [],
};

const els = {
  unifiedFile: document.getElementById('unifiedFile'),
  examStructureFile: document.getElementById('examStructureFile'),
  answerKeysFile: document.getElementById('answerKeysFile'),
  responsesFile: document.getElementById('responsesFile'),
  shiftsFile: document.getElementById('shiftsFile'),
  proctoringFile: document.getElementById('proctoringFile'),
  commandFile: document.getElementById('commandFile'),
  btnLoadSample: document.getElementById('btnLoadSample'),
  inputSummary: document.getElementById('inputSummary'),
  btnProcessExam: document.getElementById('btnProcessExam'),
  processStatus: document.getElementById('processStatus'),
  processMessage: document.getElementById('processMessage'),
  shiftStatsContainer: document.getElementById('shiftStatsContainer'),
  shiftStatsBody: document.getElementById('shiftStatsBody'),
  searchResults: document.getElementById('searchResults'),
  filterQualStatus: document.getElementById('filterQualStatus'),
  resultsBody: document.getElementById('resultsBody'),
  filterMeritCategory: document.getElementById('filterMeritCategory'),
  meritBody: document.getElementById('meritBody'),
  cutoffsBody: document.getElementById('cutoffsBody'),
  reevalForm: document.getElementById('reevalForm'),
  reevalCandidateId: document.getElementById('reevalCandidateId'),
  reevalReason: document.getElementById('reevalReason'),
  reevalMessage: document.getElementById('reevalMessage'),
  reevalHistoryBody: document.getElementById('reevalHistoryBody'),
  btnExportJson: document.getElementById('btnExportJson'),
  btnExportCsv: document.getElementById('btnExportCsv'),
  btnExportMeritCsv: document.getElementById('btnExportMeritCsv'),
};

function escapeHtml(val) {
  return String(val ?? '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;');
}

function showMessage(el, text, type) {
  el.textContent = text;
  el.className = `message-box ${type}`;
}

function updateInputSummary() {
  if (!state.payload) {
    els.inputSummary.textContent = 'No input dataset loaded.';
    return;
  }
  const cands = (state.payload.candidates || []).length;
  const secs = (state.payload.sections || []).length;
  const keys = Object.keys(state.payload.answer_keys || {}).length;
  els.inputSummary.textContent = `Loaded: ${cands} candidates, ${secs} sections, ${keys} answer keys.`;
}

async function readJsonFile(file) {
  const text = await file.text();
  return JSON.parse(text);
}

function mergePayloadPart(part) {
  if (!state.payload) {
    state.payload = {
      examination: { id: 'exam-custom' },
      sections: [],
      answer_keys: {},
      dropped_questions: {},
      candidates: [],
      responses: {},
      proctoring_events: {},
      shift_names: {},
      vacancies: 50,
      category_vacancies: { GEN: 25, OBC: 13, SC: 8, ST: 4, EWS: 5 },
    };
  }
  Object.assign(state.payload, part);
  updateInputSummary();
}

els.unifiedFile.addEventListener('change', async (e) => {
  const file = e.target.files[0];
  if (!file) return;
  try {
    state.payload = await readJsonFile(file);
    updateInputSummary();
  } catch (err) {
    showMessage(els.processMessage, `Invalid JSON in unified file: ${err.message}`, 'error');
  }
});

[
  els.examStructureFile,
  els.answerKeysFile,
  els.responsesFile,
  els.shiftsFile,
  els.proctoringFile,
  els.commandFile,
].forEach((input) => {
  input.addEventListener('change', async (e) => {
    const file = e.target.files[0];
    if (!file) return;
    try {
      const part = await readJsonFile(file);
      mergePayloadPart(part);
    } catch (err) {
      showMessage(els.processMessage, `Invalid JSON in ${file.name}: ${err.message}`, 'error');
    }
  });
});

els.btnLoadSample.addEventListener('click', async () => {
  try {
    const resp = await fetch('/api/minimal/sample');
    if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
    state.payload = await resp.json();
    updateInputSummary();
    showMessage(els.processMessage, 'Sample dataset loaded. Click "Run Evaluation Pipeline" to process.', 'success');
  } catch (err) {
    showMessage(els.processMessage, `Failed to load sample dataset: ${err.message}`, 'error');
  }
});

els.btnProcessExam.addEventListener('click', async () => {
  if (!state.payload) {
    showMessage(els.processMessage, 'Please upload input files or load the sample dataset first.', 'error');
    return;
  }

  els.processStatus.textContent = 'RUNNING';
  els.processStatus.className = 'status-badge status-running';

  try {
    const resp = await fetch('/api/minimal/process', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(state.payload),
    });
    const data = await resp.json();
    if (!resp.ok) {
      throw new Error(data.error || `HTTP ${resp.status}`);
    }

    state.result = data;
    els.processStatus.textContent = 'COMPLETED';
    els.processStatus.className = 'status-badge status-done';
    showMessage(
      els.processMessage,
      `Processed ${data.candidate_results.length} candidates successfully (Result Version v${data.result_version}).`,
      'success'
    );
    renderAll();
  } catch (err) {
    els.processStatus.textContent = 'ERROR';
    els.processStatus.className = 'status-badge status-error';
    showMessage(els.processMessage, `Processing failed: ${err.message}`, 'error');
  }
});

function renderAll() {
  if (!state.result) return;
  els.btnExportJson.disabled = false;
  els.btnExportCsv.disabled = false;
  els.btnExportMeritCsv.disabled = false;

  renderShiftStats();
  renderResultsTable();
  renderMeritTable();
  renderCutoffsTable();
}

function renderShiftStats() {
  const stats = Object.values(state.result.shift_statistics || {});
  if (!stats.length) {
    els.shiftStatsContainer.hidden = true;
    return;
  }
  els.shiftStatsContainer.hidden = false;
  els.shiftStatsBody.innerHTML = stats
    .map(
      (s) => `
      <tr>
        <td class="mono">${escapeHtml(s.shift_id)}</td>
        <td>${escapeHtml(s.shift_name)}</td>
        <td>${escapeHtml(s.candidate_count)}</td>
        <td>${s.is_pooled ? 'Yes' : 'No'}</td>
        <td>${escapeHtml(s.group_candidate_count)}</td>
        <td class="mono">${escapeHtml(s.group_mean)}</td>
        <td class="mono">${escapeHtml(s.group_top_mean)}</td>
        <td>${s.no_normalisation ? 'No (raw kept)' : 'Yes'}</td>
      </tr>`
    )
    .join('');
}

function statusPillClass(status) {
  if (status === 'QUALIFIED') return 'pill pill-qualified';
  if (status === 'DISQUALIFIED') return 'pill pill-disqualified';
  return 'pill pill-not-qualified';
}

function renderResultsTable() {
  if (!state.result) return;
  const query = els.searchResults.value.trim().toLowerCase();
  const statusFilter = els.filterQualStatus.value;

  const rows = state.result.candidate_results.filter((r) => {
    const matchQ =
      !query ||
      r.candidate_id.toLowerCase().includes(query) ||
      r.roll_number.toLowerCase().includes(query);
    const matchS = !statusFilter || r.qualification_status.startsWith(statusFilter);
    return matchQ && matchS;
  });

  if (!rows.length) {
    els.resultsBody.innerHTML = '<tr><td colspan="8" class="empty-cell">No matching candidate results.</td></tr>';
    return;
  }

  els.resultsBody.innerHTML = rows
    .map(
      (r) => `
      <tr>
        <td class="mono">${escapeHtml(r.candidate_id)}</td>
        <td class="mono">${escapeHtml(r.roll_number)}</td>
        <td class="mono">${escapeHtml(r.raw_score)}</td>
        <td class="mono">${escapeHtml(r.proctoring_penalty_marks)}</td>
        <td class="mono">${escapeHtml(r.score_after_penalty)}</td>
        <td class="mono">${escapeHtml(r.normalised_score)}</td>
        <td><span class="${statusPillClass(r.qualification_status)}">${escapeHtml(r.qualification_status)}</span></td>
        <td>${r.failure_reasons.length ? escapeHtml(r.failure_reasons.join('; ')) : 'Cleared all criteria'}</td>
      </tr>`
    )
    .join('');
}

function renderMeritTable() {
  if (!state.result) return;
  const cat = els.filterMeritCategory.value;
  const rows = state.result.merit_list.filter((m) => !cat || m.category === cat);

  if (!rows.length) {
    els.meritBody.innerHTML = '<tr><td colspan="11" class="empty-cell">No merit list entries match the filter.</td></tr>';
    return;
  }

  els.meritBody.innerHTML = rows
    .map(
      (m) => `
      <tr>
        <td class="mono">${escapeHtml(m.rank)}</td>
        <td class="mono">${m.category_rank ?? '—'}</td>
        <td class="mono">${escapeHtml(m.candidate_id)}</td>
        <td>${escapeHtml(m.name)}</td>
        <td class="mono">${escapeHtml(m.roll_number)}</td>
        <td>${escapeHtml(m.category)}</td>
        <td class="mono">${escapeHtml(m.raw_score)}</td>
        <td class="mono">${escapeHtml(m.normalised_score)}</td>
        <td>${m.allocated_under_gen ? 'GEN Quota' : escapeHtml(m.category)}</td>
        <td>${m.is_selected ? 'Yes' : 'No'}</td>
        <td>${m.tie_unresolved ? 'Yes' : 'No'}</td>
      </tr>`
    )
    .join('');
}

function renderCutoffsTable() {
  const entries = Object.entries(state.result.category_cutoffs || {});
  if (!entries.length) {
    els.cutoffsBody.innerHTML = '<tr><td colspan="2" class="empty-cell">No selected candidates to compute cut-offs.</td></tr>';
    return;
  }
  els.cutoffsBody.innerHTML = entries
    .map(
      ([cat, val]) => `
      <tr>
        <td><strong>${escapeHtml(cat)}</strong></td>
        <td class="mono">${escapeHtml(val)}</td>
      </tr>`
    )
    .join('');
}

els.searchResults.addEventListener('input', renderResultsTable);
els.filterQualStatus.addEventListener('change', renderResultsTable);
els.filterMeritCategory.addEventListener('change', renderMeritTable);

els.reevalForm.addEventListener('submit', async (e) => {
  e.preventDefault();
  const candidateId = els.reevalCandidateId.value.trim();
  const reason = els.reevalReason.value.trim();
  if (!candidateId) return;

  try {
    const resp = await fetch('/api/minimal/re-evaluate', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ candidate_id: candidateId, reason }),
    });
    const data = await resp.json();
    if (!resp.ok) {
      throw new Error(data.error || `HTTP ${resp.status}`);
    }

    state.reevalHistory.unshift(data.re_evaluation);
    if (data.updated_results) {
      state.result = data.updated_results;
      renderAll();
    }
    renderReevalHistory();
    showMessage(
      els.reevalMessage,
      `Re-evaluation processed for ${candidateId} (Version v${data.re_evaluation.new_version}).`,
      'success'
    );
  } catch (err) {
    showMessage(els.reevalMessage, `Re-evaluation rejected: ${err.message}`, 'error');
  }
});

function renderReevalHistory() {
  if (!state.reevalHistory.length) return;
  els.reevalHistoryBody.innerHTML = state.reevalHistory
    .map(
      (r) => `
      <tr>
        <td class="mono">${escapeHtml(r.candidate_id)}</td>
        <td class="mono">${escapeHtml(r.original_marks)}</td>
        <td class="mono">${escapeHtml(r.revised_marks)}</td>
        <td>${r.marks_changed ? 'Yes' : 'No'}</td>
        <td class="mono">v${escapeHtml(r.new_version)}</td>
        <td>${escapeHtml(r.audit_notes)}</td>
      </tr>`
    )
    .join('');
}

function triggerDownload(url, filename) {
  const a = document.createElement('a');
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
}

els.btnExportJson.addEventListener('click', () => {
  triggerDownload('/api/minimal/export?format=json', 'results.json');
});

els.btnExportCsv.addEventListener('click', () => {
  triggerDownload('/api/minimal/export?format=csv', 'candidate_results.csv');
});

els.btnExportMeritCsv.addEventListener('click', () => {
  triggerDownload('/api/minimal/export?format=merit_csv', 'merit_list.csv');
});
