# rq9-ntier-stack: certified margin against tier count (dry, no bar; 11 Dec 2026)

**Question** (`ambitions.md` 17). On f2fet's M3D stack, how fast does the certified runaway margin s* fall as tiers
are added, and how close does it come to 1 (runaway at nominal leakage)?

**Answer: it falls much faster than power rises.** From 2 to 4 tiers, s* drops 22x on the default unit (power
2.4x) and 3.5x on the crc32 window (power 1.7x). At the 358.15 K ambient the default unit's margin at 4 tiers is
1.71, close to the wall.

| Tiers | Power, default / crc32 w000 (mW) | s* default, 300 K | s* default, 358.15 K | s* crc32 w000, 300 K | s* crc32 w000, 358.15 K |
|---|---|---|---|---|---|
| 2 (control) | 16.84 / 6.08 | 278.41 | 36.70 | 627.91 | 71.66 |
| 3 | 28.48 / 8.34 | 60.79 | 8.18 | 316.35 | 37.95 |
| 4 | 40.11 / 10.61 | 12.72 | **1.71** | 180.87 | 22.51 |

Source: `record/2026-12-11_ntier_v1/ntier_v1.json`, keys `tiers.<n>.units.<unit>@<ambient>K` (`s_star`,
`power_W`); every bracket certified. The 2-tier control matches PACT's certificate on dry_v2's m3d_f0 within 0.02% at 300 K
and 0.032% at 358.15 K (278.42, 36.71, 628.02 in `../cert/README.md`).

## Split power: one design folded into 2, 3 and 4 tiers (rq9-split-power; dry, no bar; 15 Dec 2026)

**Question.** The table above copies the upper tier's power onto every added tier, so power grows with the tier
count. If one design's power is split over the tiers instead, with total power and power density held, does s*
still fall, and how close does it come to 1?

**Answer: s* still falls about 3x per added tier on the default unit, but stays well above 1.** From 2 to 4 tiers
at equal power, s* drops 8.8x on the default unit (8.7x at 358.15 K) and 3.7x on the crc32 window (3.4x at
358.15 K). The tightest case, the default unit at 358.15 K on 4 tiers, keeps s* 4.26 (4.16 to 4.17 with silicon
k(T)), against 1.71 when the upper tier is copied.

| Tiers | Die side (um) | Lid (um) | s* default, 300 K | s* default, 358.15 K | s* crc32 w000, 300 K | s* crc32 w000, 358.15 K |
|---|---|---|---|---|---|---|
| 2 (stack control) | 52.352 | 157.1 | 279.82 | 36.93 | 629.10 | 71.80 |
| 3 | 42.752 | 171.0 | 90.84 | 12.21 | 308.64 | 37.43 |
| 4 | 37.024 | 148.1 | 31.63 | **4.26** | 168.50 | 21.22 |

Power is 16.84 mW (default) and 6.08 mW (crc32 w000) at every tier count. With silicon k(T) (k0 (T / 300)^-1.3)
the certified bracket's low end is at most 2.2% below the fixed-k s* (default, 358.15 K, 4 tiers: 4.163 to
4.166); the shift to the low end grows with the tier count on the default unit (0.74%, 1.17%, 2.18% at 358.15 K)
and stays within 0.24% on crc32. Source: `record/2026-12-15_split/split_t23.json` (2 and 3 tiers) and `split_t4.json`, keys
`tiers.<n>.units.<unit>@<ambient>K` (`s_star`, `power_W`, `kt.s_lo`, `kt.s_hi`), `tiers.<n>.die_side_um`,
`lid_um`; every bracket certified. The 2-tier control stack equals dry_v2's m3d_f0 byte for byte (checked in
`split.py`), and its fixed-k s* equal the local run from the same bundle exactly (279.8234812373164,
36.93419083974887, 629.1023586763845, 71.79502653468205). Its power is the two tiers' average on each tier, so
it sits 0.5-0.6% above the copied-upper-tier control in the first table (278.41, 36.70).

**Method.** `split.py`: total power held, so each of n tiers carries (bottom + upper) / n of G3's maps per tile;
power density held, so the die side is 52.352 um x sqrt(2 / n), its tile pitch rounded to 1 nm. The lid is
whole die widths (3, 4, 4), so it changes by up to 9% (157 to 171 um); the cooler resistance is unchanged. Stacks
from f2fet's M3D builder, tiers added as in `ntier.py`, R from the own network, s* from G4b's certificate (rtol
1e-3); k(T) from `f2fet.kt`. Run on Kaggle CPU sessions (4 cores, Python 3.13.18, numpy 2.1.3, scipy 1.16.3) from
the bundle `rq9_kaggle.py` builds (hashes in `record/2026-12-15_split/inputs.sha256`): 2 and 3 tiers in one
session (8 h 34 min), 4 tiers in another (11 h 52 min); one k(T) bracket took 23 min to 2 h 52 min.

