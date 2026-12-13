# M2n draft: second design through the Pin-3D and electrothermal chain

Status: gated run done 4 Dec 2026: **FAIL**, recovery 0.094 against 0.50 (`gated/record/2026-12-04_gated-v1-r1/README.md`). Bars set under decision 29's delegation (section 7).
Task: `m2n-second-design` (`goals.md:234-235`).

## Goal and gap closed

Every gated F2F implementation-chain result in this repository (G1–G5, M2a–M2l) rests on one small logic-only core:
`ibex` (`22,226` placed instances in G1b, `21,885` in M2g; `52.323 x 52.323 um`; `0` macros; `gates/g2/draft.md:9-14`,
`gates/m2/record/2026-11-30_m2h_v1/README.md:28`). M2n runs a second design on the pinned toolchain (`ORFS-Research
568eb04d`, bundled OpenROAD `305d3ba2`, `TaiWei-Pin-3D 51a19d6f`, S1 build tarball `b003f6fc...`; `dry/rs/rs_lib.sh:6-11`,
`pin3d/README.md:30-31`) through Pin-3D `asap7_3D` (direct view, M2g orientation swap, M2j `0.200 um` bond pitch) and
the G3 -> G2 -> G4/G4c electrothermal chain.

Split prior-art gaps (`ambitions.md:215-233`, all commercial EDA):
- **RTL-3D** (DAC 2026): timing-driven tier assignment (timing only).
- **Zhu** (GT PhD 2023): thermal-aware memory-macro tier placement and IR/thermal analysis (macro, not stdcell, assignment).
- **Naeim et al.** (imec, JETCAS 2025): coupled electrothermal + IR analysis (with convergence/runaway) on a many-core 3D SoC.

What each M2n candidate actually closes: **`tpu`** closes design breadth beyond one small logic core (non-CPU systolic
array, and feeds ambition 10 / P1), **not** hard-memory behaviour; **`jpeg`** closes neither hard-memory behaviour nor
P1 (stdcell breadth only); only **`swerv_wrapper`** closes the hard-memory/macro gap. Whether a larger standard-cell
design is enough or a macro-bearing result is required is an owner decision (Q1).

## 1. Candidates (`pin3d/designs/asap7_3D/`)

Pinned `TaiWei-Pin-3D 51a19d6f` ships seven `asap7_3D` cases (`pin3d/README.md:40-46`): six stdcell-only (`aes`, `gcd`,
`ibex`, `jpeg`, `picorv32`, `tpu`) and one hard-macro case (`swerv_wrapper`). `gcd` (stdcell datapath) and `picorv32`
(another stdcell RV32 core, `0` macros, no `rules-base.json`) are excluded. `aes` (`0` macros) shares a byte-identical
`rules-base.json` with `ibex` (`sha256 B3BB60E3E722`, stage ceilings `placeopt__design__instance__count__stdcell <= 18,239`,
`finish__design__instance__area <= 26,342`, `rules-base.json:14-16,114-116`); that shared ceiling does **not** show
`aes` is smaller than `ibex` (which placed `22,226` instances in G1b), so `aes` is simply deferred as a non-priority
stdcell case (optional smoke test for `convert.py`). Primary candidates below are **not ordered by size or route cost**
until measured in Probes 1–2; all `rules-base.json` numbers are stage-specific ceilings, not design sizes.

