# C7 draft: does the backside heat path lower the runaway margin under real program power patterns?

Status: draft, 1 Dec 2026. Claim and bar are the owner's (goals.md decision 16). Dry results (C7a-C7c, no bars):
`dry/c7/record/2026-11-30_c7c_v3/README.md`.

## Question

C7c found, on synthetic power (uniform and a 10x centre hotspot), that every backside (BS) heat path lowers the
leakage runaway margin to 0.47-0.88 of the matching frontside (FS) path. Does that hold when the power pattern comes
from real programs running on Ibex (G3's gate-level power maps), not from a synthetic map?

## Claim and bar (owner, decision 16, 1 Dec 2026)

Claim: on G3's Ibex program power patterns, the backside heat path lowers the runaway margin.

**PASS** if, for every backside stack, the largest BS/FS margin ratio over all of its valid cells is <= 0.90.
**FAIL** otherwise. One cell = one (window, Vt, ambient, solver); the ratio is
`s_crit_thermal(bs stack) / s_crit_thermal(c6.fs_of(bs stack))` on the same cell.

## The change (only the power pattern differs from C7c)

| Choice | Value | Why |
|---|---|---|
| Power pattern | G3 `maps_32x32.npz`, dynamic only: `bottom_` + `upper_` (`internal_W` + `switching_W`) | c3 supplies leakage(T); `*_total_W` would count it twice |
| Two tiers to one die | sum of both tiers per tile | C7c's stacks are single-die; this keeps where the power is, not which tier |
| 32x32 to 16x16 | 2 x 2 block sums | C7c's grid (G = 16, the n16 operators) |
| Scale | each window normalised to c6's 0.5 W/mm^2 mean on the 1 x 1 mm die | only the pattern differs from C7c's workloads |
| Stacks, Vts, ambients, solvers | C7c's 8 stacks (3 FS, 5 BS), svt/lvt/ulvt, 300 and 358.15 K, PACT and 3D-ICE | unchanged |
| IR | one PDN (`area_L50_p20`), arm 1.0, reported only | IR cannot move s_crit_thermal (C7c README); the C7b decks were built for C7c's patterns, so IR here is an approximation |

So "real" means the Ibex spatial pattern, stretched from the ~50 um ASAP7 die and rescaled to MATRIX-A5's density:
this tests the pattern, not Ibex's absolute power. Stated in the claim text of the registration.

## Data split

| Use | Record | Windows |
|---|---|---|
| Dry run (cost, spread, can the bar fail) | `gates/g3/record/2026-11-26_power_v5` | 56 (14 train/cal programs x 4) |
| Gated run | `gates/g3/record/2026-11-23_power_v4` | 16 sealed test windows (4 programs x 4) + default |

No v4 map goes through the C7 code before the registration is queued.

## Validity (INVALID, not FAIL)

- A cell is excluded (and counted) if either side's bracket search errors or hits `c6.BRACKET`'s upper end (1e3);
  more than 5% of cells excluded, or any backside stack with no valid cell, makes the run INVALID. (C7c v3: 0 of 600
  errors, largest margin 224.)
- Exclusion and non-convergence rules (1 Dec amendment, before registration):
  - When a thermal bracket search fails with a non-convergence error, the runner retries that cell's search once with
    4x solver iteration limits (`max_it` and `picard_it`), recording `retried=true` and the final error if still
    unresolved.
  - Exclusion reasons are recorded separately as `nonconverged`, `bracket_miss`, or `ceiling`
    (`s_crit_thermal >= c6.BRACKET[1] * (1 - rtol)`).
  - In evaluation, an excluded cell (any reason) whose other-solver twin (same stack pair, window, Vt, ambient, other
    solver) is valid takes the twin's BS/FS ratio into the per-stack max and is reported under `twin_substitutions`
    in `result.json` (PACT and 3D-ICE agree to ~0.05% on these margins); a cell counts as an exclusion only if both
    solvers fail (or no valid twin exists), and the 5% exclusion budget applies to those unrecovered exclusions.
  - A row with both a non-empty `s_crit_thermal_err` and a populated `s_crit_thermal` is contradictory and makes the
    run INVALID (never an exclusion or twin substitution).
- C7c's checks rerun on the gated run: 1-D thermal check, PACT D4 symmetry, 3D-ICE direct solves on the off-wedge
  tile and one G3 map, the one-tile hand-solved fixed point.
- Reproduction: the runner rebuilds C7c's `uniform` workload for one stack and reproduces its C7c v3 s_crit_thermal
  to 1e-9 relative, or the run is INVALID.
- Every input pinned by sha256; G3 maps by the record's `power_manifest.json` sha256.

## Prediction

PASS: C7c's least affected stack (`bs_kbeol3.0`) sat at 0.86-0.88 with synthetic patterns; a spread pattern should
land near the uniform case. Risk: the 0.90 bar is within about 0.02-0.04 of that stack, a little more than the
PACT/3D-ICE gap (0.77%). If the dry max for any stack lands within 0.01 of 0.90, this goes back to the owner before
registration; the cell rule is not changed.

## Code (smallest change)

A thin runner `gates/c7/run_c7.py` that imports `dry/c7/c7c.py`, `c6` and `c7a` unchanged, builds the R operators
once per (stack, solver), and loops windows with G3 maps as `dyn`. No edits to C7c or c6 files (C7c v3's record hashes
them). An evaluator `gates/c7/evaluate.py` computes the ratios and the verdict from the runner's JSON.

## Cost

Measured on a slice first (one stack, one solver, 3 windows; time and peak RAM), then extrapolated: C7c v3 ran 2
workloads in 299 s; the loop side scales with windows (56 dry, 17 gated), the operators do not.

## Lints checked

A10 (cost measured on a slice), A14 (inputs by sha), A15 (C7c reproduction), A16 (one solver failure recorded, the
rule says when that is INVALID), A21 (two solvers), A29 (only the pattern differs), L107 (thin runner, no edits to
pinned files).
