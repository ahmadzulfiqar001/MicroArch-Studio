# Team ownership and viva

| Member | Technical responsibility |
|---|---|
| 1 | ISA/parser, reference interpreter, cycle timing, execution units and in-order baseline |
| 2 | Dependencies, renaming, RS, scheduler, ROB and retirement |
| 3 | Prediction/recovery, memory ordering, metrics, workloads and experiments |

The simulator is an integration boundary. All members share tests and UI explanation. Explain how you studied, modified and verified generated code; do not claim unsupported individual authorship.

## Demo

1. Step Hidden parallelism until DIV executes; show independent additions bypass its dependent ADD.
2. Finish and show reference validation.
3. Compare scheduling and widths, explaining fixed resources and non-linear speedup.
4. Run WAR/WAW renaming; inspect RAT mappings.
5. Play Wrong-path recovery; show squashes, unchanged memory and R5 = 42.
6. Export session JSON and experiment CSV.

## Viva answers

**Renaming?** Different writes get different physical destinations; false WAR/WAW hazards disappear while RAW remains.

**ROB?** Allows arbitrary execution completion but preserves ordered architectural retirement and precise faults.

**Correctness?** Compare all registers, memory, retired count and fault state with an independent sequential interpreter, including random/adversarial tests.

**Recovery?** Squash younger instructions, restore mappings from committed state plus surviving ROB entries, reclaim unused physical registers and redirect fetch.

**Wrong-path stores?** Execution records their address/value. Only retirement changes memory, after older branches resolve.

**Why not linear speedup?** Dependencies, unit capacity, memory ordering and branch recovery limit useful parallelism.
