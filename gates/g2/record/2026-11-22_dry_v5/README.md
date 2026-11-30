# G2 dry v5: vertical refinement (sublayer factor 1, 2, 3 on n16)

Status: `COMPLETE rc=0` ([status.txt](status.txt)). Report only, no bar. Owner decision of 22 Nov 2026 in
[../../draft.md](../../draft.md) ("Owner decisions"): refine the stack vertically with two solvers (3D-ICE, PACT);
HotSpot is left out because it does not take sublayers.

v5 ran cases n16, n16v2 and n16v3 (16 × 16 lateral grid, each layer split into 1, 2 or 3 sublayers), each with the
control and the nominal source map, so 12 units, all `rc=0` ([run.log](run.log)). Every change below comes from
[results/comparison.json](results/comparison.json) (`mesh`, `signed_peak_rise_change_K`, `field_rms_K`); the base
peak rises are the n16 values (3D-ICE 59.189 K bottom, 52.065 K upper; PACT 58.860 K, 51.670 K).

## Peak-rise change between vertical meshes (K)

| Transition | 3D-ICE bottom / upper | PACT bottom / upper | Field RMS change, 3D-ICE / PACT (bottom) |
|---|---|---|---|
| n16 → n16v2 | −0.173 / −0.167 | +0.020 / +0.070 | 0.162 / 0.057 |
| n16 → n16v3 | −0.217 / −0.209 | +0.040 / +0.100 | 0.204 / 0.085 |
| n16v2 → n16v3 | −0.044 / −0.042 | +0.020 / +0.030 | 0.042 / 0.029 |

- The step from 2 to 3 sublayers moves the peak by at most 0.044 K in either solver (3D-ICE: about a quarter of its
  1 → 2 step; PACT: 0.020-0.030 K, the same order as its 1 → 2 step of 0.020-0.070 K). The single-sublayer n16
  mesh is within 0.217 K of the finest vertical mesh tried. Three sublayers is not shown to be converged.
- The two solvers move in opposite directions under refinement (3D-ICE down, PACT up), so the 3D-ICE/PACT peak gap
  shrinks with each step: bottom 0.329 → 0.136 → 0.072 K, upper 0.395 → 0.158 → 0.086 K (`pairwise`,
  `absolute_peak_rise_difference_K`). Part of the n16 cross-solver gap is therefore vertical discretisation, not a
  model difference; why the solvers converge from opposite sides is not examined here.

## Cost (measured, `results/<case>/<map>/<solver>/receipt.json`, `wall_s`)

| Case | 3D-ICE (s) | PACT (s) |
|---|---:|---:|
| n16 | 7.2-7.9 | 17.0-17.4 |
| n16v2 | 44.0-45.2 | 60.0-61.9 |
| n16v3 | 87.7-88.6 | 113.4-116.1 |

The launcher's node-linear projection (`EXPECTED_COST`, [run.log](run.log)) predicted 25.3 s (3D-ICE) and 56.1 s
(PACT) for n16v3; measured times were 3.5× and 2.0× that, so wall time grows faster than node count (code lint L88).
