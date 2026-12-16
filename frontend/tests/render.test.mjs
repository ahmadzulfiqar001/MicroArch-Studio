import test from 'node:test';
import assert from 'node:assert/strict';
import {execFileSync} from 'node:child_process';
import {fileURLToPath} from 'node:url';
import path from 'node:path';
import * as render from '../src/render.js';

const root = fileURLToPath(new URL('../../', import.meta.url));
const python = process.env.MICROARCH_PYTHON || path.join(root, '.venv', 'Scripts', 'python.exe');
const script = `
import json
from backend.engine.isa import parse
from backend.engine.simulator import Simulator
from backend.engine.workloads import WORKLOADS
cpu = Simulator(parse(WORKLOADS['recovery']['source']))
initial = cpu.snapshot()
for _ in range(6): cpu.step()
active = cpu.snapshot()
cpu.run()
print(json.dumps([initial, active, cpu.snapshot()]))
`;
const [initial, active, finished] = JSON.parse(execFileSync(python, ['-c', script], {cwd: root, encoding: 'utf8'}));

test('escapes instruction text before HTML rendering', () => {
  assert.equal(render.escape('<img onerror="x">'), '&lt;img onerror=&quot;x&quot;&gt;');
  const state = structuredClone(finished);
  state.timeline[0].text = '<script>alert(1)</script>';
  assert.ok(!render.timeline(state).includes('<script>'));
});
test('initial metrics show essential counters and no fake accuracy', () => {
  assert.ok(render.metrics(initial).includes('0.00'));
  assert.ok(!render.metrics(initial).includes('Branch accuracy'));
  assert.ok(render.timeline(initial).includes('Press Step or Play'));
});
test('component visualization uses actual active entries', () => {
  assert.ok(render.architecture(active).includes(`${active.rob.length} in flight`));
  assert.ok(render.architecture(active).includes('cpu-node active'));
});
test('timeline includes squash and retirement events', () => {
  const html = render.timeline(finished);
  assert.ok(html.includes('cell squash'));
  assert.ok(html.includes('cell commit'));
});
test('all inspectors render engine snapshots', () => {
  for (const state of [initial, active, finished]) {
    for (const tab of ['rob','registers','rename','memory','predictor','stalls']) {
      assert.ok(render.inspector(state, tab).length > 0);
      assert.ok(!render.inspector(state, tab).includes('undefined'));
    }
  }
});
test('comparison renders measured values and validation', () => {
  const row = {config: finished.config, metrics: finished.metrics, validation: 'passed', speedup: 1};
  const html = render.laboratory([row], 'modes');
  assert.ok(html.includes(`${finished.cycle} cycles`));
  assert.ok(html.includes('passed'));
});

test('waiting reasons escape instruction and reason content', () => {
  const state = structuredClone(active);
  state.decode_queue = [];
  state.rob = [{id: 1, text: '<script>x</script>', wait_reason: 'RAW dependency: waiting for #2 <operand>'}];
  const html = render.waiting(state);
  assert.ok(html.includes('waiting for #2 &lt;operand&gt;'));
  assert.ok(!html.includes('<script>'));
  assert.ok(render.waiting(initial).includes('No blocked instructions'));
});