| Candidate | Config (`pin3d/designs/asap7_3D/`) | Scale & stage ceilings (3D unchecked) | Macros & Pin-3D 3D handling | Activity / VCD testbench | Key risks |
|---|---|---|---|---|---|
| **`tpu`** (8x8 int8 systolic tile, LogikBench MIT) | `tpu/{config.mk,config2d.mk,constraint.sdc,import_3d_manifest.json}`; `clk=core_clock` 780 ps (`constraint.sdc:9-11`); `SYNTH_HDL_FRONTEND=slang` (`config2d.mk:8`, `slang.so` in S1, `dry/rs/record/2026-11-18_s1_v2/build.log:28160`) | **0 macros** (`import_3d_manifest.json:5`); no `rules-base.json`. Same RTL in 2D mixed-Vt ASAP7 G100 (`opentsense/gates/g100/record/tpu-800/result.json`): `96,369` inst, `97.45 x 97.45 um`. 3D RVT-only count, die size, and route cost **unchecked** | N/A (stdcells only). Exact S8/M2g/M2j flow path | Can **reuse the stimulus, testbench, and 616-row checker** (`opentsense/opentsense/power/tb/tpu_tb.v:1-32` matches `tpu.sv:35-48`; `W1`/`W2`/`W3`, `opentsense/gates/g72/sim.py:48-75`). G72 used a routed mixed-Vt 2D netlist; 3D RVT smoke test required (§2) | Unmeasured 3D DRT time/RAM vs Kaggle cap; no SRAM macros; regular PE array may split critical paths across tiers; no clock gating (idle = 66% dense, `gates/p1/draft.md:36-38`) |
| **`swerv_wrapper`** (VeeR/SweRV EH1 RV32 core + SRAMs) | `swerv_wrapper/{config.mk,config2d.mk,constraint.sdc,macros.v}`; `clk=core_clock` 1,360 ps (`constraint.sdc:3-5`); `CORE_UTILIZATION=50` 3D / `30` 2D | **28 FakeRAM 2.0 macros**: `8 x fakeram7_2048x39`, `16 x 256x34`, `4 x 64x21` (`swerv_wrapper.sv2v.v:154989-156308`, `macros.v:1-63`; `33,344 um^2` LEF area). `rules-base.json:14-16,98-100` stage ceilings: `placeopt__design__instance__count__stdcell <= 167,763`, `finish__design__instance__area <= 56,249`. Actual 3D count, area, and route cost **unchecked** | Tier block/cover LEFs + libs wired (`config.mk:16-23`, pins on `M4`/`M4_m`); `rtl_macro_placer` per tier (`place_macro_{upper,bottom}.tcl`, `place_macro_util.tcl:8-63`); `generate_3d_views.tcl:480-488` suffix-maps macros. **Gap:** `pin3d_add_macro_grids` commented out in `grid_strategy-M1-M2-M5-M6.{bottom,upper}.tcl:65-76,71-82` | **None exists.** AXI4 IFU/LSU/SB/DMA + JTAG/DMI ports (`swerv_wrapper.sv2v.v:158184-158240`). **All three** shipped `fakeram7_{2048x39,256x34,64x21}.v:42` have an OR-write bug (`mem[a] <= wd \| mem[a]`) + `specify` blocks; `macros.v:14,36,57` tie `ce_in` high (`1'b1`) | Unmeasured DRT time/RAM risk; `DRT-0073` SRAM pin-access blocker seen on `ariane133` (`pin3d/DOC/issue.md:283-305`), **unchecked** here; macro PDN stripes off (floating PG unless enabled & verified); FakeRAM `.lib:386` has flat `128.9 uW` placeholder leakage (no CDL for G92e, no SS `.lib`); heavy AXI4 TB effort |
| **`jpeg`** (`jpeg_encoder`, OpenCores) | `jpeg/{config.mk,config2d.mk,constraint.sdc}`; `clk=clk` 670 ps (`constraint.sdc:3-5`); plain Yosys Verilog | **0 macros**. `rules-base.json:14-16,54-56` stage ceilings: `placeopt__design__instance__count__stdcell <= 69,094`, `finish__design__instance__area <= 106,338` — byte-identical (`sha256 73FE8283044D`) to `nangate45_3D/jpeg/rules-base.json`. Actual ASAP7 3D count, die size, and route cost **unchecked** | N/A (stdcells only). Exact S8/M2g/M2j flow path | **None exists**; streaming interface (`clk, ena, rst, dstrb, din, qnt_val, ...`, `jpeg_encoder.v:55-68`); deterministic 8x8 block TB + golden DCT/RLE checker needed | Unmeasured ASAP7 3D runtime/RAM; new TB + checker needed; closes neither hard-memory behaviour nor P1; clock named `clk` (not `core_clock`) |

**Staging approach:** Run Probe 1 on all three candidates to measure real `asap7_3D` scale and early compatibility
before ordering by size or route cost, then run Probe 2 on each finalist selected under Q1. `tpu` reuses the stimulus,
testbench, and checker and feeds P1 without closing hard memory; `swerv_wrapper` is the only candidate closing hard
memory (requiring an AXI4 TB, macro PG verification, and a macro-model policy under Q2); `jpeg` closes neither.

## 2. Required chain changes, pre-registration smoke tests, and `convert.py` plan

Existing Ibex scripts hardcode design paths, die dimensions, clock names, and single-LEF assumptions:

