# M2n Dry Run: `tpu` unswapped full-route slowdown at `1.00x` and `1.10x` upper-tier derate

Dry run only, no bar ([draft.md](../draft.md) section 4 Q4; owner decision 23 in `goals.md`: decision 19 session 3 of 3
on Kaggle CPU). Measures whether `(P_derate - P_base) > 0` on `tpu` and how large the slowdown is so the owner can
choose the M2n recovery bar (`>= 0.50`, `> 0`, or report-only).

## What it runs

`run_dry.sh`, one Kaggle CPU session (4 threads, S1 build attached, `BUDGET_S=39600` s less `TAR_RESERVE_S=1800` s =
37,800 s net): sources frozen `../probe2/probe_lib.sh` verbatim (verified by SHA-256) and runs Pin-3D's full OpenROAD
3D flow on `tpu` (**unswapped**, full routing `DETAILED_ROUTE_END_ITERATION = 20` -> 21 passes `0..20`, through
`ord-final`) twice in sequence:

1. **Arm `1p00` (`1.00x`):** untouched pinned upper-tier Liberty files (`EXPECT_BEFORE` hashes from M2b/M2g).
2. **Arm `1p10` (`1.10x`):** the five upper-tier Liberty files scaled by `1.10` via `scale_lib.py` (`EXPECT_AFTER`
   hashes from M2b/M2g).

Matched settings to M2g (`gates/m2/m2g/{run_m2g.sh,registration.md:34-42}`): S8 direct view
(`add_layers.py --view direct --config`, checked against S8's `asap7_3D/config.mk` hash `e331a03a...`),
`PIN3D_SPLIT_NET_FLOW=off`, Pin-3D's default `PAR_BAL_ITERATION` (`11`, unset by default), incremental global route
`-allow_congestion` only, and unswapped tier orientation.

Both arms preserve separate logs/reports/evidence under `record/arm_{1p00,1p10}/` and verified atomic results archives
`flow_results_{1p00,1p10}.tgz` (with SHA-256 files inside `record/`, sealed by `record/complete.txt`).

### Archive preservation, scheduler cleanup, and fresh-arm verification

- **Verified archive + fallback:** `save_arm` writes `flow_results_<arm>.tgz` atomically via `.partial`, hashes it into
  `record/flow_results_<arm>.sha256`, and verifies both the SHA-256 and `tar -tzf` before marking the arm saved. If the
  full `results` + `objects` archive fails, it records the failure in `record/archive_failure_<arm>.txt` and attempts a
  smaller timing-only fallback archive containing `6_final.{odb,sdc,spef}` plus the tier Liberty files used by that arm.
  Both attempts share one deadline, `TAR_RESERVE_S - 300` s from the start of `save_arm` (the last 300 s are kept for
  sealing the record); the full attempt leaves 300 s for the fallback, and each `tar` gets half of its share so
  hashing and verification fit in the other half.
  `run_dry.sh` **never clears Arm 1's working tree without a verified Arm 1 archive** (refusing and skipping Arm 2 with
  `skipped_arm1_archive_failed` instead).
- **Scheduler state cleanup:** before scaling upper libs or launching Arm 2's watchdog, `clear_arm_workspace` removes
  Arm 1's working outputs (`logs/`, `reports/`, `results/`, `objects/`, `run_logs/asap7_3D/ord/run/tpu_run.log`) **and**
  Pin-3D's `run_experiments.py` scheduler state (`run_logs/status/ord__asap7_3D__tpu.json` and
  `run_logs/dispatch/ord/asap7_3D/tpu`), verifying every path is gone (`cleanup_failed` otherwise) so `run_experiments.py`
  cannot see Arm 1's `ok` status and skip Arm 2.
- **Fresh arm-local completion check (`dry_control.py verify-arm-fresh`):** accepts `rc=0` for an arm only if its own
  `5_2_route.log` (containing `DRT-0198`), `6_report.log`, `final_summary.txt`, and `6_final.{odb,sdc,spef}` all exist,
  are non-empty, and have `mtime >= arm_start_epoch` (otherwise overrides `rc=4` with `stale_or_incomplete_outputs`).

### Pin-3D patches (each must match once; logged in `record/probe_patches.txt`)

