# M2 draft: a monolithic-3D (MIV) variant of the two-tier Ibex, emulated on the F2F flow

Draft, 26 Nov 2026. No bars, no verdict. Task `m2-miv` (`ambitions.md` 9). Builds on G1b (the flow), G2 (the stack),
G4/G4c (the loop, per-tier timing and IR).

## Question

How much do the two changes that separate monolithic 3D (M3D) from face-to-face (F2F) bonding move the results this
project has gated on the F2F Ibex: per-tier timing, static IR, peak temperature and the runaway margin?

1. **A slower top tier.** M3D builds the upper tier at low temperature, so its transistors are slower. Samal et al.
   (ISLPED 2016, read 21 Nov, `ambitions.md` 9) used 5 / 10 / 15% slower top-tier devices; a timing-closed M3D
   design then showed 7 / 12 / 18% timing violation, on commercial tools at 14 nm.
2. **Monolithic inter-tier vias (MIVs) in place of bond vias.** They are much finer and the upper tier is not a
   flipped, thinned die but a thin device layer on the bottom tier's BEOL. This changes routing (pitch), via RC and
   the thermal stack (no bond layer, no upper-tier bulk silicon).

## What the kit has now (verified in the pinned clone, `D:/Work/open3d-thermal-ext/pin3d/platforms/asap7_3D`)

