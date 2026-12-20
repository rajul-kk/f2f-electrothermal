# rq6-gradient-check: does the margin's sensitivity predict s* after tier swaps? (dry, no bar; 6 Dec 2026)

**Question** (`ambitions.md` 15). G4b's boundary gives, per tile, how much the certified runaway margin s* moves when
power moves there (the left-Perron vector z at the boundary). Moving cell content between the tiers at fixed (x, y)
is what a tier assignment does. Does the first-order prediction from z rank and size the real change in s*?

**Answer: yes on F2F and on M3D's workload windows, not on M3D's hotspot unit.** On F2F the prediction ranks all 18
moves per unit in the right order (Spearman 1.0 on all three units) and is within 1.0 percentage point of the
recomputed bracket. On M3D it ranks crc32 and idle at 0.99 but only 0.64 on the `default` unit, where it
overstates gains (2.0% predicted against 0.36% real for the best 5% full swap, 2.2% against 0.09% for the full tier
swap) and gets the sign wrong for moving the hottest tiles. That unit is also the one with the local upper-tier
hotspot the thin film cannot spread (`../m3d/README.md`); that the hotspot causes the weaker prediction is a
hypothesis, not tested here.

| Stack | Unit | s* before | Moves certified | Spearman, predicted vs real drop | Largest error (pp) | Best rule, 25% of positions, full swap | Hottest-tile rule, same |
|---|---|---|---|---|---|---|---|
| F2F | default | 244.5 | 18 / 18 | 1.00 | 1.02 | s* +4.7% | s* -9.8% |
| F2F | crc32 w000 | 558.0 | 18 / 18 | 1.00 | 0.19 | +3.5% | +0.4% |
| F2F | idle w000 | 536.7 | 18 / 18 | 1.00 | 0.18 | +3.5% | +0.5% |
| M3D | default | 278.4 | 17 / 18 | 0.64 | 2.13 | +1.1% | -0.9% |
| M3D | crc32 w000 | 627.9 | 18 / 18 | 0.99 | 0.14 | +0.8% | -0.0% |
| M3D | idle w000 | 604.6 | 18 / 18 | 0.99 | 0.13 | +0.8% | -0.0% |

Source: `record/2026-12-06_gradient_v2/gradient.json`, `stacks.<stack>.units.<unit>` (`s_star`, `moves[]` with
`pred_drop`, `drop`, `abs_err`, `certified`). A drop is 1 - s*_after / s*_before, so a negative drop raises the
margin; the table gives the change in s*. "Best" is the swap z predicts helps most, "hottest" the tiles hottest at
the boundary.

What it means for RQ6: moving the hottest tiles is not a safe thermal rule (on F2F's default unit it cuts the
margin by 10%), while the sensitivity rule raised s* on every unit and stack. That is the case for a margin term in
the assignment objective, which `rq6-margin-assign` tests against timing.

## Method

`gradient_check.py` on the F2F and M3D (MIV fraction 0) operators and the default, crc32/w000 and idle/w000 units of
`../m3d/runs/dry_v2`. A move swaps a fraction alpha (0.5 or 1) of upper and bottom content (dynamic power and
leakage anchor) at k positions (5%, 25% or 100% of the 256), chosen by one of four rules: best, worst, hottest, or
random (seed 6). Prediction: (z . dDyn / s0 + z . dL) / (z . L) at the boundary; truth: a re-bracketed certified s*.
108 moves, 300 K ambient, G4b's iteration limits; 1 h 24 min from launch on one core. Hashes: `inputs.sha256` (script and run
output); operator, power and leakage-curve hashes are in `gradient.json`.

## Caveats

- **One uncertified move**: M3D default, best rule at 100% with alpha 0.5, stopped on a probe near the boundary that
  neither Newton nor Picard settled (`moves[]`, `error`). The v1 run stopped on it (`runs/gradient_v1_failed.log`).
- **Swaps at fixed (x, y)** ignore timing, cut and legality: they show the margin side of a tier assignment only.
- **First order**: the largest F2F error (1.02 pp, default unit) is a full swap of every position, the move furthest
  from the boundary point; the next largest is 0.96 pp at 5% of positions. The ranking held throughout on F2F.
- One window per program, one ambient, G92e's ASAP7 leakage curve as in the a9 dry.
