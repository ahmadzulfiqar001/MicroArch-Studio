export const escape = value => String(value ?? '').replace(/[&<>"']/g, char => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[char]));
const number = value => Number(value).toFixed(2);
const empty = message => `<div class="empty-state">${escape(message)}</div>`;
const table = (headings, rows) => `<div class="table-scroll"><table><thead><tr>${headings.map(h => `<th>${escape(h)}</th>`).join('')}</tr></thead><tbody>${rows.map(row => `<tr>${row.map(cell => `<td>${escape(cell)}</td>`).join('')}</tr>`).join('')}</tbody></table></div>`;

export function metrics(state) {
  const m = state.metrics;
  const cards = [
    ['Cycles', m.cycles, 'Modeled processor cycles'],
    ['IPC', number(m.ipc), `${m.retired} instructions retired`],
    ['ROB occupancy', `${state.rob.length} / ${state.config.rob_size}`, `${number(m.average_rob)} average · ${m.max_rob} peak`],
  ];
  return cards.map(([label, value, foot], i) => `<div class="metric"><div class="metric-label">${label}</div><div class="metric-value ${i === 1 ? 'accent' : ''}">${value}</div><div class="metric-foot">${foot}</div></div>`).join('');
}

export function architecture(state) {
  const retiring = state.events.filter(e => e.stage === 'commit');
  const nodes = [
    ['01 / FETCH', `PC ${state.pc}`, state.fetch_queue],
    ['02 / DECODE', `${state.decode_queue.length} queued`, state.decode_queue],
    ['03 / RENAME', `${state.free.length} free regs`, state.rob.filter(e => e.stages.dispatch === state.cycle)],
    ['04 / SCHEDULE', `${state.reservation_stations.length} waiting`, state.reservation_stations],
    ['05 / EXECUTE', `${state.execution_units.length} active`, state.execution_units],
    ['06 / WRITE-BACK', 'Physical registers', state.rob.filter(e => e.stages.writeback === state.cycle)],
    ['07 / REORDER', `${state.rob.length} in flight`, state.rob],
    ['08 / COMMIT', `${retiring.length} this cycle`, retiring],
  ];
  const node = ([label, value, entries]) => `<div class="cpu-node ${entries.length ? 'active' : ''}"><span class="node-label">${label}</span><strong>${value}</strong><small>${entries.length ? entries.slice(0, 3).map(e => `#${e.id}`).join(' · ') : '—'}</small></div>`;
  return `<div class="pipeline-row">${nodes.slice(0, 4).map(node).join('')}</div><div class="pipeline-row">${nodes.slice(4).map(node).join('')}</div>`;
}

function stageAt(entry, cycle) {
  const s = entry.stages;
  for (const [key, letter] of [['squash', '×'], ['fault', '!'], ['commit', 'C'], ['writeback', 'W'], ['issue', 'I'], ['dispatch', 'D'], ['decode', 'd'], ['fetch', 'F']]) {
    if (s[key] === cycle) return [key, letter];
  }
  if (s.execute < cycle && (!s.writeback || cycle < s.writeback) && (!s.squash || cycle < s.squash)) return ['execute', 'E'];
  if (s.dispatch < cycle && (!s.issue || cycle < s.issue) && (!s.squash || cycle < s.squash)) return ['dispatch', '·'];
  return ['', ''];
}

export function timeline(state) {
  if (!state.timeline.length) return empty('No instructions fetched yet. Press Step or Play.');
  const start = Math.max(1, state.cycle - 39);
  const cycles = Array.from({length: Math.min(40, Math.max(12, state.cycle))}, (_, i) => start + i);
  const rows = state.timeline.filter(e => Math.max(...Object.values(e.stages)) >= start || !['commit', 'squash', 'fault'].includes(e.status)).slice(-60);
  return `<table class="timeline"><thead><tr><th>DYNAMIC INSTRUCTION</th>${cycles.map(c => `<th>${c}</th>`).join('')}</tr></thead><tbody>${rows.map(e => `<tr><td><code title="${escape(e.wait_reason || e.status)}">#${e.id} &nbsp; ${escape(e.text)}</code>${e.forwarded_from != null ? `<small>Forwarded from #${e.forwarded_from}</small>` : ''}</td>${cycles.map(c => {
    const [stage, letter] = stageAt(e, c);
    return `<td>${letter ? `<span class="cell ${stage}" title="Cycle ${c}: ${stage}">${letter}</span>` : ''}</td>`;
  }).join('')}</tr>`).join('')}</tbody></table>`;
}

