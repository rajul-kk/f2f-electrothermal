# M2m draft: library-aware, heat-aware tier assignment drop-in for Pin-3D

Status: draft, 30 Nov 2026 (design only; blocked on M2i trigger). Bars and run count: **TBD (owner)**.

**4 Dec 2026 (decision 30, cones on tpu): dry study done, no gated run** (`dry/record/2026-12-04_dry_v1/README.md`).
Whole fan-in cones are the right unit, but on tpu the near-critical logic is a large share of the design and the
critical capture PEs moved between M2n's two layouts; of the splits tried, the best near tier-area balance (rows 0-3)
recovers 0.164 statically, and the one that recovers fully (rows 0-2) fills the fast die's core with cells (100.06%).
Static on fixed layouts, splits tried only; whether any area-balanced assignment does better is untested.
Prediction: **TBD (registration)**.

## Question

When both tier-speed asymmetry and thermal resistance asymmetry matter — specifically if M2i shows that putting
Ibex's busy critical partition on the bottom tier (far from the heat sink) heats that tier enough to erode M2g's
TT timing recovery (`1.002`, `gates/m2/record/2026-11-30_m2g_v1/result.json`), or when moving to heterogeneous
`asap7_nangate45_3D` where a global tier swap cannot balance area — can a **library-aware, heat-aware
tier-assignment drop-in** that replaces only Pin-3D's partition step (handed to Pin-3D via TritonPart's
`-fixed_file` and `-group_file`, with Pin-3D keeping placement, CTS, routing, and signoff) improve timing at
temperature and peak temperature over both G1b's default orientation and M2g's blind orientation swap?

**Prior art:** Samal, Nayak, Ichihashi, Banna, and Lim (ISLPED 2016; notes in `ambitions.md:165-172`) partitioned
monolithic 3D critical paths off a slower top tier in a commercial flow (Innovus/PrimeTime) and explicitly omitted
thermal and PDN analysis. Pin-3D itself (Pentapati et al., TCAD 43(4), 2024; commercial tools) already
showed heterogeneous tiers need tier-aware placement of critical logic, and timing-aware 3D partitioners exist (TA3D,
MLCAD 2024; RTL-3D, 2024/25), none with a thermal, leakage or IR term (not yet read in full; check before
registration). So the claim is narrow: the heat term and the open, rerunnable hand-off, not tier-aware partitioning
itself. M2m extends the open Pin-3D flow (`51a19d6`) to weigh per-tier library timing and
per-cell thermal resistance together inside a single pre-placement partition handoff.

## Trigger: what M2i must show before M2m runs

M2m does **not** run until M2i (`m2i-ppa-at-temperature` in `tasks.json:361-368`, `ambitions.md:275-278,290-292`)
completes its G3 → G2 → G4c electrothermal-and-SS evaluation of M2g's layout against G1b:

1. **Homogeneous (`asap7_3D`) trigger:** M2i measures M2g's per-tier peak temperature, IR drop, and derated period
   at each tier's temperature (TT and SS corners) against G1b. In G2's SI stack
   (`gates/g2/record/2026-11-22_dry_v2/bundle/n16/stack.yaml:9-11,67-136`), the heat sink sits on top of the
   `upper` die (`50 um` Si, `25 um` TIM, `500 um` Cu lid), while the `bottom` die (`100 um` Si, adiabatic underside)
   sits behind `upper_beol` (`0.6 um`, `k = 2.0 W/m·K`), `hybrid` (`1.0 um`, `k = 0.833 W/m·K`), and `bottom_beol`
   (`0.7 um`). M2g placed the critical, active partition (`10,336` cells) on the `bottom` tier. M2m runs on
   `asap7_3D` if M2i shows that bottom-tier heating (temperature-induced slowdown, leakage feedback, or IR drop)
   gives back a material share of M2g's TT gain (`1574.53 ps` vs M2a's `1725.61 ps`,
   `gates/m2/record/2026-11-30_m2g_v1/README.md:13-16`).
2. **Heterogeneous (`asap7_nangate45_3D`) phase:** Proven on `asap7_3D` first, then extended to
   `asap7_nangate45_3D` where global orientation inversion is impossible (`dry/rs/record/2026-11-18_s3_v1/flow_logs.tgz`
   `2_3d_views.log:38-40`: area balance requires `19,107` ASAP7 upper cells vs `2,028` NanGate45 bottom cells; the
   unswapped orientation gave `28,040.9 um^2` bottom vs `171.0 um^2` upper) and where S3's detailed-routing runtime
   bottleneck must first be resolved (see A10 section below).

## Inputs

All inputs reuse existing pinned Pin-3D / G2 / G3 / G4 artifacts:

