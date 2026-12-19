# C7f v1: an uneven top cooling map barely moves the backside penalty (dry)

**G6's real, uneven cooling map (max/min 46.8, same area-integrated heat transfer) changes C7's worst backside /
frontside (BS/FS) runaway-margin ratio by +0.002 to +0.005 on every backside stack, at C7's 0.5 W/mm^2 and at Ibex's
own density.** The backside conclusion of C7 (PASS, bar 0.90; worst ratio 0.880 with uniform cooling, 0.882 with the
G6 map) does not depend on assuming uniform cooling.
Dry: no bar, no verdict beyond the evaluator's DIAGNOSTIC.

Run `c7f_v1`, 3 Dec 2026, local under a medium slot, `bash dry/c7/run_c7f.sh v1`. Every number below is from
[summary.md](summary.md) (made by `dry/c7/summarize_c7d.py`; result hashes in [outputs.sha256](outputs.sha256),
input hashes in [inputs.sha256](inputs.sha256); the run files stay local). Method and arms:
[`dry/c7/c7f_README.md`](../../c7f_README.md).

## Worst (max) BS/FS ratio per backside stack

| Backside stack | Control (0.5 W/mm^2) | G6 map, 0.5 | Change | Uniform, own density (C7d) | G6 map, own | Change |
|---|---:|---:|---:|---:|---:|---:|
| `bs_kbeol0.6_tc50_kbs10` | 0.630 | 0.635 | +0.005 | 0.298 | 0.301 | +0.003 |
| `bs_kbeol0.6_tc50_kbs71` | 0.632 | 0.636 | +0.005 | 0.319 | 0.322 | +0.003 |
| `bs_kbeol1.2_tc50_kbs10` | 0.774 | 0.777 | +0.003 | 0.539 | 0.542 | +0.003 |
| `bs_kbeol1.2_tc50_kbs71` | 0.774 | 0.777 | +0.003 | 0.547 | 0.549 | +0.003 |
| `bs_kbeol3.0_tc50_kbs71` | 0.880 | 0.882 | +0.002 | 0.749 | 0.750 | +0.002 |

The own-density baselines are C7d's `stretch@own` column (`../2026-12-02_c7d_v1/README.md`); each change is
`summary.md`'s "Change vs baseline", taken before rounding, so it can differ by 0.001 from the rounded columns.
Each row covers 16 program windows x 3 Vts x 2 ambients x 2 solvers.

## Checks (all pass, `summary.md`, Checks)

| Check | Result |
|---|---|
| Control reproduces gated C7 | 1,536 cases matched, max relative difference 0 |
| Unit map (all ones) through the uneven-map path reproduces the control | 1,536 matched, max change in s_crit 0 |
| Own-density baseline is C7d's `stretch_own` | same stacks, windows, Vts, ambients, solvers and staged inputs |
| PACT direct solve against its operator | within 0.005 K (half PACT's 0.01 K output step) |
| Map orientation, PACT against 3D-ICE (1 W) | correlation 1.0000 on the G6 arms |

## Caveats

- **A shape transplant.** G6's map comes from a 15 mm lid on a 30 mm plate-fin sink; here only its unevenness
  (normalised to mean 1) is applied to C7's 1 mm stack at the same area-integrated coefficient.
- **3D-ICE sees 0.74% less top conductance** with the map, because each cell's coefficient sits in series with the
  copper half-cell above it; the reported changes include this.
- **The solvers differ more under the map** (gap 0.881% at 0.5 W/mm^2 and 2.153% at own density, against 0.047%
  uniform); each ratio above is the maximum over both solvers and all cases of its row.