| Stage | Hardcoded Ibex assumptions (file:line) | Change & pre-registration checks required for a second design |
|---|---|---|
| **G3** (VCD & power) | `dry_adapter.py:22-51,83` (`MEMBER_ROOT=.../ibex/...`, Embench `EXPECTED_RESULTS`, `_SDC_CLOCK` regex `clk_i`); `smoke.py:22,36,218,326` (`ibex_tb_g81b.v`, Verilator harness); `power.py:45-48,62-88` (`ARCHIVE_SHA`, `VCD_SCOPE`, 5 SC libs only) | Parameterize `design`, `member_root`, `clock_port`, `vcd_scope`, TB runner; append `ADDITIONAL_LIBS` when macros exist. **`tpu` pre-registration smoke test:** simulate tier-suffixed 3D netlist with its routed clock, verify the 616 golden rows, OpenSTA VCD annotation, and that every mapped cell is covered by the intended RVT Liberty/leakage models (G72 used mixed-Vt 2D). **`swerv_wrapper` pre-registration smoke test:** overwrite/readback smoke test on **all three** corrected tier `fakeram7` models (fixing the OR-write bug in `2048x39`, `256x34`, `64x21`, with `macros.v` tying `ce_in` high) plus a **checked workload that actually accesses memory** |
| **G2** (stack & maps) | `dry_stack.py:34-46,257-334` (`DIE_UM=52.323`, `PAD_UM=52.352`, `TOTAL_W=0.0213`, square-only `DIEAREA`, `g2_ibex_n*`); `inspect_tiers.py:102-103` (single `--bottom-lef`/`--upper-lef`) | Move into `convert.py` (below): read `DIEAREA` from DEF, snap outward to integer-nm pitch (`pad_um = ceil(die_um / (n*0.001)) * n*0.001`, A22), accept repeatable LEFs (SC + macro), allow non-square dies, check HotSpot's 8,192-unit trace cap (`gates/g2/draft.md:45`) |
| **G4 / G4c** (loop, STA, IR) | `dry_loop.py:30-93` & `tierlib.py:39` (Ibex manifest/inventory pins); `sta_ir.py:20,82-84` (`VCD_SCOPE`, `CLOCK_STRETCH` hardcoded to `core_clock`); `m2i/run_m2i_g4c.py:44-84` (`ANCHORS_25C_PS`, `NODE_COUNTS`, Embench list) | Parameterize clock name (`[all_clocks]` or `--clock`), `VCD_SCOPE`, and design pins. For `swerv_wrapper`, enable `pin3d_add_macro_grids` (M4/M4_m <-> M6/M6_m), **verify physical VDD/VSS connectivity of every macro pin on both tiers**, and fix macro SS-timing + leakage(T) policy (Q2) |
| **M2g / M2j** (flow & eval) | `run_m2g.sh:12,17,97,193-194` & `run_m2j.sh:98,209-210` (`ibex`, 5 SC `UPPER_LIBS`); `m2g/evaluate.py:40-46,125` (Ibex counts `10336`/`8734`, `246`/`264`, anchors `1574.83`/`1725.61`) | Parameterize `CASE_NAME`. Recovery needs **three measured periods** on the new design with **matched pitch, seed, and routing settings** (`-allow_congestion`, `PIN3D_SPLIT_NET_FLOW=off`; `gates/m2/m2g/registration.md:34-42`): unswapped `1.00x` (`P_base`), unswapped `1.10x` (`P_derate`), and swapped `1.10x` (`P_new`), with `(P_derate - P_base) > 0` above a dry-run noise floor; report absolute period change (`P_derate - P_new`) too. Decide `0.200 um` pitch coupling (Q4) and whether upper `fakeram7` `.lib`s scale `1.10x` (Q2) |

### `convert.py` module and CLI plan (`goals.md:127-129`, `ambitions.md:342-343`)

Place reusable logic in one package module (`open3d_thermal/convert.py`, A6/A7/A8) with a thin CLI
(`python -m open3d_thermal.convert`), leaving existing `gates/g2/*` scripts intact as frozen gate records (A14/A24):

- **CLI inputs:** `--archive <flow_results.tgz>` (or `--stage-dir`), `--design <case>`, `--tech-lef <path>`,
  repeatable `--bottom-lef` and `--upper-lef`, `--opentsense-dir <path>`, `--grid <n>` (default `16`),
  `--sublayers <k>` (default `1`), optional `--power-csv <opensta_inst.csv>` (else tagged `PLACEHOLDER` area map),
  optional `--params <stack_params.yaml>`, `--out <dir>`.
