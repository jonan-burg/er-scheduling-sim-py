/**
 * app.js — ER Scheduling Dashboard Controller
 *
 * Responsibilities:
 *  - Config form → POST /api/simulate
 *  - SSE stream from /api/stream → live UI updates
 *  - Patient queue rendering (priority-sorted cards)
 *  - Doctor panel (idle / treating states)
 *  - Memory map slot rendering
 *  - Event log with colour-coded entries
 *  - Simulation timer
 *  - Chart.js bar charts for final metrics
 *  - Gantt chart per doctor
 *  - Download log file
 */

"use strict";

/* ============================================================
   State
   ============================================================ */
const state = {
  simRunning:   false,
  startTime:    null,
  totalPatients:0,
  treated:      0,
  avgWait:      null,
  avgTat:       null,
  memSize:      32,
  eventSource:  null,
  timerInterval:null,
  ganttData:    {},          // {doctorId: [{patient, start, end}]}
  chartWait:    null,
  chartTat:     null,
  chartScatter: null,
};

/* ============================================================
   DOM helpers
   ============================================================ */
const $  = id => document.getElementById(id);
const el = (tag, cls, html) => {
  const e = document.createElement(tag);
  if (cls) e.className = cls;
  if (html !== undefined) e.innerHTML = html;
  return e;
};

/* ============================================================
   Slider live-update labels
   ============================================================ */
document.querySelectorAll('input[type=range]').forEach(slider => {
  const valEl = $(`${slider.id}_val`);
  if (!valEl) return;
  const fmt = v => {
    if (slider.id === 'speed_factor') return `${parseFloat(v)}×`;
    return parseFloat(v).toFixed(slider.step?.includes('.') ? 1 : 0);
  };
  valEl.textContent = fmt(slider.value);
  slider.addEventListener('input', () => { valEl.textContent = fmt(slider.value); });
});

/* Show/hide quantum field for RR only */
const algoSel = $('algorithm');
const quantumGroup = $('quantum-group');
const toggleQuantum = () => {
  quantumGroup.style.display = algoSel.value === 'roundrobin' ? '' : 'none';
};
algoSel.addEventListener('change', toggleQuantum);
toggleQuantum();

/* ============================================================
   Timer
   ============================================================ */
function startTimer() {
  state.startTime = Date.now();
  clearInterval(state.timerInterval);
  state.timerInterval = setInterval(() => {
    const elapsed = Math.floor((Date.now() - state.startTime) / 1000);
    const m = String(Math.floor(elapsed / 60)).padStart(2, '0');
    const s = String(elapsed % 60).padStart(2, '0');
    $('sim-timer').textContent = `${m}:${s}`;
  }, 500);
}
function stopTimer() {
  clearInterval(state.timerInterval);
}

/* ============================================================
   Badge helper
   ============================================================ */
function setStateBadge(stateStr) {
  const badge = $('sim-state-badge');
  badge.className = 'state-badge';
  const map = {
    running:  ['state-running',  '● Running'],
    complete: ['state-complete', '● Complete'],
    error:    ['state-error',    '● Error'],
    idle:     ['state-idle',     '● Idle'],
  };
  const [cls, txt] = map[stateStr] || map.idle;
  badge.classList.add(cls);
  badge.textContent = txt;
}

/* ============================================================
   Event log
   ============================================================ */
const LOG_TYPE_CLASS = {
  patient_arrived:   'log-arrival',
  patient_queued:    'log-queue',
  treatment_started: 'log-treat',
  treatment_done:    'log-done',
  patient_requeued:  'log-queue',
  aging_applied:     'log-aging',
  simulation_started:'log-info',
  simulation_complete:'log-complete',
  stream_end:        'log-info',
};

function logAdd(cls, text) {
  const log = $('event-log');
  const entry = el('div', `log-entry ${cls}`, text);
  log.appendChild(entry);
  log.scrollTop = log.scrollHeight;
  // Trim to last 300 entries
  while (log.children.length > 300) log.removeChild(log.firstChild);
}

