# C7d v1: the backside penalty grows with power density; at Ibex's own density it is 0.75 at best (dry)

Run `c7d_v1`, 1-2 Dec 2026, local under a medium slot, `bash dry/c7/run_c7d.sh v1 stretch@0.5 stretch@1.0
stretch@2.0 stretch@own tile@0.5 tile@own`. Every number below is from [summary.md](summary.md) (made by
`dry/c7/summarize_c7d.py` from each config's `c7.json` and `result.json`; sha256 in [outputs.sha256](outputs.sha256),
the files stay local). Dry: no bar, no verdict beyond the evaluator's DIAGNOSTIC.

## Why

The C7 gate ([record](../../../../gates/c7/record/2026-12-01_c7_v1/README.md), PASS) stretched each G3 Ibex power map
onto the 1 mm MATRIX-A5 die and scaled it to 0.5 W/mm^2, C6's synthetic level. Ibex's own program windows draw
5.2-6.2 mW of dynamic power over their 52.352 um map, **1.94-2.26 W/mm^2**, about 4x that. C7d asks whether the
backside (BS) / frontside (FS) runaway-margin ratio holds at real density, and whether the stretch matters.

## What changed from C7

Only the power map (`dry/c7/c7d.py`; C7's runner, stacks, leakage, solvers and staged inputs unchanged, checked
against the gated run's `stage.sha256`):

| Config | Pattern | Mean density |
|---|---|---|
| `stretch@0.5` | C7's | 0.5 W/mm^2: **C7's input exactly** (the control) |
| `stretch@1.0`, `stretch@2.0` | C7's | 1.0, 2.0 W/mm^2 |
| `stretch@own` | C7's | each window's own (1.94-2.26 W/mm^2) |
| `tile@0.5`, `tile@own` | the 52.352 um map repeated at its true size (about 19 x 19 copies, a many-core die), binned onto the 16 x 16 tiles: peak/mean 1.10 vs about 3.4 stretched | 0.5; own |

Grid per config: 8 stacks x 16 program windows (power_v4, no `default`) x 3 Vts x 2 ambients x 2 solvers = 1,536
cases, 192 per stack.

## Results: worst (max) BS/FS ratio per backside stack

| BS stack | stretch@0.5 (= C7) | stretch@1.0 | stretch@2.0 | stretch@own | tile@0.5 | tile@own |
|---|---|---|---|---|---|---|
| `bs_kbeol0.6_tc50_kbs71` | 0.632 | 0.510 | 0.307 | 0.319 | 0.637 | 0.367 |
| `bs_kbeol0.6_tc50_kbs10` | 0.630 | 0.503 | 0.291 | 0.298 | 0.637 | 0.367 |
| `bs_kbeol1.2_tc50_kbs71` | 0.774 | 0.695 | 0.536 | 0.547 | 0.776 | 0.577 |
| `bs_kbeol1.2_tc50_kbs10` | 0.774 | 0.693 | 0.529 | 0.539 | 0.776 | 0.577 |
| `bs_kbeol3.0_tc50_kbs71` | **0.880** | 0.838 | 0.741 | **0.749** | 0.881 | **0.763** |

Cells that run away as built (s_crit < 1), of 192 per stack:

| Config | FS stacks | BS stacks |
|---|---|---|
| stretch@0.5 / tile@0.5 | 32 | 32-64 |
| stretch@1.0 | 64 | 64 |
| stretch@own | 91-92 | 110-160 |
| tile@own | 90 | 106-138 |

Controls: `stretch@0.5` gives C7's per-stack maxima to the third decimal; the uniform reproduction of C7c v3 holds in
every config (max relative difference 0); twin substitutions 0-11 per stack, 2 exclusions in all (stretch@1.0), within
C7's 5% rule; PACT vs 3D-ICE gap on s_crit 0.90% (stretch@own) and 0.12% (tile@own).

## What it means

- **Density, not pattern, drives the penalty.** Tiling changes the ratio by at most 0.05 at the same density; going
  from 0.5 to Ibex's own density lowers the best stack's ratio from 0.88 to 0.75-0.76 and the worst from 0.63 to
  0.30-0.37. The ratio falls steadily with density (0.5, 1.0, 2.0).
- **C7's claim holds and gets stronger.** The backside heat path lowers the margin at every density; at real
  density every stack is under 0.77, well inside C7's 0.90 bar. C7's PASS stays as registered (at 0.5 W/mm^2).
- **At Ibex's density about half the cells run away even on the frontside** (90-92 of 192): with these heat paths
  and the leakier Vts at 358 K, a 1 mm die at 2 W/mm^2 is not thermally stable as built. The ratio still compares
  the two paths, but the absolute margins say this stack needs better cooling at that density (G6's question).

## What it does not show

- Still Ibex's pattern on MATRIX-A5, not Ibex built in that technology (C7 README; a P&R of Ibex on MATRIX-A5 is the
  full fix, not attempted).
- The tiled die assumes every core runs the same window in phase.
- Dry and diagnostic: no bar was set before the run, so this is evidence, not a gate.

## Run notes

The launcher was edited (review fixes) while the sweep ran; bash then failed after the container finished (rc 127,
lint L20), so the six configs were evaluated by hand with the fixed launcher's command, after re-checking the stage
against `stage.sha256` (match). The run used `c7d.py` sha256 adabeca0... ([inputs.sha256](inputs.sha256)); the later
finite-density check rejects only invalid configs and changes no number here.