- **Wrapped / reused modules (A7/A19):** `gates/g2/inspect_tiers.py` (extended for repeatable LEFs and `BLOCK` vs
  stdcell counts), `gates/g2/dry_stack.py` (generalized over `(die_um, pad_um, design, member_root)` with BEOL heights
  checked against `--tech-lef`), and installed `opentsense.stack.model` / `gates/g93/stacks.py` (read-only import; solver
  quirks stay in `opentsense.stack.to_{3dice,pact,hotspot}`).
- **Atomic outputs to `--out`:** `inventory.json`, `stack.yaml` (SI OpenTSense stack), `power.npz` (per-tier `(n, n)`
  maps + embedded full-lid maps), and `manifest.json` (input SHA-256s, geometry snap, power residual, completion marker).
- **Equivalence check (A15):** `convert.py --design ibex` on G1b r1 must reproduce G2's recorded `tiers.json`,
  `stack.yaml`, and `power.npz` to machine precision (pytest) before any M2n run.

## 3. A10 cost probe plan

Reference Ibex `asap7_3D` Kaggle CPU costs (4 threads, 30 GiB RAM; `BUDGET_S=39600` s minus `TAR_RESERVE_S=1800` s
leaves at most **`37,800` s = 10.5 h before setup**, `dry/rs/rs_lib.sh:17`):

| Reference Ibex run | Flow wall (s) | Process max RSS | Machine peak (MiB) | Source |
|---|---:|---:|---:|---|
| S8 direct view (`ibex`) | 9,063 (DRT 5,403) | 5.01 GB | 25,104 | `dry/rs/record/2026-11-20_s8_v1/NOTE.md:17-20,31` |
| M2g (`m2g-v1-r1`, split off) | 7,442 (part 1,004) | — | 21,712 | `gates/m2/record/2026-11-30_m2g_v1/README.md:92,94`; `m2m/draft.md:137` |
| M2f control (`m2f-v1-ctl-r1`) | 8,822 | — | — | `gates/m2/m2h/registration.md:78` |
| M2h (`m2h-v1-r1`, seed 2) | 8,102 | 4.38 GB | 24,439 | `gates/m2/m2h/runs/m2h-v1-r1/record/{ibex_asap7_3D.time,steps.log}` |
| M2j arm A (`0.200 um` pitch) | 5,853 | 4.42 GB | 16,722 | `gates/m2/m2j/runs/m2j-a-v1-r1/record/{ibex_asap7_3D.time,steps.log}` |

1. **Probe 1 — compatibility and early-failure screen (1 Kaggle CPU session, all 3 candidates):** Probe 1 screens
   compatibility, real scale, and early failure only; it **cannot predict detailed routing time or RAM**. Follow
   Pin-3D's normal stage sequence (`Makefile:534-549`, `DOC/openroad_3d_cooptimization_strategy.md:124-130`):
   `ord-synth`, `ord-preplace` (`ord-floorplan` + `ord-io`), `ord-tier-partition` (`PAR_BAL_ITERATION=2` to time
   TritonPart per point), `ord-pre`, `ord-3d-floorplan`, `ord-3d-io`, and `ord-3d-split-net` with the pinned
   `PIN3D_SPLIT_NET_FLOW=off` setting (macro placement consumes `2_4_floorplan_io` artifacts, `Makefile:543`,
   `DOC/openroad_3d_cooptimization_strategy.md:127`). For `swerv_wrapper`, continue through `ord-place-macro-upper`,
   `ord-place-macro-bottom`, and `ord-3d-pdn-only` under the intended macro-grid configuration (`pin3d_add_macro_grids`
   enabled), and verify **physical VDD/VSS connectivity of every macro pin on both tiers** (`check_power_grid` /
   pin-to-strap check; a PDN command succeeding is not proof). Record post-synth stdcell/macro counts, 3D die size,
   cross-tier net count, stage wall times, process max RSS, and machine peak MiB.
2. **Probe 2 — routing lower bound & dry chain check (per finalist clearing Probe 1):** Run the full-size checkpoint
   through placement, CTS, GRT (`5_1_grt`, verifying pin access / no `DRT-0073`), and **bounded DRT** (e.g.,
   `DETAILED_ROUTE_END_ITERATION=5`) with the intended routing, pitch, and split-off settings. Record **per-iteration
   wall time, DRC marker trend, process max RSS, and machine peak MiB**, and treat these numbers as a **lower bound**
   (no uncalibrated crossing-based projection or fixed RAM multiplier). Note that splitting a run at `5_1_grt` across
   two Kaggle sessions relieves wall time only — it **keeps DRT's full memory need** — and checkpoint restore
   (`5_1_grt.odb`/`.sdc` + hash check) must be **validated before any two-session plan** (session budget and stop rules:
   Q3). Pair Probe 2 with a local fixed-layout swap probe (like `gates/m2/dry/swap_probe.py`) and 1-window local
   G3/G2/G4c dry check (including the §2 smoke tests) before registering bars.

