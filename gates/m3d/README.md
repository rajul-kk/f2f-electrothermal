# a9-m3d-stack dry: monolithic 3D (M3D) against face-to-face (F2F) on G3 power maps

4 Dec 2026. Dry comparison, no bar. Same footprint, dies, grid (n16) and power; the M3D stack swaps the upper 50 um
die and the hybrid bond for a 100 nm silicon film (k 65) on a 100 nm ILD (k 1.38, or 1.62 with an MIV fraction of
6e-4, which counts all 638 cross-tier nets: a sensitivity case above the 3.4e-4 of the 375 nets that
reach both tiers). Parameters and sources: `docs/m3d-params.md`. Builder: `python -B -m f2fet stack --variant m3d`.
6 Dec (v2): a fourth stack at f = 1.9e-3 (k 2.14), the 2,077 MIV cuts that MIV D1 routed on Ibex
(`gates/m2/miv/dry/record/2026-12-05_d1_v1/README.md`) at 50 x 50 nm over the 52.323 um die.

## Result

| Stack | Units | Max peak rise, nominal (K) | Min s*, nominal | s* / F2F s* | Certificates |
|---|---|---|---|---|---|
| F2F | 9 | 44.7 | 244 | 1 | all OK |
| M3D, MIV fraction 0 | 9 | 77.6 | 278 | 1.08-1.14 | all OK |
| M3D, MIV fraction 6e-4 | 9 | 77.2 | 279 | 1.08-1.14 | all OK |
| M3D, MIV fraction 1.9e-3 (D1's count) | 9 | 76.6 | 279 | 1.08-1.14 | all OK |

Source: `record/2026-12-04_dry_v1/compare.json` (hot ambient: same ratios, 1.08-1.13); the last row
`record/2026-12-06_dry_v2/compare.json`, whose other three rows equal v1's exactly. Per unit:
`record/2026-12-04_dry_v1/per_unit_nominal.json`.

What it shows:

- **On the 8 G3 workload windows (crc32, idle) M3D is no hotter**: upper-tier peak within 0.3 K of F2F, the bottom
  tier about 2 K cooler (e.g. crc32/w000: bottom rise 17.4 K F2F, 15.3 K M3D), and the certified runaway margin s*
  8-13% higher. Removing the 1.2 mm^2 K/W bond couples the bottom tier to the lid; the margin gain is mostly the
  bottom tier's (default unit: bottom s* 380 F2F, 521 M3D).
- **On the `default` unit M3D's upper peak is 33.6 K higher** (rise 77.6 K against 43.9 K) while the upper mean is
  the same (40.3 K against 40.8 K): a local hotspot the 100 nm film cannot spread sideways the way the 50 um die
  does. The certified margin still rises, because s* follows the tier-wide leakage feedback, not one cell.
- **The MIVs do not matter thermally here**: f = 6e-4 moves peaks by at most 0.4 K and s* by under 0.2%; the
  routed count (f = 1.9e-3, 3.2x more copper) lowers the max peak rise by 1.0 K (77.6 to 76.6 K) and raises min s*
  by 0.3% (278.4 to 279.3).

Caveats: n16 only, so a one-cell hotspot is a grid-dependent number (the n32/n64 grids exist; not run); the film k
is a modelling choice (0.5 x bulk); PACT operators only (no 3D-ICE cross-check); the bond, ILD and film values
follow `docs/m3d-params.md`; the MIV columns are a parallel upper bound (every MIV tied to metal at both ends).

## Files

| File | Job |
|---|---|
| `run_dry.sh` | builds the four stacks and 9 power units, one PACT operator per stack, one margin per unit |
| `compare.py` | per stack and ambient: max peak rise, min s*, s* against F2F; refuses incomplete or unmatched runs |
| `test_m3d.py` | ratio and refusal tests |
| `record/2026-12-04_dry_v1/` | `compare.json`, `per_unit_nominal.json`; stack SHA-256: F2F `9dd5b6a7...`, M3D f0 `21dbc420...`, M3D f6e-4 `9855a05d...` (`runs/dry_v1/stack_*/stack_meta.json`) |
| `record/2026-12-06_dry_v2/` | `compare.json` for all four stacks; M3D f1.9e-3 stack SHA-256 `22743615...` (`runs/dry_v2/stack_m3d_f1.9e-3/stack_meta.json`) |

Run: `bash gates/m3d/run_dry.sh gates/m3d/runs/dry_v2` (v1 about 12 min with three stacks; PACT 3 GiB, margins 1 GiB).
