# m3d-partition-min: how much timing a partition can still win on M3D Ibex (dry, no bar)

**Result (static timing, 9 Dec 2026): on D1's M3D Ibex layout with the upper tier 1.10x slower and TritonPart's
partition swapped (`m3d_slow`), the slow tier costs 1.85 ps of a 1201.26 ps period (0.15%). The same slowdown on the
bottom tier costs 113.7 ps (9.5%), the same as on both tiers: the critical paths lie entirely on the bottom tier.
So the swap already recovers about 98% of the loss, and a timing-driven re-partition has at most 1.85 ps to gain on
this layout.** The planned split solve and Kaggle flow run were not made (below).

## What ran

| Step | What | Output |
|---|---|---|
| Inputs | D1 r2's `m3d_slow` results archive, downloaded from its Kaggle output (`rajulkabir/open3d-miv-d1-v1-r2`), sha256 matches the run's own `flow_results.sha256` | `runs/d1r2/` (not committed) |
| Stage | `stage.py`: 6_final.odb, 6_final.sdc, the FF libraries as D1 read them before scaling (hashes match D1's `upper_libs_before.sha256`), Pin-3D's setRC without M7 and V6, and a SPEF written by `estimate_parasitics -global_routing` on 5_route.odb, as D1's final report estimated | `record/2026-12-09_stage_v1/parity.json` |
| Probe | `derate_probe.py`: minimum period with the 1.10x cell-delay derate on each tier | `record/2026-12-09_stage_v1/derate_probe.txt` |

| Derate 1.10x on | Min period (ps) |
|---|---|
| no tier (propagated clock) | 1201.26 |
| upper tier (the layout's slow tier) | 1203.11 |
| bottom tier only | 1315.00 |
| both tiers | 1315.00 |

Source: `derate_probe.txt` (`P none`, `P upper`, `P bottom`, `P both`, in seconds).

## Parity with the flow: not reached

The stage gives 1203.11 ps with the upper tier derated (`parity.json`, `stage.period_min_ps`; the SPEF round trip
equals the in-session estimate exactly), against the flow's own 1232.82 ps (D1 `summary_r2.json`); TNS is -19.83 ps
against the flow's -4,840.37 ps. The flow's final report ran OpenROAD 305d3ba with Pin-3D's cross-tier processing
loaded (`6_report.log`: "split topology", "cross-tier snapshot"); the stage runs the pinned ORFS image. The derate
filter was checked (it matches all 12,267 upper cells), the RC file covers every upper-tier layer, and both tiers'
libraries equal Pin-3D's platform files byte for byte (LF).

The gap is the wire parasitic estimate. On the flow's worst path (if_stage_i.instr_rdata_id_o[15] to
register_file rf_reg[158], all bottom-tier cells; `6_finish.rpt`), the clock arrivals agree within 2.6 ps, and the
data path is 33.7 ps longer in the flow, built up evenly over its 60 stages (median +0.36 ps per stage, largest
+2.62 ps), not at one cell. Net by net, the flow's load capacitance is 4.3% higher (median of 59 nets), its slews 3.2%
higher and its cell delays 1.7% higher. Both runs read the same per-layer RC values, so the two OpenROAD builds
estimate different wire parasitics from the same routing guides; which part of the estimate differs (length, layer
or via counts) was not checked. A ~2.8% longer data path on every path also explains the TNS: it pushes hundreds of
near-critical endpoints past the clock in the flow. A scale on every path changes neither which tier the critical
paths are on nor the order of the rows above, so the numbers describe this layout under the pinned image's
estimate, about 2.8% faster than the flow's timer.

The flow points the same way: `m3d_slow` (upper tier slow, swapped) closed at 1232.82 ps and `m3d` (no slow tier)
at 1244.78 ps (`gates/m2/miv/dry/record/2026-12-05_d1_v1/README.md`), so the slow tier cost nothing measurable there.

## Why the split solve and flow run stopped

The approved plan was: a12's cut-capped split solver on this stage, then a Kaggle flow run with its partition. With
1.85 ps of static loss left, the most the solver could recover is smaller than the flow's spread between runs of
the same arm pair (8.13 ps between `m3d` and `f2f`; F2F's a12 run turned a static 0.646 recovery into -1.44 in the
flow). Neither Kaggle session was used.

## Caveats

- One layout (D1 r2's seed partition and placement); the bottom-tier-only row moves the derate on a fixed placement,
  so it is not a flow run of the unswapped orientation.
- Setup checks are not derated in the probe, as D1's scaled libraries had no check tables scaled.

## m3d-partition-margin: can a partition or Vt choice buy back margin on D1's M3D layout? (dry, no bar; 11 Dec 2026)

**Answer: a partition change buys almost nothing; high-Vt cells buy a lot.** Moving whole tile columns between tiers by
the margin's sensitivity z raises s* by at most 1.6% on D1's map, and once cells near the critical paths stay put the
predicted gain is +0.2% or less. Swapping off-critical cells to ASAP7's highest-threshold (SRAM-Vt) masters raises s*
with no static period increase by 58% (all 10,832 cells with slack >= 100 ps) or 15% (the 1,485 leakiest of them). Source: `record/2026-12-11_margin_v1/`.

**Where D1 starts.** D1's swapped partition (`m3d_slow`) has a lower margin than G3's M3D default map: fixed k 259.70
vs 278.36 (-6.7%); with silicon k(T) (a1.3) at 300 K, D1's certified safe end 258.48 (upper end undecided) vs G3's
bracket midpoint 276.94; at 358.15 K 34.16 vs 36.39 (-6.1%) (`cert_v0.json`, `kt_safe_v1.json`). The 300 K k(T) case needed `kt_safe.py`: a bisection
probe neither certificate settles counts as not proven safe, so `s_lo` stays certified; its upper end (258.70) is not
certified runaway, so only the lower bound is quoted.

**Tile-level swaps** (`heuristics.py`, `heur_v2.json`; full upper/bottom swap at the chosen tile positions, fixed k,
300 K; change in s*):

| Rule | D1 default 5 / 10 / 25% | G3 default 5 / 10 / 25% | G3 crc32 w000 5 / 10 / 25% |
|---|---|---|---|
| z, one shot | +0.81 / +1.14 / +1.53% | +0.36 / +0.57 / +1.11% | +0.33 / +0.49 / +0.76% |
| z, re-ranked every 5% | +0.81 / +1.16 / +1.57% | +0.36 / +0.66 / +1.15% | +0.33 / +0.49 / +0.76% |
| hottest tiles | +0.79 / +0.95 / +0.79% | -0.37 / -0.97 / -0.92% | -0.03 / -0.02 / -0.01% |
| sink (own-tile heating) | -0.26 / -0.53 / -0.90% | -0.64 / -0.99 / -1.24% | -0.12 / -0.21 / -0.32% |

z wins on every map; re-ranking adds at most 0.09 points; the sink rule, which ignores the leakage loop, lowers s*.

**Cell-level candidates** (`candidates.py`, `candidates.json`): at the top K% of tile positions by z every partitioned
cell changes tier, except cells within a guard G of the worst slack; static timing (OpenSTA on D1's stage, every cell on
the upper tier after the moves derated 1.10; control 1203.11 ps) picks the smallest G whose period stays within 2 ps.

| K | Smallest safe guard | Cells moved (up) | Period change | Predicted s* change |
|---|---|---|---|---|
| 5% | 50 ps | 806 (260) | 0.0 ps | +0.18% |
| 10% | 50 ps | 1,409 (524) | 0.0 ps | +0.12% |
| 25% | 50 ps | 3,544 (1,326) | 0.0 ps | -0.25% |

Guards of 10 and 25 ps cost 10.6-38.0 ps (`arm_periods_ps`). The guard and the 5,025 unpartitioned cells (split
buffers and the like, which stay where they are) break up the full tile swap, so most of the tile-level gain is lost.
A Pin-3D flow run of these partitions (`run_part.sh`, `make_notebook.py`) was built but not run; it is not worth the
Kaggle time at these predictions, and its notebook still needs the partition files in its manifest and preflight.

**High-Vt what-if** (`vt_margin.py`, `vt_margin.json`): cells with worst slack >= G swapped to the SRAM-Vt master;
delay and leakage scaled by the master's SRAM/RVT ratio from the TT libraries (for the swapped cells delay
1.22-1.34x, leakage 0.20-0.31x), on top of the tier's 1.10 derate, early and late; same layout, fixed k.

| Arm | Cells | Period change | s* ratio |
|---|---|---|---|
| slack >= 100 ps, all | 10,832 | -2.5 ps | 1.584 |
| slack >= 100 ps, top-quarter z tiles | 1,485 | -1.4 ps | 1.059 |
| slack >= 100 ps, same count by own leakage | 1,485 | -2.5 ps | 1.152 |
| slack >= 50 ps, all | 15,167 | +33.9 ps | 2.223 |
| slack >= 50 ps, top-quarter z tiles | 3,447 | +49.1 ps | 1.164 |
| slack >= 50 ps, same count by own leakage | 3,447 | -1.8 ps | 1.379 |

For Vt, ranking by a cell's own leakage beats ranking by z: z favours positions, but a swap's effect is the cell's own
leakage drop. The negative period changes come from swapped clock buffers delaying capture clocks (useful skew);
a real flow would keep clock cells at RVT or re-balance the tree.

Caveats: static timing with per-cell derates, not a re-timed flow run with SRAM-Vt libraries (input slews and setup
checks are not rescaled); the stage's period sits 29.7 ps under the flow's own (see "Parity" above); fixed silicon k for
the swap rows; one layout and one corner (TT ratios on FF-library timing).

### Exact high-Vt check (m3d-hvt-exact; dry, no bar; 11 Dec 2026)

**The static what-if holds when the swap is made for real: the same cells as ASAP7's SRAM-Vt masters on D1's routed
layout raise s* by 1.13-1.55x, 0.3-2.1% more than the ratio model, and no arm lengthens the period (changes of -0.07
to -0.62 ps against the RVT control).** Source: `record/2026-12-11_hvt_exact/hvt_exact.json` (`rows`),
`setup_skew_ps.txt`.

| Arm (clock-tree cells excluded) | Cells | Period change | Setup skew (control 32.2 ps) | s* ratio, exact | s* ratio, ratio model on the same cells |
|---|---|---|---|---|---|
| slack >= 100 ps, leakiest | 1,485 | -0.07 ps | 32.1 ps | 1.127 | 1.124 |
| slack >= 100 ps, all | 10,745 | -0.55 ps | 32.1 ps | 1.551 | 1.519 |
| slack >= 50 ps, leakiest | 3,447 | -0.62 ps | 32.2 ps | 1.343 | 1.332 |

How (`hvt_exact.py`): tiered SRAM-Vt masters are Pin-3D's tiered RVT LEF macros renamed (ASAP7's SRAM and RVT LEFs
differ only in the Vt implant layers), tiered SRAM-Vt liberty files are ASAP7's own (FF and TT) with Pin-3D's name
suffixes; each arm's cells are swapped with `replace_cell` in one OpenSTA session per corner and swapped back, every
swap counted. FF: period with the upper tier derated 1.10 (early and late), control 1203.11 ps as above. TT: G3's
per-instance power, so leakage and internal power come from the SRAM-Vt tables (total leakage 2.135 to 1.361-1.882
uW, dynamic 17.11 to 16.87-17.08 mW); the control reproduces the power run's maps exactly. One cell's internal power
read -5e-31 W in the SRAM-Vt tables and was zeroed (`noise_zeroed`). Clock-tree cells never swap: the CTS buffers
(`clkbuf_*`, 87 of which clear the 100 ps guard, hence 10,745 cells against the static 10,832) and the two clock delay
buffers (`delaybuf_*_core_clock`); the CTS loads have no finite slack and were never candidates. A first run that
missed the delay buffers swapped them in the slack >= 50 ps arm, which moved setup skew to 27.5 ps and the period by
-5.3 ps; the table is the corrected run.

