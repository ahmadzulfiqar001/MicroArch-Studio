import test from 'node:test';
import assert from 'node:assert/strict';

const elements = new Map();
const element = id => {
  if (!elements.has(id)) elements.set(id, {value: id === 'demo-preset' ? 'mixed' : '', textContent: '', innerHTML: '', disabled: false});
  return elements.get(id);
};
const steps = [0, 1].map(i => ({dataset: {step: String(i)}}));
const runs = [0, 1].map(i => ({dataset: {run: String(i)}}));
globalThis.document = {
  getElementById: element,
  querySelectorAll(selector) {
    if (selector === '[data-step]') return steps;
    if (selector === '[data-run]') return runs;
    return ['demo-load','demo-copy','demo-play','demo-step','demo-run','demo-reset','demo-preset'].map(element);
  },
};
const sessions = new Map();
let next = 0;
function state(payload, cycle = 0, finished = false) {
  return {cycle, finished, fault: null, pc: 0, config: {width: 2, rob_size: 32, ...payload.config},
    metrics: {cycles: cycle, ipc: cycle ? 1 : 0, retired: cycle, average_rob: 0, max_rob: 0, forwarded_loads: 0},
    rob: [], free: [], decode_queue: [], fetch_queue: [], reservation_stations: [], execution_units: [], events: [], timeline: [],
    validation: finished ? {status: 'passed'} : undefined};
}
globalThis.fetch = async (url, options) => {
  const body = options.body ? JSON.parse(options.body) : undefined;
  let result;
  if (url === '/api/sessions') {
    const id = String(++next);
    sessions.set(id, {payload: body, state: state(body)});
    result = {session: id, state: sessions.get(id).state};
  } else {
    const [, , , id, action] = url.split('/');
    const record = sessions.get(id);
    if (options.method === 'DELETE') { sessions.delete(id); result = {deleted: true}; }
    else {
      const finished = action === 'run';
      record.state = state(record.payload, finished ? 20 : record.state.cycle + 1, finished);
      result = record.state;
    }
  }
  return {ok: true, json: async () => structuredClone(result)};
};
const {initComparison} = await import('../src/comparison.js');

test('comparison keeps sessions separate and supports both and individual controls', async () => {
  const workloads = {mixed: {title: 'Mixed', source: 'HALT'}, forwarding: {title: 'Forwarding', source: 'HALT'}};
  await initComparison(workloads, () => ({source: 'NOP\nHALT', memory: {}, config: {width: 4, forwarding: true}}), () => {});
  assert.equal(sessions.size, 2);
  let pair = [...sessions.values()];
  assert.equal(pair[0].payload.config.mode, 'in-order');
  assert.equal(pair[1].payload.config.mode, 'out-of-order');
  await steps[0].onclick();
  assert.equal(pair[0].state.cycle, 1);
  assert.equal(pair[1].state.cycle, 0);
  await element('demo-step').onclick();
  assert.equal(pair[0].state.cycle, 2);
  assert.equal(pair[1].state.cycle, 1);
  await element('demo-run').onclick();
  assert.match(element('demo-result').textContent, /Both results verified/);
  await element('demo-reset').onclick();
  assert.equal(sessions.size, 2);
  assert.ok([...sessions.values()].every(p => p.state.cycle === 0));
  element('demo-preset').value = 'forwarding';
  await element('demo-preset').onchange();
  pair = [...sessions.values()];
  assert.ok(pair.every(p => p.payload.config.mode === 'out-of-order'));
  assert.equal(pair[0].payload.config.forwarding, false);
  assert.equal(pair[1].payload.config.forwarding, true);
  await element('demo-copy').onclick();
  assert.ok([...sessions.values()].every(p => p.payload.source === 'NOP\nHALT' && p.payload.config.width === 4));
  assert.equal(sessions.size, 2);
});
