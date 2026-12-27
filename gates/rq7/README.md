# rq7: which program placement across two tiers has the lowest runaway margin? (dry, no bar; 6-7 Dec 2026)

**Question** (`ambitions.md` 16). One core per tier on the same footprint, each running a program. Which pair gives
the lowest certified runaway margin s*, and can per-tier power alone rank the pairs as s* does?

**Answer: on Ibex it is a total-power question.** The worst pair is the highest-power program on both tiers
(aha-mont64 twice) on both stacks. Total power ranks the pairs with Spearman -0.96 (n = 398 F2F, 400 M3D). Turning
the upper core half a turn moves s* by at most 0.007% on F2F, about the final bracket width (0.007% at rtol 1e-4),
and by up to 0.021% on M3D: resolved there (the brackets do not overlap), but tiny.
Hot-tile overlap and peak column power each explain a little of what total power leaves (rms residual 1.3% to 1.1%).
Which program goes on which tier moves s* by up to 2.0% on F2F and 0.3% on M3D.

| Stack | Certified pairs | s* min / median / max | Worst pair | Spearman with s*: total / column max / overlap (aligned) |
|---|---|---|---|---|
| F2F | 398 of 400 aligned, 399 of 400 rotated | 136.6 / 156.5 / 176.7 | aha-mont64 on both | -0.960 / -0.325 / -0.970 |
| M3D (MIV fraction 0) | 400 of 400 both | 159.8 / 181.1 / 202.5 | aha-mont64 on both | -0.956 / -0.334 / -0.967 |

| Effect | F2F | M3D | Meaning |
|---|---|---|---|
| Upper core rotated 180 degrees, largest relative change in s* | 7.0e-5 | 2.1e-4 | F2F at the bracket width (7.0e-5); M3D resolved but tiny |
| Programs swapped between tiers, largest relative change | 0.020 | 0.0031 | tier order matters a little on F2F |
| Log-log slope of s* on total power | -0.90 | -0.82 | s* falls almost as 1/power |
| Residual of that fit, rms | 1.28% | 1.24% | what total power leaves unexplained |
| Partial Spearman given total power: overlap / column max | -0.55 / -0.57 | -0.56 / -0.59 | both carry some of the rest |
| Residual rms with overlap / column max as a second regressor | 1.09% / 1.09% | 1.04% / 1.04% | a sixth of the rest, in sample |

Aligned rows only (n = 398 F2F, 400 M3D). Partial Spearman: log s* and the log predictor, each the residual of a
fit on log total power. Sources: `record/2026-12-06_pairing_v2/summary.json` (`summary`, `analysis`), per pair
`pairs.csv`. The lowest self-pair s* are aha-mont64 then idle, the highest ud then statemate (`pairs.csv`, aligned
rows with bottom = upper).

Overlap ranks almost as well as total power (-0.97) mostly because both grow with power; beyond total power it
explains about a sixth of the residual. The column-max predictor is weak aligned (-0.33) and strong rotated
(-0.90), so on its own it tracks the layout more than the margin.

## Larger dies: placement starts to matter (rq7-die-size)

The same 400 pairs on the a12 probe operators at 800 um and 3.2 mm die sides, each map stretched to the die with
power density held (power x 233.5 and x 3,736; aha-mont64 twice is 3.0 W and 48.7 W).

| Die side | Stack | Certified (aligned / rotated) | Half-turn, largest change in s* | Tier swap, largest | Spearman, total power | Partial Spearman, overlap | Residual rms, total power / plus overlap |
|---|---|---|---|---|---|---|---|
| 52 um | F2F | 398 / 399 | 0.007% | 2.0% | -0.96 | -0.55 | 1.28% / 1.09% |
| 52 um | M3D | 400 / 400 | 0.021% | 0.31% | -0.96 | -0.56 | 1.24% / 1.04% |
| 800 um | F2F | 400 / 400 | 0.26% | 1.95% | -0.97 | -0.55 | 1.25% / 1.06% |
| 800 um | M3D | 397 / 400 | 0.51% | 0.29% | -0.97 | -0.55 | 1.21% / 1.01% |
| 3.2 mm | F2F | 400 / 399 | 1.7% | 2.1% | -0.99 | -0.68 | 1.60% / 1.19% |
| 3.2 mm | M3D | 400 / 399 | 2.4% | 0.41% | -0.99 | -0.71 | 1.68% / 1.20% |

Sources: `record/2026-12-06_die_{800,3200}/summary.json` (`summary`, `analysis`) and the 52 um rows above. The worst
pair is aha-mont64 on both tiers at every size and orientation.

Placement grows with die size: at 3.2 mm a half-turn of the upper core moves s* by up to 1.7% (F2F) and 2.4% (M3D),
240 to 340 times the bracket width, and on M3D more than which program goes on which tier. Overlap of hot tiles now
explains a quarter of what total power leaves. But total power still ranks the pairs (-0.99), and the choice of
programs spans s* by a factor of 2 (6.2 to 13.0). With one core per tier, placement is a second-order term; it can
only become the main lever where total power is fixed, as when a set of programs is mapped onto a tiled array.

