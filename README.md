# MicroArch Studio

An educational **Out-of-Order Superscalar CPU Simulator** for Introduction to Computer Architecture. It executes real assembly-style programs and compares architectural state with an independent sequential interpreter.

## Run on Windows

Double-click **START.bat** in this folder, leave its terminal open, then visit **http://127.0.0.1:8000**.

Or use the VS Code terminal from the project root:

```powershell
.\.venv\Scripts\python.exe -m backend.app.server
```

If the virtual environment is unavailable, use any working Python 3.10+ executable:

```powershell
python -m backend.app.server
```

No third-party packages, Node.js, npm, build step, account, API key or internet connection are required by this implementation. The server is for local use and binds to 127.0.0.1 only. Stop it with Ctrl+C. If port 8000 is busy, add `--port 8001` and open the matching URL.

## Try this first

1. Choose **Hidden parallelism** and press **Step** several times.
2. Inspect the ROB, register mappings and execution timeline.
3. Press **Run to end** and check the correctness result.
4. Open **Performance lab**, select **Scheduling & width**, and run the experiment.
5. Choose **Wrong-path recovery** to see squashes and verify that the wrong-path store never changes memory.

Editing a program or configuration applies to the next new run. **Apply & reset** explicitly starts a new session. Step/Play resume the latest engine state, even when viewing a previous recorded snapshot.

## Implemented

- 20 instructions, labels, comments, line-specific parser errors and signed 32-bit semantics.
- Widths 1/2/4/8; configurable ALU, multiplier, divider, memory and branch units.
- In-order and oldest-ready-first out-of-order scheduling with identical underlying resources.
- Physical register renaming, ready bits, RAT, committed mappings, free list and ROB.
- Reservation stations, RAW dependencies, false WAR/WAW removal and precise in-order commit.
- Conservative memory ordering by default; optional store-to-load forwarding. Stores modify memory only at retirement.
- Static not-taken, one-bit and two-bit branch prediction; speculation and recovery.
- Precise faults: wrong-path division/address faults do not escape speculation.
- Eleven workloads, controlled width/unit/predictor experiments and JSON/CSV exports.
- Browser dashboard with component occupancy, timeline, replay snapshots and state inspectors.
- Independent reference checks, seeded random differential tests and HTTP handler tests.

## Code map

| Location | Responsibility |
|---|---|
| `backend/engine/isa.py` | Parser and instruction semantics |
| `backend/engine/reference.py` | Independent sequential interpreter |
| `backend/engine/simulator.py` | CPU stages, renaming, ROB and recovery |
| `backend/engine/config.py` | Resource validation |
| `backend/engine/predictor.py` | Prediction policies |
| `backend/engine/analysis.py` | Dependency overlaps and comparisons |
| `backend/app/service.py` | Session and experiment operations |
| `backend/app/server.py` | Local HTTP and static-file adapter |
| `frontend/src/app.js` | Controls and session state |
| `frontend/src/render.js` | State-based visualizations |
| `frontend/src/api.js` | API communication and downloads |

## Tests and benchmarks

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s backend/tests -v
.\.venv\Scripts\python.exe -m scripts.benchmark
```

HTTP handler tests parse real request bytes and inspect response bytes through an in-memory connection. They do not prove browser or live socket connectivity.

## Architecture guide

The processor fetches and decodes instructions, then allocates physical destination registers during dispatch. Ready instructions execute when a suitable unit is free. The reorder buffer retires results in program order. In-order mode uses the same resources but stops issuing at the first blocked instruction.

Branches predict at fetch and resolve during execution. A wrong prediction squashes younger instructions and restores register mappings from committed state and surviving ROB entries. Predictor counters update when branches retire. In conservative mode, loads and stores wait for older memory instructions to retire. With forwarding enabled, all older store addresses must be resolved and fault-free before a memory operation issues. A load captures the youngest matching pending store value at issue, or reads memory when no store matches. Store addresses and values resolve together; this intentionally waits for store data too. Stores change memory only at commit. Forwarding uses the same modeled load latency, saving retirement waits rather than reducing execution latency.

```text
ADDI R1, R0, 12
ADDI R2, R0, 3
DIV  R3, R1, R2
ADD  R4, R3, R2
STORE R4, 0(R0)
HALT
```

Use R0–R31, labels ending in a colon, and comments starting with `#`, `;` or `//`. R0 stays zero. Memory addresses are multiples of four between 0 and 4092. Arithmetic uses signed 32-bit values with wrapping overflow. DIV truncates toward zero; division by zero faults at retirement. SRL uses unsigned bits, and shifts use the lowest five bits of the shift count.

