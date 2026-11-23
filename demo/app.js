const state = { view: 'overview', selectedRun: null, runs: [], busy: false, loading: false, previewRun: null, previewFile: null,
  consoleCursor: 0, consoleGeneration: null, consoleEvents: [], consoleFilter: 'all', consoleLoading: false };
const $ = id => document.getElementById(id);
const fmt = (value, digits = 1) => Number.isFinite(Number(value)) ? Number(value).toFixed(digits) : '—';
const labels = { uplink_mbps: 'Uplink', downlink_mbps: 'Downlink', idle_rtt_ms: 'RTT không tải', loaded_rtt_ms: 'RTT có tải' };

function node(tag, className, text) {
  const element = document.createElement(tag);
  if (className) element.className = className;
  if (text !== undefined) element.textContent = text;
  return element;
}

function showNotice(message) {
  $('notice').textContent = message || '';
  $('notice').hidden = !message;
}

function switchView(view) {
  state.view = view;
  document.querySelectorAll('.nav-item').forEach(button => button.classList.toggle('active', button.dataset.view === view));
  document.querySelectorAll('.view').forEach(section => section.classList.toggle('active', section.id === view));
  if (view === 'logs') loadLogs();
}

function renderStatus(services, runs) {
  const items = services.items || [];
  const active = items.filter(item => item.state === 'running');
  const ueCount = active.filter(item => item.name === 'ue1' || item.name === 'ue2').length;
  const db = items.find(item => item.name === 'db');
  $('running-count').textContent = services.error ? '—' : `${active.length}/${items.filter(item => item.name !== 'subscriber-init').length}`;
  $('ue-count').textContent = services.error ? '—' : `${ueCount}/2`;
  $('run-count').textContent = String(runs.length);
  $('db-state').textContent = db?.health === 'healthy' ? 'Sẵn sàng' : db?.state === 'running' ? 'Đang chạy' : 'Ngoại tuyến';
  $('db-state').classList.toggle('warn', db?.state !== 'running');
  const connection = $('connection');
  const total = items.filter(item => item.name !== 'subscriber-init').length;
  const allOnline = total >= 17 && active.length === total && ueCount === 2;
  connection.className = `connection ${allOnline ? 'online' : active.length ? 'partial' : 'offline'}`;
  connection.lastChild.textContent = allOnline ? 'Container đang chạy' : active.length ? 'Container chưa đầy đủ' : 'Ngoại tuyến';
  if (services.error) showNotice(services.error);
  else if ($('notice').dataset.source !== 'action') showNotice('');
}

function metric(title, value, unit, max, color) {
  const wrapper = node('div', 'metric');
  const label = node('div', 'metric-label');
  label.append(node('span', '', title), node('strong', '', `${fmt(value, 2)} ${unit}`));
  const track = node('div', 'track');
  const fill = node('span', 'track-fill');
  fill.style.width = `${Math.min(100, Math.max(0, Number(value) / max * 100))}%`;
  if (color) fill.style.backgroundColor = color;
  track.append(fill);
  wrapper.append(label, track);
  return wrapper;
}

function renderSlices(record, policy) {
  const grid = $('slice-grid');
  grid.replaceChildren();
  for (const [index, sliceId] of ['000001', '000002'].entries()) {
    const row = record?.rows?.find(item => item.slice === sliceId);
    const session = record?.sessions?.[sliceId];
    const profile = policy?.[sliceId];
    const card = node('article', 'slice-card');
    const top = node('div', 'slice-top');
    const title = node('div');
    title.append(node('div', 'slice-tag', `Slice ${sliceId}`), node('h3', '', `UE ${index + 1}`),
      node('p', '', `SST 1 / SD ${sliceId}`));
    const badge = node('span', `session-state ${session?.active ? '' : 'inactive'}`, session?.active ? 'Phiên lúc đo' : 'Chưa đo');
    top.append(title, badge);
    const policyRow = node('div', 'policy-row');
    for (const [label, value] of [['5QI', profile?.five_qi ?? '—'], ['ARP', profile?.arp ?? '—'],
      ['AMBR', session?.ambr_down_mbps ? `${session.ambr_down_mbps} Mbps` : profile?.ambr_down ? `${profile.ambr_down} Mbps` : '—']]) {
      const item = node('div'); item.append(node('span', '', label), node('strong', '', String(value))); policyRow.append(item);
    }
    card.append(top, policyRow, metric('Uplink', row?.uplink_mbps, 'Mbps', 50), metric('Downlink', row?.downlink_mbps, 'Mbps', 50));
    const latency = node('div', 'latency-line');
    latency.append(node('span', '', 'RTT không tải'), node('strong', '', `${fmt(row?.idle_ping_avg_ms, 2)} ms`),
      node('span', 'loaded', `Có tải ${fmt(row?.loaded_ping_avg_ms, 2)} ms`));
    card.append(latency);
    grid.append(card);
  }
  $('record-label').textContent = record ? `Lượt đo: ${record.id}` : 'Chưa có kết quả đo';
}

