# M2i at 2.5x power: M2g's timing gain does not shrink when the die runs hotter (measurement, no bar)

Run 2 Dec 2026, local, under a heavy slot: `gates/m2/m2i/runs/run_tt_density.sh` (log
`gates/m2/m2i/m2i-g4c-tt-x2.5.log`, rc 0 for both layouts). It is M2i's TT chain unchanged except
`--power-scale 2.5`: every program window's dynamic and 25 C leakage power maps multiplied by 2.5, PDNSim's IR drop
scaled with them (code and checks in the [M2i README](../../m2i/README.md)). Every number below is from
[result.json](result.json), made by `python -B gates/m2/m2i/compare_power.py gates/m2/m2i/runs tt tt_x2.5` from
the four run summaries (sha256 in result.json; runs stay local). The `tt` entry reproduces the
[M2i v1 record](../2026-12-01_m2i_v1/README.md) exactly and serves as the control.

## Why

M2i v1 found no thermal give-back at Ibex's own power (about 6 mW of G3 tier power over the 52.352 um map,
0.00274 mm^2: about 1.9-2.3 W/mm^2 by window, as C7d computed, `dry/c7/record/2026-12-02_c7d_v1`): both tiers sat 15-18 K above
ambient. M2m's heat term (task `m2m-cones`) is worth building only if heat can eat M2g's gain somewhere realistic, so
this run raises power 2.5x (about 5.5 W/mm^2, taken as a realistic hotspot upper bound in task `m2i-density`, `tasks.json`) and asks whether
the M2g - G1b gap shrinks.

## Result

| Measure | Power x1 | Power x2.5 |
|---|---|---|
| M2g - G1b TT period at the fixed point, 16 windows | -151.71 to -152.65 ps | -152.32 to -154.59 ps |
| Same, worst window md5sum/w000 (G1b / M2g) | 1760.73 / 1608.08 ps | 1805.79 / 1651.20 ps |
| Coupled timing penalty vs 25 C (temperature and IR drop), G1b | 29.84-35.12 ps | 67.88-80.18 ps |
| Coupled timing penalty vs 25 C (temperature and IR drop), M2g | 28.93-33.55 ps | 65.96-76.67 ps |
| Hottest tier peak, any window (G1b / M2g) | 317.65 / 317.69 K | 344.02 / 344.11 K |
| md5sum/w000 upper-tier peak (G1b / M2g) | 315.04 / 314.93 K | 337.51 / 337.22 K |
| md5sum/w000 bottom-tier worst IR drop (G1b / M2g) | 6.64 / 5.64 mV | 18.16 / 15.43 mV |
| md5sum/w000 stack runaway leakage multiplier s_crit, relative to each run's leakage map at its dynamic power (G1b / M2g) | 557.5 / 582.5 | 82.7 / 87.3 |

Every window converged in both layouts; the anchor, C0, C1, C5 and the power-scale control (frozen-leak temperature
rise equals 2.5x the unscaled one, within 1e-6 K) passed on every window (`failed_checks` empty in result.json).

## What it means

At 2.5x power the die runs about 26 K hotter and the coupled temperature and IR penalty costs each layout more than twice as much time (68-80 ps
instead of 30-35 ps), but it costs M2g slightly less than G1b, so the gap widens by up to 2 ps instead of shrinking.
M2g's hottest peak stays within 0.1 K of G1b's (344.11 vs 344.02 K). M2m's trigger therefore does not fire at this density either:
**M2m-cones would go ahead timing-only** (the rule written in task `m2i-density` before the run: a heat term only if the gain shrinks materially); the owner then parked M2m until M2n (decision 21), since M2g already recovers 1.002 on Ibex.

Caveats: one design (Ibex), one stack (G4c's), TT only (M2i v1's SS result was not rerun at 2.5x); the 2.5x scale
multiplies the measured maps, so it raises density without changing where the power is.