function formatEvent(ev) {
  const d = ev.data;
  const ts = `[+${ev.ts.toFixed(1)}s]`;
  switch (ev.type) {
    case 'patient_arrived':
      return `${ts} 🚑 Arrived: <b>#${d.patient.patient_id} ${d.patient.name}</b> — ${d.patient.priority_label} | Burst ${d.patient.burst_time}s`;
    case 'patient_queued':
      return `${ts} 📥 Queued: <b>#${d.patient.patient_id}</b> | Queue length: ${d.queue_length}`;
    case 'treatment_started':
      return `${ts} 💊 Dr.${d.doctor_id} treating <b>#${d.patient.patient_id} ${d.patient.name}</b> (${d.patient.priority_label}) | Wait: ${d.patient.waiting_time?.toFixed(2)}s`;
    case 'treatment_done':
      return `${ts} ✅ Done: <b>#${d.patient.patient_id} ${d.patient.name}</b> | TAT: ${d.patient.turnaround_time?.toFixed(2)}s`;
    case 'patient_requeued':
      return `${ts} 🔄 Re-queued: <b>#${d.patient.patient_id}</b> — ${d.remaining_time.toFixed(2)}s remaining`;
    case 'aging_applied':
      return `${ts} 👴 Aging boost applied to patients: [${d.boosted_ids.join(', ')}]`;
    case 'simulation_started':
      return `${ts} 🏥 Simulation started — ${d.config.num_doctors} doctors · ${d.config.num_patients} patients · ${d.config.algorithm}`;
    case 'simulation_complete':
      return `${ts} 🏁 Simulation complete in ${d.duration}s | AvgWait: ${d.metrics.avg_waiting_time}s | AvgTAT: ${d.metrics.avg_turnaround_time}s`;
    default:
      return `${ts} ${ev.type}`;
  }
}

/* ============================================================
   Stats panel
   ============================================================ */
function updateStats(data) {
  const total = (data.total_patients !== undefined) ? data.total_patients : state.totalPatients;
  state.totalPatients = total;
  $('stat-total').textContent = total;
  $('stat-done').textContent  = state.treated;
  $('stat-queue').textContent = data.queue_length ?? 0;
  $('stat-avgwait').textContent = state.avgWait !== null ? state.avgWait.toFixed(2) : '—';
  $('stat-avgtat').textContent  = state.avgTat  !== null ? state.avgTat.toFixed(2)  : '—';
  const memUsed = data.mem_used ?? 0;
  const memTotal = state.memSize;
  $('stat-mem').textContent = `${memUsed}/${memTotal}`;
}

/* ============================================================
   Memory map
   ============================================================ */
function renderMemory(slots) {
  if (!slots || !slots.length) return;
  const grid = $('memory-grid');
  grid.innerHTML = '';
  const used = slots.filter(s => s.used).length;
  $('mem-info-tag').textContent = `${used} / ${slots.length} slots used`;
  $('stat-mem').textContent = `${used}/${slots.length}`;
  slots.forEach(s => {
    const div = el('div', `mem-slot ${s.used ? 'used' : ''}`);
    div.dataset.tip = s.used ? `Slot ${s.slot} — P#${s.patient_id}` : `Slot ${s.slot} — Free`;
    div.title = div.dataset.tip;
    grid.appendChild(div);
  });
}

/* ============================================================
   Patient queue
   ============================================================ */
function priorityClass(p) {
  return ['', 'p1', 'p2', 'p3'][p.priority] || 'p3';
}

function renderQueue(queue) {
  const container = $('patient-queue');
  container.innerHTML = '';
  if (!queue || !queue.length) {
    container.innerHTML = '<div class="empty-hint">Queue empty</div>';
    return;
  }
  queue.forEach(p => {
    const pc = priorityClass(p);
    const card = el('div', `patient-card ${pc}`);
    card.innerHTML = `
      <span class="pc-priority">P${p.priority}</span>
      <div class="pc-info">
        <div class="pc-name">#${p.patient_id} ${p.name}</div>
        <div class="pc-meta">${p.priority_label} · arr: ${p.arrival_time.toFixed(1)}s</div>
      </div>
      <span class="pc-burst">${p.remaining_time.toFixed(1)}s</span>`;
    container.appendChild(card);
  });
}

/* ============================================================
   Doctors panel
   ============================================================ */
function renderDoctors(doctors) {
  if (!doctors || !doctors.length) return;
  const panel = $('doctors-panel');
  panel.innerHTML = '';
  doctors.forEach(d => {
    const card = el('div', `doctor-card ${d.status === 'Treating' ? 'treating' : ''}`);
    let patientInfo = '';
    if (d.patient) {
      const pc = priorityClass(d.patient);
      patientInfo = `<div class="doctor-patient">#${d.patient.patient_id} ${d.patient.name} (${d.patient.priority_label})</div>`;
    }
    card.innerHTML = `
      <span class="doctor-icon">🩺</span>
      <div>
        <div class="doctor-id">Doctor ${d.doctor_id}</div>
        ${patientInfo}
      </div>
      <div class="doctor-status">
        <span class="status-pill ${d.status === 'Treating' ? 'status-treating' : 'status-idle'}">${d.status}</span>
      </div>`;
    panel.appendChild(card);
  });
}