**Caveats.**
- The fold keeps every tile's power in place and divides it by n; a real partition would move cells between
  tiers and change the maps.
- The lid changes by up to 9% with the tier count (whole die widths), which is not monotone in n.
- G2's uniform sink, not G6's cooling map; no backside variant (rq9-cooling-bs); one die size (52 um).

## Cooling map and backside power on the folded stacks (rq9-cooling-bs; dry, no bar; 15 Dec 2026)

**Answer: C6's backside build lowers s* by 21.5-73.1%, mostly through its silicon carrier; G6's cooling map moves
it by at most 0.13%; no case reaches 1 by 4 tiers.** The tightest case, 4 tiers with a 200 um carrier and backside
k 10, gives s* 1.14 at 358.15 K on the default unit, against 4.26 frontside. The frontside, uniform-cooling rows
equal the split-power table above exactly at 2, 3 and 4 tiers. Full table, controls, method and caveats:
`record/2026-12-15_cooling_bs/README.md` (code `cooling_bs.py`, Kaggle runner `cbs_kaggle.py`).

## The tier wall: 5 and 6 tiers (rq9-tier-wall; dry, no bar; 17 Dec 2026)

**Answer: on the default unit at 358.15 K, the folded frontside stack reaches the wall between 5 and 6 tiers. Its s*
is 1.64 at 5 tiers and 0.616 at 6. The backside build brings the wall forward by one tier, to between 4 and 5. At
300 K, frontside stays above 1 through 6 tiers (4.58), while the 200 um-carrier backside stack drops below 1 at 6
(0.786 and 0.752 under uniform cooling for k_bs 71 and 10). The crc32 window stays above 1 in all 20 cases (minimum 3.61).** Below 1, the stack runs away at nominal
leakage. Every bracket that ran is certified at rtol 1e-3.

| s*, default unit, 358.15 K | 2 | 3 | 4 | 5 | 6 |
|---|---|---|---|---|---|
| frontside, uniform | 36.93 | 12.21 | 4.26 | 1.64 | **0.616** |
| backside, carrier 50 um, k_bs 71 / 10 | 24.44 / 23.74 | 7.10 / 6.82 | 2.20 / 2.10 | **0.734 / 0.700** | 0.242 / 0.231 |
| backside, carrier 200 um, k_bs 71 / 10 | 16.75 / 16.30 | 4.36 / 4.20 | 1.19 / 1.14 | **0.362 / 0.346** | 0.106 / 0.101 |

| Other columns at 5 / 6 tiers | default, 300 K | crc32 w000, 358.15 K |
|---|---|---|
| frontside, uniform | 12.20 / 4.58 | 13.12 / 8.19 |
| backside, carrier 50 um, k_bs 71 | 5.46 / 1.80 | 8.91 / 5.30 |
| backside, carrier 200 um, k_bs 71 | 2.69 / **0.786** | 6.35 / 3.62 |
| backside, carrier 200 um, k_bs 10 | 2.57 / **0.752** | 6.33 / 3.61 |

Sources:
- 5 and 6 tiers: `record/2026-12-17_tier_wall/wall.json`, keys `tiers.<n>.cases.<case>.<unit>@<ambient>K.s_star`. The three missing cases (`5: bs_tc200_kbs10/g6`, `6: bs_tc200_kbs10/{uniform,g6}`) are in [the follow-up record](record/2026-12-19_wall_fill/cooling_bs.json), keys `tiers.<n>.cases.<case>.units.<unit>@<ambient>K.s_star`.
- 2-4 tiers: `record/2026-12-15_cooling_bs/cooling_bs.json`.
- G6's cooling map moves s* by less than 0.064% at 5 and 6 tiers.
- Each added tier divides the frontside default s* at 358.15 K by roughly 3: 3.0x from 2 to 3 tiers, 2.9x from 3 to 4,
  2.6x from 4 to 5 and 2.7x from 5 to 6.

**Run.**
- Each tier count ran as its own Kaggle CPU session on dataset `rajulkabir/open3d-rq9-cbs-bundle-v1`, the cooling_bs run's
  dataset. The bundle's `cooling_bs.py`, `ntier.py` and `cbs_kaggle.py` hash equal to the repo's; its `split.py` is a
  CRLF copy of the same text (`run.txt`). Both bundle checks returned rc=0.
