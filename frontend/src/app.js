import './gpu.js';
import {showAnalysis} from './analysis.js';
import {initComparison, pauseComparison} from './comparison.js';
import {request, download} from './api.js';
import * as render from './render.js';

const $ = id => document.getElementById(id);
let session = null;
let current = null;
let history = [];
let selected = 0;
let inspectorTab = 'rob';
let workloads = {};
let playing = false;
let timer = null;
let busy = false;
let dirty = false;
let labRows = [];

function inputs() {
  const units = Object.fromEntries(['alu','multiply','divide','memory','branch'].map(unit => [unit, Number($(`units-${unit}`).value)]));
  let memory;
  try { memory = JSON.parse($('initial-memory').value); }
  catch { throw new Error('Initial memory must be valid JSON, for example {"0": 12, "4": 8}.'); }
  return {source: $('source').value, memory, config: {
    mode: $('mode').value, width: Number($('width').value), rob_size: Number($('rob-size').value),
    rs_size: Number($('rs-size').value), physical_registers: Number($('physical-count').value),
    predictor: $('predictor').value, forwarding: $('forwarding').value === 'on', units,
  }};
}

function error(message = '') {
  $('error').textContent = message;
  $('error').hidden = !message;
}

function pause() {
  playing = false;
  clearTimeout(timer);
  $('play').textContent = '▶ Play';
}

function controls() {
  for (const id of ['step','run','reset','compare','check','export']) $(id).disabled = busy;
  $('play').disabled = busy && !playing;
  if (current?.finished && !dirty) {
    for (const id of ['step','run','play']) $(id).disabled = true;
  }
}

async function action(task) {
  if (busy) return;
  busy = true;
  controls();
  error();
  try { await task(); }
  catch (exception) { pause(); error(exception.message); }
  finally { busy = false; controls(); }
}

function renderState(state) {
  $('metrics').innerHTML = render.metrics(state);
  $('cpu-map').innerHTML = render.architecture(state);
  $('timeline').innerHTML = render.timeline(state);
  $('waiting').innerHTML = render.waiting(state);
  $('inspector').innerHTML = render.inspector(state, inspectorTab);
  $('cycle-label').textContent = `Cycle ${state.cycle}`;
  $('config-description').textContent = `${state.config.width}-wide ${state.config.mode} · ${state.config.forwarding ? 'store forwarding' : 'conservative memory'}`;
  $('cpu-status').textContent = state.fault ? 'Fault' : state.finished ? 'Complete' : state.cycle ? 'In progress' : 'Ready';
  $('event-summary').textContent = state.events.slice(-3).map(e => `#${e.id} ${e.stage}`).join(' · ') || 'Ready for the next cycle';
  $('replay').max = Math.max(0, history.length - 1);
  $('replay').value = selected;
  $('replay-label').textContent = selected === history.length - 1 ? 'Live state' : `Inspecting cycle ${state.cycle}`;
  const validation = state.validation;
  $('validation').querySelector('strong').textContent = validation?.status === 'passed' ? 'Verified against sequential interpreter' : 'Architectural correctness';
  $('validation').querySelector('p').textContent = validation?.status === 'passed'
    ? `All 32 registers, memory, retired count and fault state match.${state.fault ? ` Precise fault: ${state.fault}` : ''}`
    : validation?.status === 'failed' ? 'Mismatch detected. Export this session for investigation.' : 'Complete a run to compare against the sequential interpreter.';
}

function accept(state) {
  current = state;
  history.push(state);
  if (history.length > 300) history.shift();
  selected = history.length - 1;
  renderState(state);
  if (state.finished) pause();
}

async function reset() {
  pause();
  const previousSession = session;
  const result = await request('/sessions', inputs());
  session = result.session;
  history = [];
  dirty = false;
  accept(result.state);
  $('reset').textContent = '↻ Apply & reset';
  if (previousSession) await request(`/sessions/${previousSession}`, undefined, 'DELETE').catch(() => {});
}

async function ensureSession() {
  if (!session || dirty) await reset();
}

async function step() {
  await ensureSession();
  if (current.finished) return;
  const state = await request(`/sessions/${session}/step`, {});
  if (state.finished) state.validation = await request(`/sessions/${session}/validate`);
  accept(state);
}

async function tick() {
  if (!playing) return;
  await action(step);
  if (playing) timer = setTimeout(tick, Number($('speed').value));
}

function updateLines() {
  const count = $('source').value.split('\n').length;
  $('line-numbers').textContent = Array.from({length: count}, (_, i) => i + 1).join('\n');
  $('line-count').textContent = `${count} lines`;
}

function changed() {
  pause();
  dirty = true;
  $('reset').textContent = '↻ Apply changes & reset';
  controls();
}