| Patch | File:line (Pin-3D `51a19d6f`) | Why |
|---|---|---|
| TritonPart under `TIME_CMD` (`probe_lib.sh`) | `Makefile:325` | logs `Elapsed` and `Peak` like every other stage |
| `pdn_only_{upper,bottom}.tcl`: failed `pdngen` exits 1; source `probe1_pdn_check.tcl` (`probe_lib.sh`) | `scripts_openroad/pdn_only_upper.tcl:41,47`, `pdn_only_bottom.tcl:40,42` | fail fast on PDN error; record master-suffix-only tier counts and power checks |
| Incremental GRT `-allow_congestion` | `scripts_openroad/global_route.tcl:177` | matches M2g/M2j/Probe 2: repair-stage congestion warns (`GRT-0115`) instead of aborting (`GRT-0116`); initial `global_route` (`215-218`) stays without `-allow_congestion` |

Not patched (verified before Arm 1): `test/openroad/ORD_3D_NEW_FLOW.sh` (runs through `ord-final`),
`designs/asap7_3D/tpu/config.mk:22` (`DETAILED_ROUTE_END_ITERATION = 20`, 21 passes), and
`scripts_openroad/generate_3d_views.tcl:897` (unswapped `choose_partition_orientation`).

## Stop rule and Arm 2 budget gate

- **Per-arm DRT watchdog (`dry_control.py watch`, importing frozen `../probe2/drt_watchdog.py`):** reuses
  `drt_watchdog.py`'s log parsing, progress-timestamp anchoring, `DRT-0198` guard, timestamped RAM logging
  (`record/watchdog_memory_{1p00,1p10}.log`), and signaling, enforcing decision 22's **28 GiB** (`28,672 MiB`) RAM cap
  and a **dry-specific 21-pass DRT projection** (never stopping on DRC marker count):
  - **Pass 0:** compares only pass 0's own projected remaining time (as `drt_watchdog.py`).
  - **Early passes `1..4`:** prices remaining early passes (to pass 4) from their samples as in Probe 2 (waiting until
    `>= 30%` on pass 1 unless active remaining time alone exceeds budget), plus the 16-pass tail (`5..20`) estimated as
    `1.39x` the projected total of passes `0..4` (`1.39` is the worst measured Ibex tail ratio, `m2f-v1-ctl-r1`:
    `3,200 / 2,308 s`).
  - **Tail passes `5..20`:** prices each future tail pass at `max(observed mean of tail passes so far, 1.39 * measured
    total of passes 0..4 / 16)`.
- **Post-run stop classification (`dry_control.py classify-stop`):** wraps `drt_watchdog.classify_post_run_stop` with
  per-arm `case_key=tpu_asap7_3D_<arm>` and adds `final_failed` when `DRT-0198` completed but `ord-final` failed.
- **Arm 2 budget gate (`dry_control.py check-arm2-budget`):** admits Arm 2 (`1p10`) if Arm 1 completed cleanly (`rc=0`,
  no stop reason) and `remaining_budget_s >= max(600, ceil(arm1_wall_s * 1.0))` (`1.0x` threshold, recording the
  estimate and margin; the live watchdog and session deadline handle overruns). Otherwise writes
  `record/stop_reason_1p10.txt` (`skipped_budget` or `skipped_arm1_failed`), appends `tpu_asap7_3D_1p10 skipped` to
  `rc.txt`, and exits 0 cleanly so `record/complete.txt` seals Arm 1's record.

## What `summarize.py` reports

Default offline mode prints warnings, stop/skip details, and four Markdown sections:

### Arm Summary table