| Operation | Modeled cycles |
|---|---|
| Integer arithmetic / branch | 1 |
| Multiply | 3 |
| Divide | 8 |
| Load | 3 |
| Store | 2 |

Execution units are non-pipelined. IPC is retired instructions divided by cycles; CPI is its inverse. Speedup compares with the first experiment row. Stalls count blocked instruction attempts, so several can occur in a cycle. ROB occupancy is sampled at cycle end. Branch accuracy includes retired conditional branches only.

Timeline labels: F fetch, d decode, D rename/dispatch, I issue, E execute, W write-back, C commit, × squash. Play and Step record intermediate replay snapshots; Run to end records the final snapshot. Open **Registers, memory and processor details** to inspect detailed state, branch statistics and stalls.

## Current limitations

This is an implementation candidate, not a completed final academic submission. See `docs/progress.md` for verified results and pending gates.

The proposed React/TypeScript/FastAPI stack was revised for the first local version: Node/npm were unavailable in PATH, dependency installation failed, and the managed environment restricts network sockets. The delivered UI uses native JavaScript modules and CSS; the backend uses Python's standard library. Engine and application logic remain separate for future framework migration. React/FastAPI, Monaco, React Flow and Plotly are **not implemented**.

The model has no caches, interrupts, OS boot or gem5. Execution units are non-pipelined. Fetch/decode/dispatch/issue/commit widths are coupled. Predictor training occurs at commit. It is not full RISC-V or an exact commercial CPU.

Timeline payloads include the last 500 dynamic instructions; the screen shows up to 60 recent rows / 40 cycles. Browser replay keeps up to 300 visited snapshots; **Run to end** adds only the final snapshot. Exports declare timeline truncation. Sessions are in memory, capped at 16, and disappear on restart. Programs are capped at 2000 static instructions and 10000 simulated cycles.

Official scope checked against **Combined_CompAdv_30_Unique_Projects.pdf**, Project 01, page 3. It permits a Python core and browser dashboard; gem5 and store forwarding are optional.

## Quick demonstration

Open **Side-by-side demo**. It uses separate sessions and keeps the individual Simulator and Performance lab available.

- **Hidden parallelism**: in-order vs out-of-order, identical resources. Press **Run both to end** for the final comparison, or **Step both** / **Play both** for cycle-by-cycle explanation.
- **Dependency chain**: shows why true dependencies can limit the benefit of reordering.
- **Forwarding off / on**: two out-of-order CPUs with identical resources, differing only in the forwarding setting.
- Each CPU also has **Step this CPU** and **Run this CPU**. **Reset both** repeats the loaded comparison. **Use workbench program** copies the current source, memory and configuration without replacing the workbench session; only scheduling differs.

Individual forwarding is under **Processor configuration > Memory mode**. Default is conservative. **Why are instructions waiting?** lists current operand, unit, dispatch-capacity and scheduling reasons. These are snapshot explanations; aggregate stalls remain blocked-attempt counts, not exclusive cycles. The timeline marks forwarded loads and gives current instruction reasons on hover.

The two demo CPUs advance one simulated cycle per Step both; a finished CPU stays fixed while the other finishes. Reported speedup is the left/right final cycle ratio, not host runtime. Both final states are independently validated. Retired forwarded-load counts exclude squashed work.
