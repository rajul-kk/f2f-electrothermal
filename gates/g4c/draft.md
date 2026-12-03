# G4c draft: per-tier timing, static IR drop, and coupled power-temperature-IR fixed point

Written 24 Nov 2026. Status: **DRAFT (no runs executed); owner answered the open questions 24 Nov (see the end)**. Bars are fixed in a registration after the dry pre-flight probe. Any dry probe built from this draft must read only G3's dry (train) units (`v3-tt`: `default`, `crc32/w000-w003`, `idle/w000-w003`), never the sealed `v4` test windows.

## Question

G4 computed the steady-state per-tier temperature fixed point `T*` and runaway margin `s*` on the two-tier Pin-3D Ibex stack at fixed supply voltage `V_dd = 0.70 V` and fixed `25 °C` timing. G4c asks three concrete questions on that same folded layout:

1. **Per-tier timing at G4 `T*`:** When bottom-tier cells/wires and upper-tier cells/wires are evaluated at their respective G4 temperatures (`T_bot*`, `T_up*`), how much do worst negative slack (`WNS`), total negative slack (`TNS`), and minimum clock period (`period_min` / `f_max`) shift relative to the `25 °C` TT baseline?
2. **Per-tier static IR drop at G4 `T*`:** With temperature-scaled interconnect resistance `rho(T)` applied separately to bottom and upper PDN metal stacks, what are the static IR drops (`IR_avg`, `IR_max`) on each tier's power grid (`BOT_VDD`/`BOT_VSS` and `TOP_VDD`/`TOP_VSS`)?
3. **Coupled `(P, T, V)` fixed point:** Closing the outer loop `P(T, V) -> T = T_amb + R P -> V = V_dd - IR(P, rho(T)) -> STA timing`, does the coupled fixed point converge cleanly, how much does `IR(T)` perturb `T*` and timing, and (if a scaled-current / timing-wall control is included by owner decision) does the stack hit a timing wall (`WNS = 0`) before thermal runaway (`rho = 1`)?

Precedents: `gates/g4/draft.md` (two-tier thermal loop and pinned inputs) and FYP `gates/stretch_tir/README.md` (goal 14: `derate_probe.py` BSIM-CMG FO4 delay derating, `rho(T)` metal scaling, and `sta_ir.tcl` OpenSTA + PDNSim in the ORFS image).

## Pinned Inputs (Dry Run Only)

All dry-probe inputs come from existing verified records; **G3 `v4` sealed test windows are strictly excluded** from the dry probe.

| Input | Pinned path | Hash / identity | Scope |
|---|---|---|---|
| Folded 3D layout | `gates/g1/runs/g1-v1-r1/flow_results.tgz` (`results/asap7_3D/ibex/openroad/6_final.{odb,def,v,sdc,spef}`) | `archive_sha256 = afa5157fb45e0c80...2bb0aee08` (`gates/g3/record/2026-11-23_power_v3/power_manifest.json`) | `ibex_core`, die `52.323 × 52.323 µm`, `22,226` components, `core_clock = 1200 ps` (`833.3 MHz`) |
| ORFS container | `openroad/orfs@sha256:55266bc72fd67238407fa0c60da5a7f83c25ea14123829df769437d0dd0649ed` | Pinned in `power_manifest.json` | OpenROAD / OpenSTA / PDNSim |
| Tier Liberties (`tierlib_v1`) | 10 TT `25 °C / 0.70 V` `.bottom.lib` and `.upper.lib` files (`gates/g4/tierlib.py`, `gates/g3/power.py`) | All 10 SHAs pinned in `power_manifest.json` (`liberty_sha256`) | Same TT corner as G3 `v3-tt` and G4 |
| Dry power windows (`v3-tt`) | `gates/g3/record/2026-11-23_power_v3/` (`default`, `crc32/w000-w003`, `idle/w000-w003`, 9 units) | `power_manifest_sha256 = 6c35e75f382090e9...23b672e` | **Dry only** (never `v4-tt-test`) |
| Thermal operator `R` | `gates/g4/record/2026-11-22_dry_v1/operators/n16/R.npz` (and `n16v2` optional check) | `R_sha256 = e96fa5bc...` (`G4_DRY_V1_OPERATOR_PINS["n16"]`) | `512 × 512` (`16 × 16` per tier) |
| Leakage curve | `D:/Work/FYP-search/fyp/opentsense/gates/g92e/record/asap7/result.json` | `g92e_result_sha256 = 383d07de2689dbba...a6b15919` | ASAP7 RVT TT `0.70 V` (`0-125 °C`), normalised at `25 °C` |
| G4 dry `v3` per-tier `T*` | `gates/g4/record/2026-11-23_dry_v3/results/*/margin_n16.json` | Nominal `1×` fixed points (table below) | Initial `T^(0)` and single-pass `T*` targets |

### G4 Dry `v3` Per-Tier Fixed-Point Temperatures (`n16`, nominal `1×` leakage)

Every dry unit from `gates/g4/record/2026-11-23_dry_v3/results/*/margin_n16.json` converges (`picard_it = 0`):

| Unit (`v3-tt`) | Ambient (`K`) | `T_bot` mean / peak (`K`) | `T_up` mean / peak (`K`) | `ΔT_tier` mean (`K`) | Stack `s*` |
|---|---:|---:|---:|---:|---:|
| `crc32/w000-w003` (4 win) | `300.00` | `317.24-317.28` / `317.35-317.39` | `314.68-314.72` / `314.72-314.76` | `+2.56` | `557.8-558.6` |
| `crc32/w000-w003` (4 win) | `358.15` | `375.55-375.59` / `375.66-375.70` | `372.97-373.01` / `373.01-373.05` | `+2.58` | `64.38-64.45` |
| `idle/w000, w002` | `300.00` | `317.79-317.88` / `317.89-317.98` | `315.13-315.22` / `315.17-315.26` | `+2.66` | `535.6-536.7` |
| `idle/w001, w003` | `300.00` | `305.40` / `305.45` | `304.78` / `304.79` | `+0.62` | `738.1` |
| `idle/w000, w002` | `358.15` | `376.10-376.20` / `376.20-376.30` | `373.42-373.51` / `373.47-373.56` | `+2.68` | `62.10-62.18` |
| `idle/w001, w003` | `358.15` | `363.67` / `363.73` | `363.04` / `363.06` | `+0.64` | `77.66` |
| `default` (vectorless) | `300.00` | `344.28` / `344.74` | `340.81` / `343.93` | `+3.47` | `244.5` |
| `default` (vectorless) | `358.15` | `402.74` / `403.20` | `399.23` / `402.35` | `+3.51` | `32.50` |

Note: `default` at `358.15 K` exceeds the `398.15 K` (`125 °C`) upper end of the G92e leakage table (`403.20 K`, as noted in `gates/g4/README.md`) and is reported only, never gated for out-of-table extrapolation. All workload windows stay inside `304.8-376.3 K` (`31.6-103.2 °C`).

## Per-Tier OpenSTA / PDNSim Feasibility on the Pin-3D Folded Design

Audited against the G1 r1 logs (`2_6_floorplan_pdn_{bottom,upper}.log`, `6_report.log`), `ibex/openroad/6_final.def` (`SPECIALNETS`), `asap7_3D_config.mk`, and Pin-3D's OpenROAD scripts (`platforms/asap7_3D/openRoad/pdn/grid_strategy-M1-M2-M5-M6.{bottom,upper}.tcl`, `scripts_openroad/final_report.tcl`). Items verified from files vs. items that require live confirmation in the dry probe are separated explicitly below.