- Both sessions hit the 12 h cap before `cooling_bs.py` wrote its JSON. `wall.json` is built from the per-case lines
  it prints (`run.txt`). Each case is printed twice, and the copies are identical.
- On 19 Dec, `open3d-rq9-wall-fill-r1` completed the three missing cases using the same verified bundle.
  The run selected only `bs_tc200_kbs10` in the stack loop for tiers 5 and 6 and kept both cooling variants.
  All four five-tier uniform control values and power hashes matched the original record exactly.
  The [additional record](record/2026-12-19_wall_fill/cooling_bs.json) stores each case under
  `tiers.<n>.cases.<case>.units`. All 16 brackets certified. The extra cases leave the crossings unchanged.

**Caveats.**
- The same fold as rq9 split: tile power divided by n, footprint shrunk to hold density (die side 33.104 um at 5
  tiers, 30.224 um at 6), lid set by whole die widths, one die size.
- Fixed silicon k. Silicon k(T) leaves both crossings where they are (next section).
- One design (Ibex, default unit and crc32 w000). No supply coupling. The backside variants are C6's build: bottom
  silicon thinned, a backside power layer under it, and a silicon carrier with an oxide bond between the TIM and the
  top tier, which sits in the whole stack's heat path.
- Answers a17's first part for the default unit at 358.15 K: the frontside wall is between 5 and 6 tiers, the backside
  wall between 4 and 5, and the G6 map gives the same crossings. At 300 K only the 200 um backside reaches 1 by 6
  tiers. It does not test CFET.

## The tier wall under silicon k(T) (rq9-wall-kt; dry, no bar; 21 Dec 2026)

**Answer: silicon k(T) (k0 (T / 300)^-1.3) does not move the wall on the default unit at 358.15 K. The frontside stack
is still safe at 5 tiers (k(T) s* 1.586-1.587) and runs away at nominal leakage at 6. The backside stack (50 um
carrier, k_bs 71) is still safe at 4 tiers (1.837-1.840) and runs away at 5.** k(T) lowers s* by more as tiers are
added and on the backside build, but no case changes side of 1.

| Case | fixed-k s* | k(T) s*, certified bracket | k(T) low end vs fixed | at s = 1 under k(T) |
|---|---|---|---|---|
| 4 tiers, frontside | 4.255 | 4.163-4.166 | -2.18% | safe |
| 5 tiers, frontside | 1.641 | 1.586-1.587 | -3.34% | safe |
| 6 tiers, frontside | 0.616 | not bracketed | | **runaway** |
| 4 tiers, backside 50 um, k_bs 71 | 2.196 | 1.837-1.840 | -16.34% | safe |
| 5 tiers, backside 50 um, k_bs 71 | 0.734 | not bracketed | | **runaway** |

Sources:
- `record/2026-12-21_wall_kt/wall_kt.json`, keys `cases.<n>:<variant>.fixed.s_star`, `.kt.s_lo` / `.kt.s_hi` and
  `.kt_low_vs_fixed_pct`. "safe" means the certified k(T) low end is above 1; the two runaway cells are
  `cases.6:fs@1.status` and `cases.5:bs50_71@1.status`. The 4-tier backside -16.34% is
  100 (1.837052877561273 / 2.195983275980131 - 1).
- The 4-tier backside k(T) bracket is in `run.txt`, section "Recovered 4:bs50_71 k(T) bracket", and its two ends are
  the rows `cases.4:bs50_71@1.8401967411318172` (runaway) and `cases.4:bs50_71@1.837052877561273` (converged).
- Fixed-k s* at 6 tiers frontside and 5 tiers backside: the tier-wall section above.

**Run.**
- Five Kaggle CPU sessions ran on the cooling_bs bundle. All bundle checks returned rc=0 (`run.txt`).
- `wall_kt.py` builds each folded stack as `split.py` and `cooling_bs.py` do. It brackets the fixed-k s*, then
  brackets k(T) from it with `split.bracket_kt`.
- The full brackets at 6 tiers frontside and 5 tiers backside hit the notebook's 11 h subprocess timeout. Those two cases instead
  ran `tier:variant@1`, which certifies one leakage scale with `kt.classify` (converged = safe, or runaway) and
  skips the tile operator.
- The 4-tier backside k(T) bisection stopped on a probe where neither certificate held. `kt_replay.py` replays the
  bisection from the fixed-k s* and the failing probe, and recovers the last certified bounds. One session checked
  both ends directly: runaway at 1.8402 and converged at 1.8371.