| Input | Phase 1 (`asap7_3D`) | Phase 2 (`asap7_nangate45_3D`) | Source / contract |
|---|---|---|---|
| Pre-partition design | `2_2_floorplan_io.{odb,def,v}`, `1_synth.sdc` | Same (Pin-3D's `ord-pre` output) | `scripts_openroad/tier_partition_helpers.tcl:99,109` |
| Tier libraries & LEFs | `SC_LIB_BOTTOM` (unscaled) + `SC_LIB_UPPER` (`1.10x` scaled FF, plus TT/SS for STA) | `SC_LIB_BOTTOM` (NanGate45, `1.40 um` rows) + `SC_LIB_UPPER` (ASAP7, `0.27 um` rows) + `platforms/asap7_nangate45_3D/map.json` | `platforms/asap7_3D/config.mk:62-74`; `platforms/asap7_nangate45_3D/config.mk:30-41,76-78`; `generate_3d_views.tcl:266-317` |
| Per-instance power / activity | G3 workload per-instance switching + internal + leakage power (`gates/g3/record/2026-11-23_power_v4` / `2026-11-26_power_v5`) + G92e leakage(T) (`383d07de...`) | Matched G3 workload power on the heterogeneous netlist | `gates/g4c/registration.md:52,60` |
| Thermal stack model | G2 F2F stack (`gates/g2/record/2026-11-22_dry_v2/bundle/n16/stack.yaml`) & linear response operator `R` (`gates/g4/record/2026-11-22_dry_v1/operators/n16`, `R_sha256` `e96fa5bc...`) | Matched 2-tier stack YAML with NanGate45/ASAP7 layer thicknesses & `R` | `gates/g4c/registration.md:59`; `upper` tier is sink-adjacent, `bottom` tier is buried |

## Cost terms (ponytail: reuse TritonPart, no new placer)

Instead of writing a new 3D placer or custom hypergraph partitioner, M2m computes a lightweight pre-partition
assignment score `J(i, t)` for each cell `i` and tier `t in {bottom, upper}` on the pre-partition design
(`2_2_floorplan_io.odb`), locks only the high-leverage cells/clusters, and hands the remaining cells plus balance
and cut optimization to TritonPart:

1. **Timing sensitivity `Delta_D(i, t)` (library-aware):**
   - Run static timing on `2_2_floorplan_io` using both tiers' libraries (on `asap7_3D`: fast bottom vs `1.10x` slow
     upper; on `asap7_nangate45_3D`: mapped bottom NanGate45 vs upper ASAP7 cell delays via `map.json`).
   - Score each instance by its slack criticality (e.g. path slack within a window of WNS, or arrival-sensitivity
     weighted by `(d_upper(i) - d_bottom(i))`), favouring placing timing-critical cells on the faster tier.
2. **Thermal sensitivity `Delta_T(i, t)` (heat-aware):**
   - Weight each instance's active + temperature-dependent leakage power `P_i` (from the workload map and G92e curve)
     by the tier-to-sink thermal resistance from `R` (the buried `bottom` tier has strictly higher `R_th` to the top
     sink than the sink-adjacent `upper` tier in `stack.yaml:67-136`).
   - Optionally include spatial crowding from coarse `2_2_floorplan_io.def` coordinates so co-located hot cells do
     not stack directly on top of one another on the buried tier.
3. **Cut size and area balance (owned by TritonPart):**
   - Select the top timing-critical / thermal-critical subset (or Pareto-ranked frontier controlled by a single
     trade-off weight `lambda` in `J(i, t) = Delta_D(i, t) + lambda * Delta_T(i, t)`) to lock via `-fixed_file`,
     and bundle tightly coupled critical path cones via `-group_file` so TritonPart cannot split them across tiers.
   - TritonPart's existing timing-aware multilevel partitioner (`triton_part_design -timing_aware_flag true`)
     places all remaining free cells while enforcing `-balance_constraint` / `-base_balance` and minimizing hybrid-bond
     cut count (`scripts_openroad/tier_partition_helpers.tcl:496-502`).
   - On `asap7_nangate45_3D`, `PAR_SCALE_FACTOR` (Mode A `BB_SWEEP`, `tier_partition.tcl:76-80,102-144`) sets the
     target area balance between NanGate45 and ASAP7 cells using `map.json`'s per-tier cell dimensions
     (`map.json:18-19`).

## How the result reaches Pin-3D (A19 tool grammar & A30 orientation guard)

Verified directly in pinned OpenROAD-Research (`305d3ba2ddfd00591924cc586ad408179f566afe`) and Pin-3D (`51a19d6`):

1. **TritonPart CLI flags (`src/par/src/partitionmgr.tcl:395-411,442-458,584-594,708-723`):**
   `triton_part_design` accepts `[-fixed_file fixed_file]` and `[-group_file group_file]` and forwards both to
   `TritonPart::ReadNetlist` (`src/par/src/TritonPart.cpp:372,1204-1206`).