/* ============================================================
   Gantt data collection
   ============================================================ */
function ganttRecord(ev) {
  const d = ev.data;
  if (ev.type === 'treatment_started') {
    if (!state.ganttData[d.doctor_id]) state.ganttData[d.doctor_id] = [];
    state.ganttData[d.doctor_id].push({
      patient: d.patient,
      start: ev.ts,
      end:   null,
    });
  } else if (ev.type === 'treatment_done') {
    const track = state.ganttData[d.doctor_id];
    if (track && track.length) {
      const last = track[track.length - 1];
      if (last.end === null) last.end = ev.ts;
    }
  }
}

function renderGantt(totalDuration) {
  const section = $('gantt-section');
  section.style.display = '';
  const container = $('gantt-container');
  container.innerHTML = '';

  const maxTs = totalDuration || 1;

  Object.entries(state.ganttData).forEach(([did, segments]) => {
    const row = el('div', 'gantt-row');
    const lbl = el('div', 'gantt-label', `Dr.${did}`);
    const track = el('div', 'gantt-track');

    segments.forEach(seg => {
      if (seg.end === null) seg.end = maxTs;
      const leftPct  = (seg.start / maxTs) * 100;
      const widthPct = Math.max(((seg.end - seg.start) / maxTs) * 100, 0.5);
      const pc = priorityClass(seg.patient);
      const span = el('div', `gantt-segment gantt-seg-${pc}`,
        `#${seg.patient.patient_id}`);
      span.style.left  = `${leftPct}%`;
      span.style.width = `${widthPct}%`;
      span.title       = `#${seg.patient.patient_id} ${seg.patient.name} (${seg.patient.priority_label}) ${seg.start.toFixed(1)}s–${seg.end.toFixed(1)}s`;
      track.appendChild(span);
    });

    row.append(lbl, track);
    container.appendChild(row);
  });
}

/* ============================================================
   Final metrics charts
   ============================================================ */
const CHART_COLORS = ['rgba(59,130,246,0.75)', 'rgba(139,92,246,0.75)', 'rgba(20,184,166,0.75)'];
const CHART_BORDER = ['rgba(59,130,246,1)',    'rgba(139,92,246,1)',    'rgba(20,184,166,1)'];

function destroyCharts() {
  [state.chartWait, state.chartTat, state.chartScatter].forEach(c => c && c.destroy());
  state.chartWait = state.chartTat = state.chartScatter = null;
}

