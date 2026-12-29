# Tier-wall law on measured ASAP7 corners

## Full gate: FAIL (B1 PASS, B2 crossing PASS with k(T) not run, B3 FAIL)

`node_wall_gate.py` runs the gate as registered in `registration.md`. Record: `record/2026-12-21_gate_v1/result.json`.
- The FV stage took 13,217 s in a medium slot.
- It covers 2 designs x 6 stacks x tiers 2-6 x 2 units x 2 ambients x 3 Vt x 3 corners: 2,160 table cells (**480 distinct FV solves**, since uniform corner multipliers rescale `s*` analytically; **128 distinct held-out single-sided solves** among the 576 single-sided held-out cells), every fixed-k bracket certified.

**B1 law accuracy: PASS.**

| Held-out cells, tiers 5-6 | Cells | Median abs error | Worst |
|---|---|---|---|
| Single-sided (the bar) | 576 | **2.4%** | **12.5%** |
| Dual-side (reported) | 288 | 10.8% | 31.7% |

- All 160 overlapping `pvt_wall` cells are reproduced with relative difference 0.0.
- By stack, the 5-tier / 6-tier worst errors are:
  - frontside 2.4% / 10.1%;
  - backside_power 4.3% / 12.5%;
  - CFET oxide 3.3% / 9.9%;
  - CFET SiN 3.1% / 9.3%.

**B2 wall prediction: crossing part PASS, k(T) part not run.**
- The law's crossing tier equals the FV crossing in **98.6%** of 288 single-sided groups (bar 90%).
- 114 single-sided cells have FV s* in [0.7, 1.5] and are queued for exact k(T) (`node_wall_gate.py kt`).
- The queue was **not run**. Single-scale k(T) classifies take 0.5-3 h each (`gates/rq9/record/2026-12-21_wall_kt`), about 57-340 h in total, and B3's failure already fixes the verdict.
- `registration.md` said B2 stays PENDING until the queue finishes. It is reported here as not run.

**B3 real inputs: FAIL.**
- Coverage is 100% in every Vt and corner.
- Only **12.2%** of the 1,440 single-sided cells lie in s* in [0.5, 2] (bar 50%).

| Stack | Share in band |
|---|---|
| frontside | 10.8% |
| backside_power | 12.8% |
| CFET oxide | 12.5% |
| CFET SiN | 12.5% |
| dual-side | 0% |

**Multipliers** (Ibex / TPU):
- `k_vt`: LVT 9.66 / 9.63, SRAM 0.228 / 0.230 (TT leakage relative to RVT).
- `m_FF`: RVT 2.37 / 2.76, LVT 1.61, SRAM 3.55 / 3.59.
- `m_SS`: 0.54-0.59.
- Most cells sit far above the band: LVT multiplies leakage by about 9.6 and drops low tiers to around s* 1, while RVT and SRAM at 2-4 tiers sit at s* in the tens to thousands.

**Other results.**
- **CFET stacks:** against backside_power (same backside build, 0.1 um ILD), the thinner 30 nm MDI raises s* by +0.3% to +7.3% for oxide (k 1.4) and +0.3% to +9.1% for SiN (k 3.0). The gain grows with tier count.
- **2 nm scenario** (power density x1.177, outside the bars): s* falls to 0.34-0.84 of the 7 nm value.

**Caveats.**
- Corners are uniform design-level multipliers. Their tile spread is reported in the dry run, not applied.
- SRAM uses the RVT curve.
- The CFET stacks model the tier interface only.
- PECVD SiNx (0.4-0.7 W/mK) was not run.
- The Ibex multipliers come from the `m3d_part` routed run, while its power maps come from `m3d/dry_v2`.

## Dry run

`node_wall_dry.py` checks the inputs of the full #5 gate before it is registered. It does four things:

- reads the real ASAP7 RVT/LVT/SRAM TT/FF/SS Liberty files;
- weights each corner's leakage over the routed cells of Ibex and TPU;
- rebuilds the 2-tier rows of `gates/rq9/record/2026-12-21_pvt_wall` bit for bit;
- fits a lumped tier-wall law on 2-4 tiers and predicts 5 and 6 tiers.

Record: `record/2026-12-21_dry_v1/result.json`. Wall time 52 s on the laptop.

```
python -B gates/a25_node_wall/node_wall_dry.py gates/a25_node_wall/runs/libs gates/a25_node_wall/runs/work \
    gates/a25_node_wall/record/2026-12-21_dry_v1/result.json
```

`runs/libs` holds the 46 Liberty files copied from the `openroad/orfs` image (`flow/platforms/asap7/lib`), 87 MB, untracked. Where a family has two dated versions, the oldest one is used.