- Controls: the 4-tier frontside fixed and k(T) values equal the split record exactly. The 5-tier frontside and
  4-tier backside fixed-k values equal the tier-wall and cooling_bs records exactly.

**Caveats.**
- Default unit at 358.15 K only. crc32 and 300 K were not rerun with k(T); at fixed k their margins are far from 1
  except the 200 um backside at 300 K, 6 tiers (0.786 / 0.752), which k(T) would push lower (silicon k falls above 300 K).
- At the two runaway cases only scale 1 was certified, so their k(T) s* is known only to be below 1.
- The 5-tier frontside control at scale 1 in the 6-tier session was killed before it wrote a row. The 5-tier
  frontside bracket (s_lo 1.586) covers that point.
- Same fold, one design, no supply coupling, as in the tier-wall section.

## Method (rq9-ntier-stack)

`ntier.py`: dry_v2's m3d_f0 stack with each extra tier a copy of the upper tier's BEOL (0.6 um), silicon film
(0.1 um, k 65) and ILD (0.1 um, k 1.38) stacked above the last, the sink on top as in G2 (`docs/m3d-params.md`).
Power: the bottom tier keeps G3's bottom map; every upper tier gets a copy of G3's upper map (dynamic power and
leakage anchor). R from the own network (`tools/f2fet/network.py`, parity with PACT 7.0e-8 in `../cert/`), s* from
G4b's certificate at fixed k, rtol 1e-3. Wall time 55-194 s per operator; peak 5.2 GB.

## Caveats (rq9-ntier-stack)

- **Replicated upper tiers.** The default unit (vectorless activity) puts 11.6 of its 16.8 mW on the upper tier, so
  each copied tier adds that much; real 3- or 4-tier partitions would split one design's power, not repeat a tier.
  The crc32 window (2.3 mW per upper tier) is the milder case. The steep fall is the point to test, not the exact
  numbers. The split-power section above holds total power instead.
- Fixed silicon k, no supply coupling (on 2 tiers k(T) lowers s* by up to 0.9% on M3D and up to 7.3% on F2F, `../cert/README.md`; on the split stacks
  it grows to 1.2% at 3 and 2.2% at 4 tiers, section above); G2's uniform sink,
  not G6's cooling map; one die size (52 um).
- No CFET variant yet; backside: the rq9-cooling-bs section above.

## Multi-corner PVT, design, and cooling sweep (`tier_wall_pvt.py`, dry, no bar)

`tier_wall_pvt.py` solves the exact mirror-symmetric stack via four quarter-size parity sectors across **2T–6T**, two
folded real M3D designs (**Ibex** `default`/`crc32__w000` and **TPU** `W1`/`W3`), three leakage corners (`SS 0.35x`,
`TT 1.0x`, `FF 4.5x`), and four cooling modes (`frontside`, `backside_power`, `dual_10pct`, `dual_full`).
Record: [record/2026-12-21_pvt_wall/result.json](record/2026-12-21_pvt_wall/result.json) (`40/40` rows, `480` certified
brackets, `all_certified: true`, `4812.6 s`).

Crossings at `358.15 K` (`last safe tier / first runaway tier`; `6+` = safe through 6 tiers):

| Design / cooling | SS (`0.35x`) | TT (`1.0x`) | FF (`4.5x`) |
|---|---|---|---|
| Ibex `default`, frontside | `6+` | `5 / 6` | `3 / 4` |
| Ibex `default`, backside | `5 / 6` | `4 / 5` | `3 / 4` |
| TPU `W1`, frontside | `6+` | `6+` | `4 / 5` |
| TPU `W1`, backside | `6+` | `5 / 6` | `3 / 4` |
| `dual_10pct` and `dual_full` (all designs & workloads) | `6+` | `6+` | `6+` |

Across all designs and workloads at `FF 358.15 K`, the minimum 6-tier `s*` is **`20.40`** for `dual_10pct` and
**`22.54`** for `dual_full` (both on TPU `W3`).

**Caveats.**
- `SS` (`0.35x`) and `FF` (`4.5x`) are assumed uniform leakage multipliers applied to TT power maps rather than
  extracted from separate corner Liberty libraries, so each corner divides `s*` by its multiplier.
- `dual_full` applies an idealised mirrored bottom sink and serves as an upper bound.
- Fixed silicon conductivity `k`; with temperature-dependent `k(T)` the wall shifts slightly lower (`-2.2%` at 4T and
  `-3.3%` at 5T frontside `1.6406 -> 1.5865`, certified).