Caveats: a stretched Ibex is synthetic (each of its 16 x 16 tiles becomes 200 um wide at 3.2 mm), and 4.8 W/mm² for
the hottest pair is near a12's 5.5 W/mm² upper bound. Uncertified: 3 M3D aligned pairs at 800 um and one rotated
pair per stack at 3.2 mm (`summary.json`, `uncertified`). Run: `run_die_size.sh 800 3200` under a 1.5 GB slot,
6 workers, 1 h 53 min for both sizes.

## Core array: with total power fixed, placement is the lever (rq7-array-map)

`array_map.py`: each tier a 4 x 4 array of cores (16 per tier) on the a12 probe operators; 32 jobs, the 20 programs
plus 12 clock-gated cores (idle's leakage, no dynamic power), so every mapping has the same total power (26.7 W at
3.2 mm, 1.67 W at 800 um; each core is a whole Ibex map at its own density). Compared: 120 random mappings (seed 7),
three hand rules (the hottest jobs stacked in vertical pairs; the 16 hottest staggered in a checkerboard across the
tiers, the other slots filled with the four lowest-power programs and the 12 gated cores; the 16 hottest on the
bottom tier), and a greedy swap search from four starts (three random, the stacked rule): it tries the core swap the
margin sensitivity z predicts raises s* most, keeps it only if the recomputed certified bracket confirms it, and
stops when no swap is predicted to help or after 40 attempts.

| Die | Stack | Random: min / median / max (certified n) | Stacked | Checkerboard | Hot on bottom | Guided search, ends | Guided vs best random / median / stacked |
|---|---|---|---|---|---|---|---|
| 3.2 mm | F2F | 30.3 / 34.4 / 36.2 (118) | 27.2 | 34.4 | 33.0 | 37.7, 37.2, 37.7 | +4.3% / +9.8% / +39% |
| 3.2 mm | M3D | 31.4 / 36.0 / 38.2 (113) | 28.4 | 36.6 | 35.4 | 39.2, 39.3 | +2.9% / +9.2% / +38% |
| 800 um | F2F | 188.8 / 193.4 / 198.2 (117) | 188.7 | 190.9 | 186.1 | 201.1, 201.2, 201.2 | +1.5% / +4.0% / +6.6% |
| 800 um | M3D | 211.9 / 215.6 / 217.1 (114) | 205.0 | 214.6 | 212.5 | 218.4, 218.2, 218.3 | +0.6% / +1.3% / +6.5% |

Source: `record/2026-12-06_array_gated/array_gated_{3200,800}.json`, `stacks.<stack>` keys `random`, `rules`,
`greedy` (orders in `greedy_rows`).

With total power fixed, the mapping moves s* by 20-22% across random mappings at 3.2 mm (2.5-5% at 800 um).
Stacking hot cores on hot cores is the worst rule tried in three of the four cells (at 800 um F2F, hot-on-bottom
is lower). The guided search beats every certified random mapping and every hand rule at both sizes and on both
stacks. Its mappings put 75-81% of the power on the upper tier, with the gated cores mostly on the bottom tier; at
3.2 mm the checkerboard, the usual peak-temperature heuristic, ends 7.0-8.9% below it. A likely reason: in the a12
probe (uniform power, even split) the upper tier rises less per W/mm² than the bottom at these sizes (F2F 7.60
against 8.53 K at 800 um, 16.63 against 17.56 K at 3.2 mm; `../a12/heat/README.md`).

Caveats: the search is greedy and capped at 40 attempts, and at least one end (800 um F2F) stopped at the cap with
predicted improvements untried, so each end is the best certified mapping found within that budget, not a proven
optimum; ends differ by up to 1.5% (3.2 mm F2F). Five of the 16 search starts stopped at their first boundary on an
unsettled probe (`greedy[].error`), and uncertified random mappings are excluded (2-7 per cell). One clock-gated
filler level only; the programs differ by 5.1 to 6.5 mW per core on the unscaled Ibex die, so the spread comes
mostly from where the 12 gated cores go. Run: `run_array.sh 3200 800`, 6 workers, 2 h 33 min for both sizes
(v1 stopped on an unsettled probe at a search start, `runs/array_gated_v1_failed.log`).

## Registered gate on held-out windows (rq7-array-gate): PASS (10 Dec 2026)

Registration: `registration.md` (owner bars 7 Dec, "go with you bars": the guided mapping at least 1% above the best
certified one of 120 random mappings (113-117 certified per cell below; fewer than 100 would be INVALID) and at least 5% above the checkerboard, F2F and M3D at 3.2 mm, in each held-out
window w001-w003). **All six cells are valid and pass; verdict PASS** (`record/2026-12-10_gate/result.json`).

| Cell | Guided s* | Best random | Checkerboard | Gain vs best random | Gain vs checkerboard | Random certified | Failed starts |
|---|---|---|---|---|---|---|---|
| w001 F2F | 37.51 | 36.15 | 34.61 | +3.8% | +8.4% | 113 | 1 |
| w001 M3D | 39.22 | 38.16 | 36.78 | +2.8% | +6.6% | 113 | 0 |
| w002 F2F | 38.86 | 37.01 | 35.18 | +5.0% | +10.4% | 117 | 0 |
| w002 M3D | 40.25 | 39.02 | 37.44 | +3.1% | +7.5% | 115 | 0 |
| w003 F2F | 38.24 | 36.82 | 35.33 | +3.9% | +8.2% | 113 | 0 |
| w003 M3D | 39.92 | 38.78 | 37.53 | +2.9% | +6.4% | 116 | 0 |