2. **Exact file formats (`src/par/src/TritonPart.cpp:1323-1404`):**
   - `-fixed_file` (`L1324-1348`): one `<inst_name> <partition_id>` per line, where `<partition_id>` is `0` or `1`
     (unlisted vertices stay `-1`, i.e. free).
   - `-group_file` (`L1378-1403`): one stay-together group per line, whitespace-separated `<inst_name>` tokens
     (`instA instB ...`); groups with `size > 1` are coarsened into single vertices (`L1972`).
   - **Mandatory A19 pre-flight guard:** `TritonPart.cpp:1339-1341` and `L1390-1392` execute
     `odb::dbIntProperty::find(block_->findInst(inst_name.c_str()), "vertex_id")->getValue()` **without any null
     check**. A blank line, comment line, top-level port name, or mis-escaped instance name will segfault OpenROAD.
     The M2m generator must emit exact OpenDB `dbInst::getName()` strings only, zero blank/comment lines, and verify
     every name exists in `2_2_floorplan_io.odb` before launching `triton_part_design`.
3. **Pin-3D call-site hook (`scripts_openroad/tier_partition_helpers.tcl:491-503`):**
   `run_triton_part` currently does **not** pass `-fixed_file` or `-group_file`. M2m adds one minimal patch to
   `run_triton_part` forwarding `-fixed_file $::env(PIN3D_FIXED_FILE)` and `-group_file $::env(PIN3D_GROUP_FILE)`
   when those env vars are set and non-empty.
4. **Orientation lock (A30):**
   `scripts_openroad/generate_3d_views.tcl:897` calls `::pin3d::choose_partition_orientation`, which can swap labels
   `0 <-> 1` after TritonPart finishes (by top-level pin count on homogeneous stacks, `L422-461`; by area on
   heterogeneous stacks, `L361-420`). If `choose_partition_orientation` swaps labels behind M2m's back, every fixed
   cell lands on the **wrong** tier. Therefore M2m fixes the label convention (`0 -> bottom`, `1 -> upper`, or
   explicitly disables swapping at `generate_3d_views.tcl:897` by keeping `$part_map` unchanged) and checks the
   realized `_bottom`/`_upper` masters in `2_3_floorplan_3d.v`.

## What stays Pin-3D's

Everything downstream of `2_tritonpart` stays Pin-3D's unchanged:

- 3D view generation (`generate_3d_views.tcl` — including heterogeneous cell/pin remapping from `map.json`,
  `L266-317,898`), 3D floorplan (`floorplan_3d.tcl`), tiered I/O placement (`io_place_3d.tcl`), split-net
  pass-through (`PIN3D_SPLIT_NET_FLOW=off`).
- Per-tier global and detailed placement, including mixed row-height rebuilding via `or_rebuild_rows_for_site`
  (`scripts_openroad/placement_utils.tcl:383-441`: `49` × `1.40 um` NanGate45 bottom rows and `258` × `0.27 um`
  ASAP7 upper rows, verified with `0` row/site/overlap violations in S3 `3_4_lg_bottom.log:73,517-520` and
  `3_5_lg_upper.log:73,1211-1214`).
