# rq7-pairing-sweep: which program pair across two tiers has the lowest runaway margin? (dry, no bar; 6 Dec 2026)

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

**For RQ7:** no gate. Total power is the predictor, as the plain model expects, so there is nothing new to register on
Ibex. Alignment moves s* by about 2% only at a 3.2 mm die; the test where it could lead is a tiled array with total
power fixed.