Caveats: hold timing and a re-placed, re-routed flow run are not checked; the swapped flip-flops change clock-pin
loads (setup skew moves by at most 0.2 ps); fixed silicon k; one layout, one activity (vectorless).

### Routed physical check of k0.05 (rq6-physical; dry, no bar; 19 Dec 2026)

**Answer: the fixed-placement prediction does not survive full place-and-route.** Running the `k0.05` partition
(806 cells moved, 50 ps guard; predicted `0.0 ps` period change and `+0.18%` `s*` above) through TaiWei-Pin-3D
beside the D1 `m3d_slow` control lengthens the period by `+12.17 ps` in the flow (`+16.13 ps` on the pinned ORFS
stage) and lowers the certified runaway margin `s*` by `-9.81%` at 300 K (`-9.08%` at 358.15 K). Source:
`record/2026-12-19_routed_v1/summary.json` (Kaggle CPU run `rajulkabir/open3d-m3d-part-v1-r1`; both arms exit 0;
402 completed entries (`complete_entries`); all 806 intended tier moves realized with 0 mismatches across 17,399 / 17,446 matched
partition cells).

| Arm | Flow period / WNS / TNS (ps) | Stage period / WNS / TNS (ps) | DRC / ERC | Cross-tier / split nets / MIVs | Stdcell area (um^2) | OpenSTA routed `total_W` bottom / upper / total (mW) | Certified s* 300 K / 358.15 K |
|---|---|---|---|---|---|---|---|
| `control` (D1 `m3d_slow`) | 1232.82 / -32.82 / -4840.37 | 1203.11 / -3.11 / -19.83 | 1 / 0 | 631 / 178 / 2,077 | 2,543.95 | 12.90 / 4.21 / 17.11 | 259.59 / 34.38 |
| `k0.05` (806 moves, 50 ps guard) | 1244.99 / -44.99 / -6636.37 | 1219.24 / -19.24 / -1079.38 | 1 / 0 | 1,205 / 425 / 2,542 | 2,585.46 | 11.59 / 6.41 / 18.01 | 234.11 / 31.26 |