## 4. Proposed bar structure

- **M2g tier-orientation recovery:** `recovery = (P_derate - P_new) / (P_derate - P_base)` from three measured periods
  (unswapped `1.00x`, unswapped `1.10x`, swapped `1.10x`) with matched pitch, seed, and routing settings
  (`gates/m2/m2g/registration.md:34-42`). Require `(P_derate - P_base) > 0` and above a dry-run noise floor; report
  absolute period change (`P_derate - P_new`) too. Bar options: `>= 0.50`, `> 0`, or report-only (Q4).
- **M2j `0.200 um` bond-pitch DRC:** bond option `0 hb_layer DRC markers` (decision 18; non-bond reported) vs `0 total
  DRC markers` vs report-only (Q5).
- **Electrothermal chain (G2 / G3 / G4c):** keep the **integrity checks with their exact denominators and validity
  conditions**; set design-sensitive bars (mesh/sublayers, workload limits, `10x` IR scope thresholds, thermal/timing
  gain targets) **only after a dry run** of the new workload and mesh:
  - **G2** (`gates/g2/registration.md:30-39`): per window, per die, all 3 solver pairs: peak rise diff `<= 1 K` and
    `<= 4%` of 3D-ICE peak rise; die-field RMS diff `<= 2%` of 3D-ICE mean rise; validity requires finite fields,
    **positive reference rises**, control peak check, and bar-can-fail control.
  - **G3** (`gates/g3/registration.md:36-40`): V1–V5: expected checksum/markers; complete scheduled VCDs; `>= 99%` of
    OpenSTA power-relevant pins annotated **per window** with zero unmatched scopes; map tile sum within `0.1%` of
    audited leaf total **per tier and category**; pinned hashes.
  - **G4c** (`gates/g4c/registration.md:92-99,118-120`): validity: no `thermal_*` unconverged thermal fixed point,
    `out_of_grid` false, every tier peak `<= 398.15 K` (G92e leakage table temperature ceiling), uniform delay sign; B1
    convergence (`max|ΔT| <= 1e-4 K`, `max|ΔV| <= 1e-5 V` within `K_MAX=10`), B2 monotone response (`25 C < 300 K <
    358.15 K`), B3 observable per-tier timing asymmetry (`|period_min(bound) - period_min(single pass)| > 0.1 ps` at
    `k=0`, `V_nom`). Runaway margin vs coupled-analysis reporting is Q6.

## 5. Lints checked

Lints checked: A2, A3, A5, A6, A7, A8, A9, A10, A11, A14, A15, A16, A17, A18, A19, A22, A24, A25, A26, A29, A30, A32.

- **A2/A3/A5:** `convert.py` inventories every DEF component against all LEFs, uses one lower-left um / SI boundary, and checks DEF-to-Verilog instance identity (including escaped names and macro suffixes) bijectively across G3/G2/G4c.
- **A6/A7/A8/A9:** reusable logic lives in `open3d_thermal/convert.py` with a thin `main()` CLI, zero Ibex globals, and one source of truth for `StackParams` and per-design pins.
- **A10:** Probe 1 screens compatibility/scale; Probe 2 measures GRT + bounded DRT (s/iter, marker trend, RSS, machine peak) as a lower bound before any full Kaggle session.
- **A11:** Kaggle sessions share `BUDGET_S=39600` minus `TAR_RESERVE_S=1800` (`<= 37,800` s = 10.5 h net before setup, `rs_lib.sh:17`).
- **A14/A15:** frozen Ibex scripts/records stay untouched; `convert.py --design ibex` must match G2's recorded `tiers.json`, `stack.yaml`, and `power.npz` before running on M2n.
- **A16/A17/A18:** one container per G3/G4c unit with hash-checked resume; any two-session `5_1_grt` split keeps DRT's memory need and requires validated checkpoint restore; Kaggle reuses the pinned S1 binary tarball.
- **A19/A22/A24:** tool quirks checked in source (`slang.so`, commented `pin3d_add_macro_grids`, OR-write bug in all three `fakeram7` `.v` files + `ce_in=1'b1` wrappers, `clk` vs `core_clock`, `DRT-0073`); `DIEAREA` snaps once outward to integer-nm pitch; existing `gates/g2/*` imports keep working.
- **A25/A26:** every count/time/RAM cites `file:line`; `rules-base.json` values are labeled as stage-specific ceilings; no unmeasured size/route-cost ordering; Probes 1–2 and §2 smoke tests run before registration.
- **A29/A30/A32:** matched 3-period M2g comparison (`1.00x` unswapped, `1.10x` unswapped, `1.10x` swapped; matched pitch, seed, `-allow_congestion`, `PIN3D_SPLIT_NET_FLOW=off`); inversion stays at `generate_3d_views.tcl:897`; direct-view `asap7_3D` config cited throughout.

