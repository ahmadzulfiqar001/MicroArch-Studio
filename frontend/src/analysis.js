import {request, download} from './api.js';
import {escape} from './render.js';

const element = id => document.getElementById('analysis-' + id);
const width = element('width');
const modes = ['in-order', 'out-of-order'];
let runs = [];
let loading = false;
let csvRows = [];

function chart(title, pairs, value, digits) {
  const max = Math.max(1, ...pairs.flatMap(pair => pair.map(value)));
  const rows = pairs.map(pair => {
    const bars = pair.map(run => {
      const n = value(run);
      return `<div class="analysis-bar"><i style="width:${100 * n / max}%"></i><span>${n.toFixed(digits)}</span></div>`;
    }).join('');
    return `<div class="analysis-row"><span>${escape(pair[0].title)}</span><div>${bars}</div></div>`;
  }).join('');
  return `<section class="panel analysis-chart"><h2>${title}</h2>
    <div class="analysis-key"><span>In-order</span><span>Out-of-order</span></div>${rows}</section>`;
}

function heatmap(names) {
  const widths = [...new Set(runs.map(run => run.config.width))].sort((a,b) => a-b);
  const rows = names.map(name => widths.map(w => {
    const pair = runs.filter(run => run.title === name && run.config.width === w);
    if (pair.some(run => run.validation !== 'passed')) return null;
    const [baseline, scheduled] = modes.map(mode => pair.find(run => run.config.mode === mode).metrics.cycles);
    return 100 * (baseline - scheduled) / baseline;
  }));
  const peak = Math.max(1, ...rows.flat().map(Math.abs));
  function cell(change) {
    if (change === null) return '<td>Unverified</td>';
    const intensity = Math.abs(change) / peak;
    const color = change < 0 ? '166 62 22' : '6 108 105';
    const shade = change === 0 ? '#eef2f6' : `rgb(${color} / ${0.15 + 0.85 * intensity})`;
    const label = change === 0 ? '0%' : (change > 0 ? '+' : '') + change.toFixed(1) + '%';
    return `<td style="background:${shade};color:${intensity > 0.65 ? 'white' : '#102737'}">${label}</td>`;
  }
  return `<section class="panel savings">
    <h2>Cycle savings across issue widths</h2>
    <p>Each cell compares out-of-order with in-order execution at the same width. Teal means fewer cycles, grey means a tie and orange means more cycles.</p>
    <table><thead><tr><th scope="col">Workload</th>${widths.map(w =>
      `<th scope="col" class="${w === Number(width.value) ? 'selected-width' : ''}">${w}-wide</th>`).join('')}</tr></thead>
    <tbody>${rows.map((row,i) => `<tr><th scope="row">${escape(names[i])}</th>${row.map(cell).join('')}</tr>`).join('')}</tbody></table>
  </section>`;
}

function draw() {
  const selected = runs.filter(run => run.config.width === Number(width.value));
  const names = [...new Set(selected.map(run => run.title))];
  const pairs = names.map(name => modes.map(mode =>
    selected.find(run => run.title === name && run.config.mode === mode)));
  const totals = modes.map((_, i) => pairs.reduce((sum, pair) => sum + pair[i].metrics.cycles, 0));
  const passed = selected.filter(run => run.validation === 'passed').length;
  const headings = ['Workload','Width','Mode','Cycles','IPC','Avg ROB','Stall attempts','Mispredicts','Validation'];
  const rows = selected.map(({title, config, metrics, validation}) => [
    title, config.width, config.mode, metrics.cycles, metrics.ipc.toFixed(3),
    metrics.average_rob.toFixed(2), Object.values(metrics.stalls).reduce((a,b) => a+b,0),
    metrics.mispredictions, validation
  ]);
  csvRows = [headings, ...rows];
  const summary = [['In-order cycles', totals[0]], ['Out-of-order cycles', totals[1]],
    ['Overall speedup', (totals[0] / totals[1]).toFixed(2) + '×'], ['Verified runs', passed + ' / ' + selected.length]];
  element('status').textContent = names.length + ' workloads · Speedup divides total in-order cycles by total out-of-order cycles.';
  element('results').innerHTML = `
    <div class="panel analysis-summary">${summary.map(([label,n]) => `<div>${label}<strong>${n}</strong></div>`).join('')}</div>
    <div class="comparison-grid">
      ${chart('Cycles to completion', pairs, r => r.metrics.cycles, 0)}
      ${chart('Instructions per cycle', pairs, r => r.metrics.ipc, 2)}
    </div>
    ${heatmap(names)}
    <section class="panel"><div class="panel-heading"><h2>Workload results</h2></div>
    <div class="table-scroll"><table><thead><tr>${headings.map(h => '<th>'+h+'</th>').join('')}</tr></thead>
    <tbody>${rows.map(row => '<tr>'+row.map(v => '<td>'+escape(String(v))+'</td>').join('')+'</tr>').join('')}</tbody></table></div>
    <p class="inspector-note">Avg ROB measures occupied reorder buffer entries. Several instructions can stall in one cycle.</p></section>`;
}

async function runSuite() {
  if (loading) return;
  loading = true;
  width.disabled = element('run').disabled = element('csv').disabled = true;
  element('results').replaceChildren();
  runs = [];
  try {
    const presets = Object.values(await request('/workloads'));
    const results = [];
    for (const [index, preset] of presets.entries()) {
      element('status').textContent = 'Running ' + (index+1) + ' of ' + presets.length + ' · ' + preset.title;
      const response = await request('/compare', {source: preset.source, memory: preset.memory || {}});
      for (const row of response.results) results.push({...row, title: preset.title});
    }
    runs = results;
    draw();
    element('csv').disabled = false;
  } catch (error) {
    runs = [];
    element('status').textContent = error.message;
  } finally {
    loading = width.disabled = element('run').disabled = false;
  }
}

export function showAnalysis() {
  if (!runs.length) runSuite();
}
width.onchange = draw;
element('run').onclick = runSuite;
element('csv').onclick = () => {
  const csv = csvRows.map(row => row.map(v => '"' + String(v).replaceAll('"','""') + '"').join(',')).join('\n');
  download('cpu-analysis-' + width.value + '-wide.csv', csv, 'text/csv');
};
