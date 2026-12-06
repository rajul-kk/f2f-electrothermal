# G6 solver patches: per-cell sink coefficient in 3D-ICE, PACT and HotSpot

Checked 27 Nov 2026 (decision 10: patch all three solvers in one image derived from G2's `opentsense:g93a`; the
patches stay dormant without a map file; a solver that fails its control is dropped, not tuned). Code:
`gates/g6/solvers/` (three patches, Dockerfile, build.sh), `gates/g6/dry/patch_check.py` (+ `run_patch_check.sh`),
`gates/g6/dry/amp_probe.py` (+ `run_amp_probe.sh`). Hashes of the v5 inputs and both images:
[inputs_v5.sha256](inputs_v5.sha256).

## Result (v5, rules fixed before the run): 3D-ICE and PACT pass; HotSpot misses one rule (9 uK against 1 uK)

From [check_v5.json](check_v5.json). Test case: G2's n16 stack without lid and TIM, sink htc x 0.01, crc32/w000 TT
power x 20 (a linear solve; the scales lift the signal above the printed steps, chosen from
[amp_v1.json](amp_v1.json) before the run).

| Rule | 3D-ICE | PACT | HotSpot |
|---|---|---|---|
| Rebuild: patched image, no variable, vs base image (<= 1e-9 K) | 0 | 0 | 0 |
| Unit map vs no variable (<= 1e-9 K) | 0 | 0 | 0 |
| Factor 2 map vs native htc x 2 (<= printed step: 1e-3 / 1e-2 / 1e-6 K) | 1.0e-3 K, pass | 0, pass | **9e-6 K, fail** |
| Tilt map, upper die: high-factor quartile, right and lower halves cooler | pass | pass | pass |
| Tilt map, upper die vs 3D-ICE: corr >= 0.9, slope in [0.8, 1.25], rel. L2 <= 0.25 | 1 / 1 / 0 | 0.9992 / 0.9969 / 0.069 | 1.0 / 0.984 / 0.033 |

HotSpot's factor-2 map gives 396.796306 K peak, the same as the native doubling at its printed precision
(`gates/g6/runs/patch_v5/patched.log`, not in this record; both `out.grid.steady` files beside it), against a 26.25 K change from the unpatched peak; the 8-9 uK maximum is 3.4e-7 of that change.
The 1e-6 K bar assumed exact equality and set no float allowance; the gap is consistent with round-off between
`rz + r_conv (1/f - 1)` and a native rz built with half the coefficient, but that cause is not verified. A second
possible cause, from the second review (28 Nov): native `r_convec` also scales the package-perimeter convection
(HotSpot `temperature.c`, commit f18831e4, line 494), which the patch leaves unchanged; its share of the gap is
not measured either.
Under decision 10, HotSpot is out of G6's chip case unless the owner amends that bar (owner item).

Reported, not barred: the bottom die's tilt signal (3D-ICE quartile gap 16 mK) is near PACT's 10 mK print step, and
PACT's bottom-die map correlates 0.88 with 3D-ICE's; HotSpot's 0.998. Peak rise gaps between solvers: 0.2-0.9%.

## Earlier runs (each failed or read nothing; rules were revised before the next run, never after reading it)

| Run | Setup | What it showed |
|---|---|---|
| v1 | n16 stack as built | PACT's SuperLU solver read the ambient conductance as a scalar: the patch crashed on a per-cell array (`patch-v1.log`); patch extended |
| v2 | as v1 | HotSpot factor 2 vs native x 2: 5.07e-4 K; at G2's htc (8.1e7) the sink is so small a share that a 2x change moves the field ~1 mK, at 3D-ICE's print step |
| v3 | htc x 1e-4, lid kept | HotSpot 4.5 K: its spreader-sink link (`find_res`: rz_spreader/2 + rz_sink/2) holds the sink's convective term, which the ambient-branch patch missed (2/3 of a native change); the 500 um copper lid spreads a tilt map flat (~0.1 mK) |
| v4 | lid and TIM dropped, native htc | HotSpot still 2/3 (4.5 mK): the v4 hunk patched the other builder's `Rb`, which the steady SuperLU path (`direct_SLU`, via `find_res`) does not read; tilt signal ~1 mK |
| amp_v1 | probe, no bars | upper-die quartile gap 10-14 mK at htc x 0.003-0.03 and 6-7 mK at 0.1 (`amp_v1.json`), with G3's unscaled v3-tt unit power: too small at any htc, so power is scaled |
| v5 | htc x 0.01, power x 20 | this record; the HotSpot patch now applies the factor in `find_res_3D` for the sink layer, read by both builders |

## What this means for G6

- 3D-ICE and PACT take an OpenFOAM coefficient map, oriented correctly and dormant otherwise.
- PACT's per-cell map reaches its SuperLU solver only; its SPICE solvers still read a scalar (logged shortcut).
- HotSpot waits on the owner: amend the uniform-control tolerance (dated, with this 3.4e-7 relative gap as the
  reason), or drop it from the chip case.