| Item | Value | Source |
|---|---|---|
| Inter-tier cut in the direct view (S8, G1b) | `hb_layer`, `TYPE CUT`, width 0.032 um, spacing 0.968 um (1.0 um pitch), LEF `RESISTANCE 3` | `lef/asap7_tech_1x_6M7M.lef:474-479` |
| Its via | `hb_layer_0`: M7 (bottom top metal) to M6_m (upper tier's mirrored M6) | same LEF, lines 811-815 |
| Its RC in the flow | `set_layer_rc -via hb_layer -resistance 6.30E-02` (same units as V1's 1.72E-02) | `setRC_6M7M.tcl` |
| Layer order | M1..M7, hb_layer, M6_m..M1_m: the upper tier is mirrored (face to face); its cells' pins sit on M1_m, the far end of the stack | LEF and `gates/g4c/sta_ir.py` `TOP_LAYERS` |

The LEF resistance (3, in LEF ohms) and the setRC value (6.30E-02 in the flow's resistance unit) are two numbers for
one cut. **Extraction uses the setRC value (checked 27 Nov):** G1b's final SPEF (`*R_UNIT 1 OHM`) has 399 resistors
of exactly 63 ohm (6.30E-02 kOhm), the number of `hb_layer_0` vias in `6_final.def` across the 386 cross-tier nets,
and none of 3 ohm; the ordinary vias (17.2 / 11.8 / 8.2 ohm) have the same value in the LEF and the setRC file, so
only `hb_layer` tells the two sources apart. An M2c via change must edit
both the setRC file (estimates and extraction) and the LEF (which other readers, such as PDNSim, may use).

## Plan (stepwise; each step is its own gate or dry study)

| Step | What | Cost | Needs |
|---|---|---|---|
| M2a (dry, this draft) | Slower top tier on the existing F2F layout: OpenSTA with `set_timing_derate` on upper-tier cells only, factors 1.00 / 1.05 / 1.10 / 1.15, both edges (G4c p10: one edge overstates), vectorless activity. Plus the inter-tier via's sensitivity: net derate on `hb` nets 0.5x / 2x / 10x (a proxy for MIV RC before any re-route) | one ORFS container per state, about 17 s and 0.7 GB each (G4c pre-flight p1-p10) | G4c's `sta_ir.py` state runner, unchanged |
| M2b | Timing-aware partition response: does the flow, re-run with a derated upper Liberty, recover slack (Samal's TA-M3D idea) | one Pin-3D run on Kaggle CPU per factor, about 9,063 s each (S8 ibex) | Upper-tier Liberty scaled per factor; A18 parity is already shown for G1b |
| M2c | MIV geometry: a LEF variant with an MIV cut (pitch and size from a cited M3D source; Mono3D or the PDK-style values in the M3D papers, **to be sourced**), the setRC entry, and the upper tier unmirrored (M1 of the upper tier just above the MIV) | one Pin-3D run per variant on Kaggle | A19 first: read how Pin-3D's partitioning, pin projection and `5_route` use the mirrored layer order before changing it (S4-S7 lessons) |
| M2d | M3D thermal stack in the G2 converter: no bond layer, upper-tier silicon a thin device layer on the bottom BEOL, ILD between; G2's three solvers and G4's margin on it | G2/G4 scale (minutes) | Layer thicknesses and conductivities from a cited M3D source (**to be sourced**) |

## M2a probe design (feasibility, no bars)

- Inputs: G4c's pinned v3 stage (`gates/g3/record/2026-11-23_power_v3/stage`, checked by
  `gates/g4c/dry_probe.py::verify_stage`), `sta_ir.render(sta_ir.vectorless_activity(), sta_ir.state_body(state))`,
  `sta_ir.docker_runner` (one container per state, so no derate leaks between states).
- States: `df_up` in {1.00, 1.05, 1.10, 1.15} with `df_bot = wf_* = 1`; then `wf_hb` in {0.5, 2, 10} at
  `df_up = 1`. Seven containers.
- Read: WNS, TNS, `period_min` per state (`sta_ir.parse_log`). Controls: the 1.00 state must equal G4c's base
  timing on this stage (G4c pre-flight: TT 25 C `period_min` 1574.83 ps); the upper-only derate must move only
  upper-cell arcs (G4c's C3 check, reused).
- Already seen (G4c pre-flight, `gates/g4c/record/2026-11-25_preflight/p10.log`, summarised in `gates/g4c/draft.md`
  "Derate edges"): a 1.10 derate on upper cells, both edges, gives `period_min` 1724.01 ps; on all cells 1723.48 ps;
  on bottom cells 1610.96 ps. So the critical path runs almost wholly through upper-tier cells, and a slow top tier
  costs nearly its full factor on this layout: against the underated 1574.83 ps (`p10.log` line 7), +149.18 ps or
  +9.5% for a 10% slowdown. M2a adds the 1.05 / 1.15 points and the hb-net
  sensitivity; the result is predictable enough that M2a is a short dry study, not a gate.
- M2a done (27 Nov, `record/2026-11-27_derate_v1/`): +4.79 / +9.57 / +14.36% `period_min` at 1.05 / 1.10 / 1.15
  (cell delay and checks); hb-net factor 0.5 / 2 / 10 moves it -0.03 / +0.14 / +5.26%.
- M2d done (27 Nov, `record/2026-11-27_m2d_v1/`, stack only, F2F power maps): with the sink on the bottom bulk,
  the M3D stack lowers the upper tier's per-watt rise 16% against the flipped F2F stack and raises median s* 7.9%;
  against G2's F2F as built, the hottest-tier peak drops 3.1% and s* rises 0.9%; face-up M3D has median s* +12.3%.
  3D-ICE agrees with the PACT operator within 1.1% on every variant.
- M2b A19 read (27 Nov, G1b r1 logs): synthesis and TritonPart read only the 2D `platforms/asap7` libs
  (`1_1_yosys.log`, `2_tritonpart.log`), so a slower upper Liberty cannot move the partition; it reaches every 3D
  stage from `2_3_floorplan_3d` on (`lib_upper/NLDM/*.upper.lib`), whose `repair_timing` resizes and buffers per
  tier (e.g. `3_5_lg_upper.log`: 403 resized, 117 inserted). M2b therefore measures the post-partition
  optimisation response, not Samal's timing-aware partitioning. Code: `gates/m2/m2b/`.
- What it answers: how much of Samal's 7-18% violation appears on this design without re-partitioning, and whether
  the inter-tier via's RC matters for timing at all (if 10x on hb nets moves WNS by less than 1 ps, MIV RC is a
  routing-pitch question, not a timing one, and M2c's priority drops).

## Lints checked

| Lint | What this design does |
|---|---|
| A19 | Any LEF/layer-order change (M2c) reads how every later Pin-3D stage uses the order first; M2a changes no flow setting |
| A21 | The derate is ours inside OpenSTA: C3-style check that it lands on upper cells only |
| A10 | M2a cost from G4c's measured states; M2b/M2c cost from S8's measured ibex run |
| A18 | Kaggle runs reuse G1b's parity |
| A25 | Every MIV, thickness and slowdown number is cited or marked to be sourced |
| L102/L103 | sta_ir's fixed Tcl order (OpenDB edits before liberty/SDC/SPEF) and the both-edges derate are kept |

## Open

- MIV dimensions: sourced 28 Nov (below). ILD and thin-silicon thicknesses: M2d used Samal et al. (DAC 2014) Table 1.
- Whether M2 is in scope at all after G5 is the owner's call (`goals.md` lists it as an agent task).

## M2c sourcing (28 Nov): MIV values at 7 nm

| Source | Node | MIV diameter | Resistance | Capacitance | Where |
|---|---|---|---|---|---|
| Chang, Acharya, Sinha, Cline, Yeric, Lim, "Power Benefit Study of Monolithic 3D IC at the 7nm Technology Node", ISLPED 2015 | 7 nm (scaled from 45 nm) | 0.025 um | 64 ohm | 0.1 fF | Table IV (45 nm column: 0.1 um, 16 ohm, 0.1 fF) |
| Acharya, Chang, Ku, Panth, Sinha, Cline, Yeric, Lim, "Monolithic 3D IC Design: Power, Performance, and Area Impact at 7nm", ISQED 2016 | 7 nm | 25 nm | 16 ohm | 0.1 fF | PDF page 2 (printed p. 42), Section 3 text |
| Chang, Ku, Sinha, Lim, "Full-chip Monolithic 3D IC Design and Power Performance Analysis with ASAP7 Library", invited paper, IEEE 2017 (ISBN 978-1-5386-3093-8; venue not printed on the page; gtcad.gatech.edu/www/papers/08203891.pdf) | ASAP7 | 50-100 nm (range, intro) | not stated | not stated | p. 1005; the flow duplicates the metal stack for the top tier (p. 1006), it does not mirror it |

The two 7 nm papers from the same group disagree on resistance (64 vs 16 ohm). An M2c variant would cite ISLPED 2015
Table IV (the only table) and report the 16 ohm case as a sensitivity.

What this means for M2c: the kit's `hb_layer` already extracts at 63 ohm per via (SPEF, above), the ISLPED 7 nm MIV
resistance; its capacitance is not set (`setRC_2A6M7M.tcl:20` gives only `-resistance`), against 0.1 fF in both
papers, so equal RC is not shown. M2a found cross-tier net delay second order (2.2 ps at 2x the whole net delay,
`record/2026-11-27_derate_v1`), so keeping the via's RC is a reasonable choice for a first variant, stated as a
choice. What an MIV would change: (1) the cut pitch, 1.0 um for the hybrid bond against tens of nm for an MIV, and
that pitch binds today: all 99 of G1b's ibex DRC markers are `hb_layer` cut spacing (`gates/g1b/record/v1/result.json`,
`drc_by_layer_and_rule`), on 399 vias; (2) the layer order: the ASAP7 M3D flow stacks the top tier face to back
(upper M1 just above the via), where Pin-3D mirrors it face to face. A pitch-only variant (spacing rules only, layer
order kept) is the cheap first step and could clear those 99 markers; that it would is a prediction, not checked. No
source found yet for an MIV pitch at ASAP7 dimensions; a patent range (30-76 nm, US 12388013) is not a design value.

### A19 read (28 Nov): where Pin-3D depends on the cut pitch and the layer order

Paths under `D:/Work/open3d-thermal-ext/pin3d/platforms/asap7_3D/` unless named. G1b runs S8's direct view: the
flow reads the `*_add` copies that `dry/rs/add_layers.py --view direct --config` writes from the kit's `2A6M7M` files
(`lef/asap7_tech_1x_2A6M7M.lef`, `openRoad/make_tracks.2A6M7M.tcl`, `setRC_2A6M7M.tcl`), adds `V1_add`..`M3_add`, and
sets `MAX_ROUTING_LAYER` to `M3_add` (`add_layers.py:94-110`). A variant edits the kit files before that step, or
adds its edits to `add_layers.py`.

| Reader | What it assumes | Pitch-only variant | Face-to-back variant |
|---|---|---|---|
| `lef/asap7_tech_1x_2A6M7M.lef` | cut `hb_layer` `SPACING 0.968` (474-479); via rule `hb_layerArray-0` `SPACING 1.0 BY 1.0` (914-922); `SAMENET hb_layer hb_layer 0.968` (979) | all three spacings | layer order rewritten |
| `scripts_openroad/tier_partition.tcl:59-67` | TritonPart's cut budget = floor(die area / pitch^2 x HB_VIA_DENSITY / CUTS_PER_NET), pitch = `HB_LAYER_WIDTH_UM` + `HB_LAYER_SPACING_UM` (`config.mk:130-132`) | the target grows by about (1.0 / new pitch)^2; on G1b's Ibex it is not binding (gcd: budget 41, no candidate feasible): all 11 sweep candidates are feasible (cuts 329-574 against target 2205, G1b r1 `2_tritonpart.log` STAT lines), and the rule prefers feasible, then the lowest cut, so a larger target keeps the pick (`ub2.5`, cut 329) | same |
| `config.mk` routing range, edited by `add_layers.py` to `M2`..`M3_add` | a contiguous span of the LEF order covering both tiers because the upper stack is mirrored | unchanged | must follow the new order; the upper M1 then sits inside the range, just above the cut |
| `scripts_openroad/detail_route.tcl:40-48` | upper-die pins on the mirrored M1, just outside the GRT range (guide-reload widening) | unchanged | upper pins sit mid-stack; the widening rule no longer fits |
| `scripts_openroad/placement_tier_metrics_policy.tcl:134-145` | a layer is upper if its name ends in `_m`; `hb_layer` is neither | unchanged | new names must keep the `_m` suffix or this tags every upper layer bottom |
| `scripts_openroad/final_util.tcl:170` | inter-tier vias are named `hb_layer_<n>` | unchanged if the via keeps the name | same |
| `config.mk:125-126` (`IO_PLACER_*_UPPER` = `M4_m`/`M3_m`), `openRoad/pdn/*.upper.tcl`, `openRoad/make_tracks.2A6M7M.tcl`, `setRC_2A6M7M.tcl` | upper-tier layer names and order | unchanged (setRC: the cut's RC only if changed) | each rewritten |

The cut has no tracks of its own (`make_tracks.2A6M7M.tcl` lists M7 at 0.064 um and M6_m at 0.048 / 0.064 um, no
`hb_layer`): the router puts a cut where those tracks cross, and the three LEF spacing rules keep cuts apart. So a
pitch-only variant edits those three rules and `HB_LAYER_SPACING_UM` (budget), and its first check is whether the
99 cut-spacing markers go. A face-to-back variant rewrites the tech LEF order and at least seven readers, the kind
of change that took S4-S7 to get right on the mirrored stack.