### Verified from G1 r1 Record and Pin-3D Scripts

1. **Separate per-tier cell masters and Liberties:** Every standard cell instance uses a tier-tagged master (`*_bottom` or `*_upper`) backed by distinct Liberty files (`*.bottom.lib`, `*.upper.lib`; `2_6_floorplan_pdn_bottom.log:47-49`, `power_manifest.json:6-17`).
2. **Disjoint per-tier metal stacks:** The folded tech LEF (`asap7_tech_1x_2A6M7M_add.lef`, `41` layers, `15` routing layers) assigns `M1-M7` to the bottom tier, `M1_m-M6_m` plus `M2_add-M3_add` to the upper tier, and `hb_layer` (`0.032 µm` width, `1.0 µm` pitch) to face-to-face hybrid bonds (`6_report.log:64,89-106`, `asap7_3D_config.mk:129-132`). `6_final.spef` already exists inside `flow_results.tgz` (`22,856` nets extracted with `OpenRCX`, `6_report.log:76-77`); cross-tier nets total `638` (`UB=374, UIO=17, BIO=246, UBIO=1`, `6_report.log:63`).
3. **Two electrically separate physical PDN grids (`BOT` and `TOP`):** `grid_strategy-M1-M2-M5-M6.{bottom,upper}.tcl` and `ibex/openroad/6_final.def` confirm **4 special nets**:
   - Bottom tier (`BOT` grid): `BOT_VDD`, `BOT_VSS` routed on `M1, M2` (followpins, `0.018 µm` wide, `0.27 µm` pitch), `M3` (`0.234 µm`, `5.4 µm` pitch), and `M6` (`0.288 µm`, `5.4 µm` pitch), with stacked vias through `M4-M5`.
   - Upper tier (`TOP` grid): `TOP_VDD`, `TOP_VSS` routed on `M1_m, M2_m` (followpins), `M3_m`, and `M6_m`, with stacked vias through `M4_m-M5_m`.
   - There are **no** PDN connections bridging `BOT_VDD` to `TOP_VDD` through `hb_layer`; each tier has an independent power-delivery mesh.
4. **CRITICAL DEFECT IN `6_final.def` GLOBAL PG CONNECTIONS (must fix in G4c script before PDNSim):** Verified in
   the G1 r1 log (`gates/g1/runs/g1-v1-r1/record/flow_logs/asap7_3D/ibex/openroad/6_report.log:56,60`): 22,226
   components but only 4 special nets with 712 connections, and `ODB-0378 Global connections are not set up`. The
   cause below (the Pin-3D tcl lines) and the "only split buffers" reading were not re-checked against a local copy
   of the scripts (unverified). In both `grid_strategy-M1-M2-M5-M6.bottom.tcl:38` and `.upper.tcl:38`, `rename_upper_bottom_insts` is commented out, yet lines `45-54` connect power using `-inst_pattern {.*_bottom}` and `-inst_pattern {.*_upper}` (matching instance names, not master names). As a result, `ibex/openroad/6_final.def` `SPECIALNETS` has **only `178` pin connections per net (`712` total, `6_report.log:56`)** — exclusively the `356` `*_SPLITBUF_*_{bottom,upper}` bridge buffers — leaving all ~`21,870` regular logic and filler cells unconnected to `BOT_VDD`/`BOT_VSS`/`TOP_VDD`/`TOP_VSS` (`6_report.log:60`: `WARNING ODB-0378: Global connections are not set up`).
   - **Required G4c fix on load:** After `read_db 6_final.odb`, before `analyze_power_grid`, G4c must clear and rebuild per-tier global PG connections keyed on **master name** (`*_bottom` -> `BOT_VDD`/`BOT_VSS`, `*_upper` -> `TOP_VDD`/`TOP_VSS`, e.g. via `add_global_connection -master` or an OpenDB instance loop over `[$block getInsts]`), run `global_connect`, and assert that connected logic-cell counts match the total placed `*_bottom` and `*_upper` stdcell counts (Control 4).
5. **Pin-3D did not run PDNSim in `6_report.log`:** `final_report.tcl` and `report_metrics.tcl` run timing, wirelength, and power only (`6_report.log` FF corner `0.77 V / 0 °C`: `WNS = -10.93 ps`, `TNS = -162.89 ps`, `period_min = 1210.93 ps`). `asap7_3D_config.mk:185-186` sets legacy single-net defaults (`PWR_NETS_VOLTAGES = "VDD 0.77"`) that do not match the actual `BOT_VDD`/`TOP_VDD` nets or the TT `0.70 V` corner.

### Unverified Until Dry Probe (Must Check First in Pinned ORFS Container)

Mark every item below as an explicit pre-flight check in the dry probe before any full 18-case run:

- **[UNVERIFIED-1] OpenSTA per-tier cell derating syntax:** Whether `set_timing_derate -cell_delay -early/-late $df_bot [get_cells -filter "ref_name =~ *_bottom"]` (or targeting `[get_lib_cells *_bottom]` / `[get_libs *bottom*]`) is accepted and applies cleanly to `*_bottom` vs `*_upper` cells in OpenROAD `55266bc7…`, without overriding `-cell_check` or colliding with global derates.
- **[UNVERIFIED-2] OpenSTA per-net delay derating for intra-tier vs cross-tier nets:** Whether `set_timing_derate -net_delay` accepts separate net collections (`bottom_only`, `upper_only`, and `638` cross-tier `mixed` nets weighted by mean temperature or layer wirelength share), or whether re-extracting / scaling SPEF resistance per tier is cleaner and more exact.
- **[UNVERIFIED-3] OpenDB `$layer setResistance` on mirrored `M*_m` layers and vias:** Following `stretch_tir/sta_ir.tcl`, whether scaling routing and via layer resistance (`M1-M7` + `V1-V6` by `wf_bot`; `M1_m-M6_m`, `M2_add-M3_add` + mirrored vias by `wf_up`) propagates directly into `analyze_power_grid` for both `BOT_VDD` and `TOP_VDD` (verified quantitatively by Control 2).
- **[UNVERIFIED-4] PDNSim `analyze_power_grid` on `TOP_VDD` (`M6_m` mirrored stack) and voltage-source (`-vsrc`) layer selection:** Because the upper tier is mirrored in the folded LEF, automatic bump/vsrc placement in PDNSim may pick the wrong layer (`M1_m` instead of `M6_m`) or fail on a non-monotone via stack. The dry probe must test `set_pdnsim_net_voltage -net BOT_VDD -voltage 0.70` and `TOP_VDD` with explicit `-vsrc` pad files on `M6` (bottom) and `M6_m` (upper), plus `BOT_VSS`/`TOP_VSS` at `0.0 V`, and confirm PDNSim resolves connected current sources for all cells on each tier.
- **[UNVERIFIED-5] `ngspice` availability for `derate_probe.py`:** Confirm whether `derate_probe.py` runs inside the pinned `ngspice` environment used by G92e / `stretch_tir` and pin its image/binary version and BSIM-CMG model SHA256.

### Pre-flight probe results (25 Nov 2026, `record/2026-11-25_preflight/`)