The smallest margins over the bars are M3D's: +2.8% against the 1% bar (w001) and +6.4% against the 5% bar (w003).
The prediction (PASS, about 0.7; M3D the risk) held. The code that ran matches the registration's pins
(`record/2026-12-10_gate/inputs.sha256`). Run: `run_gate.sh` under a medium slot, 6 workers, 19:48 to 02:49
(w001 to 00:30, w002 to 01:33, w003 to 02:49).

Caveats:
- Every search start that began stopped at the 200-attempt cap (`stop: cap` in `array_w00*.json`), none at a local
  optimum, so "guided" is what the capped search reached, not the best mapping it could find.
- One w001 F2F start failed all three tries on an unsettled probe (`start_error`, tries 3); the bar allows two.
- Dense PACT operators (a12 probe stacks), fixed k and the G92e leakage curve, as in the dry; the k(T) and mesh
  checks of strand 2 (`gates/cert/`) are not applied here.

## The gate's mappings under silicon k(T) (dry, no bar; 11 Dec 2026)

**The guided mappings keep their lead with silicon k(T) = k0 (T / 300)^-1.3: in five of six cells they clear both
gate bars on certified ends, by as much as or more than at fixed k; in w003 M3D the gain over the best random mapping
is an estimate (+2.9%), because that mapping's upper end is not certified runaway.** k(T) lowers every mapping's s* (by 0.9-3.3%), the guided one
least. Source: `record/2026-12-11_kt_check/kt_check_v1.json`, keys `cells.<window>/<stack>` (`gain_vs_random`,
`gain_vs_checkerboard`; per mapping `s_fixed`, `s_lo`, `s_hi`, `ratio`).

| Cell | Gain vs best random, k(T) (fixed k) | Gain vs checkerboard, k(T) (fixed k) | k(T) / fixed: guided, best random, checkerboard |
|---|---|---|---|
| w001 F2F | +4.3% (+3.8%) | +9.0% (+8.4%) | 0.978, 0.972, 0.971 |
| w001 M3D | +3.0% (+2.8%) | +6.9% (+6.6%) | 0.991, 0.988, 0.988 |
| w002 F2F | +5.6% (+5.0%) | +11.4% (+10.4%) | 0.976, 0.969, 0.967 |
| w002 M3D | +3.9% (+3.1%) | +8.2% (+7.5%) | 0.991, 0.984, 0.984 |
| w003 F2F | +4.4% (+3.9%) | +8.9% (+8.2%) | 0.978, 0.972, 0.971 |
| w003 M3D | +2.9%, estimate (+2.9%) | +6.4% (+6.4%) | 0.989, 0.988, 0.988 |

The k(T) gain is the guided mapping's certified safe end over the other mapping's upper end, so where that upper
end is certified runaway it errs low (all but w003 M3D best random); the
fixed-k gains are the gate's (above). Why the guided mapping loses least is not tested here (a guess: it spreads the
hot cores, so less silicon runs hot at the boundary).

How (`kt_check.py`): for each window and stack, the gate's guided (best certified greedy end), best random and
checkerboard mappings, rebuilt from `record/2026-12-10_gate/array_w00*.json` (fixed-k values reproduce the gate's
table), certified with `kt.critical_scale` on the own network with a safe-side bisection
(`../m3d_part/kt_safe.py`: a probe neither certificate settles counts as not proven safe), rtol 1e-3, 300 K. 18
brackets, 5 h 10 min on one medium slot, peak 4.0 GB.

Caveats: 11 probes over the M3D rows settled under neither certificate; every bracket still has a certified safe
end, but w003 M3D best random's upper end is not certified runaway, so that row's gain (+2.9%) assumes s* is below
its upper end. "Best random" is the fixed-k best of the gate's random mappings; the others were not re-certified
under k(T) (the mappings' k(T) ratios differ by under 1%, against gaps of 2.8% or more). Fixed k elsewhere in this
README; no supply coupling.

## Does the win generalise? Job mixes, hot ambient, adverse stack (rq7-gen-dry; dry, no bar; 14 Dec 2026)

**The guided mapping clears both gate bars at 358.15 K and on the adverse stack, but not with other job mixes: with
half the cores idle the checkerboard comes within 1.7-4.9% of it, and with every core busy no mapping moves s* by
more than about 3%.** `gen_dry.py` runs the gate's comparison unchanged (`array_map.py`, 120 random mappings, three rules,
four greedy starts of 200 attempts) on training window w000 at 3.2 mm, changing one thing per case: the job mix
(busy32: the 20 programs plus 12 more drawn from them, no gated cores; half16: 16 programs drawn plus 16 gated
cores; seed 11), the ambient (hot358: the gate's mix at 358.15 K), or the stack (adverse: F2F with BEOL k 1.0, BEOL
twice as thick and hybrid-bond R 12, `f2fet stack` then the PACT operator; F2F only).