function buildCharts(metrics) {
  destroyCharts();
  $('metrics-section').style.display = '';

  // Summary chips
  const summary = $('metrics-summary');
  summary.innerHTML = '';
  const m = metrics;
  const algo = m.algorithm;
  summary.innerHTML = `
    <div class="metric-chip"><strong>${m.avg_waiting_time}s</strong><span>Avg Waiting Time</span></div>
    <div class="metric-chip"><strong>${m.avg_turnaround_time}s</strong><span>Avg Turnaround Time</span></div>
    <div class="metric-chip"><strong>${m.throughput} p/s</strong><span>Throughput</span></div>
    <div class="metric-chip"><strong>${m.completed}/${m.total_patients}</strong><span>Completed</span></div>`;

  const chartOpts = (title) => ({
    responsive: true,
    plugins: {
      legend: { display: false },
      tooltip: { callbacks: { label: ctx => ` ${ctx.raw.toFixed(3)} s` } },
    },
    scales: {
      x: { ticks: { color: '#94a3b8', font: { size: 11 } }, grid: { color: 'rgba(255,255,255,0.05)' } },
      y: { ticks: { color: '#94a3b8', font: { size: 11 } }, grid: { color: 'rgba(255,255,255,0.05)' } },
    },
  });

  // Per-priority waiting time bars (from per_patient data)
  const perPatient = m.per_patient || [];
  const byPriority = { 1: [], 2: [], 3: [] };
  perPatient.forEach(p => byPriority[p.priority]?.push(p.waiting_time));
  const avgByPriority = p => byPriority[p].length
    ? byPriority[p].reduce((a, b) => a + b, 0) / byPriority[p].length
    : 0;

  state.chartWait = new Chart($('chart-wait'), {
    type: 'bar',
    data: {
      labels: ['P1 Critical', 'P2 Serious', 'P3 Minor'],
      datasets: [{
        label: 'Avg Waiting Time',
        data: [avgByPriority(1), avgByPriority(2), avgByPriority(3)],
        backgroundColor: ['rgba(239,68,68,0.7)', 'rgba(245,158,11,0.7)', 'rgba(34,197,94,0.7)'],
        borderColor:     ['#ef4444', '#f59e0b', '#22c55e'],
        borderWidth: 2,
        borderRadius: 6,
      }],
    },
    options: chartOpts('Avg Waiting Time (s)'),
  });

  state.chartTat = new Chart($('chart-tat'), {
    type: 'bar',
    data: {
      labels: ['P1 Critical', 'P2 Serious', 'P3 Minor'],
      datasets: [{
        label: 'Avg Turnaround Time',
        data: [
          avgByPriority(1) + (byPriority[1].length ? byPriority[1].reduce((a,b)=>a+b,0)/byPriority[1].length : 0),
          avgByPriority(2) + (byPriority[2].length ? byPriority[2].reduce((a,b)=>a+b,0)/byPriority[2].length : 0),
          avgByPriority(3) + (byPriority[3].length ? byPriority[3].reduce((a,b)=>a+b,0)/byPriority[3].length : 0),
        ],
        backgroundColor: ['rgba(239,68,68,0.5)', 'rgba(245,158,11,0.5)', 'rgba(34,197,94,0.5)'],
        borderColor:     ['#ef4444', '#f59e0b', '#22c55e'],
        borderWidth: 2,
        borderRadius: 6,
      }],
    },
    options: chartOpts('Avg Turnaround Time (s)'),
  });

  // Scatter: patient ID vs waiting time, colored by priority
  const scatterDatasets = [1, 2, 3].map((pr, i) => ({
    label: ['P1 Critical', 'P2 Serious', 'P3 Minor'][i],
    data: perPatient.filter(p => p.priority === pr).map(p => ({ x: p.patient_id, y: p.waiting_time })),
    backgroundColor: [CHART_COLORS[0].replace('0.75','0.8'), CHART_COLORS[1].replace('0.75','0.8'), CHART_COLORS[2].replace('0.75','0.8')][i],
    pointRadius: 5,
    pointHoverRadius: 7,
  }));

  state.chartScatter = new Chart($('chart-scatter'), {
    type: 'scatter',
    data: { datasets: scatterDatasets },
    options: {
      responsive: true,
      plugins: {
        legend: { labels: { color: '#94a3b8', font: { size: 11 } } },
        tooltip: { callbacks: { label: ctx => `Patient #${ctx.raw.x} — Wait: ${ctx.raw.y.toFixed(2)}s` } },
      },
      scales: {
        x: { title: { display: true, text: 'Patient ID', color: '#94a3b8' }, ticks: { color: '#94a3b8' }, grid: { color: 'rgba(255,255,255,0.05)' } },
        y: { title: { display: true, text: 'Waiting Time (s)', color: '#94a3b8' }, ticks: { color: '#94a3b8' }, grid: { color: 'rgba(255,255,255,0.05)' } },
      },
    },
  });
}

/* ============================================================
   SSE event processing
   ============================================================ */
function handleEvent(ev) {
  ganttRecord(ev);

  const cls = LOG_TYPE_CLASS[ev.type] || 'log-info';
  logAdd(cls, formatEvent(ev));

  switch (ev.type) {
    case 'simulation_started':
      state.treated = 0;
      state.avgWait = null; state.avgTat = null;
      $('stat-total').textContent = ev.data.config.num_patients;
      state.totalPatients = ev.data.config.num_patients;
      break;

    case 'patient_arrived':
      break;

    case 'patient_queued':
      if (ev.data.memory) renderMemory(ev.data.memory);
      break;

    case 'treatment_done':
      state.treated++;
      $('stat-done').textContent = state.treated;
      if (ev.data.memory) renderMemory(ev.data.memory);
      if (ev.data.patient) {
        // Rolling avg
        const wt = ev.data.patient.waiting_time ?? 0;
        const tt = ev.data.patient.turnaround_time ?? 0;
        state.avgWait = state.avgWait === null ? wt : (state.avgWait * (state.treated - 1) + wt) / state.treated;
        state.avgTat  = state.avgTat  === null ? tt : (state.avgTat  * (state.treated - 1) + tt) / state.treated;
        $('stat-avgwait').textContent = state.avgWait.toFixed(2);
        $('stat-avgtat').textContent  = state.avgTat.toFixed(2);
      }
      break;

    case 'simulation_complete':
      setStateBadge('complete');
      stopTimer();
      state.simRunning = false;
      $('run-btn').disabled = false;
      buildCharts(ev.data.metrics);
      renderGantt(ev.data.duration);
      break;

    case 'stream_end':
      // Fetch full results just in case stream ended before complete event
      fetch('/api/results').then(r => r.json()).then(res => {
        if (res.algorithm) buildCharts(res);
      }).catch(() => {});
      break;
  }
}