The `control` arm reproduces D1 r2's flow timing (1232.82 ps, TNS -4840.37 ps), stage timing (1203.11 ps, TNS
-19.83 ps) and routed default power map (`power_sha256` `beb54e62...`, identical to `cert_v0.json`). In `k0.05`,
moving 806 cells without cut control nearly doubled cross-tier nets (631 to 1,205) and more than doubled split nets
(178 to 425), adding 41.51 um^2 of standard-cell area and raising OpenSTA routed total power (`total_W`) by `+5.2%` (`+52.3%` on the
upper tier, from 4.21 to 6.41 mW; `flow_power_W` rose 21.9 to 23.3 mW), consistent with reversing the small static margin gain into a `-9.81%` loss (contributions not isolated). Both arms end
with one DRC marker (`drc_errors`: 1) and zero ERC violations.

Caveats: `control` is D1's swapped orientation rather than a matched timing-only optimisation; Ibex only (one seed,
one flow run per arm); default vectorless activity at TT; fixed silicon k on the same operator as `cert_v0.json`'s `m3d_f0` (`operator_sha256` match, `rtol` 1e-3, all four brackets certified).

### Registered gate: post-route high-Vt swapping (`hvt-gate`; **PASS**, 19 Dec 2026)

**Verdict: PASS** on all three precommitted bars (**B1–B3**, set under decision 42 in `hvt_registration.md`, scored by
`hvt_eval.py`) across all 14 held-out real workload cells (8 Ibex cells: `crc32`/`idle` `w002–w003` at 300 K and
358.15 K; 6 `tpu` cells: `W1–W3` at 300 K and 358.15 K). Source: `record/2026-12-19_hvt_gate/result.json`,
`ibex.json`, `tpu.json` (dry runs in `record/2026-12-19_hvt_dry/{ibex,tpu}.json`; script `hvt_study.py`).

