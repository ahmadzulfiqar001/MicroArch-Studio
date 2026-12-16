import {request} from './api.js';

const el = id => document.getElementById(id);
const form = el('gpu-form');
let groups = [];

function vector(id) {
  const parts = el(id).value.split(',').map(value => value.trim());
  const values = parts.map(Number);
  if (parts.length > 64 || parts.some((part, i) => !/^[+-]?\d+$/.test(part) ||
      values[i] < -2147483648 || values[i] > 2147483647)) {
    throw Error('Enter 1 to 64 comma-separated signed 32-bit integers per vector.');
  }
  return values;
}

function executeGroups(a, b, width) {
  const output = [], trace = [];
  for (let base = 0; base < a.length; base += width) {
    const left = a.slice(base, base + width);
    const right = b.slice(base, base + width);
    const sums = left.map((value, lane) => (value + right[lane]) | 0);
    output.push(...sums);
    trace.push(Array.from({length: width}, (_, lane) => lane < sums.length
      ? {a: left[lane], b: right[lane], sum: sums[lane]} : null));
  }
  return {output, trace};
}

async function runCpu(a, b) {
  const memory = {};
  a.forEach((value, i) => { memory[i * 4] = value; memory[256 + i * 4] = b[i]; });
  const source = [
    'ADDI R1,R0,0', 'ADDI R2,R0,' + a.length * 4, 'loop: LOAD R3,0(R1)',
    'LOAD R4,256(R1)', 'ADD R5,R3,R4', 'STORE R5,512(R1)', 'ADDI R1,R1,4',
    'BLT R1,R2,loop', 'HALT'
  ].join('\n');
  const {session} = await request('/sessions', {source, memory});
  try { return await request('/sessions/' + session + '/run', {}); }
  finally { await request('/sessions/' + session, undefined, 'DELETE').catch(() => {}); }
}

function inspect() {
  el('gpu-lanes').replaceChildren(...groups[Number(el('gpu-group').value)].map((lane, i) => {
    const cell = document.createElement('div');
    cell.className = 'gpu-lane' + (lane ? ' active' : '');
    cell.textContent = 'Lane ' + i + '\n' + (lane ? lane.a + ' + ' + lane.b + ' = ' + lane.sum : 'Inactive');
    return cell;
  }));
}
el('gpu-group').onchange = inspect;
form.oninput = () => {
  el('gpu-results').hidden = true;
  el('gpu-message').textContent = '';
};
form.onsubmit = async event => {
  event.preventDefault();
  el('gpu-results').hidden = true;
  const controls = Array.from(form.elements);
  try {
    const a = vector('gpu-a'), b = vector('gpu-b'), width = Number(el('gpu-width').value);
    if (a.length !== b.length) throw Error('Both vectors must have the same length.');
    controls.forEach(control => control.disabled = true);
    el('gpu-message').textContent = 'Running CPU and GPU models…';
    const gpu = executeGroups(a, b, width);
    const cpu = await runCpu(a, b);
    const cpuOutput = a.map((_, i) => cpu.memory[512 + i * 4]);
    groups = gpu.trace;
    el('gpu-group').replaceChildren(...groups.map((_, i) => new Option(String(i + 1), String(i))));
    inspect();
    el('gpu-metrics').textContent = groups.length * 4 + ' GPU group instructions · ' +
      (100 * a.length / (groups.length * width)).toFixed(1) + '% lane utilization · ' + cpu.cycle + ' CPU cycles';
    el('gpu-cpu').textContent = 'CPU  [' + cpuOutput.join(', ') + ']';
    el('gpu-output').textContent = 'GPU  [' + gpu.output.join(', ') + ']';
    el('gpu-message').textContent = cpu.validation.status === 'passed' && cpuOutput.every((v,i) => v === gpu.output[i])
      ? 'Verified · CPU and GPU outputs match.' : 'Verification failed. Inspect the output vectors.';
    el('gpu-results').hidden = false;
  } catch (error) { el('gpu-message').textContent = error.message; }
  finally { controls.forEach(control => control.disabled = false); }
};