Run on dry unit `crc32/w000` (G3 `v3-tt` stage, VCD sha256 `a7731e2d…` as in G3's receipt), pinned ORFS image
`55266bc7…`. Each probe took 0–17 s with a peak of at most 0.67 GB (`p*.log`, `WALL_S` / `PEAK_BYTES`).

| Item | Result | Evidence |
|---|---|---|
| PG defect (item 4 above) | Confirmed: each PG net holds only 178 iterms. Rebuilding by **master** suffix with an OpenDB loop over POWER/GROUND iterms connects all 11,316 `*_bottom` and 10,910 `*_upper` instances; no instance is left untiered. | `p1.log` `NET`, `COUNTS`, `CONNECTED` |
| [UNVERIFIED-4] PDNSim sources | PDNSim refuses (PSM-0025, no terminals) until each PG net gets a block terminal. One BTerm per net, with pins on that tier's top-layer straps (9 straps on `M6` for BOT, 9 on `M6_m` for TOP), makes `check_power_grid` pass on all four nets and `analyze_power_grid -source_type FULL` run. BUMPS gives the same numbers as FULL. **Modelling assumption:** supply enters each tier at its top PDN metal. | `p3.log`, `p8.log` |
| Order of operations | **All OpenDB edits (PG rebuild, BTerms) must come before `read_liberty`/`read_sdc`/`read_spef`/`read_vcd`.** Adding BTerms after STA has loaded drops the VCD annotation (power 6.08 → 33.4 mW) and, after re-reading the VCD, the SPEF too (5.45 mW). With edits first, power matches G3 exactly. | `p5.log`, `p6.log`, `p7.log`, `p8.log` |
| C1 power | `report_power` total 6.07992010e-3 W = G3 `crc32/w000` `design_total_W`, before and after timing and after all IR runs. PDNSim tier totals 3.81 / 2.27 mW = G3 tier totals. | `p8.log` |
| C4 | Count: 100% of instances on their tier's nets (above). Current: PDNSim per-tier power equals OpenSTA's tier power (it reads the same STA power), so "within 5%" holds by construction. It checks the hookup, not an independent current. | `p1.log`, `p8.log` |
| [UNVERIFIED-3] / C2 | `$layer setResistance` on per-tier layer lists reaches PDNSim within one session (no `-allow_reuse`). `wf_bot = 2`: BOT IR ×2.00002 avg / ×2.00029 max (VDD), TOP ×1.00000. `wf_up = 2`: TOP ×1.99996 / ×1.99843, BOT ×1.00000. Restoring returns the baseline exactly. All inside `2.000 ± 0.002` / `1.000 ± 0.001`. | `checks.txt` (C2 lines) |
| [UNVERIFIED-1] / C3 | `set_timing_derate -cell_delay -late 1.10 [get_cells -filter "ref_name =~ *_upper"]` scales every upper-cell arc on the fixed worst reg-to-reg path by 1.10 (within 1e-4 ps print rounding); wire increments are unchanged. The bottom-cell derate leaves that path's data cells unchanged but moves arrival 1706.36 → 1718.94 ps through the bottom-tier clock tree. `unset_timing_derate` restores the baseline exactly (`reset_timing_derate` does not exist in this build). The worst path is all upper-tier, so the dry script must pick a path crossing both tiers for C3. | `p9.log`, `checks.txt` |
| Derate edges | A tier slowdown must use the same factor on `-early` and `-late`. With a 1.10 derate on bottom cells, `-late` alone gives `period_min` 1624.01 ps (+49.18) and both edges give 1610.96 ps (+36.13). `-late` alone slows the launch clock but not the capture clock, so it overstates the shift by 36%. On upper cells both settings give 1724.01 ps, because the clock tree is mostly on the bottom tier. All cells with both edges: 1723.48 ps. The dry script derates both edges, as goal 14's `sta_ir.tcl` does. | `p10.log` `SLACK` / `period_min` lines |
| [UNVERIFIED-2] | `set_timing_derate -net_delay` accepts a list of net objects, so intra-tier and cross-tier nets can be derated separately. | `p8.log` `DERATE_NETS_OK` |
| [UNVERIFIED-5] | `derate_probe.py` runs in `opentsense:g94b` (`sha256:bc6e5483…`) and reproduces goal 14's `runs/derate.json` byte for byte (sha256 `b988d898…`), 8 s, 58 MiB. Delay rises with T at 0.7 V (INVx1 ×1.083, NAND2x1 ×1.091 at 125 °C), so there is no inversion; B2's sign check will expect slowdown. The (T, V) grid still needs a supply-voltage parameter in the probe. | `derate.log` |
| Hot-leakage share at `T*` | Calculation, not a probe. G3 `crc32/w000` leakage is 2.61 µW of 6.08 mW (0.043%). G92e's TT 0.7 V RVT curve scales it ×2.36 at the 300 K peak (317.4 K) and ×25.6 at the 358.15 K peak (375.7 K), giving about 0.1% and about 1.1% of total power. PDNSim reads OpenSTA's 25 °C power, so it understates hot current by at most about 1.1%. That is about 0.04 mV on the 3.47 mV worst drop, above the 1e-5 V loop tolerance. The dry script therefore scales each tier's IR by its current ratio `(P(T, V)/V) / (P_0/V_nom)`. This is exact for a linear resistive grid under a uniform per-tier scale (C2 shows linearity in R). Spreading the extra leakage uniformly instead of by its own map changes the result by under 1% of 1% of IR. A linearity control (one global activity on every pin with the clock period stretched 2×, which halves every toggle rate exactly) checks the IR scaling in current. | G4 `record/2026-11-23_dry_v3/stage/g3_power/results/crc32/w000/receipt.json` `tier_totals_W`; `margin_n16.json` peaks; `g92e_asap7_result.json` `b.windows.k0.design_leak_W` |
| Linearity perturbation | The first linearity design (propagated vectorless activity, clock period stretched 2×) did not perturb current uniformly. Sequential and clock power halved (×0.5001, ×0.5000) but combinational power fell only ×0.518, so tier power fell ×0.504 (bottom) and ×0.520 (upper) and the IR ratio missed the power ratio by −1.36e-3 and +1.53e-3, outside the 1e-3 bar. With one global activity on every pin, every power group scales ×0.5000–0.5002 (dynamic power ×0.5000; leakage stays) and the IR ratio matches the tier power ratio to −4.3e-6 (bottom) and +3.3e-5 (upper). The control keeps its 1e-3 bar and uses the global activity. | `record/2026-11-25_preflight/linearity.txt` (power groups of the four calls and the output of `lin_ratio.py` in the same directory) |
| C3 restructured | Full-clock-expanded report on the picked cross-tier path (133 rows, 105 NETTIER pins). Bottom-cell derate moves 15 rows, upper-cell 51, bottom-net 3, upper-net 46; worst error against the expected ×1.10 / ×1.00 is 1.4e-4 ps (4-digit print rounding). | `record/2026-11-25_preflight/c3_smoke2.log`, `smoke2b.log` |
| Baseline timing at TT 25 °C | WNS −374.83 ps, TNS −449,280 ps, `period_min` 1574.83 ps (`f_max` 635 MHz) against the 1200 ps clock. Pin-3D signed off at FF (−10.93 ps). Timing bars must use `period_min`/shifts, not "WNS ≥ 0". | `p8.log`, `p9.log` |
| IR scale on `crc32/w000` (25 °C) | Worst static drop 3.47 mV on BOT_VDD and 0.64 mV on TOP_VDD (averages 0.41 / 0.24 mV). With vectorless activity (0.2/0.5) the upper tier reaches 32.7 mV (VDD) / 39.5 mV (VSS) worst-case in a lower-left cluster (x 4–20, y 0–20 µm) on an otherwise uniform 5.4 µm strap grid. Activity, not the grid, sets the hotspot, so the `default` arm will carry far larger IR than the workload windows. | `p3.log`, `checks.txt` (IR lines), `irmap.py` |

### Dry script design (25 Nov 2026, after the pre-flight)

**Files.**
- `sta_ir.py`: renders the Tcl for one state, runs it, and parses the log and the voltage CSVs.
- `coupled.py`: the pure models, `df(T, V)`, `wf(T)`, power at `(T, V)`, the IR current scale, and the outer loop. The loop takes an `evaluate_state` callable, so tests drive it with fakes.
- `dry_probe.py`: the CLI. It checks pins, loops over units, ambients and arms, writes one JSON per case, and writes the summary.

**Orchestration.**
- The orchestrator runs on the host (numpy and OpenTSense, as in G4b's evaluation).
- Each state is one `docker run` of the pinned ORFS image: stateless, about 17 s (design review, 25 Nov).
- Thermal solves use G4's `load_g3_unit_power`, `load_verified_operator`, `load_g92e_rvt_curve` and `runaway.classify` on the n16 mesh.
- **C0 (new, can fail):** at `V = V_nom`, the host fixed point must reproduce G4 dry v3's `margin_n16.json` nominal tier peaks and means within 1e-6 K. This shows the host solve matches the pinned image (A18).

**One state's Tcl, in this order:**
1. Read the DB, rebuild PG by master, add BTerms (all OpenDB edits first, L102).
2. Read liberty, SDC and SPEF, then the VCD (or G3's vectorless 0.2/0.5 settings for `default`).
3. Report annotation and `report_power` (per-call C1 guard).
4. Set layer resistances to `wf`, run `analyze_power_grid` on the four nets to CSVs. Nothing is restored: each state runs in its own container.
5. Apply `set_timing_derate -cell_delay` and `-cell_check` (setup/hold arcs) with `df`, and `-net_delay` with `wf` (intra-tier nets by tier, cross-tier nets at `wf_hb`), each on `-early` and `-late` (both edges, per p10).
6. Report WNS, TNS and `period_min`, then write a positive end marker.

PDNSim runs before the derate so the current it reads cannot depend on the derate.

**Per-call guards (abort the case; validity, not a bar):**
- End marker present; no `ERROR`.
- VCD units: 0 unannotated pins and VCD-annotated pins equal to G3's receipt.
- Total power within 1e-6 relative of G3's `design_total_W.total`.
- Four CSVs with the baseline node counts.

**Loop.**
- `k = 0` solves T at `V_nom`.
- Each state uses tier means for `df(T̄, V)` and `wf(T̄)`, with `wf_hb` at the mean of the two.
- `IR_tier = (mean VDD drop + mean VSS bounce) × s_tier × arm`, where `s_tier = (P_tier(T, V) / V_tier) / (P0_tier / V_nom)` (IR follows current, and current is P/V), `P = Σ dyn·(V/V_nom)² + Σ leak(T_tile)·(V/V_nom)`, and `arm` is 1 or 10.
- Then `V_tier = V_nom − IR_tier`, and T is re-solved with the V-scaled power.
- Stop when `max|ΔT| ≤ 1e-4 K` and `max|ΔV| ≤ 1e-5 V`, with `K_max = 10`.
- `k = 0` is the single pass, recorded separately (A1).
- The worst-node `IR_max` is reported.
- Leakage in `V` is first order (`V/V_nom`), stated as a model choice.
- `df` uses bilinear interpolation in `(T, V)` on the 0.70 V-normalised mean of the INVx1 and NAND2x1 ratios (`derate_tv.json`, sha `7b54fba0…`). Outside the grid it extrapolates linearly from the edge segment and flags `out_of_grid`. *Amended 25 Nov (owner, after dry v1): the table now runs 0–150 °C (`record/2026-11-25_derate_tv150/derate_tv150.json`, sha `3d3ac25a…`); see "Owner decisions (25 Nov 2026, after dry v1)".*
- The 10× arm scales PDN current only; thermal power is unchanged. Whether thermal power should also scale is an owner question.

**Per unit:**
- One 25 °C state (C1 timing baseline; B2's first point).
- Per ambient: the coupled 1× loop and the coupled 10× loop. *Amended 25 Nov: the 10× loop runs only on units with a VCD (`default` runs 1× alone at both ambients); see "Owner decisions (25 Nov 2026, after dry v1)".*
- Two uniform-T bound states at the single-pass `T*` (`T̄_up` on both tiers, `T̄_bot` on both tiers; B3).

**One-off controls on `crc32/w000`:**
- C2: `wf = 2` per tier and on both tiers.
- C3: on a reg-to-reg path whose cells cover both tiers, reported with launch and capture clocks expanded, four states: a both-edge 1.10 cell derate per tier and a both-edge 1.10 net derate per tier. Cell states: every derated-tier cell arc (clock buffers on both sides included) ×1.10 within 1e-3 ps, all other rows unchanged. Net states: data-path wire rows on nets of the derated tier ×1.10, other data-path wires and all cell arcs unchanged (clock-path wires carry no printed tier and are not checked). Each state must move at least one row.
- Linearity: one global activity (0.2, duty 0.5) on every pin at the SDC clock period against the period stretched 2×. Each tier's IR ratio must equal its tier power ratio within 1e-3, and tier power must drop by at least 25% (else the control tested nothing). Node counts are checked as in every call.

**Cost and outputs.**
- About 24 calls per unit. Measured in dry v1: about 5.2 min per VCD unit, 6.3 min for `default`, 47 min for the 9 units plus controls, at 0.64 GB peak container memory.
- One JSON per case, written atomically, holding the settings hash and the input pins. Resume skips a case only when its settings and input pins match.
- `summary.json` carries `complete: true` and `expected_cases`.
- Only `v3-tt` units are accepted; only that unit's VCD is mounted.

**Lints checked.**

| Lint | What the design does |
|---|---|
| A1 | Single pass, bounds and coupled results are separate records. |
| A2 | Input and output inventory is checked against G3 receipts. |
| A4 | Every arm uses the same DB, libraries and activity. |
| A6/A8 | Logic lives in `coupled.py` and `sta_ir.py`; the CLI is thin; nothing runs at module level. |
| A9 | Units come from G4's `G3_POWER_SOURCES`. |
| A10 | Cost from p8/p10. |
| A11/A17 | Detached slot, per-case resume with a settings hash, end marker. |
| A14 | New run directory per attempt. |
| A15 | `derate_probe` 0.70 V output unchanged (`b988d898`). |
| A16 | One case fails alone. |
| A18 | C0. |
| A19 | PDNSim reads 25 °C power, which the s-scale accounts for. |
| A21 | Ours: PG rebuild, BTerms, derate and R scale, each with a control. |
| L5/L67/L72 | End markers. |
| L42 | Atomic writes. |
| L53 | Divergence stop: `T` above the cap or V below 0.5 V aborts. |
| L62 | Guards tested both ways. |
| L66 | Tolerances with reasons. |
| L94 | Non-finite values give INCONCLUSIVE. |
| L98 | One test per bar conjunct, at the evaluator stage. |
| L100 | A missing pin is a failure. |
| L101 | Load by path. |
| L102 | Edit order and per-call guards. |

## Method and Coupled Outer Loop

### 1. Temperature and Voltage Delay/Resistance Models

- **Cell delay factor `df(T, V)`:** Re-use `stretch_tir/derate_probe.py` (`INVx1` and `NAND2x1` FO4 chains in `ngspice` with ASAP7 TT BSIM-CMG models) extended from 1D `(T at 0.70 V)` to a small 2D grid: `T in {0, 25, 50, 75, 100, 125} °C` × `V in {0.63, 0.665, 0.70} V` (0%, 5%, 10% IR drop), normalised so `df(25 °C, 0.70 V) = 1.0000`. Interpolate smoothly (monotone/bilinear or quadratic in `(T, V)`) per tier using tier mean `T_tier` (and report peak-`T_tier` sensitivity as a bound).
  *Amended 25 Nov: the T axis is `{0, 25, 50, 75, 100, 125, 150} °C` (see "Owner decisions (25 Nov 2026, after dry v1)").*
- **Interconnect resistance factor `wf(T)`:** Bulk-Cu linear TCR from `stretch_tir/README.md`: `wf(T) = 1 + 0.0039 * (T - 25 °C)`, applied independently to bottom metal/via layers (`wf(T_bot)`) and upper metal/via layers (`wf(T_up)`), with `hb_layer` at `wf(0.5 * (T_bot + T_up))`. Thin-film size-effect TCR reduction (which would make metal `wf(T)` smaller) is noted as a caveat, matching goal 14.
- **Per-tier activity input to OpenSTA/PDNSim:** Load the exact G3 `v3-tt` VCD / toggle activity (or `default` vectorless `0.2 / 0.5` activity) with the pinned TT `tierlib_v1` Liberties so OpenSTA's per-instance power matches G3 `v3-tt`.

### 2. Outer Coupled `(P, T, V)` Fixed-Point Loop

Given a G3 unit (`dyn_0`, `anchor_0` at `V_nom = 0.70 V, 25 °C`), ambient `T_amb`, and G4's `n16` thermal operator `R`:

1. **Initialize (`k = 0`):** Set `V_bot^(0) = V_up^(0) = V_nom = 0.70 V`, and solve G4's electrothermal fixed point `T^(0) = T_amb + R (P_dyn(V^(0)) + P_leak(T^(0), V^(0)))` (identical to G4 `nominal` `1×` solution). Extract per-tier summaries `T_bot^(0) = mean(T_bot_tiles^(0))`, `T_up^(0) = mean(T_up_tiles^(0))` (and also record peak `T` per tier).
2. **Electro-IR-Timing step (`k -> k+1`):**
   - In OpenROAD (`55266bc7…`), load `6_final.odb`, `6_final.spef`, `6_final.sdc`, `tierlib_v1` TT libs, and the unit's G3 activity; apply the per-tier master-based `global_connect` fix.
   - Apply per-tier cell derates `df(T_bot^(k), V_bot^(k))`, `df(T_up^(k), V_up^(k))` and per-tier wire/PDN resistance scaling `wf(T_bot^(k))`, `wf(T_up^(k))` (scaling per-instance leakage in PDNSim to match `T_tier^(k)` if OpenSTA's `25 °C` TT leakage understates hot leakage — check exact magnitude vs dynamic power first; the leakage share at `375 K` is unverified here; the pre-flight probe measures it).
   - Run OpenSTA (`report_wns`, `report_tns`, `report_clock_min_period`, `report_power`) and PDNSim (`analyze_power_grid` on `BOT_VDD`, `BOT_VSS`, `TOP_VDD`, `TOP_VSS` at `V_nom = 0.70 V` / `0.0 V`) to extract per-tier `IR_avg,tier^(k+1)` (VDD drop + VSS bounce) and `IR_max,tier^(k+1)`, plus `WNS^(k+1)`, `TNS^(k+1)`, `period_min^(k+1)`.
   - Set effective tier supply `V_tier^(k+1) = V_nom - IR_avg,tier^(k+1)` (and record worst-node `V_min,tier = V_nom - IR_max,tier` for a conservative timing-sensitivity bound).
3. **Thermal update:** Update tile power for the new supply `V_tier^(k+1)`: `P_dyn(V_tier) = P_dyn,0 * (V_tier / V_nom)^2` and `P_leak(T, V_tier) = P_leak(T, V_nom) * g_V(V_tier)` (where `g_V` comes from the same ngspice BSIM-CMG sweep or `V_tier / V_nom` first-order; also compute PDN Joule heating residual `P_joule,tier = I_tier * IR_avg,tier` and check whether including `P_joule` shifts `T` by `< 1e-3 K`). Re-solve G4's fixed point `T^(k+1)` via `runaway.classify` to `1e-12 K`.
4. **Convergence criterion:** Stop when **both**:
   - `max_i |T_i^(k+1) - T_i^(k)| <= 1e-4 K` (across all `512` tiles), AND
   - `max_{tier in {bot, up}} |V_tier^(k+1) - V_tier^(k)| <= 1e-5 V` (`0.01 mV`).
   - Hard iteration cap: `K_max = 10` (non-convergence within `K_max` is `INCONCLUSIVE`, not silently truncated).

**Note on expected RVT scale and timing-wall vs runaway-wall:** On the 2D ASAP7 RVT Ibex of FYP goal 14 (window k3), the worst static VDD drop was `1.440 mV` at 25 °C and `1.747 mV` (0.25% of VDD) at the stack peak of 79.77 °C (`stretch_tir/README.md`, result table). On G4's nominal 3D Ibex (`s* = 62-738` for measured activity, G4 dry v3 README), `V`-feedback on `T*` is therefore expected to be small, converging in a few outer iterations (expectation, unverified). That smallness is a real physical finding for nominal RVT, not a bug. If the owner wants to test whether the coupled `(T, V)` loop separates a **timing wall** (`WNS = 0`) from the **runaway wall** (`rho = 1`) in a non-trivial IR regime, an optional **scaled-power-density control arm** (e.g., `10×` current density or LVT leakage scale) can be added as an explicit diagnostic arm without altering the nominal RVT gate.

## Controls (Must Pass Before Interpreting Results)

1. **C1 — `25 °C` TT baseline reproduction:** At `T_bot = T_up = 25 °C`, `df = 1.0`, `wf = 1.0`, `V = 0.70 V`, OpenSTA total and per-tier power must match G3 `v3-tt` within `1e-6` relative error, and timing (`WNS`, `TNS`, `period_min`) must reproduce an un-derated `6_final.odb` + `6_final.spef` + `tierlib_v1` baseline to `0.00 ps`.
2. **C2 — Resistance-doubling and tier-isolation control (goal 14):** At fixed `25 °C` and fixed cell currents:
   - Setting `wf_bot = wf_up = 2.0` scales `IR_max` and `IR_avg` by `2.000 ± 0.002` on **both** `BOT_VDD`/`BOT_VSS` and `TOP_VDD`/`TOP_VSS`.
   - Setting `wf_bot = 2.0, wf_up = 1.0` scales `BOT` IR by `2.000 ± 0.002` while `TOP` IR stays `1.000 ± 0.001` (and symmetrically for `wf_bot = 1.0, wf_up = 2.0`).
3. **C3 — Per-tier timing-derate isolation:** as built (see "Dry script design" and the "C3 restructured" pre-flight row): on a reg-to-reg path whose cells cover both tiers, both-edge 1.10 cell and net derates per tier must move exactly the rows of their tier (×1.10 within 1e-3 ps) and leave every other checked row unchanged.
4. **C4 — PG connection completeness:** After applying the master-based `global_connect` fix on `6_final.odb`, assert that the number of logic instances electrically connected to `BOT_VDD`/`BOT_VSS` + `TOP_VDD`/`TOP_VSS` equals `100%` of placed standard-cell logic instances (not the `356` split buffers present in raw `6_final.def`), and that PDNSim total grid current matches `P_tier / V_nom` within `5%`. As built: PDNSim node rows per net are pinned (BOT 11316, TOP 10910 per net), their VDD sum equals the receipt instance count 22226, and every call checks them.

## Cost Estimate (A10)

Measured precedents on this host (`15.7 GB` RAM, `with_slot.sh`):
- G3 `power_v3` OpenSTA per unit (`6_final.odb` + `6_final.spef` + VCD in `openroad/orfs@sha256:55266bc7…`): `13.2-16.8 s` wall, `0.46-0.55 GiB` peak container RAM (`gates/g3/record/2026-11-23_power_v3/README.md:29`).
- `stretch_tir/sta_ir.tcl` (OpenSTA + PDNSim on 2D Ibex) and `derate_probe.py` (ngspice FO4 sweep): no wall time or
  peak recorded in the goal-14 README (unverified); the pre-flight probe measures both on the folded design (A10).

| Phase | Workload | Projected wall (1 slot, 4 threads) | Projected peak RAM (1.5× L88 margin) |
|---|---|---|---|
| Pre-flight probe | Check `[UNVERIFIED-1..5]` + Controls C1-C4 on `crc32/w000` | `3-6 min` | `< 1.5 GiB` (`2.3 GiB` margined) |
| Dry probe (`v3-tt`) | `9` dry units × `2` ambients × ~`3` outer iters (~`54` OpenROAD calls) | `25-45 min` | `< 1.5 GiB` (`2.3 GiB` margined) |
| Gated run (`v4-tt-test`, later) | `17` units × `2` ambients × ~`3` outer iters (~`102` OpenROAD calls) | `50-85 min` | `< 1.5 GiB` (`2.3 GiB` margined) |

Note: If all `K_max` outer iterations are executed inside a single persistent OpenROAD Tcl process per `(unit, ambient)` (re-scaling `$layer setResistance` and `set_timing_derate` without reloading `6_final.odb`/`6_final.spef`), per-case wall time drops by ~`2-3×`. Verify reset semantics (`reset_timing_derate` and restoring original layer resistances) in the pre-flight probe before using persistent sessions.

## Proposed Bars (Owner Decisions — Not Yet Registered)

All thresholds below are proposals for owner review prior to registration:

- **Validity (INCONCLUSIVE, not FAIL):** All input SHAs verified (`archive_sha256`, `power_manifest_sha256`, 10 `liberty_sha256`, `R_sha256`, `g92e_result_sha256`, `derate_table_sha256`); Controls `C1-C4` all PASS; no unconverged thermal fixed point (`runaway.classify`) and no `NaN`/`Inf` outputs.
- **B1 — Outer-loop convergence (proposed):** Every workload window (`crc32`, `idle` in dry; 16 `v4` test windows in gated) at `300 K` and `358.15 K` converges within `K_max = 10` outer iterations to `max|ΔT| <= 1e-4 K` and `max|ΔV| <= 1e-5 V`.
- **B2 — Monotonic physical response (proposed):** For every window, moving from `25 °C` baseline to `300 K` ambient `T*` to `358.15 K` ambient `T*` strictly increases `period_min` (or degrades `WNS` monotonically; note ASAP7 temperature-inversion check from `derate_probe.py` — **owner decision:** if BSIM-CMG at `0.70 V` shows inverse temperature dependence / ITD where cells get slightly faster at higher `T`, B2 must check agreement with the `derate_probe.py` sign rather than assuming slowdown!) and strictly increases `IR_max` on both tiers due to `wf(T) > 1`.
- **B3 — Per-tier asymmetry observable (proposed):** At `T_bot* > T_up*`, per-tier derating produces a non-zero difference from uniform-`T_up*` and uniform-`T_bot*` single-temperature bounds, bracketed between them (`metric(T_up) <= metric(T_bot, T_up) <= metric(T_bot)` up to sign of `df/dT`, verified on timing and IR).
- **Reported (not gated unless owner adds bars):** `WNS`, `TNS`, `period_min`, `f_max`, `IR_avg`/`IR_max` on `BOT_VDD`, `BOT_VSS`, `TOP_VDD`, `TOP_VSS`, outer-loop `ΔT*` and `ΔWNS` vs uncoupled G4, PDN Joule heat residual `I * IR_avg`, peak-`T` vs mean-`T` sensitivity, and `default` arm (`358.15 K` out-of-table caveat).

## Lints Checked (`architecture-lints.md`)

| Lint | Status / how G4c satisfies it |
|---|---|
| **A1** (every state gets its own code) | The single-pass state (STA/IR at G4 `T*`) and the coupled state (outer loop) are separate functions with separate outputs, not one loop with a mode flag; the single pass is recorded before feedback is turned on, so the two effects are not confounded. |
| **A2** (inventory generated data against an independent source) | Every input (`flow_results.tgz`, `power_manifest.json`, 10 TT libs, `R.npz`, `g92e`, `derate_table`) is SHA-256 verified at runtime and recorded in the run manifest. |
| **A4** (like-for-like comparison) | `25 °C` baseline, uniform-`T` bounds, single-pass `T*`, and coupled `(T, V)` fixed point all run on identical `6_final.odb`, `6_final.spef`, `tierlib_v1`, and G3 VCD activity. |
| **A6/A8** (reusable logic in the package; no logic at module level) | Imports G4's thermal loaders/operator (`gates/g4/dry_loop.py`), OpenTSense `runaway`/`electrothermal`, and adapts `stretch_tir/{derate_probe.py,sta_ir.tcl}` rather than re-implementing solvers. |
| **A9** (one source of truth for shared configuration) | The unit lists come from G4's `G3_POWER_SOURCES` (dry: `v3-tt`; any other unit is refused), the derate table from one pinned `derate.json`, the TCR from one constant. Sealed `v4-tt-test` windows are never read before registration. |
| **A10** (cost before launch) | Per-unit cost projected from measured G3 `power_v3` and `stretch_tir` runs; pre-flight probe measures exact 3D PDNSim time/RAM before launching the full dry sweep. |
| **A11/A17/L42** (detached, atomic, resumable) | Detached via `with_slot.sh`; one JSON per `(unit, ambient)` written via `.tmp` + `os.replace`; `summary.json` written atomically with `complete: true` and `expected_units`; settings checked on resume. |
| **A14** (results are append-only and versioned) | Distinct run directory per attempt (`runs/dry-v1`, etc.); mismatching settings on resume raises an error. |
| **A15** (refactors prove equivalence on real data) | C1 is the equivalence check: the adapted `sta_ir.tcl` at 25 °C, `df = wf = 1` must reproduce G3 v3-tt power and the un-derated timing. Controls C2-C4 have concrete failure modes (raw `6_final.def` PG hookup fails C4; a derate or resistance scale leaking across tiers fails C2/C3). |
| **A21** (name what is ours inside a third-party path; check it against an independent reference) | Ours inside ORFS: the master-based PG reconnect, per-tier derates and layer-resistance scaling. Each is checked by C2-C4. OpenRCX's 3D extraction is the flow's (`final_report.tcl:122`, unverified here) and is not cross-checked by a second extractor; stated as a limit. |
| **A25** (receipt-backed claims) | Every G1/G3/G4 number in this draft cites its exact source file; dry results will cite `summary.json` directly. |
| **L51 / L88** (LF endings, RAM budget) | UTF-8 LF scripts/JSONs; projected `< 1.5 GiB` (`< 2.3 GiB` at `1.5×`) inside host `15.7 GiB`. |

## Open Questions for Owner

1. **PG connection fix:** Approve rebuilding `BOT_VDD`/`BOT_VSS` and `TOP_VDD`/`TOP_VSS` global connections by master suffix (`*_bottom`/`*_upper`) on load of `6_final.odb` in memory (leaving `flow_results.tgz` untouched), rather than re-running G1 PDN?
2. **B2 sign:** goal 14 already measured no temperature inversion at 0.7 V TT (FO4 delay ×1.054 at 79.77 °C,
   ×1.034 at 58.01 °C; `stretch_tir/README.md`, Inputs). Should B2 gate on the sign that `derate_probe.py` measures
   on the extended (T, V) grid (expected: slowdown), or only on `IR(T)` growth and the size of the timing shift?
3. **Mean vs peak tier temperature:** Use per-tier mean `T_tier*` as the primary STA/PDNSim temperature (with peak `T_tier*` reported as a bound), given intra-tier spread on workload windows is only `0.05-0.11 K` (`default` `0.46-3.12 K`)?
4. **Scaled-current / timing-wall arm:** Keep G4c strictly at nominal RVT `1×` power (expecting tiny ~`1-3 mV` IR drop), or add a secondary scaled-current control arm (e.g., `10×` current) to exercise non-trivial `(T, V)` coupling and timing-wall vs runaway-wall ordering?
5. **Bar thresholds:** Confirm `max|ΔT| <= 1e-4 K`, `max|ΔV| <= 1e-5 V`, `K_max = 10`, and control tolerances (`C1: 1e-6` power / `0 ps` timing; `C2: ±0.002` on `×2.000`; `C4: 100%` logic cells, `±5%` current closure).

## Owner decisions (24 Nov 2026)

The owner wrote "do recommended" in the review thread on 24 Nov, accepting the recommended answer to each
question above. These are to be fixed in a registration after the dry pre-flight probe.
1. PG connection: rebuild the `BOT_*`/`TOP_*` global connections by master suffix, in memory, on load of
   `6_final.odb`. `flow_results.tgz` stays untouched and G1's PDN is not re-run. Control C4 checks the hookup.
2. B2: gate on agreement with the timing sign that `derate_probe.py` measures on the extended (T, V) grid, plus
   monotonic `IR(T)` growth on both tiers. Slowdown is not assumed.
3. Temperature: per-tier mean `T_tier*` is primary for STA/PDNSim; peak `T_tier*` is reported as a bound.
4. Add a secondary 10× scaled-current arm to exercise non-trivial (T, V) coupling and the timing-wall vs
   runaway-wall ordering. The nominal 1× arm stays primary.
5. The convergence settings (`max|ΔT| <= 1e-4 K`, `max|ΔV| <= 1e-5 V`, `K_max = 10`) and the C1-C4 tolerances
   stand as drafted.

6. (25 Nov, owner, in chat: "do the same for c") The F44/G4b rule applies to G4c too. A control that does not
   behave as designed makes the verdict INCONCLUSIVE, never PASS or FAIL. This covers C1-C4, which the validity
   rule above already lists, and any can-fail control added at registration. The bars are judged only when every
   control holds.

### Dry run v1 (25 Nov 2026)

Run: `record/2026-11-25_dry_v1` (`run.sh`, `log.txt`, `summary.json`, `controls.json`, `results/`). All 9 v3-tt units, both ambients, 1x and 10x arms; 47 min (03:02-03:49) in one 2 GB slot; container peak 0.64 GB (637173760 bytes, the maximum over 190 calls). `summary.json`: complete, no failures, `controls_ok`, `c0_all_ok`, `c1_all_ok` all true.

| Unit | 300 K x1 period_min (ps) | 300 K x10 | 358.15 K x1 | 358.15 K x10 | iterations (x1 / x10) |
|---|---|---|---|---|---|
| default (vectorless 0.2/0.5) | 1659.61 | 1748.92 | 1746.73 | 1852.02 | 4 / 6 |
| crc32/w000-w003 | 1606.45-1606.53 | 1622.35-1622.53 | 1702.30-1702.38 | 1721.01-1721.19 | 3 / 4-5 |
| idle/w000, w002 | 1607.27, 1607.45 | 1623.35, 1623.74 | 1702.97, 1703.11 | 1721.93, 1722.33 | 3 / 4-5 |
| idle/w001, w003 | 1587.58, 1587.57 | 1594.59 | 1685.60 | 1694.09 | 3 / 4 |

Base (no derate) period_min is 1574.83 ps for every unit (C1). Controls on crc32/w000: C2 ok (all three states), C3 ok (rows moved 15/51/3/46), linearity ok (IR / power ratio deviation -4.3e-6 bottom, +3.3e-5 upper). C0: 0.0 K on every case.

Out of grid: only `default` at 358.15 K. Its bottom-tier mean is 129.59 C at k = 0 and settles at 129.17 C (x1) and 125.78 C (x10); its upper-tier mean is 126.08 C at k = 0 and settles at 125.69 C (x1), and 122.44 C (x10, inside). Both are above the 125 C edge of `derate_tv.json` in places, so `df` there is a linear extrapolation over at most 4.6 K (`results/default/hot.json`, `out_of_grid` per iteration). Every VCD unit stays inside the grid.

Worst-node drop: the loop uses the mean drop and guards only the mean (`V_FLOOR`). The worst-node sums are recorded as a bound and are not physical everywhere. For `default` at 358.15 K the final upper-tier worst-node sum (worst VDD drop + worst VSS bounce, possibly on different nodes) is 104.7 mV at x1 (15% of the 0.7 V supply) and 986.5 mV at x10 (455 + 532 mV), which exceeds the supply. A linear IR model cannot hold there. For comparison, `crc32/w000` at 358.15 K has 8.1 / 1.8 mV (bottom / upper) at x1 and 79.7 / 17.3 mV at x10 (`results/*/hot.json`, `final.ir.*.max_V`). This bears on the 10x arm scope (owner question).

## Owner decisions (25 Nov 2026, after dry v1)

The owner wrote "real activity and extend the table and do your recommendations" in chat on 25 Nov, answering the questions raised by dry v1.

1. **10x arm scope: real activity only.** The 10x arm runs only on units with a VCD. `default` (vectorless 0.2/0.5) runs the 1x arm alone, because at 10x its upper-tier worst VDD drop (455 mV) plus worst VSS bounce (532 mV) is 986.5 mV, more than the 0.7 V supply (`record/2026-11-25_dry_v1/evidence/default_hot_x10_k5.log`, raw TOP worst drops 47.9 / 56.0 mV × current scale 0.950 × 10). The two worst values may sit on different nodes, so no single node is shown past the supply, but a 532 mV ground bounce alone is outside any linear grid model. At 300 K the same sum is 829.5 mV (dry v1 `results/default/nominal.json`, x10 `final.ir.up.max_V`), so `default` drops 10x at both ambients. In code: `dry_probe.arms_for`; `summarize` counts a case with a missing 10x arm, or a 10x arm on `default`, as missing. Each arm records the worst VDD drop and worst VSS bounce per tier separately (`ir_max_V`), so the 10x scope on the VCD units rests on their own numbers (dry v2).
2. **Derate table extended to 150 °C.** `derate_probe.py --temps` (grid mode only; without `--vdd` the output is still goal 14's). Run: `record/2026-11-25_derate_tv150` (`run.sh`, `log.txt`), 65 s, 58 MiB peak, in `opentsense:g94b`. The same run reproduced the goal 14 table (`b988d898…`) and the 0–125 °C table (`7b54fba0…`) byte for byte, and the new table equals the old one at every shared (T, V) node, so values below 125 °C cannot move. The 150 °C points continue the trend (0.7 V: INVx1 1.0832 → 1.0993, NAND2x1 1.0905 → 1.1052). The model card's validity above 125 °C is not checked here: `derate_probe.py` discards ngspice output whenever both delays are measured, so a model-range warning would not show; stated as a limit. The hottest tier mean any `df` call sees in dry v1 is 129.59 °C (`default` at 358.15 K, bounds and k = 0), inside the new edge. This does not bring `default` at 358.15 K inside the G92e leakage table, which still ends at 125 °C (note under the inputs table): `default` stays reported only.
3. **Linearity bars confirmed:** IR ratio equals tier power ratio within `LIN_TOL = 1e-3`, and tier power must drop by at least `LIN_MIN_DROP = 0.25`, with the global-activity perturbation (pre-flight row "Linearity perturbation").
4. **C4 amended: the ±5% current-closure clause is dropped.** PDNSim takes each instance's current from OpenSTA's power on the same activity, so total grid current equals `P_tier / V_nom` by construction and the clause cannot fail. C4 is the pinned node rows per net and their sum against the receipt instance count (as built, above). This changes a tolerance fixed "as drafted" on 24 Nov (decision 5); recommended, applied under "do your recommendations".
5. **IR is a lower bound (limit, not a bar).** Supply enters each tier at ideal top-strap terminals (pre-flight row [UNVERIFIED-4]), with no package, bump or TSV resistance, so every IR number is a lower bound on the real drop. The README states it next to every IR result.
6. **Commit of `derate_probe.py`.** The earlier (T, V) change was queued without loop receipts; the `--temps` change goes through the full loop, and its commit carries both.

### Dry run v2 (25 Nov 2026)

Run: `record/2026-11-25_dry_v2` (`run.sh`, `log.txt`, `summary.json`, `controls.json`, `manifest.json`, cited `results/`). This run uses the 0–150 °C table (`3d3ac25a…`), with 10x on the eight VCD units only. All 9 v3-tt units, both ambients. It took 59 min (10:45–11:44) in one 2 GB slot, and the container peak was 0.64 GB (641843200 bytes, the maximum over 178 calls). `summary.json`: complete, no failures, with `controls_ok`, `c0_all_ok` and `c1_all_ok` all true. An earlier start (10:41) was stopped after one unit, before the `vdd_max_V`/`vss_max_V` split was added, and is not used.

**Free control against dry v1** (`compare_v1_v2.py`, output `compare_v1_v2.txt`). Below 125 °C the new table equals the old one, so a number can change only where a `df` call reaches above 125 °C.
- Every number in every result file equals dry v1, except `default/hot.json`. The worst-node split fields are new, and the 10x arms of `default` are no longer run.
- In `default/hot.json` only the derate state and the timing move (all 48 differing values are `.state.df_*` or `.timing.*` fields; `compare_v1_v2.txt` prints the first four, and the rest were checked against the file). The x1 final `period_min` goes from 1746.73 to 1746.66 ps. The bounds move from 1734.55 to 1734.44 ps (uniform `T_up`) and from 1739.13 to 1738.65 ps (uniform `T_bot`). T, V and IR are unchanged, because PDNSim runs before the derate.
- `out_of_grid` is false on every iteration and every bound.

**Worst nodes on the VCD units at 10x** (`compare_v1_v2.txt` to 0.1 mV; `summary.json` `ir_max_V` breaks the ties, 44.69 / 35.03 mV). The largest worst VDD drop is 44.7 mV (bottom tier, `crc32/w002` at 358.15 K) and the largest worst VSS bounce is 35.0 mV (bottom tier, `idle/w002` at 358.15 K). These are 6.4% and 5.0% of the 0.7 V supply. So the 10x arm stays in a range where a linear grid is a fair model on every real-activity unit.

**Proposed bars on dry v2.** This is not a verdict, because the bars are not registered. Source: `bars_on_dry.py`, output `bars_on_dry_v2.txt`.

| Bar | Result on dry v2 | Notes |
|---|---|---|
| B1 convergence | holds: all 34 loops (17 unit-arms × 2 ambients) converge in 3–5 iterations (`summary.json`) | |
| B2 monotone (`period_min`, worst-node IR on both tiers: 25 °C < 300 K < 358.15 K) | holds on every unit and arm, on the coupled final state and on the single pass (`bars_on_dry_v2.txt`) | the script hard-codes slowdown, which is the sign `derate_probe.py` measured at every V (`derate_tv150` log); registration must pin whether B2 reads the single pass, the final state or both, and take the sign from the pinned table |
| B3 bracket, timing | **fails on all 18 unit-ambients by 0.01–0.04 ps**: the single pass is faster than the uniform-`T_up` bound (for example `crc32/w000` at 358.15 K: 1700.27 against 1700.29 ps; WNS −500.2657 against −500.2929 ps) | the clock tree is mostly on the bottom tier (pre-flight "Derate edges" row). Heating only the bottom tier past `T_up` delays the capture clock more than the launch path, so the bracket's monotonicity premise does not hold for timing. The size is 0.01–0.13% of the single pass's shift from 25 °C. Cause inferred from the pre-flight clock-tree finding; no path was traced on dry v2. Pre-flight support: a both-edge 1.10 bottom-cell derate on the all-upper worst path moves the capture clock 147.5168 → 160.6375 ps and improves slack −374.8321 → −374.2979 ps (`record/2026-11-25_preflight/p10.log` lines 5, 127, 260, 269). Per-case margins: `bars_on_dry_v2.txt` (B3 lines) |
| B3 bracket, IR | the weak bracket (≤) holds and the strict one fails on all 18: each tier's raw IR depends only on that tier's `wf`, so the single pass equals one bound exactly on each tier (`bars_on_dry_v2.txt`, `ir_strict_ok=False`) | B3 as drafted asks for a non-zero difference from both bounds, so per-tier IR fails it by construction; the weak form cannot fail. Either way it tests nothing |

B3 needs an owner decision before registration (see the report of 25 Nov).

## Owner decisions (25–26 Nov 2026, after dry v2)

The owner wrote "go ahead" in chat on 25 Nov, accepting the three recommendations from the dry v2 report. On 26 Nov
the owner chose the single-pass reading of B3. The bars are fixed in [registration.md](registration.md).
1. **B3 becomes "per-tier asymmetry observable".** The bracket is dropped because it fails on timing by construction
   of the clock tree (see the dry v2 table above). B3 is now `|period_min(uniform hotter-tier bound) −
   period_min(1× single pass)| > 0.1 ps`, both at `V_nom`. The coupled final-state gap is reported only, because the
   final state also carries the IR supply drop, while the bounds are at 0.7 V. On dry v2 the single-pass gap is
   1.00–4.85 ps on the workload windows, against 0.05–3.03 ps for the final state.
2. **The per-tier IR equality becomes control C5, which can fail.** Each tier's single-pass raw IR must equal the
   bound at that tier's own temperature and must differ from the other bound. On dry v2 the deviation is exactly 0.0,
   and the other bound differs by at least 2.0e-3.
3. **10× scope on the sealed windows.** A window's 10× arm is reported only, not gated, if its worst VDD drop or
   worst VSS bounce exceeds 70 mV (10% of supply). On dry v2 the maximum over every iteration is 45.5 mV.
   Registration review also routes a 10× arm whose `df` leaves the derate grid to reported only, for the same
   reason.
4. **B2** is gated on both the single pass and the final state, with the delay sign taken from the pinned table.