function renderResults(record, runs) {
  const select = $('run-select');
  const previous = state.selectedRun;
  select.replaceChildren();
  if (!runs.length) select.append(new Option('Chưa có lượt đo', ''));
  for (const run of runs) select.append(new Option(run.id, run.id));
  if (record) { select.value = record.id; state.selectedRun = record.id; }
  else if (previous) state.selectedRun = null;
  select.disabled = !runs.length;
  $('run-date').textContent = record ? new Date(runs.find(item => item.id === record.id)?.modified * 1000).toLocaleString('vi-VN') : '';
  const body = $('results-body'); body.replaceChildren();
  if (!record) {
    const tr = node('tr'); const td = node('td', 'empty-cell', 'Chưa có kết quả đo'); td.colSpan = 6; tr.append(td); body.append(tr);
  } else {
    for (const row of record.rows) {
      const tr = node('tr');
      for (const [i, value] of [row.slice, `${fmt(row.uplink_mbps, 2)} Mbps`, `${fmt(row.downlink_mbps, 2)} Mbps`,
        `${fmt(row.idle_ping_avg_ms, 2)} ms`, `${fmt(row.loaded_ping_avg_ms, 2)} ms`, `${fmt(row.loaded_loss_percent, 1)}%`].entries()) {
        tr.append(node('td', i === 0 ? `cell-slice ${row.slice === '000001' ? 'one' : 'two'}` : '', value));
      }
      body.append(tr);
    }
  }
  const distribution = $('distribution-body'); distribution.replaceChildren();
  $('distribution-scope').textContent = !record ? '' : record.distribution_scope === 'experiment'
    ? `${record.distribution_run_count} lượt: tốc độ theo lượt, RTT theo gói ping`
    : 'Lượt này: tốc độ theo khoảng iPerf3, RTT theo gói ping';
  if (!record?.distribution?.length) {
    const tr = node('tr'); const td = node('td', 'empty-cell', 'Chưa có đủ dữ liệu thô để tính phân bố'); td.colSpan = 8; tr.append(td); distribution.append(tr);
  } else for (const row of record.distribution) {
    const tr = node('tr');
    for (const value of [row.slice, labels[row.metric] || row.metric, row.samples, row.min, row.median, row.mean, row.p95, row.max]) tr.append(node('td', '', String(value)));
    distribution.append(tr);
  }
  const artifacts = $('artifacts'); artifacts.replaceChildren();
  for (const file of record?.files || []) {
    const row = node('div', 'artifact-item');
    const preview = node('button', 'artifact-name', file);
    preview.type = 'button';
    preview.addEventListener('click', () => loadArtifact(record.id, file));
    const download = node('a', 'artifact-download', 'Tải');
    download.href = `/api/artifact?${new URLSearchParams({ run: record.id, file })}`;
    download.setAttribute('download', file);
    row.append(preview, download);
    artifacts.append(row);
  }
  if (!record) {
    artifacts.append(node('p', '', 'Chưa có file bằng chứng'));
    $('artifact-preview').textContent = 'Chọn một file bằng chứng.';
    $('artifact-title').textContent = 'Nội dung file';
    state.previewRun = null;
  } else if (state.previewRun !== record.id) {
    loadArtifact(record.id, record.files.includes('slice-000001-session.txt') ? 'slice-000001-session.txt' : record.files[0]);
  } else if (state.previewFile) {
    artifacts.querySelectorAll('.artifact-name').forEach(button => button.classList.toggle('selected', button.textContent === state.previewFile));
  }
  const download = $('download-summary');
  download.href = record ? `/api/artifact?${new URLSearchParams({ run: record.id, file: 'summary.csv' })}` : '#';
  download.classList.toggle('disabled-link', !record);
}