| Design (M3D) | Held-out cells | B1: Setup delta / Hold WNS / ERC vs control | B2: `all_g100` min `s*` ratio (bar) | B3: `z_leak_p10 - temp_p10` min gap (bar) | Verdict |
|---|---|---|---|---|---|
| Ibex D1 (`10,745` / `1,074` cells) | 8 (`crc32`/`idle` `w002–w003`) | `-0.57` to `-0.07 ps` / `+39.16` to `+40.06 ps` / `0` vs `0` | **`1.5075x`** (`>= 1.40x`) | **`+4.48 pp`** (`>= +2.0 pp`) | **PASS** |
| `tpu` M2n (`10,724` / `1,072` cells) | 6 (`W1–W3`) | `0.00` to `+0.21 ps` / `+4.33` to `+10.50 ps` / `107–109` vs `109` | **`1.1757x`** (`>= 1.15x`) | **`+2.99 pp`** (`>= +2.0 pp`) | **PASS** |

Every control power map reproduced its pinned power run (`rtol=1e-9`), every `NSRAM` swap-and-revert matched, and all
scored brackets certified (`0` invalid reasons). Caveats: in-place `replace_cell` without re-routing (ASAP7 SRAM-Vt
and RVT LEFs share identical footprints); workload leakage maps scale each workload's anchor by the exact per-tile
TT SRAM-Vt leakage ratio; fixed silicon `k`; `tpu` timing uses its TT stage (`stage_1p10`).
