# a12-heat-scale-probe (dry, no bar)

**Question.** Could a tier assignment gain anything from heat? A cell's delay rises about 0.1% per K (ASAP7 at 0.7 V,
`o3dt/derate.py`). Heat would matter only if the two tiers run at temperatures far enough apart that their delay
factors differ by more than M2n's timing noise floor, 18.1 / 1049.24 = 1.7% of the period.

**Answer: no, at any die size from 52 µm to 3.2 mm.** The two tiers stay within 1.9 K of each other per W/mm². At
5.5 W/mm² (M2i's 2.5x power case, taken there as a realistic hotspot upper bound: `gates/m2/record/2026-12-02_m2i_x2.5`), the largest delay-factor gap is 0.93% (F2F, all power on the bottom
tier). That is about half the noise floor. Die size changes how hot the whole stack gets, not the gap between tiers.
Heat is a whole-die derate to sign off against, not something to optimise tier by tier.

| Stack | Die side (µm) | Rise per W/mm², bottom / upper (K), even split | Delay-factor gap at 5.5 W/mm², even / all on bottom | Upper tier at 5.5 W/mm² (C) |
|---|---|---|---|---|
| F2F | 52.352 | 7.55 / 6.63 | -0.46% / -0.93% | 61.5 |
| F2F | 200 | 7.76 / 6.83 | -0.47% / -0.93% | 62.6 |
| F2F | 800 | 8.53 / 7.60 | -0.47% / -0.93% | 66.8 |
| F2F | 3200 | 17.56 / 16.63 | -0.35% / -0.69% | 116.5 |
| M3D | 52.352 | 6.76 / 6.55 | -0.11% / -0.22% | 61.0 |
| M3D | 200 | 6.98 / 6.76 | -0.11% / -0.22% | 62.2 |
| M3D | 800 | 7.74 / 7.52 | -0.11% / -0.22% | 66.4 |
| M3D | 3200 | 16.78 / 16.56 | -0.08% / -0.16% | 116.1 |

Source: `record/2026-12-05_probe_v1/probe.json`, keys `stacks.<variant>_<side>.<split>`. The gap is upper minus
bottom, so a negative value means the upper tier is faster. With all power on the upper tier, the two tiers' rises
are equal to 0.01 K and the gap is 0. Every `exceeds_noise` is false.

## Method

`run_probe.sh` builds each stack with f2fet (`tools/f2fet`, the n16 G2 stack scaled to the die side, F2F or the
monolithic variant). It computes one PACT thermal operator R per stack in f2fet's pinned container (2 GB, 2 CPUs),
one at a time. `probe.py` applies R to uniform power at 1 W/mm² with three splits (even, all on the bottom tier,
all on the upper tier), scales to 0.5, 2 and 5.5 W/mm² over a 25 C ambient, and turns each tier's mean temperature
into a delay factor. Hashes of the scripts, operators and stacks: `record/2026-12-05_probe_v1/inputs.sha256`.
OpenTSense 547c2e3.

## Caveats

- Uniform power, not M2n's tpu maps tiled N x N as the task first planned. The densities cover the same range: 2
  W/mm² is Ibex's program power (C7d) and 5.5 W/mm² is its 2.5x case. A hotspot puts a larger gap under the cells beside it, but the gate's question is the tier mean.
  M2n's noise floor is also a whole-design figure.
- Above 150 C the delay curve is extended linearly. No row here exceeds 117 C.
- The thermal stack is the G2 package model scaled in plane only. The cooling coefficient and layer thicknesses are
  unchanged.

Consequence for a12: no heat term in the timing-aware partitioner (`../diffpart/`). The 3.2 mm rows show that a
large die needs a whole-die derate (about 9% at 116 C), which G4c already models.

# a12-heat-tiled: real tpu power on a tiled array (dry, no bar; 5 Dec 2026)

**Question** (`tiled_draft.md`). An array of 16 x 16 tpus runs G72's real-activity workloads (OpenTSense, read
only). Does heat change which tier assignment is best? The candidates are the base split, the swap and the a12
split. Heat would matter if the ranking by period flips against 25 C, or if heat moves one layout's period against
another's by more than M2n's 1.7% noise floor.

**Answer: no, in all six cases.** The ranking stays a12, then swap, then base everywhere. The largest difference in
heat shift between layouts is 0.82% (F2F, default activity), half the floor. M3D's is 0.07%.