async function loadArtifact(runId, file) {
  if (!file) return;
  state.previewRun = runId;
  state.previewFile = file;
  $('artifact-title').textContent = file;
  $('artifact-preview').textContent = 'Đang tải...';
  document.querySelectorAll('.artifact-name').forEach(button => button.classList.toggle('selected', button.textContent === file));
  try {
    const response = await fetch(`/api/artifact?${new URLSearchParams({ run: runId, file })}`);
    if (!response.ok) throw new Error('Không đọc được file');
    const content = await response.text();
    if (state.previewRun !== runId || state.previewFile !== file) return;
    $('artifact-preview').textContent = file.endsWith('.json') ? JSON.stringify(JSON.parse(content), null, 2) : content;
  } catch (error) { $('artifact-preview').textContent = error.message; }
}

function renderTask(task) {
  state.busy = Boolean(task.running);
  for (const id of ['start', 'reconnect', 'check', 'measure', 'stop']) $(id).disabled = state.busy;
  $('duration').disabled = state.busy;
  const name = { start: 'Khởi động', reconnect: 'Kết nối lại', check: 'Kiểm tra kết nối', measure: 'Chạy đo', stop: 'Dừng' }[task.name] || 'Chưa có thao tác';
  $('task-state').textContent = task.running ? `${name} · đang chạy` : task.exit_code === null ? name : `${name} · ${task.exit_code === 0 ? 'hoàn tất' : 'lỗi'}`;
  if (task.exit_code !== null && task.exit_code !== 0) { $('notice').dataset.source = 'action'; showNotice(`${name} thất bại. Xem bảng log.`); }
  if (task.exit_code === 0 && $('notice').dataset.source === 'action') { $('notice').dataset.source = ''; showNotice(''); }
}

function consoleMatches(entry) {
  return state.consoleFilter === 'all' || entry.source === state.consoleFilter ||
    (state.consoleFilter === 'docker' && entry.source === 'system');
}

function consoleLine(entry) {
  const line = node('div', `console-line ${entry.source}`);
  const time = new Date(entry.time).toLocaleTimeString('vi-VN');
  line.append(node('span', 'console-time', time),
    node('span', 'console-source', entry.source === 'action' ? 'Thao tác' : entry.source === 'docker' ? 'Docker' : 'Hệ thống'),
    node('span', 'console-text', entry.text));
  return line;
}

function renderConsole() {
  const area = $('console-log');
  const visible = state.consoleEvents.filter(consoleMatches);
  area.replaceChildren(...(visible.length ? visible.map(consoleLine) : [node('div', 'console-empty', 'Chưa có log từ nguồn này.') ]));
  area.scrollTop = area.scrollHeight;
}

async function loadConsole() {
  if (state.consoleLoading) return;
  state.consoleLoading = true;
  try {
    let response = await fetch(`/api/console?after=${state.consoleCursor}`);
    if (!response.ok) throw new Error('Không nhận được log');
    let data = await response.json();
    let reset = data.truncated || (state.consoleGeneration !== null && data.generation !== state.consoleGeneration);
    if (reset || data.latest < state.consoleCursor) {
      response = await fetch('/api/console?after=0');
      if (!response.ok) throw new Error('Không nhận được log');
      data = await response.json();
      reset = true;
    }
    if (reset) state.consoleEvents = [];
    state.consoleGeneration = data.generation;
    state.consoleCursor = data.latest;
    state.consoleEvents.push(...data.events);
    if (state.consoleEvents.length > 800) state.consoleEvents = state.consoleEvents.slice(-800);
    if (reset) { renderConsole(); return; }

    const area = $('console-log');
    const follow = area.scrollHeight - area.scrollTop - area.clientHeight < 50;
    const visible = data.events.filter(consoleMatches);
    if (visible.length) {
      if (!area.firstElementChild || area.firstElementChild.classList.contains('console-empty')) area.replaceChildren();
      area.append(...visible.map(consoleLine));
      while (area.childElementCount > 800) area.firstElementChild.remove();
      if (follow) area.scrollTop = area.scrollHeight;
    } else if (!state.consoleEvents.length) {
      area.textContent = 'Đang nhận log...';
    }
  } catch (error) {
    if (!state.consoleEvents.length) $('console-log').textContent = error.message;
  } finally { state.consoleLoading = false; }
}

