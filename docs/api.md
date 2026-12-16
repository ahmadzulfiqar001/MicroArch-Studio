# Local API

Base URL: `http://127.0.0.1:8000`. JSON bodies. Errors: `{"error":"message"}`, status 400 or 404. Cross-origin requests are rejected. A lock serializes requests.

| Method | Path | Result |
|---|---|---|
| GET | `/api/health` | Status |
| GET | `/api/workloads` | Example sources and memory |
| POST | `/api/parse` | Instructions and static overlaps |
| POST | `/api/sessions` | Session ID and initial state |
| GET | `/api/sessions/{id}` | Current state |
| POST | `/api/sessions/{id}/step` | Advance one cycle |
| POST | `/api/sessions/{id}/run` | Finish and validate |
| GET | `/api/sessions/{id}/validate` | Pending/passed/failed |
| GET | `/api/sessions/{id}/export` | Source, state, configuration and validation |
| DELETE | `/api/sessions/{id}` | Release session |
| POST | `/api/compare` | Experiment results |

Create/parse/compare example:

```json
{"source":"ADDI R1, R0, 42\nHALT","memory":{"0":7},"config":{"mode":"out-of-order","width":2,"rob_size":32,"rs_size":16,"physical_registers":64,"predictor":"two-bit","units":{"alu":2,"multiply":1,"divide":1,"memory":1,"branch":1}}}
```

Config fields are optional. Compare accepts `sweep`: `modes`, `alu`, `predictor`. Step/run accept `{}`. Source/body limits are 100000 characters / 150000 bytes. No authentication, database persistence or remote deployment support is provided.
