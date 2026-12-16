# Architecture and timing contract

The browser renders engine state and sends actions. `Service` owns sessions. `Simulator` depends only on the engine package. The sequential interpreter shares parsing, signed normalization and address validation, but implements arithmetic and control flow independently.

## One cycle

Order: **commit → execute/write-back → issue → dispatch/rename → decode → fetch**.

An instruction fetched in cycle 1 can decode in 2, dispatch in 3 and issue in 4. A one-cycle operation writes back in 5 and commits no earlier than 6. Write-back can wake dependent issue in the same cycle. A released execution unit can accept another instruction that cycle. Units are non-pipelined and occupied for the full operation latency.

Rename/dispatch is one stage. Issue/execution-start share a timestamp. Fetch/decode queues hold up to twice the width. RS capacity counts dispatched instructions waiting to issue. ROB includes every dispatched, unretired instruction. LSQ is the ordered subset of ROB memory instructions without a separate capacity limit.

By default, each memory instruction waits for all older memory instructions to commit. Optional forwarding permits issue once all older store addresses and data have resolved without faults. A load captures the youngest matching pending store value at issue; nonmatching loads read memory. Unknown older store addresses block issue. Store addresses and data resolve together, so data readiness is conservative. Stores modify architectural memory only at commit. Forwarded loads keep normal load latency. Squashed forwarded work never contributes to architectural state or retired forwarding counts.

## Register ownership and recovery

R0 maps permanently to P0. Every nonzero destination receives a fresh physical register. Source mappings are captured before destination rename. Committing updates architectural state and committed RAT, then frees the previous mapping.

On misprediction, squash younger ROB/front-end entries. Rebuild RAT from the **current** committed mapping plus surviving entries. Recompute free registers from surviving mappings, sources and destinations. This includes older commits since prediction.

Branches resolve oldest first within a cycle. Recovery suppresses fetch/decode/dispatch that cycle; surviving instructions may still issue. Fetch resumes next cycle. No separate recovery-delay parameter is modeled. Conditional predictors train at retirement. JUMP predicts its direct target and is excluded from conditional accuracy.

## Invariants

R0/P0 stay zero. Free IDs are unique and disjoint from mappings/live sources. ROB, RS and unit capacities hold. No committed/squashed entry remains in ROB. Tests check unique increasing retirement IDs and prohibit squash-and-retire on the same instruction.

## ISA

| Instructions | Syntax |
|---|---|
| ADD, SUB, MUL, DIV, AND, OR, XOR, SLL, SRL, SLT | `OP Rd, Rs1, Rs2` |
| ADDI | `ADDI Rd, Rs, immediate` |
| LOAD | `LOAD Rd, offset(Rbase)` |
| STORE | `STORE Rvalue, offset(Rbase)` |
| BEQ, BNE, BLT, BGE | `OP Rs1, Rs2, label` |
| JUMP | `JUMP label` |
| NOP, HALT | No operands |

Registers R0–R31 are case-insensitive; labels are case-sensitive. Constants accept decimal or 0x hexadecimal; decimal values should not have leading zeros. Comments start with #, ; or //. Memory operands have no internal spaces. Memory is 4096 bytes addressed as aligned words at 0, 4, …, 4092. Unwritten memory and initial registers are zero. Initial memory is configurable.

Signed 32-bit arithmetic wraps on overflow. Comparisons are signed. SRL uses the unsigned bit pattern. Shift counts use five low bits. DIV truncates toward zero; MIN_INT / -1 wraps. Divide-by-zero and invalid addresses fault precisely at retirement. An instruction writing R0 still executes and may fault. A faulting instruction does not retire; earlier committed state remains.

HALT counts as retired. Falling beyond program end drains the pipeline. A final label is a valid termination target. PCs are instruction indexes, not byte addresses. Nontermination is bounded by cycle/instruction limits.

Latencies: integer/branch 1, MUL 3, DIV 8, LOAD 3, STORE 2. These are modeled assumptions.

## Metrics

- IPC = retired / cycles; CPI = cycles / retired (zero before retirement).
- Retired includes HALT/NOP/branches/stores, excludes squashed/faulting instructions.
- ROB/RS averages sample occupancy at each cycle end, including termination.
- Stalls count blocked instruction attempts, not exclusive stalled cycles. In-order stops at its first blocked instruction; out-of-order can examine several.
- Utilization = occupied unit cycles / (unit count × total cycles).
- Prediction accuracy uses retired conditional branches; no branches gives null.
- Squashed counts discarded dynamic instructions in ROB and front-end queues.
- Speedup = first experiment row cycles / candidate cycles, holding unrelated resources fixed.

In-order uses the same renaming/resources but blocks issue at the first stalled instruction, isolating scheduling differences. Static dependency analysis reports pairwise register overlaps, not a reaching-definition graph; scheduling uses dynamic physical dependencies.