$('unit-settings').innerHTML = ['alu','multiply','divide','memory','branch'].map(unit => `<label>${unit === 'alu' ? 'Integer ALUs' : unit + ' units'}<input id="units-${unit}" type="number" min="1" max="8" value="${unit === 'alu' ? 2 : 1}"></label>`).join('');
$('source').addEventListener('input', () => { updateLines(); changed(); });
$('source').addEventListener('scroll', () => { $('line-numbers').scrollTop = $('source').scrollTop; });
document.querySelectorAll('.settings input,.settings select,.settings textarea').forEach(element => element.addEventListener('input', changed));
$('reset').onclick = () => action(reset);
$('step').onclick = () => { pause(); action(step); };
$('run').onclick = () => { pause(); action(async () => { await ensureSession(); accept(await request(`/sessions/${session}/run`, {})); }); };
$('play').onclick = async () => {
  if (playing) { pause(); return; }
  await action(ensureSession);
  if (!current || current.finished || dirty || !$('error').hidden) return;
  playing = true;
  $('play').textContent = 'Ⅱ Pause';
  tick();
};
$('workload').onchange = () => {
  pause();
  const workload = workloads[$('workload').value];
  $('source').value = workload.source;
  $('workload-description').textContent = workload.description;
  $('initial-memory').value = JSON.stringify(workload.memory || {}, null, 2);
  updateLines();
  changed();
  action(reset);
};
$('check').onclick = () => action(async () => {
  const result = await request('/parse', inputs());
  const types = ['RAW','WAR','WAW'].map(type => `${result.dependencies.filter(e => e.type === type).length} ${type}`).join(' · ');
  $('syntax-message').textContent = `${result.instructions.length} valid instructions. Static register overlaps: ${types}.`;
});
$('export').onclick = () => action(async () => {
  await ensureSession();
  const result = await request(`/sessions/${session}/export`);
  download('microarch-session.json', JSON.stringify(result, null, 2));
});
$('replay').oninput = () => { pause(); selected = Number($('replay').value); renderState(history[selected]); };
$('previous').onclick = () => { pause(); if (selected > 0) renderState(history[--selected]); };
$('latest').onclick = () => { if (history.length) { selected = history.length - 1; renderState(current); } };
document.querySelectorAll('[data-inspector]').forEach(button => button.onclick = () => {
  inspectorTab = button.dataset.inspector;
  document.querySelectorAll('[data-inspector]').forEach(item => { item.classList.toggle('active', item === button); item.setAttribute('aria-selected', String(item === button)); });
  if (history.length) $('inspector').innerHTML = render.inspector(history[selected], inspectorTab);
});
document.querySelectorAll('[data-page]').forEach(button => button.onclick = () => {
  pause();
  pauseComparison();
  const page = button.dataset.page;
  document.querySelectorAll('[data-page]').forEach(item => item.classList.toggle('active', item === button));
  for (const name of ['simulator','laboratory','comparison','gpu','analysis']) $(`${name}-page`).hidden = page !== name;
  $('export').hidden = page !== 'simulator';
  if (page === 'analysis') showAnalysis();
  const titles = {analysis: ['Overall analysis', 'CPU benchmark results'], gpu: ['GPU comparison', 'Vector addition on CPU and simulated GPU.'], comparison: ['Side-by-side demo', 'Same program, controlled comparison.'], simulator: ['Simulation workbench', 'Configure the processor and inspect instruction execution.'], laboratory: ['Performance comparison', 'Compare scheduling, issue width and execution resources.']};
  $('page-title').textContent = titles[page][0];
  $('page-subtitle').textContent = titles[page][1];
  $('breadcrumb').textContent = button.textContent.trim();
});
$('compare').onclick = () => action(async () => {
  $('compare').textContent = 'Running…';
  try {
    const sweep = $('sweep').value;
    const result = await request('/compare', {...inputs(), sweep});
    labRows = result.results;
    $('lab-results').classList.remove('empty-state');
    $('lab-results').innerHTML = render.laboratory(labRows, sweep);
    $('export-lab').disabled = false;
  } finally { $('compare').textContent = 'Run experiment →'; }
});
$('export-lab').onclick = () => {
  const rows = [['mode','width','alu_count','predictor','cycles','retired','ipc','cpi','speedup','average_rob','mispredictions','validation'], ...labRows.map(r => [r.config.mode,r.config.width,r.config.units.alu,r.config.predictor,r.metrics.cycles,r.metrics.retired,r.metrics.ipc,r.metrics.cpi,r.speedup,r.metrics.average_rob,r.metrics.mispredictions,r.validation])];
  download('microarch-experiment.csv', rows.map(row => row.join(',')).join('\n'), 'text/csv');
};

await action(async () => {
  workloads = await request('/workloads');
  $('connection').textContent = '● Engine connected';
  $('workload').innerHTML = Object.entries(workloads).map(([id, workload]) => `<option value="${render.escape(id)}">${render.escape(workload.title)}</option>`).join('');
  $('workload').value = 'mixed';
  const workload = workloads.mixed;
  $('source').value = workload.source;
  $('workload-description').textContent = workload.description;
  updateLines();
  await reset();
  await initComparison(workloads, inputs, pause);
});