| Column | Source |
|---|---|
| `arm`, `derate`, `rc`, `wall_s` | `1p00`/`1p10`, `rc.txt`, `steps.log` |
| `flow_completed`, `drt_complete`, `final_complete` | `tpu_run.log` completion marker, `DRT-0198`, complete `6_report.log` + `final_summary.txt` |
| `stop_reason` | `record/stop_reason_<arm>.txt` (`ram_cap`, `projected_time`, `session_deadline`, `killed`, `initial_grt_failed`, `post_grt_failed`, `pre_drt_failed`, `drt_failed`, `final_failed`, `stale_or_incomplete_outputs`, `cleanup_failed`, `skipped_budget`, `skipped_arm1_failed`, `skipped_arm1_archive_failed`, or `none`) |
| `machine_sampled_peak_MiB` | max over `memory.log` and `watchdog_memory_<arm>.log` within that arm's recorded start/end window |
| `die_um`, `cut`, `area_ratio`, `std_cells_up_bot`, `cross_tier_nets_pdn`, `pg_check` | 3D floorplan, TritonPart, master-suffix-only PDN check |
| `frontend_pdn_s`, `placement_s`, `cts_s`, `grt_s`, `drt_s`, `final_s` | Pin-3D `Elapsed:` stage totals grouped by phase |
| `grt_usage_pct`, `grt_overflow_H_V_tot` | `[INFO GRT-0096]` `Total` row in `5_1_grt.log` |
| `drt_iters_done`, `drt_last_markers`, `drt_log_peak_MB` | completed DRT passes (`0..20`), latest `DRT-0199` violation count, peak RSS MB from `DRT-0267` |
| `drc_total`, `drc_hb_nonhb` | `final_summary.txt` `DRC Violations` and `5_route_drc.rpt` split into `hb_layer / non_hb_layer` |
| `ff_period_min_ps`, `ff_wns_ps`, `ff_tns_ps`, `ff_fep`, `bond_vias`, `cross_tier_all`, `wirelength_um` | FF flow signoff from `6_report.log` and `final_summary.txt` |
| `partial_logs` | any stage left as `<log>.tmp` |

### Slowdown Comparison table

