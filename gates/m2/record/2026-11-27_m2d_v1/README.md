# M2d dry study v1: the monolithic-3D thermal stack against the face-to-face one (no bars)

27 Nov 2026. Code `gates/m2/dry/m2d.py`, launcher `gates/m2/dry/run_m2d.sh v1` (hashes in `inputs.sha256`).
Outputs: `m2d.json` (per variant: operator hash, uniform per-watt rises, 64 windows' tier rises and s*),
`ice.json` (3D-ICE against the PACT operator on one window), `operators.log`, `fields.log`.

## What was run

Five variants of G4's pinned n16 stack (G2 dry v2 bundle), layers from the sink side (`m2d.py` docstring):

| Variant | Stack | Why |
|---|---|---|
| f2f | G2 as built: lid, TIM, upper Si 50 um, upper BEOL, hybrid bond, bottom BEOL, bottom Si 100 um | control |
| f2f_flip | the same dies, sink on the bottom die's bulk | separates orientation from the stack change |
| m3d | flip-chip M3D (Samal et al., DAC 2014): bottom Si 100 um, bottom BEOL, ILD 0.1 um SiO2 k 1.38, upper device layer 0.03 um, upper BEOL | the M3D stack |
| m3d_t500 | m3d with a 0.5 um upper device layer | device-layer thickness sensitivity |
| m3d_faceup | the M3D stack with the sink on the upper tier's BEOL | the other orientation |

Power: G3's TT maps of G5's 64 train and calibration windows, placed as in the F2F layout. The M3D variants change
the stack only. No M3D placement, no M3D power. One PACT operator per variant (G4's builder, 39-48 s each,
`operators.log`). Fixed points and the certified runaway scale s* per window come from G5's `thermal_unit`. s* is
the leakage scale at the certified runaway boundary, so higher means more margin.

## Controls

| Check | Result | Source |
|---|---|---|
| f2f operator equals G4's pinned R | max relative difference 0.0 | `operators.log` line 1 |
| f2f reproduces G5's s* on crc32/w000 | 557.98 (G5: 557.98) | `m2d.json` f2f units[0].s_star; `gates/g5/record/2026-11-27_gated/fields.json` units[crc32/w000].s_star |
| 3D-ICE against R @ P, crc32/w000 | peak-rise difference 0.48 / 0.53 / 1.02 / 0.83 / 0.52% (f2f, f2f_flip, m3d, m3d_t500, m3d_faceup); max abs 0.13-0.19 K | `ice.json` |

The thin layers (0.03 um device layer, 0.1 um ILD) agree between the two solvers within 1.1%.

## Results (64 windows; medians unless stated)

| Variant | s* median | s* min | bottom peak rise (K) | upper peak rise (K) | hottest tier peak, max over windows (K) | per W, uniform: bottom on bottom / upper on upper (K/W) |
|---|---:|---:|---:|---:|---:|---:|
| f2f | 577.49 | 535.60 | 16.284 | 13.790 | 18.514 | 3091.9 / 2422.5 |
| f2f_flip | 539.69 | 497.13 | 14.622 | 15.990 | 18.571 | 2562.6 / 3236.2 |
| m3d | 582.53 | 539.27 | 14.641 | 15.397 | 17.932 | 2563.3 / 2717.5 |
| m3d_t500 | 584.23 | 540.94 | 14.635 | 15.130 | 17.526 | 2563.3 / 2718.8 |
| m3d_faceup | 648.43 | 603.52 | 14.276 | 13.998 | 16.354 | 2546.8 / 2393.0 |

Source: `m2d.json`, summarised per variant (median and min of `units[*].s_star`, of `bottom_peak` and `upper_peak`;
`per_W_uniform`).

## What it shows

- **Sink placement is about as large an effect as the stack change.** Stack, sink on the same die (f2f_flip to
  m3d): median s* +7.9% (539.69 to 582.53), and the upper tier's per-watt rise drops from 3236.2 to 2717.5 K/W
  (-16%). Three things change at once in that step: the upper bulk silicon goes, the hybrid bond is replaced by the
  0.1 um ILD, and the upper BEOL moves out of the upper tier's path to the sink. Sink side: -6.5% on the F2F dies
  (f2f to f2f_flip, 577.49 to 539.69) and +11.3% on the M3D stack (m3d to m3d_faceup, 582.53 to 648.43).
- **Against G2's F2F as built** (f2f), the flip-chip M3D stack moves the hot tier from bottom to upper. The hottest
  tier peak drops from 18.514 to 17.932 K (-3.1%) and median s* rises by 0.9% (577.49 to 582.53).
- **Device-layer thickness** (0.03 vs 0.5 um) moves the upper peak by 0.27 K (15.397 vs 15.130 K) and s* by 0.3%.
- **Face-up M3D** (sink on the upper BEOL) has the most margin: median s* 648.43 (+12.3% on f2f).

## Limits

- Only the stack changes. The power maps are the F2F Ibex's per-tier maps. A real M3D design would have its own
  placement and wire load (M2c).
- Materials are G2's (Si k 130, Samal 141). The bottom tier keeps G2's 100 um silicon (Samal 75 um). The ILD (0.1 um,
  k 1.38) is from Samal et al. Table 1. The two device-layer thicknesses are bracketing values, **unverified**:
  0.03 um from a secondary summary, 0.5 um as read for Shukla et al. (GLSVLSI 2019). Neither was checked against
  the paper's own table, which is why both are run.
- This is one package (G2's n16 lid, TIM and coefficient), with no bars. It is a feasibility and size study.