async function refreshOverview() {
  if (state.loading) return;
  state.loading = true;
  try {
    const params = state.selectedRun ? `?${new URLSearchParams({ run: state.selectedRun })}` : '';
    let response = await fetch(`/api/overview${params}`);
    if (response.status === 404 && state.selectedRun) { state.selectedRun = null; response = await fetch('/api/overview'); }
    if (!response.ok) throw new Error('Không tải được trạng thái');
    let data = await response.json();
    if (state.busy && !data.task.running && data.task.name === 'measure' && data.task.exit_code === 0 &&
        data.runs[0]?.id !== state.selectedRun) {
      state.selectedRun = null;
      const latest = await fetch('/api/overview');
      if (latest.ok) data = await latest.json();
    }
    state.runs = data.runs;
    renderStatus(data.services, data.runs);
    renderSlices(data.record, data.policy);
    renderResults(data.record, data.runs);
    renderTask(data.task);
    $('updated-at').textContent = `Cập nhật ${new Date().toLocaleTimeString('vi-VN')}`;
  } catch (error) { showNotice(error.message); }
  finally { state.loading = false; }
}

async function loadLogs() {
  const service = $('service-select').value;
  $('log-state').textContent = 'Đang tải';
  try {
    const response = await fetch(`/api/logs?${new URLSearchParams({ service })}`);
    if (!response.ok) throw new Error('Không tải được log');
    const data = await response.json();
    if ($('service-select').value !== service) return;
    $('service-log').textContent = data.text || 'Chưa có log.';
    $('log-state').textContent = data.error ? 'Không đọc được log' : `100 dòng cuối · ${new Date().toLocaleTimeString('vi-VN')}`;
  } catch (error) { $('service-log').textContent = error.message; $('log-state').textContent = 'Lỗi'; }
}

async function action(name) {
  if (state.busy) return;
  if (name === 'stop' && !window.confirm('Dừng các container của mô hình? Dữ liệu MongoDB vẫn được giữ.')) return;
  try {
    const response = await fetch('/api/action', { method: 'POST', headers: { 'Content-Type': 'application/json', 'X-Demo-Action': '1' },
      body: JSON.stringify({ action: name, duration: Number($('duration').value) }) });
    const data = await response.json();
    if (!response.ok) throw new Error(data.error || 'Không chạy được thao tác');
    renderTask(data.task);
    loadConsole();
    if (state.view !== 'overview') switchView('overview');
  } catch (error) { $('notice').dataset.source = 'action'; showNotice(error.message); }
}

document.querySelectorAll('.nav-item').forEach(button => button.addEventListener('click', () => switchView(button.dataset.view)));
for (const id of ['start', 'reconnect', 'check', 'measure', 'stop']) $(id).addEventListener('click', () => action(id));
$('refresh').addEventListener('click', () => refreshOverview());
$('refresh-logs').addEventListener('click', loadLogs);
$('service-select').addEventListener('change', loadLogs);
$('run-select').addEventListener('change', event => { state.selectedRun = event.target.value || null; refreshOverview(); });
document.querySelectorAll('.console-filter').forEach(button => button.addEventListener('click', () => {
  state.consoleFilter = button.dataset.consoleFilter;
  document.querySelectorAll('.console-filter').forEach(option => {
    const active = option === button;
    option.classList.toggle('active', active);
    option.setAttribute('aria-pressed', String(active));
  });
  renderConsole();
}));
$('clock').textContent = new Date().toLocaleDateString('vi-VN');
refreshOverview();
loadConsole();
setInterval(refreshOverview, 8000);
setInterval(loadConsole, 2500);
setInterval(() => { if (state.view === 'logs') loadLogs(); }, 12000);