- Two-die staged CTS (`cts.tcl:50-75`, `cts_post.tcl:50-77` — OpenROAD `305d3ba2` `TritonCTS.cpp` has no native
  3D CTS, so Pin-3D's owner-tier + receive-tier staged flow is kept).
- Global routing (`global_route.tcl` with `-allow_congestion`), detailed routing (`detail_route.tcl`), and
  OpenRCX/OpenSTA signoff (`final_report.tcl`), followed by the G3/G2/G4c electrothermal evaluation chain.

## A10 cost probe (dry run plan)

Before registering any gated M2m run, run a two-step dry cost probe:

1. **Step A (local host, light slot, no Kaggle cost):**
   - Measure wall time and peak RAM of the tier-assignment scorer (`2_2_floorplan_io.odb` + G3 power + G2/G4 `R` →
     `fixed.txt` + `groups.txt`) and of one patched `triton_part_design` sweep on Ibex `asap7_3D`.
   - Measured baseline from `m2g-v1-r1`: `2_tritonpart.log` ran all 11 UB sweep points in `16 min 44 s` (`1,004 s`,
     `19:25:12` to `19:41:56`, `gates/m2/m2g/runs/m2g-v1-r1/flow_logs.tgz` `2_tritonpart.log:22,363`; ~91 s per point).
   - Check sensitivity of cut count, area balance, and estimated timing/peak-T across 3–5 values of the timing/heat
     weight `lambda` and fixed-fraction caps (`5%`, `15%`, `30%`) **without** spending a full P&R session.
2. **Step B (Phase 1 `asap7_3D`, one Kaggle CPU session):**
   - Measured baseline cost: M2g took `7,442 s` (2:04:02 wall), peak machine RAM `21,712 MiB`
     (`gates/m2/record/2026-11-30_m2g_v1/README.md:92,94`); M2f control took `8,822 s` (2:27:02,
     `gates/m2/m2g/registration.md:80`). Fits comfortably inside one 12 h Kaggle CPU session (no GPU quota).
3. **Phase 2 (`asap7_nangate45_3D`) A10 blocker to measure before any gated run:**
   - In S3 (`dry/rs/record/2026-11-18_s3_v1/NOTE.md:17-35`, `steps.log:15,19`), Ibex on `asap7_nangate45_3D` ran
     `35,324 s` (`9 h 48 min 44 s`, killed by the 11 h deadline with `rc=124`) at `26,478 MiB` (`25.86 GiB`) peak
     machine RAM (DRT process peak `8,228 MB`): stages `1_1_yosys`–`5_1_grt` took only `36.1 min`, while DRT
     iterations `0–3` took `8 h 24 min 37 s` (`578` violations after iter 3; `510` at 60% of iter 4).
   - Therefore Phase 2 must first prove DRT convergence within budget (via M2j's bond-pitch fix, fewer initial
     congestion/bond conflicts, or an A17 two-session resume from `5_1_grt`) in a dry slice before registering a
     gated `asap7_nangate45_3D` run.

## Validity checks (INVALID, not FAIL)

Every M2m download must pass M2b v2 / M2f / M2g sealed controls (sealed `complete.txt`, exact runner/sidecar pins,
S8 platform config, scaled/heterogeneous libs, `PIN3D_SPLIT_NET_FLOW=off`, `6_final.v` free of `__SPLITBUF__`),
plus M2m-specific provenance and coverage checks:

1. **Patched partitioner & sealed constraint files:** `record/partition_patch.txt`, `record/fixed_file.txt`, and
   `record/group_file.txt` (when used) are sealed in `complete.txt` and match their registered SHA-256 pins;
   `2_tritonpart.log` (sealed) contains TritonPart's `Fixed file:` / `Group file:` confirmation lines
   (`TritonPart.cpp:2042-2049`).
2. **Orientation provenance (A30):** `record/orientation_patch.txt` (if swapping is disabled) and `2_3d_views.log` /
   `2_4_floorplan_io.log` match the registered label-to-tier convention.
3. **Fixed-cell and group realization with full coverage (L123, L136):** in `2_3_floorplan_3d.v` from
   `flow_results.tgz`, every instance in `fixed_file.txt` is found (`matched == len(fixed_file) > 0`) and carries the
   exact requested `_bottom` or `_upper` master (proving neither TritonPart nor orientation logic dropped or flipped
   the constraints); every group in `group_file.txt` has all members found (`matched == len(members)`) on a single
   tier.
4. **Constraint files actually read:** TritonPart only warns (PAR-21, PAR-23) when it cannot open either
   file and then partitions unconstrained (`TritonPart.cpp:1326-1329,1380-1382`), so any PAR-21 or PAR-23 line is
   INVALID; check 3 catches the same case from the netlist.
5. **No early return after seal verification (L127):** if base download/seal controls fail, stop before reading
   unsealed files; once sealed, run every M2m check independently and report all failures in `problems`.

## Bars, runs, and prediction

- **Pass bar:** **TBD (owner)** — proposed after M2i and the Step A/B dry probe (candidates: recovery on derated
  period at tier temperatures against G1b and/or M2g, plus peak-temperature or runaway-margin improvement without
  regressing DRC).
- **Run plan:** **TBD (owner)** — one or more Kaggle CPU runs plus matched control (reusing M2f's control / M2g's
  layout where the flow differs by the partition step alone, A29).
- **Prediction:** **TBD (registration)**.

## Lints checked

- **A10** (cost probe split into local partition sweep + Phase 1 vs Phase 2 time/RAM budgets, citing `m2g-v1-r1` and
  `2026-11-18_s3_v1` measurements).
- **A17** (two-session resume noted for Phase 2 DRT if needed).
- **A19** (`triton_part_design` `-fixed_file`/`-group_file` grammar, `TritonPart.cpp:1339-1341,1390-1392` null-deref
  guard, `placement_utils.tcl:383-441` row rebuilding, `TritonCTS.cpp` checked).
- **A25** (every quoted timing, cell count, area, iteration, violation, wall-time, and RAM number cites its source
  file).
- **A30** (`generate_3d_views.tcl:897` post-partition orientation swap explicitly handled so fixed cells cannot be
  silently inverted).
- **L123 / L127 / L136** (full coverage check on every fixed/grouped instance in `2_3_floorplan_3d.v`; all post-seal
  validity checks report independently; unsealed runs stop before reading unsealed files).
