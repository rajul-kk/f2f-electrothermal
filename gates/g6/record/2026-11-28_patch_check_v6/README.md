# G6 solver patches v6: HotSpot's perimeter convection scaled; all three solvers kept

Checked 28 Nov 2026. Why a v6 run: decision 11 (27 Nov) kept HotSpot only if a second review found v5's 9 uK
uniform-control gap to be round-off; the 28 Nov review found a possible defect instead (native HotSpot builds the
package-perimeter convection from `r_convec` too, `temperature.c` f18831e4:494, and v5 left it unscaled). Decision 12
(28 Nov, before this run) lifted the stop rule once: one v6 run with the held fixes (`gates/g6/draft.md`, "changes
held for v6") and v5's rules unchanged; under the 1e-6 K bar, the gap was the defect; still over it, decision 11's
option (a) applies (a relative tolerance of 1e-6 of the change). Inputs and both images:
[inputs_v6.sha256](inputs_v6.sha256); result: [check_v6.json](check_v6.json). The checker
(`gates/g6/dry/patch_check.py`, `run_patch_check.sh`) is byte-identical to v5's (same hashes as
`../2026-11-27_patch_check/inputs_v5.sha256`).

## What changed from v5

| Solver | Change |
|---|---|
| HotSpot | the three perimeter ambient resistances divided by the map's mean factor (a uniform factor f now gives native `r_convec / f`); the map loads once at the top of `direct_SLU`, and the scaling is re-applied after every `populate_package_R`; transient solves and the iterative path refuse the variable; factors must be finite; trailing tokens refused |
| 3D-ICE | factors must be finite; an empty variable is unset in the guard as in the reader; trailing tokens refused |
| PACT | refuses the variable before the grids unless the solver is steady SuperLU with the NoPackage boundary |
| Image | `FROM opentsense:g93a@sha256:76e26852...` (a wrong digest fails to build); `build.sh` hashes itself with the inputs |

Reviewed before the run: second reviewer (no findings), triage pass (1 must, 2 should, 1 nit), two re-checks of
the fixes (2 should, then none). All fixed.

## Result: every barred rule passes for 3D-ICE and PACT; HotSpot's gap falls from 9 print steps to 1

| Rule | 3D-ICE | PACT | HotSpot v5 | HotSpot v6 |
|---|---|---|---|---|
| Rebuild: patched image, no variable, vs base image (<= 1e-9 K) | 0 | 0 | 0 | 0 |
| Unit map vs no variable (<= 1e-9 K) | 0 | 0 | 0 | 0 |
| Factor 2 vs native htc x 2 (bar: 1e-3 / 1e-2 / 1e-6 K) | 1.0e-3 K, pass | 0, pass | 9e-6 K, fail | 1.0000000543e-6 K upper, 9.99999997e-7 K bottom |
| Tilt, upper die vs 3D-ICE: corr >= 0.9, slope [0.8, 1.25], rel. L2 <= 0.25 | 1 / 1 / 0 | 0.9992 / 0.997 / 0.069 | 1.0 / 0.984 / 0.033 | 1.0 / 0.984 / 0.033 |
| Tilt, upper die: high-factor quartile, right and lower halves cooler | pass | pass | pass | pass |

Cells where HotSpot's factor-2 map differs from its native doubling, in print steps of 1e-6 K (computed from the
two runs' `patched.npz`, upper / bottom die):

| | cells differing (of 2304) | largest difference | change being tested (peak) |
|---|---|---|---|
| v5 | 1996 / 2010 | 9 / 8 steps | 26.319 / 26.254 K |
| v6 | 14 / 11 | 1 / 1 step | 26.319 / 26.254 K |

    python -c "import numpy as np; d=np.load('gates/g6/runs/patch_v6/patched.npz'); \
      [print(s, abs(d['double/hotspot/'+s]-d['native2/hotspot/'+s]).max()) for s in ('upper','bottom')]"

Reading: v5's gap was systematic (most cells, up to 9 steps); the v6 fixes, of which only the perimeter scaling
changes the factor-2 arithmetic, reduce it to a one-step residual in 14 and 11 cells. That residual is consistent with
rounding at HotSpot's output precision; its cause is not verified (no higher-precision output was compared). On the
upper die that one
step reads back as 1.0000000543e-6 K, over the 1e-6 K bar by 5e-14 K (the bar had no float allowance; 3D-ICE's and
PACT's carry +1e-9 K). So the run is still over the bar, and by decision 12 option (a) applies: HotSpot's
uniform-control tolerance becomes 1e-6 of the change, about 2.6e-5 K here; its 1.0e-6 K passes. HotSpot stays in
G6's chip case. The amendment was fixed by the owner before this run, not chosen after it.

Reported, not barred (as v5): PACT's bottom-die tilt map correlates 0.88 with 3D-ICE's (slope 1.22), its 10 mK
print step being near the bottom die's 16 mK signal; HotSpot's 0.998. Peak-rise gaps between solvers 0.2-0.9%.

## What this means for G6

- All three solvers take an OpenFOAM coefficient map: steady solves only, PACT on its SuperLU / NoPackage path only.
- For a non-uniform map, HotSpot's perimeter (the sink outside the chip footprint, which the map does not cover)
  takes the map's mean factor: a stated modelling choice, exact for a uniform map, not checked for a tilted one.
- Next: the chip case (A10 cost probe of the mesh, then registration under decision 9's bars).
