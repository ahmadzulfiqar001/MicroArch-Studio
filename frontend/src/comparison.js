import {request} from './api.js';
import * as render from './render.js';

const $ = id => document.getElementById(id);
let examples, getInputs, pauseSimulator;
let panels = [], payloads = [], playing = false, timer, busy = false;

export function pauseComparison() {
  playing = false;
  clearTimeout(timer);
  $('demo-play').textContent = 'Play both';
}

function controls() {
  document.querySelectorAll('#comparison-page button, #demo-preset').forEach(button => button.disabled = busy);
  $('demo-play').disabled = busy && !playing;
}

async function action(task) {
  if (busy) return;
  busy = true;
  controls();
  try { await task(); }
  catch (error) { pauseComparison(); $('demo-result').textContent = error.message; }
  finally { busy = false; controls(); }
}

function draw() {
  $('demo-panels').innerHTML = panels.map((panel, i) => {
    const state = panel.state;
    return `<section class="panel"><div class="panel-heading"><h2>${render.escape(panel.title)}</h2><span class="status">${state.fault ? 'Fault' : state.finished ? 'Complete' : 'Cycle ' + state.cycle}</span></div>
      <div class="metrics">${render.metrics(state)}</div>
      <div class="demo-controls"><button class="button" data-step="${i}">Step this CPU</button><button class="button" data-run="${i}">Run this CPU</button></div>
      <details class="waiting-details"><summary>Program used</summary><pre class="demo-source">${render.escape(payloads[i].source)}</pre></details>
      <div class="cpu-map">${render.architecture(state)}</div>
      <details class="waiting-details" open><summary>Waiting reasons</summary>${render.waiting(state)}</details>
      <details class="waiting-details"><summary>Execution timeline</summary><div class="table-scroll">${render.timeline(state)}</div></details>
      <p class="inspector-note">Forwarded loads retired: ${state.metrics.forwarded_loads || 0}. Validation: ${render.escape(state.validation?.status || 'pending')}.</p></section>`;
  }).join('');
  document.querySelectorAll('[data-step]').forEach(b => b.onclick = () => { pauseComparison(); return action(() => advance('step', Number(b.dataset.step))); });
  document.querySelectorAll('[data-run]').forEach(b => b.onclick = () => { pauseComparison(); return action(() => advance('run', Number(b.dataset.run))); });
  if (panels.length === 2 && panels.every(p => p.state.finished)) {
    pauseComparison();
    const [left, right] = panels.map(p => p.state);
    const verified = panels.every(p => p.state.validation?.status === 'passed');
    $('demo-result').textContent = `${verified ? 'Both results verified.' : 'Check validation results.'} Left: ${left.cycle} cycles. Right: ${right.cycle} cycles. Left/right cycle ratio: ${(left.cycle / Math.max(1, right.cycle)).toFixed(2)}x. Modeled cycles, not laptop runtime.`;
  }
  controls();
}

async function create(nextPayloads = payloads, description = $('demo-description').textContent) {
  pauseComparison();
  const previous = panels;
  const created = [];
  try {
    for (const payload of nextPayloads) {
      const result = await request('/sessions', payload);
      created.push({...result, title: `${payload.config.mode} / forwarding ${payload.config.forwarding ? 'on' : 'off'}`});
    }
  } catch (error) {
    for (const panel of created) await request(`/sessions/${panel.session}`, undefined, 'DELETE').catch(() => {});
    throw error;
  }
  panels = created;
  payloads = nextPayloads;
  $('demo-description').textContent = description;
  for (const panel of previous) await request(`/sessions/${panel.session}`, undefined, 'DELETE').catch(() => {});
  $('demo-result').textContent = '';
  draw();
}

async function load(copy = false) {
  pauseSimulator();
  let base;
  const forwardingDemo = !copy && $('demo-preset').value === 'forwarding';
  if (copy) base = getInputs();
  else {
    const example = examples[$('demo-preset').value];
    base = {source: example.source, memory: example.memory || {}, config: {width: 2, forwarding: false}};
  }
  const nextPayloads = [0, 1].map(i => ({...base, config: {...base.config,
    mode: forwardingDemo ? 'out-of-order' : i ? 'out-of-order' : 'in-order',
    forwarding: forwardingDemo ? Boolean(i) : Boolean(base.config.forwarding)}}));
  const description = forwardingDemo
    ? 'Same program and out-of-order CPUs. Only forwarding changes: off on the left, on on the right.'
    : `${copy ? 'Workbench program copied.' : examples[$('demo-preset').value].title + '.'} Same resources and memory. Only scheduling changes. Individual simulator stays separate.`;
  await create(nextPayloads, description);
}

async function advance(kind, only = null) {
  for (let i = 0; i < panels.length; i++) {
    if (only !== null && only !== i || panels[i].state.finished) continue;
    const panel = panels[i];
    panel.state = await request(`/sessions/${panel.session}/${kind}`, {});
    if (panel.state.finished && !panel.state.validation) panel.state.validation = await request(`/sessions/${panel.session}/validate`);
  }
  draw();
}

async function tick() {
  if (!playing) return;
  await action(() => advance('step'));
  if (playing) timer = setTimeout(tick, 500);
}

export function initComparison(workloads, inputs, pause) {
  examples = workloads; getInputs = inputs; pauseSimulator = pause;
  $('demo-load').onclick = () => { pauseComparison(); return action(() => load()); };
  $('demo-copy').onclick = () => { pauseComparison(); return action(() => load(true)); };
  $('demo-preset').onchange = () => { pauseComparison(); return action(() => load()); };
  $('demo-reset').onclick = () => { pauseComparison(); return action(create); };
  $('demo-step').onclick = () => { pauseComparison(); return action(() => advance('step')); };
  $('demo-run').onclick = () => { pauseComparison(); return action(() => advance('run')); };
  $('demo-play').onclick = () => {
    if (playing) { pauseComparison(); return; }
    if (!panels.length || panels.every(p => p.state.finished)) return;
    playing = true; $('demo-play').textContent = 'Pause both'; tick();
  };
  return action(() => load());
}