## 6. Owner questions

1. **Scope & candidate priority:** Is a larger standard-cell design (`tpu` or `jpeg`) enough for M2n, or is a macro-bearing result (`swerv_wrapper`) required? Confirm running Probe 1 on all three before selecting finalists.
2. **Macro model completeness & policy (if `swerv_wrapper` proceeds):** Does a TT-only, explicitly model-conditional result count if macro SS timing or characterised leakage(T) is unavailable? Approve (i) enabling `pin3d_add_macro_grids` in `grid_strategy-M1-M2-M5-M6.{bottom,upper}.tcl`, (ii) scaling upper `fakeram7` `.lib`s `1.10x` vs leaving unscaled, and (iii) macro leakage(T) policy (scale `128.9 uW` placeholder by G92e RVT curve vs hold constant).
3. **Session budget & Probe 2 stop rules:** Approve the Kaggle run budget (single `10.5 h` net session before setup vs validated two-session `5_1_grt` split still fitting DRT in 30 GiB RAM) and Probe 2 abort rules (max DRT s/iter, peak RAM cutoff, or marker-stagnation stop).
4. **M2g orientation experiment & recovery bar:** Is `0.200 um` bond pitch held fixed during the orientation experiment or tested separately? Once `(P_derate - P_base)` clears the dry-run noise floor, choose the recovery bar: `recovery >= 0.50`, `recovery > 0`, or report-only (gating M2m if global swap is structurally limited).
5. **M2j `0.200 um` bond-pitch DRC bar:** Keep `0 hb_layer DRC markers` (non-bond markers reported), require total DRC cleanliness (`0 total DRC markers`), or make `0.200 um` report-only?
6. **Electrothermal end-state claim (G2 / G3 / G4c):** Alongside keeping the G2/G3/G4c integrity checks (and deferring design-sensitive bars until after a dry run), does M2n require a certified runaway margin, or is a completed coupled electrothermal + IR analysis with deltas reported sufficient?

## 7. Bars and choices set under decision 29's delegation (4 Dec 2026), not by the owner

The owner, asleep for 8 h, delegated the pending bars and choices, each to be recorded (`goals.md` decision 29).
Fixed before any swapped tpu run exists; the dry run's TT periods (`dry/runs/tt-v2`) are the noise check below, not
an input to the bar.

| Question | Choice | Reason |
|---|---|---|
| Q4 recovery bar | `recovery = (P_derate - P_new) / (P_derate - P_base) >= 0.50` PASS, else FAIL; TT 25 C vectorless, G4c's state runner, as M2g | the bar M2g passed on Ibex (1.002); the same number makes the two designs comparable, and 0.50 means the swap wins back at least half of the slow tier's loss |
| Q4 validity | INVALID unless `P_derate - P_base > 18.1 ps` at TT (twice M2h's largest seed shift, 9.07 ps) | the loss must be larger than placement-seed noise for a ratio to mean anything |
| Q4 pitch and settings | the swapped run uses the dry arms' settings unchanged (`dry/run_dry.sh`: bond pitch, seed, `PAR_BAL_ITERATION 11`, `-allow_congestion`); only the orientation changes | matched three-period comparison (A29) |
| Q5 DRC | report-only: hb_layer and total markers of all three runs reported, no bar | M2j's 0-marker bar was a pitch question on Ibex; here the question is timing recovery, and the dry arms already end with 9 and 11 markers |
| Q6 electrothermal end state | a completed coupled electrothermal + IR analysis with deltas reported is enough; no certified runaway margin is required | G4's margins sit hundreds of times above operating power (f2fet margin s* about 558 on crc32/w000, `gates/m3d/runs/dry_v1`), so a margin bar would not discriminate |
| Q1, Q2, Q3 | already settled (decisions 19, 22: tpu, no macros, Kaggle session rules) | |