| Stack | Workload over the array | Peak (C) | Heat shift base / swap / a12 | Largest gap | Ranking flips |
|---|---|---|---|---|---|
| F2F | W1 (dense) everywhere | 208.1 | 12.40% / 12.50% / 12.89% | 0.49% | no |
| F2F | default activity everywhere | 303.5 | 17.61% / 17.76% / 18.42% | 0.82% | no |
| F2F | W1 in the centre quarter, W3 (idle) around it | 161.6 | 9.93% / 10.01% / 10.25% | 0.32% | no |
| M3D | W1 everywhere | 190.9 | 12.31% / 12.36% / 12.31% | 0.05% | no |
| M3D | default activity everywhere | 278.0 | 17.47% / 17.54% / 17.52% | 0.07% | no |
| M3D | W1 block in W3 | 152.4 | 10.08% / 10.12% / 10.05% | 0.07% | no |

Source: `record/2026-12-05_tiled_v1/tiled.json`, keys `cases.<op>/<scenario>`. Heat shift is the hot period over
the 25 C period, minus 1, at the layout's worst tile. The peak is the base layout's hottest tile.

At 25 C the periods are 1142.58 (base), 1105.10 (swap) and 1076.65 ps (a12) (`model.<layout>.p25`). Two controls
reproduce earlier records: base equals M2n's derated stage, and a12 equals cut_v4's checked period
(`../diffpart/record/2026-12-05_cut_v4`). The layouts differ in where their critical path sits. Base's runs almost
entirely on the slow upper tier: 1% of upper-tier slowdown costs 11.2 ps against 0.06 ps for the bottom tier. The
a12 path is split, at 8.8 and 5.5 ps (`model.<layout>.dp_dfu`, `dp_dfb`, per unit factor). That split is why only
F2F shows any gap: its two tiers differ by up to 30.5 K at the worst tile, while M3D's differ by at most 7.0 K.

## How it was computed

| Step | File | What |
|---|---|---|
| 1 | `tier_power.tcl`, `run_tier_power.sh` | Vectorless OpenSTA power of all 39,870 cells of tpu's partition netlist (ASAP7 RVT TT, G72's pinned ORFS image) |
| 2 | `tier_shares.py` | Power per tier per layout. Sequential and combinational cells scaled to each G72 workload's category totals; G72's clock power (28% of W1; our netlist has no clock tree yet) split by flip-flop share. Bottom share: base 56-59%, swap 41-45%, a12 54-55% (`shares.json`) |
| 3 | `run_tiled.sh` | f2fet F2F and M3D stacks for a 16 x 16 array of tpu's 3D die (64.789 µm, from M2n's `6_final.odb`; 1,036.6 µm side), one PACT operator each |
| 4 | `tiled.py`, `run_tiled_sta.sh` | Tile temperatures, then delay factors (`o3dt/derate.py`, 1 at 25 C) on top of the upper tier's 1.10. Period per layout by static timing on M2n's stage (`../diffpart/lp_bound.py` `verify`, which now takes a factor for the fast tier too). A linear model from three timing runs per layout picks the worst tile; one exact run there gives the hot period |

Input hashes: `record/2026-12-05_tiled_v1/inputs.sha256`.

## Caveats

- **The temperatures are not an operating point.** G72's tpu power over the 3D die is about 20 W/mm² for W1. The G2
  package then puts the array at 150-300 C, past the delay table's 150 C end, where the curve is extended linearly.
  A real array would cut its clock or power first. The test is therefore stronger than reality: the gaps shrink with
  the temperature rise.
- **32 x 32 is not run.** f2fet refused its operator: a projected 4.9 GiB peak against the 2 GiB cap
  (`runs/tiled_ops_v1/refused_op_f2f_n32/receipt.json`). It needs about 7 GB free.
- **One tile is one tpu,** so hotspots inside a tpu are not resolved. The single-tile probe above covers that scale.
- **The tier split's activity is approximate.** The pattern is our netlist's vectorless power, scaled by category
  to G72's real-activity totals. G72's netlist is a separate synthesis, so its cells cannot be matched to ours by name.
- **The linear model overshoots a12** by up to 5.3% (`p_linear` against `p_hot`), because a12's critical path moves
  as the factors change. It only picks the worst tile, and the hot period is the exact run there. In the uniform
  scenarios every tile sits at almost the same temperature.

Consequence for a11 and a12: tier assignment stays timing-only. Heat is a whole-die derate of 10-18% at these powers,
the same for every layout to within 0.82%.

# a12-heat-stacks: stacks where the tiers' temperatures part (dry, no bar; 5 Dec 2026)

**Of the stacks tested, heat moved the layouts apart by more than M2n's noise floor (1.73%) only in the two stress
stacks, with the bond's thermal resistance at 10x the default.** There it did so for the all-W1 and default workloads
(gaps 1.87-3.39%, bond 12 and adverse) but not for the W1 block in the bond 12 stack (1.63%); the base layout's peaks
in those two stacks are 123-240 C. For BEOL changes and a bond up to twice G2's value, the three layouts' heat
shifts agree to within 0.6%, a third of the noise floor. No value between 2.5 and 12 mm² K/W was run. The one rank
flip is swap against a12 by 1.13 ps, inside the noise.