| Case | Stack | Random: min / median / max (certified n) | Stacked | Checkerboard | Guided, best end | Guided vs best random | Guided vs checkerboard | Spread of ends |
|---|---|---|---|---|---|---|---|---|
| busy32 | F2F | 13.65 / 13.76 / 13.85 (120) | 13.74 | 13.76 | 13.98 | +0.95% | +1.65% | 0.00% |
| busy32 | M3D | 14.63 / 14.80 / 14.93 (120) | 14.82 | 14.83 | 15.11 | +1.18% | +1.85% | 0.01% |
| half16 | F2F | 39.12 / 47.00 / 49.93 (115) | 34.44 | 49.87 | 52.29 | +4.73% | +4.85% | 0.95% |
| half16 | M3D | 40.21 / 48.70 / 52.19 (118) | 35.60 | 52.61 | 53.50 | +2.51% | +1.69% | 0.83% |
| hot358 | F2F | 4.02 / 4.57 / 4.82 (119) | 3.62 | 4.58 | 5.06 | +4.85% | +10.42% | 0.13% |
| hot358 | M3D | 4.17 / 4.79 / 5.07 (120) | 3.79 | 4.87 | 5.25 | +3.51% | +7.93% | 0.39% |
| adverse | F2F | 12.60 / 15.99 / 20.99 (118) | 10.54 | 14.06 | 25.11 | +19.67% | +78.62% | 0.53% |

Source: `record/2026-12-14_gen_dry/<case>.json`, `stacks.<stack>` keys `random`, `rules`, `greedy`; gains are the
best certified greedy end over `random.max` and `rules.checkerboard`; spread is (best - worst certified end) / best.
The gate's own setup on w000 (`record/2026-12-06_array_gated/array_gated_3200.json`: +4.3% and +9.8% F2F, +2.9%
and +7.5% M3D) ran with a 40-attempt search and no replacement starts, so it is not a matched baseline: these cases
show where the bars are met, not how much the ambient or the stack changes the gain.

Against the gate's bars (+1% over the best random, +5% over the checkerboard, every cell): hot358 and adverse clear
both; half16 misses the checkerboard bar on both stacks (F2F by 0.15 points, inside its 0.95% spread of ends); busy32
misses the checkerboard bar on both and the random bar on F2F. With every core busy, each core draws 5.1 to
6.5 mW (unscaled), so the random mappings and rules span only 1.5-2.0% and the search adds 1-1.2% on top; with half the cores gated
the checkerboard (8 busy cores per tier, alternating with gated ones) is already within 1.7-4.9% of the search, whose
best ends put the busy cores mostly on the upper tier (16 of 16 on F2F, 12 of 16 on M3D;
`stacks.<stack>.greedy_rows`), as in the gate.

Noise floor: the greedy ends of one cell agree within 0.95% (half16 F2F), and within 0.01% where every start stopped
at a local optimum (busy32, `stop: no_gain`); elsewhere every start stopped at the 200-attempt cap. The random
maxima are one draw of 120 per cell.

Caveats: two of the four half16 M3D starts failed three tries on an unsettled probe (`start_error`), so that cell's
guided value is the better of two ends; the gate allows two failed starts. One window, one seed per mix. The adverse
stack is a hand-made F2F stack with more thermal resistance between the tiers (BEOL and bond below the upper die),
not a measured process; a backside-power stack was
not available as a two-tier operator. Run: `run_gen_dry.sh` under one medium slot, 2 workers, 22:04 to 05:23
(7 h 19 min), peak 2.35 GB.