## Inputs

| Input | Source |
|---|---|
| Corner conditions | Each library's `nom_temperature` and `nom_voltage`: TT 25 C / 0.70 V, FF 0 C / 0.77 V, SS 100 C / 0.63 V. |
| Cell leakage | Mean over each cell's `leakage_power` states (`o3dt.eco.parse_liberty_leakage`). |
| Temperature referral | g92e leakage curve per Vt: RVT `asap7` (sha `383d07de...`), LVT `asap7_lvt` (sha `b8efa14a...`). SRAM uses the RVT curve because g92e has no SRAM-Vt curve. |
| Ibex cells | `gates/m3d_part/runs/power_v0/default/sta.log`: 22,424 instances, 75 masters. |
| TPU cells | `gates/rq1/runs/tpu_prog_v2/power/W1/sta.log`: 45,864 instances, 64 masters. |

## Corner ratios

Each ratio is the leakage-weighted corner / TT ratio, with both libraries referred to 25 C through the g92e curve. Tile min and max are over 16 x 16 tiles. Coverage is 100% of instances and of leakage for every Vt, corner and design.

| Design | Vt | FF / TT | FF tile range | SS / TT | SS tile range |
|---|---|---|---|---|---|
| Ibex | RVT | **2.367** | 1.948-6.026 | **0.591** | 0.046-0.704 |
| Ibex | LVT | 1.608 | 1.482-3.816 | 0.546 | 0.061-0.622 |
| Ibex | SRAM | 3.546 | 2.792-4.362 | 0.559 | 0.046-0.762 |
| TPU | RVT | **2.760** | 2.091-3.786 | **0.585** | 0.567-0.704 |
| TPU | LVT | 1.613 | 1.482-1.633 | 0.544 | 0.529-0.622 |
| TPU | SRAM | 3.594 | 2.792-3.779 | 0.546 | 0.500-0.762 |
| pvt_wall assumption | | 4.5 | | 0.35 | |

The raw library ratios, without temperature referral, are 0.77-1.18 for FF and 9.7-13.8 for SS. The FF library is characterised at 0 C and the SS library at 100 C, so most of the raw spread is temperature, not process.

## Parity with pvt_wall

The script rebuilds the 2-tier frontside rows for Ibex (default, crc32) and TPU (W1, W3) at 300 K and 358.15 K. The TT `s_lo` and `s_hi` match the record with a relative difference of **0.0 in all 8 cells**.

## Tier-wall law

The law is s* = max over T of (T - Ta - R_n P) / (R_n L0 phi(T)), with R_n = R_2 + dR (n - 2). It is fitted per design and cooling on 2-4 tiers, using the TT geometric-mean s* of pvt_wall, and tested on held-out tiers.

| Held out | Cells | Median abs error | Max abs error |
|---|---|---|---|
| 5 tiers | 32 | **2.7%** | 20.5% |
| 6 tiers | 32 | 9.6% | 31.7% |

On frontside and backside_power cooling the 5-tier error is at most 4.3%. The two dual-side coolings carry the large errors (Ibex dual_full 20.5%), where one linear series resistance per tier fits worst. Its train error is also the highest there (up to 9.7%, against at most 2.6% elsewhere).

## Regime

The regime count takes each pvt_wall cell (tiers, design, cooling, unit, ambient) at TT and at the measured RVT FF and SS ratios, 480 in all. **22 of 480 (4.6%)** have s* in [0.5, 2.0]. All 22 are frontside or backside_power stacks with 4-6 tiers. Every dual-side cell is above 2: s* ranges from 0.10 to 16,576 overall. The plan asked for at least half of the planned cells in this band, so **this dry check fails** on the current pvt_wall cells. The CFET and backside stacks planned for the full gate are not built in this dry run.

## Caveats

- Referring a corner to 25 C uses the TT-voltage temperature curve for FF and SS too. The voltage effect is therefore folded into the ratio, not separated from it.
- The low SS tile values on Ibex (0.046) come from tiles dominated by masters whose SS leakage barely rises from 25 C to 100 C in the library. That is real library data on a few tiles; the design-level ratio is 0.59.
- The law is fitted on the field solver's own pvt_wall margins, so its error measures how well the lumped form compresses those margins, not an independent check.
- The regime count rescales the TT s* by a constant corner ratio. That is exact only when the ratio is uniform across tiles.

`test_node_wall_dry.py` covers the curve extrapolation, Liberty file selection and nominal checks, ratio weighting and coverage, the lumped s* edge, and the record's parity and coverage bars.