The G2 package puts the heat sink on the upper die, so the bottom die's heat crosses both BEOLs and the bond. Each
variant makes that path worse. The power is scaled by 0.437 so the default F2F stack peaks at 105 C on the
calibration workload (all W1, base layout); the same stack peaks at 146.7 C on the default workload. Every variant
runs the same power.

| Stack | Change from default | Peak C (W1 / def / W1 block) | Gap between layouts' heat shift | Rank flips |
|---|---|---|---|---|
| F2F default | none | 105.0 / 146.7 / 84.7 | 0.20-0.30% | no |
| F2F BEOL k 1.0 | BEOL conductivity 2.0 to 1.0 W/(m K) | 108.2 / 151.4 / 87.0 | 0.30-0.45% | no |
| F2F BEOL x2 | BEOL twice as thick | 108.2 / 151.4 / 87.0 | 0.30-0.45% | no |
| F2F bond 2.5 | bond R'' 1.2 to 2.5 mm² K/W | 111.4 / 156.2 / 89.3 | 0.39-0.59% | no |
| F2F bond 12 | bond R'' 1.2 to 12 mm² K/W | 158.0 / 225.4 / 122.8 | **1.63-2.91%** | no |
| F2F adverse | all three changes | 167.6 / 239.6 / 129.7 | **1.87-3.39%** | def: swap and a12 trade places (1210.5 / 1211.7 ps) |
| M3D | none | 97.5 / 135.6 / 80.7 | 0.03-0.05% | no |
| M3D + 12 K | 12 K added to the upper tier | 107.4 / 144.5 / 91.4 | 0.20-0.23% | no |

Sources: `record/2026-12-05_stacks_v1/tiled.json` (F2F rows and M3D) and `tiled_m3d_up12K.json` (last row), keys
`cases.<op>/<scenario>.layouts.base.peak_C`, `max_shift_gap` and `rank_25C` / `rank_hot`. The 25 C periods equal the
a12-heat-tiled record's (`model` keys identical).

What the numbers show:

- **a12 pays most when the bottom die is hot.** Its critical path runs partly on the bottom tier (above), so in the
  bond 12 and adverse stacks its heat shift is 6.7-12.5% against base's 5.1-9.2%. It stays ahead of base in every
  case (adverse all_def: 1211.7 against 1247.1 ps), but its lead over swap shrinks from 28.5 ps at 25 C to between
  -1.13 and +14.64 ps.
- **BEOL k 1.0 and BEOL x2 gave the same temperatures to 0.1 K** on these workloads. Both double the BEOL's
  through-plane resistance (thickness over conductivity), though they change its in-plane conductance in opposite
  directions; the agreement is an observed result for this stack, not a general equivalence. The two stack hashes
  differ.
- **M3D's self-heating case uses Chhabria and Sapatnekar's 12 K SOI average** (`../../she/README.md`), added to the
  whole upper tier. It keeps the ranking and the spread of heat shifts within 0.23 percentage points on every workload,
  though its cost differs by layout (all W1: +10.12 ps base, +9.14 swap, +7.16 a12).

## How it was computed

`run_stacks.sh` builds the five F2F variants (G2's own sensitivity values for BEOL k, BEOL thickness and bond R'',
plus a 10x bond stress case) and one PACT operator each. `tiled.py` runs as in a12-heat-tiled, with the power scale
and an upper-tier offset as its two new arguments. The default F2F and M3D operators are a12-heat-tiled's
(`runs/tiled_ops_v1`, same stack hashes). Input hashes: `record/2026-12-05_stacks_v1/inputs.sha256`.

## Caveats

- **The bond 12 and adverse stacks are stress cases.** 12 mm² K/W is 10x G2's hybrid bond value. Their bottom dies
  run at 123-240 C, past the delay table's 150 C end, where the curve is extended linearly.
- **The self-heating offset is uniform.** Real self-heating follows each cell's power; 12 K is an average from a
  model, not a measurement, and no calibrated BSIM-CMG card exists to check it (`../../she/README.md`).
- **Backside power and memory-on-logic are not run.** C7 covers the backside heat path's runaway margin; tpu has no
  memory tier to place.

Consequence for a11 and a12: unchanged. Tier assignment stays timing-only for any stack with a bonded interface near
G2's value. In the tested stacks only the 10x bond stress cases make heat worth a place in the cost, and even there the best layout by
period at 25 C stays within noise of the best when hot.