**Proposed bar for the gate (rq7-gen-gate; the owner's decision):** the same comparison on held-out windows
w001-w003 for these seven cells, with the original bars judged per cell, so the verdict says where the win holds:
"generalises to cell X" if the guided mapping is at least 1% above the best of 120 random mappings and 5% above the
checkerboard in all three windows. Predicted: hot358 (both stacks) and adverse pass; busy32 and half16 fail. A
softer alternative for the job-mix cells is "not below the checkerboard and at least 1% above the best random",
which half16 meets on the dry data and busy32 F2F does not. Cost: about 3 h per window at 6 workers (the gate took 2 h 20 min per
window for six cells), 9-10 h in all on one medium slot.

## Registered generalisation gate (rq7-gen-gate): PASS on hot358 and adverse, FAIL on busy32 and half16 (15 Dec 2026)

**The guided mapping's win generalises to a hot ambient and to an adverse stack, and not to the other job mixes:
hot358 (F2F, M3D) and adverse F2F pass on all three held-out windows; busy32 and half16 fail on both stacks.**
Registration: `gen_registration.md` (bars decision 41: per cell, at least 1% over the best of 120 random mappings and
5% over the checkerboard in each of w001-w003), with Amendment 1 (the cases ran on Kaggle CPU sessions after an exact
parity check). Every verdict matches the registered prediction.

| Case | Stack | Guided vs best random (w001 / w002 / w003) | Guided vs checkerboard | Random certified (failed starts) | Verdict |
|---|---|---|---|---|---|
| hot358 | F2F | +3.52% / +4.72% / +3.62% | +7.85% / +10.11% / +7.67% | 120 (0) / 120 (0) / 120 (0) | PASS |
| hot358 | M3D | +2.58% / +3.66% / +2.96% | +6.18% / +7.75% / +6.16% | 120 (0) / 120 (0) / 120 (0) | PASS |
| adverse | F2F | +21.56% / +19.92% / +21.08% | +64.18% / +77.70% / +62.96% | 117 (0) / 119 (0) / 120 (0) | PASS |
| half16 | F2F | +3.90% / +4.49% / +3.71% | +5.39% / +4.60% / +5.15% | 116 (0) / 117 (0) / 111 (1) | FAIL |
| half16 | M3D | +2.40% / +2.53% / +2.26% | +3.51% / +1.44% / +3.63% | 112 (0) / 119 (0) / 116 (1) | FAIL |
| busy32 | F2F | +1.02% / +1.16% / +0.95% | +3.69% / +2.14% / +3.61% | 120 (0) / 120 (0) / 120 (0) | FAIL |
| busy32 | M3D | +1.11% / +1.26% / +1.19% | +4.24% / +2.44% / +4.11% | 119 (0) / 120 (0) / 120 (0) | FAIL |

Source: `record/2026-12-15_gen_gate/result.json` (`cells.<case>/<stack>.<window>`, `verdicts`), written by the pinned
`gen_evaluate.py` from the 12 outputs whose hashes are in `record/2026-12-15_gen_gate/inputs.sha256`. Every cell is
valid (at least 100 random mappings certified, at most 2 failed starts), so no repeat was run. Every output's operator
and leakage-curve hashes equal the registration's pins table.

Where the failures are: half16 F2F clears the random bar everywhere and the checkerboard bar on w001 and w003, but
misses it on w002 by 0.40 points; half16 M3D misses the checkerboard bar on all three windows. busy32 misses the
checkerboard bar on every window on both stacks, and busy32 F2F also misses the random bar on w003 (+0.95%). As in the
dry, with every core busy no mapping moves s* much, and with half the cores idle the checkerboard is close to the
search.

Caveats: each cell is one seeded mix and one draw of 120 random mappings per window; of the 84 search starts, 58
stopped at the 200-attempt cap, 24 at a local optimum and 2 failed (`greedy[*].stop`), so most guided values are lower
bounds. The adverse stack is a
hand-made F2F stack with more thermal resistance between the tiers, not a measured process. Run: three Kaggle CPU
sessions (4 cores, Python 3.13.18, numpy 2.1.3, scipy 1.16.3), 4 workers, one per window: w001 3 h 46 min, w002
1 h 55 min, w003 3 h 18 min of cases. w002 ran on an AMD EPYC host and the parity check on an Intel Xeon one
(`runs/kaggle/gate-w002-r1/out/env.txt`); a rounding difference there moves s* within its certified bracket (rtol
1e-4), and w002's nearest gain to a bar is 0.16 points away (busy32 F2F, +1.16% against 1%).

## Repeating one program on a fully busy array (19 Dec 2026, dry, no bar)

For w001 at 300 K, all 20 programs ran once and one of them occupied the remaining 12 slots.
On both stacks, guided placement beat the best certified random mapping by less than 1% and
the checkerboard by less than 5%. These are exploratory comparisons with the original thresholds.

| Repeated program | Stack | Best guided s* | Best random s* | Checkerboard s* | Gain over best random | Gain over checkerboard |
|---|---|---:|---:|---:|---:|---:|
| crc32 | F2F | 14.25173 | 14.13461 | 13.89921 | 0.83% | 2.54% |
| crc32 | M3D | 15.40150 | 15.25548 | 14.95090 | 0.96% | 3.01% |
| nsichneu | F2F | 16.01008 | 15.90237 | 15.61886 | 0.68% | 2.50% |
| nsichneu | M3D | 17.25525 | 17.11164 | 16.76293 | 0.84% | 2.94% |

In the [busy32 w001 control](record/2026-12-15_gen_gate/result.json), the gains over the best random
mapping were 1.02% on F2F and 1.11% on M3D. The repeated mixes also changed total power, so the
comparison does not isolate the effect of repetition. Only one window and seed were tested here.

The [record](record/2026-12-19_distributions/summary.json) reports all four guided ends per case.
All four certified and stopped at `no_gain` in each case, and all 120 random draws per case certified.
Gains use the largest certified `s_last` divided by the baseline, minus one. To reproduce from the repo
root with the same environment as `run_gate.sh`, substitute each program name for FILLER and use a fresh output path.

```
python -B gates/rq7/array_map.py gates/a12/heat/runs/probe_v1 OUT.json 3200 2 120 FILLER w001
```

## Mixed cores: tpu and Ibex in one array (rq7-tpu-mix; dry, no bar; 14 Dec 2026)

**With six tpu cores among fourteen Ibex cores, the guided mapping is +7.5% over the best of 120 random mappings on
F2F and +5.6% on M3D, and +21% and +14% over the checkerboard: both gate bars are met on this one window.** `tpu_mix.py` keeps the gate's comparison
(`array_map.py`, 120 random mappings, three rules, four greedy starts of 200 attempts) on training window w000 at
3.2 mm and changes only the jobs: 14 of the 20 Ibex programs drawn with the gate's mix seed, the three tpu workload
windows (W1-W3, `gates/rq1/runs/tpu_prog_v2/power`) twice each, and 12 gated cores. A tpu core, both tiers folded and
resized to the Ibex core's area at its own power density, draws 7.2, 10.2 and 11.6 mW (W3, W2, W1) against 5.1-6.5 mW
for the Ibex cores (unscaled, as above).

| Stack | Random: min / median / max (certified n) | Stacked | Checkerboard | Guided, best end | Guided vs best random | Guided vs checkerboard | Spread of ends |
|---|---|---|---|---|---|---|---|
| F2F | 16.68 / 20.60 / 23.68 (120) | 10.71 | 21.06 | 25.45 | +7.48% | +20.87% | 0.59% |
| M3D | 16.35 / 21.28 / 24.95 (118) | 11.09 | 23.14 | 26.35 | +5.58% | +13.88% | 0.89% |

Source: `record/2026-12-14_tpu_mix/tpu6.json`, `stacks.<stack>` keys `random`, `rules`, `greedy`, computed as in the
section above. Every guided end on F2F puts all six tpu cores on the upper tier (`greedy_rows[*].order`, slots
16-31); on M3D the ends keep 2 to 5 of them there. The mix spreads core power 2.3 to 1 (Ibex only: 1.3 to 1), and the
random mappings span 1.42 to 1 in s* on F2F and 1.53 to 1 on M3D (busy32: 1.01 and 1.02 to 1), which is where the
search has room.

Not a matched comparison: no Ibex-only mix with the same 12 gated cores and a 200-attempt search was run at 300 K on
w000 (the gate's own w000 setup used 40 attempts), so this shows the gain in a mixed array, not how much the tpu cores
add to it. Every start stopped at the 200-attempt cap, so the guided values are lower bounds; two M3D random mappings
did not settle (`error`: not converged). One window, one draw of the mix. Run: `run_tpu_mix.sh` under one medium
slot, 18:39 to 20:52 (2 h 13 min), peak 2.35 GB.

## Registered mixed-array gate (rq7-mix-gate): FAIL, M3D misses the random bar on w003 (17 Dec 2026)

**The guided mapping keeps a large lead in the mixed array on five of the six held-out cells, but not all six. On
M3D w003 it is +4.55% over the best random mapping, short of the +5% bar.** Registration: `mix_registration.md`. The
bar was set by delegated review, not by the owner (decision 42): at least +5% over the best of 120 random mappings and
+10% over the checkerboard, in each of w001-w003, on both stacks. Both registered predictions named M3D against the
best random mapping as the main risk. Reviewer A's blind proposal (+3%) would have passed this cell. The stricter of
the two proposals applies, so the verdict is FAIL.

| Stack | Guided vs best random (w001 / w002 / w003) | Guided vs checkerboard | Random certified (failed starts) | Cells passed |
|---|---|---|---|---|
| F2F | +6.05% / +7.46% / +6.22% | +18.72% / +20.44% / +18.81% | 120 (0) / 118 (0) / 119 (0) | 3 of 3 |
| M3D | +5.29% / +6.36% / **+4.55%** | +13.54% / +14.17% / +13.01% | 118 (0) / 113 (0) / 117 (0) | 2 of 3 |

Source: `record/2026-12-17_mix_gate/result.json` (`cells.<window>/<stack>`), written by the pinned `mix_evaluate.py`
from the three held-out outputs. The hashes of those outputs, the code and the notebooks are in
`record/2026-12-17_mix_gate/inputs.sha256`. All six cells are valid: at least 113 random mappings certified, no failed
start, and every checkerboard certified. A valid FAIL is not rerun. Every output's operator hashes (f9b86137 F2F,
3a57a922 M3D) and its leakage-curve hash (383d07de) equal the pins table.

Parity came first, as registered. Session A's w000 output equals the dry (`record/2026-12-14_tpu_mix/tpu6.json`) on
the map, operator and curve hashes, the random orders, the certified sets and the greedy certification. Every
certified random, rule and greedy-end s* is identical, with a relative difference of 0.0 over 127 F2F and 125 M3D values
(`record/2026-12-17_mix_gate/parity.txt`).

The miss is 0.45 points, about half the M3D search spread. The four greedy ends agree within 0.87% on M3D w003, and
within 0.28-1.19% across the six cells. All 24 starts stopped at the 200-attempt cap, so every guided value is a
lower bound, and a longer search might clear the bar. The gate tests the registered search, not the best mapping
there is. F2F clears both bars by at least 1.05 points (w001's +6.05% against 5%).

Caveats: one seeded mix and one draw of 120 random mappings per window, at 300 K and fixed silicon conductivity. The
tpu cores use their own windows W1-W3 in every Ibex window, so the held-out part is the Ibex activity. Run: two Kaggle
CPU sessions, both Intel Xeon hosts (Python 3.13.18, numpy 2.1.3, scipy 1.16.3, 4 CPUs, one BLAS thread per worker).
Session A ran w000 and w001 in 2 h 26 min; session B ran w002 and w003 in 2 h 31 min. Each session's bundle check
returned rc=0 on dataset `rajulkabir/open3d-rq7-bundle-v2`, and each kernel exited 0.

## More tiers: does the mapping buy tiers back? (rq7-ntier-map; dry, no bar; 16 Dec 2026)

**No. The guided mapping gains 10-12% over the median random mapping at every tier count, but adding a tier costs
far more than that: the best guided mapping on 3 tiers is below the worst random mapping on 2, and the same holds
for 4 against 3.** `ntier_map.py` runs `array_map.py`'s comparison (120 random mappings, two rules, four greedy
starts of 200 attempts, w000, 300 K) on the M3D array folded into n tiers: a 4 x 4 core grid per tier, the die
shrunk as 3200 x sqrt(2 / n) um so silicon area is held, with 10 of 16 cores per tier busy and the
rest gated, each n on its own n-tier tile operator (`gates/rq9/ntier.py`).

| Tiers | Die side (um) | Jobs | Power (W) | Random: min / median / max (certified n) | Stacked | Hot on bottom | Guided, best end | Guided vs median | Guided vs best random |
|---|---|---|---|---|---|---|---|---|---|
| 2 | 3200.0 | busy20of32 | 26.73 | 31.38 / 36.00 / 38.23 (113) | 28.41 | 35.41 | 39.49 | +9.7% | +3.3% |
| 3 | 2612.8 | busy30of48 | 27.15 | 13.04 / 15.63 / 16.63 (119) | 10.66 | 15.97 | 17.24 | +10.3% | +3.7% |
| 4 | 2262.7 | busy40of64 | 26.73 | 8.16 / 9.58 / 10.29 (119) | 5.57 | 9.27 | 10.76 | +12.3% | +4.6% |

Source: `record/2026-12-16_ntier_map/n<tiers>.json`, `stacks.m3d` keys `random`, `rules`, `greedy` (`s_last`);
`run.txt` holds the sessions' output hashes, environment, notebook and code hashes. Every guided end is certified.

What it shows:

- **The median falls 2.3x from 2 to 3 tiers and 1.6x from 3 to 4** (3.8x from 2 to 4). On the folded Ibex design
  (rq9 split, default unit, 300 K) the same steps cost 3.1x and 2.9x (8.8x): each tier likely costs less because the
  array's die is about 61 times wider, but it still costs far more than the mapping's gain.
- **The gain grows a little with tiers** (+3.3%, +3.7%, +4.6% over the best random mapping). Stacking the hot cores stays the worst choice at every n (0.79, 0.68, 0.58 of the median).

Control: the 2-tier operator is built on the own n-tier network, not the PACT operator the earlier sections use,
yet its s* equal `runs/array_gated_3200.json`'s `m3d_f0` rows exactly for all 122 shared mappings (120 random, two
rules; the same 7 random mappings uncertified in both). The greedy ends differ from that file, which used a shorter
search; their starts agree (`s_first`).