/* ============================================================
   Status polling (for queue / doctors while running)
   ============================================================ */
let _pollInterval = null;
function startPolling() {
  stopPolling();
  _pollInterval = setInterval(() => {
    if (!state.simRunning) return;
    fetch('/api/status').then(r => r.json()).then(snap => {
      renderQueue(snap.queue);
      renderDoctors(snap.doctors);
      updateStats(snap);
    }).catch(() => {});
  }, 600);
}
function stopPolling() {
  clearInterval(_pollInterval);
  _pollInterval = null;
}

/* ============================================================
   Start simulation
   ============================================================ */
$('config-form').addEventListener('submit', async e => {
  e.preventDefault();

  // Close old SSE
  if (state.eventSource) { state.eventSource.close(); state.eventSource = null; }
  stopPolling();
  destroyCharts();
  $('metrics-section').style.display  = 'none';
  $('gantt-section').style.display    = 'none';
  $('event-log').innerHTML = '';
  $('patient-queue').innerHTML = '<div class="empty-hint">Queue is empty.</div>';
  $('doctors-panel').innerHTML = '<div class="empty-hint">Doctor threads will appear here.</div>';
  state.ganttData = {};
  state.treated = 0;
  state.avgWait = null; state.avgTat = null;

  const fd = new FormData(e.target);
  const payload = {};
  for (const [k, v] of fd.entries()) { if (v !== '') payload[k] = v; }
  // Coerce numerics
  ['num_doctors','num_patients','time_quantum','arrival_rate','speed_factor','aging_interval','seed','mem_pool_size']
    .forEach(k => { if (payload[k] !== undefined) payload[k] = Number(payload[k]); });
  if (!payload.seed) delete payload.seed;

  state.memSize = payload.mem_pool_size || 32;

  $('run-btn').disabled = true;
  setStateBadge('running');
  state.simRunning = true;
  startTimer();
  logAdd('log-info', '⏳ Starting simulation…');

  try {
    const res = await fetch('/api/simulate', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    });
    const json = await res.json();
    if (!res.ok) throw new Error(json.error || 'Start failed');
    logAdd('log-info', `✅ Simulation started (id: ${json.sim_id})`);
  } catch (err) {
    logAdd('log-error', `❌ Error: ${err.message}`);
    setStateBadge('error');
    $('run-btn').disabled = false;
    state.simRunning = false;
    stopTimer();
    return;
  }

  // Open SSE stream
  const es = new EventSource('/api/stream');
  state.eventSource = es;

  es.onmessage = msg => {
    if (!msg.data || msg.data.trim() === '') return;
    try {
      const ev = JSON.parse(msg.data);
      handleEvent(ev);
    } catch (_) {}
  };
  es.onerror = () => {
    if (state.simRunning) {
      // SSE ended — simulation may be done
      es.close();
      state.simRunning = false;
      $('run-btn').disabled = false;
      stopPolling();
      stopTimer();
      // Fetch final status
      fetch('/api/status').then(r => r.json()).then(snap => {
        renderQueue(snap.queue);
        renderDoctors(snap.doctors);
        if (snap.state === 'complete') setStateBadge('complete');
      });
      fetch('/api/results').then(r => r.json()).then(res => {
        if (res.algorithm) buildCharts(res);
      }).catch(() => {});
    }
  };

  startPolling();
});

/* ============================================================
   Log controls
   ============================================================ */
$('clear-log-btn').addEventListener('click', () => {
  $('event-log').innerHTML = '';
});

$('download-log-btn').addEventListener('click', async () => {
  const res  = await fetch('/api/logs?lines=2000');
  const json = await res.json();
  const blob = new Blob([json.lines.join('\n')], { type: 'text/plain' });
  const url  = URL.createObjectURL(blob);
  const a    = document.createElement('a');
  a.href = url; a.download = 'simulation.log'; a.click();
  URL.revokeObjectURL(url);
});

/* ============================================================
   Initial memory grid
   ============================================================ */
function initMemoryGrid(size) {
  const slots = Array.from({ length: size }, (_, i) => ({ slot: i, patient_id: null, used: false }));
  renderMemory(slots);
}
initMemoryGrid(32);