Always reports FF flow signoff (`6_report.log` `1.10x` vs `1.00x`). With `--measure-tt OUT_DIR` (local Docker, same
pinned ORFS image and 10 verified TT 25 C ASAP7 RVT libs as M2b/M2g via `gates/g4c/sta_ir.py`, vectorless),
`measure_tt_periods` first verifies `record/complete.txt` (every sealed file's SHA-256), each arm's sealed
`flow_results_<arm>.sha256` against `flow_results_<arm>.tgz`, and clean arm completion (`rc=0`, `DRT-0198`,
`final_complete`, no `stop_reason`). Any single verified completed arm is still measured and reported; cross-arm deltas
are published only when both arms pass verification:

- **TT 25 C fixed-layout (M2a-style):** `1p00` layout at `df_up=1.10` minus `1p00` layout at `df_up=1.00` (`P_base`).
- **TT 25 C unswapped re-run (M2f-control-style):** `1p10` layout at `df_up=1.10` minus `P_base`.
- **TT 25 C layout shift at nominal:** `1p10` layout at `df_up=1.00` minus `P_base` (note: this mixes library-driven
  optimization differences and layout perturbation effects, not pure seed noise).

Also checks `partition_inputs.sha256` equality (`2_2_floorplan_io.v` and `partition.txt`) between both arms and prints
per-arm Stages and DRT Iterations tables.

## Session wall-time estimate and noise floor

From Probe 2 on the slower Kaggle CPU (`Intel Xeon @ 2.20 GHz`, `gates/m2/record/2026-12-03_m2n_probe2_v1`):

- **Setup (once):** 922 s (~15 min; typical 13–25 min), leaving ~36,850 s (~10.2 h) of the 37,800 s net budget.
- **Pre-DRT per flow:** 3,423 s with `PAR_BAL_ITERATION=2`, or ~4,220 s with default `PAR_BAL_ITERATION=11`
  (`2_tritonpart` 177 s -> ~970 s; placement 802 s, CTS 202 s, GRT 1,963 s).
- **Full DRT (`0..20`) per flow:** passes `0..4` took 2,953 s (833/730/683/445/188 s, 17,634 -> 101 markers). Across
  Ibex full-route records, passes `5..20` take `0.88x–0.98x` of passes `0..4` on M2h/M2g (1,989–2,075 s vs
  2,120–2,263 s) and `1.39x` on M2f-control (3,200 s vs 2,308 s, stubborn-tile tail). Scaling `tpu` (which ends pass 4
  with fewer markers, 101 vs Ibex's 315–368) gives ~1,400–4,000 s for passes `5..20`, i.e. **~4,350–6,950 s** full DRT.
- **`ord-final` per flow:** ~90–150 s (Ibex M2g took 42 s).
- **Two flows (`1p00` + `1p10`) total:** **~18,350–23,550 s (5.1–6.5 h, central ~5.8 h)** on Xeon (~35% faster on AMD
  EPYC 7B12), leaving ~3.9–5.4 h headroom inside 10.5 h net.
- **Third flow and noise floor:** A third flow pushes the Xeon total to **~7.5–9.7 h** (borderline under a
  stubborn-tile tail). Repeating `1.00x` at the same seed measures zero flow noise on Ibex: in G1 (`gates/g1/README.md`)
  and G1b (`gates/g1b/README.md`), Ibex reproduced all 10 metrics with spread 0 and byte-identical `6_final.{odb,def,v}`
  across three fresh mixed-CPU sessions. **`tpu` seed noise is unmeasured by this run** (both arms use Pin-3D's default
  seed); Ibex's M2h seed spread (`gates/m2/record/2026-11-30_m2h_v1/README.md`: `improve_placement -random_seed 2` moved
  Ibex by `+2.07 ps` at `df_up=1.10` and `-9.07 ps` at `df_up=1.00`) is **external context only**, not a `tpu` noise
  measurement. Likewise, the `1.10x` re-run layout shift (`1p10@1.00` vs `1p00@1.00`) **mixes library-driven
  optimization differences and layout effects**, so it is not a pure seed-noise floor.

## Commands

    python -B gates/m2/m2n/dry/make_notebook.py gates/m2/m2n/dry/runs/kernels m2n-dry-v1-r1
    export KAGGLE_API_TOKEN="$(tr -d '\r\n' < ~/.kaggle/access_token)"; export WSLENV=KAGGLE_API_TOKEN
    MSYS_NO_PATHCONV=1 wsl -e bash -lc '~/kgl/bin/kaggle kernels push -p /mnt/d/Work/open3d-thermal/gates/m2/m2n/dry/runs/kernels/open3d-m2n-dry-v1-r1'
    # when COMPLETE:
    MSYS_NO_PATHCONV=1 wsl -e bash -lc '~/kgl/bin/kaggle kernels output rajulkabir/open3d-m2n-dry-v1-r1 -p /mnt/d/Work/open3d-thermal/gates/m2/m2n/dry/runs/m2n-dry-v1-r1'
    python -B gates/m2/m2n/dry/summarize.py gates/m2/m2n/dry/runs/m2n-dry-v1-r1
    # local TT 25 C period measurement (same G4c state runner as M2g, requires Docker):
    python -B gates/m2/m2n/dry/summarize.py gates/m2/m2n/dry/runs/m2n-dry-v1-r1 --measure-tt gates/m2/m2n/dry/runs/tt-v1

    python -B -m pytest gates/m2/m2n/dry

## Unclocked flops (tpu-unclocked-flops, 12 Dec 2026)

Pin-3D's tpu layouts leave flops with no clock net: 13 in `stage_1p00`, 27 in `stage_1p10`, 25 in the gated
`stage_1p10s` (Ibex's G3, M2g and M2j layouts: none). The CTS step drops them: in the 1.00x arm's archived layouts
(`flow_results_1p00.tgz`) `2_2_floorplan_io.odb` has none, CTS reports all 3,895 flops as sinks (`4_0_cts.log`,
`clock_tree_synthesis -sink_clustering_enable -repair_clock_nets`), and its output `4_0_cts.odb` has the 13, which
every later layout keeps.
`reclock.py` reruns each TT state with every such flop joined to its nearest same-tier flop's clock net:

| State | Flops joined | Min period (ps), recorded = joined | WNS (ps), recorded = joined | TNS change |
|---|---|---|---|---|
| `stage_1p00`, df 1.00 / 1.10 | 13 | 1049.24 / 1152.76 | -269.24 / -372.76 | +0.72% / +0.73% |
| `stage_1p10`, df 1.00 / 1.10 | 27 | 1040.50 / 1142.58 | -260.50 / -362.58 | +1.32% / +1.38% |
| gated `stage_1p10s`, df 1.00 / 1.10 | 25 | 1032.53 / 1133.79 | -252.53 / -353.79 | +1.06% / +1.00% |

Source: `record/2026-12-12_reclock/reclock.json`. The periods behind M2n's verdict and a12's and rq6's tpu periods
do not move; the bound omits the joined pins' wire parasitics. Run: `python -B gates/m2/m2n/dry/reclock.py
gates/m2/m2n/dry/runs/tt-v2 <out>` (and `gates/m2/m2n/gated/runs/eval-v1`), about 1 min per state.