Caveats:

- **The 3-tier mix is uneven**: 30 busy cores take the 20 programs once and the first 10 by name again, so its power
  is 1.6% higher than at 2 and 4 tiers, where every program appears equally often.
- **The lid spans a whole number of die widths.** Rounding 9600 um divided by the die width gives the count
  (`ntier_map.py`), so the widths are 9600, 10451 and 9051 um for 2, 3 and 4 tiers (`stack_meta.json` in
  each run's work folder): not monotone in n, which may colour the step from 3 to 4 tiers.
- **Lower bounds**: every guided start stopped at the 200-attempt cap.
- **Two runs of 3 and 4 tiers.** The first sessions ran four worker processes with threaded BLAS and were cut off at
  Kaggle's 12 h limit; a probe showed one BLAS thread per worker is 7x faster with identical s*
  (1147 against 164 s for three greedy steps on four workers), so `kaggle_rq7.py` now sets it and the reruns took
  78 min (3 tiers) and 2 h 32 min (4 tiers). The 2-tier result comes from the first session.
- One window (w000), one ambient (300 K), the M3D stack only.

## Additional windows and hot ambient (rq7-ntier-robust, dry, no bar)

In all eight comparisons, the best guided placement found after adding a tier had a lower s* than even
the lowest certified random result with one fewer tier. Within a tier count, guided placement still
improved s* by 7.6% to 12.3% over the certified random median across the twelve cases.

Each column compares the best guided s* on the larger stack with the minimum certified random s* on
the smaller stack. The hot run uses w000 only.

| Window | Ambient (K) | 3 tiers vs 2 | 4 tiers vs 3 |
|---|---:|---:|---:|
| w001 | 300 | 17.623 < 32.532 | 10.872 < 14.629 |
| w002 | 300 | 17.602 < 32.266 | 11.117 < 13.291 |
| w003 | 300 | 18.127 < 33.083 | 11.191 < 14.991 |
| w000 | 358.15 | 2.318 < 4.172 | 1.447 < 1.748 |

The [M3D record](record/2026-12-17_ntier_robust/summary.json) gives `guided`, `random.min` and
`random.median` by case and tier count. The gain is 100 times (guided / median - 1).
All searches reached their attempt cap, so a better placement may exist. The uneven three-tier job
mix and lid geometry described above also limit how much of the difference can be attributed to tier count.

Two-tier control against the original array runs (`runs/gate/array_w00*.json` for w001-w003 and
[hot358](record/2026-12-14_gen_dry/hot358.json.gz) for hot w000), matching the 120 random and two shared
rule placements by core order in each case. All jointly certified margins agreed. One certification
differed. On w003, random row 36 (zero-based) had s* = 34.0502 in the original run but failed to converge
in the rerun. Including that value would leave the two-tier minimum of 33.083 unchanged.

## Margin and peak temperature together (rq6-dual-objective; dry, no bar; 16 Dec 2026)

**At core-placement scale the two objectives mostly agree: across random mappings, more margin goes with a lower
peak, and the margin-guided mapping does not pick a hotspot.** `dual_dry.py` takes every mapping a run scored (120 random, three rules, four
guided starts with three or four certified ends), rebuilds its power on the run's own operator, and solves the leakage loop at nominal power (s = 1) for
each tier's peak tile rise; the hotter tier's peak is the one compared.

| Run | Stack | Spearman s* vs peak (random) | Random peak rise, min / median / max (K) | Best-s* mapping: peak (K), random mappings cooler | Lowest-peak mapping: s* cost, peak saved |
|---|---|---|---|---|---|
| gate w001 | F2F | -0.72 | 53.28 / 57.32 / 62.22 | 53.88, 4% | 0.02%, 0.70 K |
| gate w001 | M3D | -0.81 | 52.71 / 56.65 / 61.11 | 54.61, 11% | 2.71%, 1.91 K |
| gate w002 | F2F | -0.83 | 53.98 / 57.76 / 62.39 | 53.84, 0% | 0.08%, 1.02 K |
| gate w002 | M3D | -0.84 | 53.77 / 57.07 / 61.84 | 53.40, 0% | 0.11%, 0.71 K |
| gate w003 | F2F | -0.78 | 52.33 / 56.56 / 61.62 | 53.59, 7% | 0.29%, 1.50 K |
| gate w003 | M3D | -0.82 | 52.07 / 55.82 / 60.52 | 55.33, 38% | 3.19%, 3.26 K |
| tpu mix w000 | F2F | -0.79 | 65.34 / 75.91 / 90.87 | 63.31, 0% | 0.59%, 2.88 K |
| tpu mix w000 | M3D | -0.84 | 63.68 / 74.76 / 91.32 | 62.80, 0% | 0.89%, 0.40 K |

Source: `record/2026-12-16_dual/<run>.json`, `stacks.<stack>.summary` (`spearman_s_star_peak`, `random_peak_K`,
`best_s_star`, `lowest_peak`); the runs are the RQ7 gate's `record/2026-12-10_gate/array_w00N.json` and
`record/2026-12-14_tpu_mix/tpu6.json`, and each operator and the leakage curve are checked against the run's hashes.
"s* cost" is 1 - (lowest-peak mapping's s*) / (best s*); "peak saved" is the best-s* mapping's peak minus the lowest.

What it shows:

- **Margin and peak rank random mappings alike** (Spearman -0.72 to -0.84 on every run and stack). Among the few guided
  ends the order can reverse: on the tpu mix F2F the highest-margin end is the hottest of the four (63.31 K), though
  still cooler than every random mapping.
- **The margin-best mapping is cool**: on seven of eight runs it is cooler than 89-100% of random mappings; the
  exception is gate w003 M3D (38% of random mappings cooler).
- **Choosing the coolest mapping instead costs at most 3.2% of s* and saves at most 3.3 K** (both on gate w003 M3D); on
  five of eight it costs under 0.6%, and the lowest-peak mapping is itself a guided end on six of eight. A joint
  objective adds little at this scale.

Caveats: this is placement of whole cores on 4 x 4 tiles each, so it cannot see the hotspot inside a core that rq1's
M3D check found (+35 K on Ibex's `default` unit at n32, `gates/rq1/README.md`); that one is set by the design's own
floorplan and tier split, not by which core goes where. 0-8 mappings per run and stack without a certified s* are left out
(`summary.left_out`). One window per run, 300 K.

## Method

`pairing_sweep.py`: 20 programs from G3's TT power records (v3: crc32, idle; v4: matmult-int, md5sum, nsichneu,
qrduino; v5: 14 more), window w000, each manifest authenticated by its pinned sha. Each program's whole core is its
G3 bottom plus upper map on the n16 footprint, a synthetic projection: a tier carries a whole Ibex core, on average
twice the folded design's power density (for aha-mont64, 1.67 times its bottom tier and 2.50 times its upper tier),
10-13 mW per pair. Every ordered pair (400) on the F2F and M3D operators of `../m3d/runs/dry_v2`, the upper core
aligned or rotated 180 degrees: 1,600 bracket attempts, 1,597 certified, at 300 K (rtol 1e-4, G4b's iteration
limits), 4 worker processes, 44 min. `analyse.py` gives the second table; `write_record.py` writes each `record/` folder. Operator, leakage-curve and map hashes: `summary.json`;
script and output hashes: `inputs.sha256`.

## Caveats

- **Uncertified pairs.** Three brackets (nsichneu over statemate on F2F in both orientations, sglib-combined over
  crc32 on F2F aligned) stopped when a bisection probe near the boundary settled under neither Newton nor Picard
  iteration. They are excluded and listed in `summary.json`; v1 stopped on the first such probe (`runs/pairing_v1.log`).
- **One small design.** The Ibex die is 52 um across, so heat spreads over the whole die and the margin follows
  tier-wide leakage. That is why rotation does nothing here. On a large die, or a tiled array, alignment could matter:
  the next tests are the same maps stretched to larger dies (`rq7-die-size`), then a tiled array.
- **Narrow power range.** The 20 programs differ in total power by about 28% (10.2 to 13.0 mW per pair), so s* spans
  0.77-0.79 of its maximum. Programs that differ more would spread s* more, but the ranking rule would not change
  unless the layout did.
- Window w000 only; one ambient; leakage from G92e's ASAP7 curve as in the a9 dry.

**For RQ7:** one core per tier is a total-power question (nothing to register). On a core array with total power
fixed, the margin-guided mapping beats every certified random mapping and hand rule at both die sizes: a candidate gate (bar: owner),
guided search against the best of N random mappings and the checkerboard rule, on a held-out job set.