export function inspector(state, tab) {
  if (tab === 'rob') return state.rob.length ? table(['ID', 'Instruction', 'State', 'Sources', 'Dest.', 'Result'], state.rob.map(e => [`#${e.id}`, e.text, e.status, e.sources.map(p => `P${p}`).join(', '), e.destination === null ? '—' : `P${e.destination}`, e.status === 'writeback' ? e.value : '—'])) : empty('The reorder buffer is empty. Instructions appear after dispatch.');
  if (tab === 'registers') return `<div class="register-grid">${state.registers.map((v, i) => `<div class="register ${v ? 'nonzero' : ''}"><span>R${i}${i === 0 ? ' / ZERO' : ''}</span>${v}</div>`).join('')}</div>`;
  if (tab === 'rename') return `<p class="inspector-note">Free physical registers: ${state.free.map(p => `P${p}`).join(', ') || 'none'}. Sources keep their original physical mappings when later instructions rename the same architectural register.</p>${table(['Register', 'Speculative RAT', 'Committed RAT', 'Physical value', 'Ready'], state.rat.map((p, i) => [`R${i}`, `P${p}`, `P${state.committed_rat[i]}`, state.physical[p].value, state.physical[p].ready ? 'Yes' : 'Waiting']))}`;
  if (tab === 'memory') return `<p class="inspector-note">Stores update memory at retirement. ${state.config.forwarding ? 'Loads can use the youngest matching older store; unresolved older store addresses block them. Retired forwarded loads: ' + state.metrics.forwarded_loads + '.' : 'Memory instructions wait for all older memory operations to retire.'}</p>${state.lsq.length ? table(['LSQ ID', 'Instruction', 'State', 'Address'], state.lsq.map(e => [e.id, e.text, e.status, e.address ?? 'Unresolved'])) : ''}${Object.keys(state.memory).length ? table(['Byte address', 'Signed word'], Object.entries(state.memory).sort((a, b) => Number(a[0]) - Number(b[0]))) : empty('Memory is zero-initialized; no words have been stored or supplied.')}`;
  if (tab === 'predictor') return `<p class="inspector-note">Policy: ${escape(state.config.predictor)}. Prediction at fetch; training at commit. Two-bit counters start weakly not taken (1). Conditional branches retired: ${state.metrics.branches}. Mispredictions: ${state.metrics.mispredictions}. Squashed instructions: ${state.metrics.squashed}. Accuracy: ${state.metrics.prediction_accuracy === null ? "Not available" : (state.metrics.prediction_accuracy * 100).toFixed(1) + "%"}.</p>${Object.keys(state.predictor).length ? table(['Branch PC', 'Counter', 'Next prediction'], Object.entries(state.predictor).map(([pc, value]) => [pc, value, value >= (state.config.predictor === 'two-bit' ? 2 : 1) ? 'Taken' : 'Not taken'])) : empty('No trained dynamic predictor entries yet.')}`;
  if (tab === 'stalls') {
    const stalls = Object.entries(state.metrics.stalls);
    const max = Math.max(1, ...stalls.map(([, count]) => count));
    return `<p class="inspector-note">Counts are blocked instruction attempts, not exclusive stalled cycles. One cycle can contain several attempts.</p><div class="bar-list">${stalls.map(([reason, count]) => `<div class="chart-row"><span>${escape(reason)}</span><div class="bar-track"><div class="bar" style="width:${count / max * 100}%"></div></div><strong>${count}</strong></div>`).join('') || empty('No stalls recorded yet.')}</div>`;
  }
  return '';
}

export function laboratory(rows, sweep) {
  const max = Math.max(...rows.map(r => r.metrics.cycles));
  const label = row => sweep === 'alu' ? `${row.config.units.alu} ALUs` : sweep === 'predictor' ? row.config.predictor : `${row.config.width}-wide ${row.config.mode}`;
  return `<div class="panel-heading"><h2>Cycle comparison</h2><span class="subtle">Fewer cycles is better · first row is baseline</span></div><div class="lab-chart">${rows.map(r => `<div class="chart-row"><span>${escape(label(r))}</span><div class="bar-track"><div class="bar ${r.config.mode === 'out-of-order' ? 'ooo' : ''}" style="width:${r.metrics.cycles / max * 100}%"></div></div><strong>${r.metrics.cycles} cycles</strong></div>`).join('')}</div>${table(['Configuration', 'Cycles', 'IPC', 'Speedup', 'Avg ROB', 'Stall attempts', 'Mispredicts', 'Validation'], rows.map(r => [label(r), r.metrics.cycles, number(r.metrics.ipc), `${number(r.speedup)}×`, number(r.metrics.average_rob), Object.values(r.metrics.stalls).reduce((a,b) => a+b,0), r.metrics.mispredictions, r.validation]))}<p class="inspector-note">The ${escape(sweep)} sweep holds all unrelated resources fixed. Results are modeled cycles, not host execution time.</p>`;
}

export function waiting(state) {
  const rows = [...state.decode_queue, ...state.rob].filter(e => e.wait_reason);
  return rows.length ? table(['Instruction', 'Current reason'], rows.map(e => [`#${e.id} ${e.text}`, e.wait_reason])) : empty('No blocked instructions in this snapshot.');
}
