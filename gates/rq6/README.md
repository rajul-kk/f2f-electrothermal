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

# rq6-margin-assign: a margin term in a12's cut-capped tier assignment (dry, no bar; 11 Dec 2026)

**Question** (`ambitions.md` 15). Does adding the certified margin's first-order sensitivity to a12's cut-capped tier
assignment (`../a12/diffpart/lp_cut.py`) raise s* on tpu, and at what timing and cut cost, against timing-only
assignment, M2g's whole-partition swap and TritonPart's own split?

**Answer: yes: at lambda 10, by 5.0% on F2F and 1.1% on M3D at the timing-only solution's static period, with the net
cut at its 5x cap** (lambda 100 adds under 0.1 point and gives back the 1.3 ps timing gain). The
timing-only solution at the same freedom lowers s* (F2F -1.4%, M3D -0.2%) for the same period; M2g's whole swap moves
s* by +0.2% / +0.1%.

| Arm | s* F2F (ratio) | s* M3D (ratio) | Static period (ps) | Cells moved F2F / M3D | Cut F2F / M3D |
|---|---|---|---|---|---|
| TritonPart split (M2n 1.10x layout) | 87.30 | 109.12 | 1142.58 | 0 | 423 |
| M2g whole swap | 1.0023 | 1.0009 | not checked here | all 39,870 placed partition cells | 423 |
| timing only (lambda 0) | 0.9857 | 0.9980 | 1141.27 | 1,309 / 1,996 | 1,367 / 1,627 |
| margin and timing (lambda 10 ps per % of s*) | **1.0498** | **1.0106** | 1141.27 | 2,311 / 3,464 | 2,115 |
| margin and timing (lambda 100) | 1.0506 | 1.0108 | 1142.58 | 2,331 / 3,469 | 2,115 |

Source: `record/2026-12-11_assign_v1/eval_{f2f,m3d}.json` (`arms.<arm>.s_ratio`, every bracket certified) and
`assign.json` (`<stack>.lam<l>.results[0].rounds[1]`: `checked_period_ps`, `moved`, `cut`; the last round's
partition is the one evaluated; TritonPart's cut and period from `../a12/diffpart/README.md`). The M2g row flips every
label in partition.txt; 389 of its 40,259 names are ports, not placed cells. Commands: `run_tpu_inputs.sh`,
`run_eval.sh <run> prep`, `run_assign.sh <run> <stack>`, `run_eval.sh <run> eval`.

How. Inputs (`run_tpu_inputs.sh`): tpu's per-instance power on M2n's 1.10x stage by G3's power flow
(`../m3d_part/power.py`, TT, vectorless), binned 16 x 16 over a 64.8 um square (the layout is 64.789 um; 3D-ICE needs
an exact pitch); f2fet F2F and M3D stacks and PACT operators at that die. Vectorless activity gives tpu 43 W/mm2 and
s* 0.017 (F2F) / 0.044 (M3D), far past runaway (`prep_unscaled.json`), so dynamic power is scaled by 0.2082 to
G72's simulated tpu W1 density (8.868 W/mm2, `../a12/heat/tiled_draft.md` from OpenTSense G72), as a12-heat did;
leakage is kept. Gains (`margin_assign.py prep`): per cell, the first-order
change of s* in % if it sits on the upper tier rather than the bottom (`gradient_check.predict` at the start's
boundary: z / s* per W dynamic, z c(T*) per W leakage anchor, over z . L); every cell gains on the upper tier (at most
+0.032% F2F, +0.0056% M3D), so under the area balance the term swaps high-power cells up and low-power cells down.
`lp_cut.py --gain --lam --extra-free`: objective T - lambda x gain, the cells of the top 10% of tiles by |gain|
(4,921 F2F, 4,983 M3D) freed beside the path cells; cut cap 2,115, 2 rounds, 600 s per solve, each round checked by
static timing (lp_cut's own check). Evaluation (`margin_assign.py eval`): each partition's cells re-binned and s*
recomputed exactly with G4b's certificate; the unchanged split reproduces the power run's maps.

Caveats:
- Static timing only, on a fixed placement; a12-dpf showed a cut-capped split at this cut (5x TritonPart's) did not
  survive the flow (recovery -1.44). The margin gain is the result here, not a flow-ready partition.
- At lambda 0 the extra free cells carry no cost, so the solver moves some at random (hence its small s* loss).
- The timing-only baseline is weak (recovery 0.013 against 0.646 in a12's own run with 900 s and 4 rounds and no
  extra free cells); a stronger timing solve could trade some of the margin gain away.
- Power: vectorless distribution scaled to one workload's density; fixed silicon k; 300 K; one design.
- Not compared: ReSynP3D (a12-resyn-baseline ran separately, `gates/a12/resyn/`, but is not compared here); worst case over workloads (no per-cell workload power for this
  netlist); static timing at tier temperature (a12-heat: the tier gap is below M2n's noise floor).
