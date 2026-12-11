# M2n Probe 2: placement, CTS, GRT and bounded DRT lower bound for `tpu`

Feasibility and routing lower bound only, no bar ([draft.md](../draft.md) section 3 item 2; owner decisions 19 and 22
in `goals.md`: session 2 of at most 3 Kaggle CPU sessions, `tpu` only).

## What it runs

`run_probe2.sh`, one Kaggle CPU session (4 threads, S1 build attached, `BUDGET_S=39600` s less `TAR_RESERVE_S=1800` s =
37,800 s net): sources `probe_lib.sh` (Probe 1's preflight, sealing, patching and PDN-check helpers factored out so
`../probe1/run_probe1.sh` stays byte-identical to its pinned record, with the master-suffix-only tier helper fix;
shipped beside it by `make_notebook.py` and verified by SHA-256). Runs S8's direct view
(`add_layers.py --view direct --config`, checked against S8's `asap7_3D/config.mk` hash), `PIN3D_SPLIT_NET_FLOW=off`,
and `PAR_BAL_ITERATION=2` on `tpu` only, continuing past `ord-3d-pdn-only` through placement, CTS, global route
(`5_1_grt`) and bounded detailed route (`DETAILED_ROUTE_END_ITERATION=4`, iterations `0..4`, the 5 passes of decision 22), then stops before
`ord-final`.

Patches to the Pin-3D tree (each must match once; all logged in `record/probe_patches.txt`):

| Patch | File:line (Pin-3D `51a19d6f`) | Why |
|---|---|---|
| TritonPart under `TIME_CMD` (`probe_lib.sh`) | `Makefile:325` | logs `Elapsed` and `Peak` like every other stage |
| `pdn_only_{upper,bottom}.tcl`: failed `pdngen` exits 1; source `probe1_pdn_check.tcl` (`probe_lib.sh`) | `scripts_openroad/pdn_only_upper.tcl:41,47`, `pdn_only_bottom.tcl:40,42` | fail fast on PDN error; record tier counts (fixed to master suffix only via `probe_tier_of_inst`, never instance name) and power checks |
| Launcher stop marker + `exit 0` after `ord-route` | `test/openroad/ORD_3D_NEW_FLOW.sh:254` | stop after bounded DRT, skipping `ord-final` |
| `DETAILED_ROUTE_END_ITERATION = 20` -> `?= 4` | `designs/asap7_3D/tpu/config.mk:22` | `tpu/config.mk` uses `=`, which would overwrite an env export; with `?=` and `export DETAILED_ROUTE_END_ITERATION=4`, `scripts_openroad/detail_route.tcl:68` passes `-droute_end_iter 4` |
| Incremental GRT `-allow_congestion` | `scripts_openroad/global_route.tcl:177` | matches M2g/M2j (`draft.md:56,102`): repair-stage congestion warns (`GRT-0115`) instead of aborting (`GRT-0116`); initial `global_route` (`global_route.tcl:215-218`) stays without `-allow_congestion` and any failure is recorded as `initial_grt_failed` |

## Owner stop rule (decision 22)

`drt_watchdog.py` polls every 15 s while `tpu` runs (catching `FileNotFoundError` if `5_2_route.log.tmp` is renamed
to `5_2_route.log`), logs timestamped `<epoch> <MiB>` machine RAM samples to `record/watchdog_memory.log`, and stops
only the OpenROAD `detail_route.tcl` process early — **never after `DRT-0198` (`Complete detail routing.`)**, with a
fresh re-read for `DRT-0198` immediately before signaling — if either:

1. **RAM cap:** machine RAM in use (`(MemTotal - MemAvailable) // 1024` from `/proc/meminfo`, same formula as
   `rs_lib.sh:21`) passes **28 GiB** (`> 28,672 MiB`).
2. **Projected time cap:** once the active DRT pass has logged a 10%-step `Completing <pct>%` progress sample (never
   at the start of a pass before its first `Completing` sample): anchors each distinct progress sample to the timestamp
   it was first seen and compares `(first_seen + projected_remaining)` against the fixed session deadline
   (`T0 + 39,600 - 1,800`), refreshing when a new sample arrives (preventing double-counting between samples). During
   pass 0, compares only pass 0's own projected remaining time (`elapsed / (pct / 100) - elapsed`); during pass >= 1,
   prices future passes from `mean(completed_post_pass0 + [active_est])` (waiting until `>= 30%` on pass 1 unless
   `active_rem` alone exceeds the budget). Falls back to the session deadline before the first progress sample.

Never stops on DRC marker count. `drt_watchdog.py` writes `record/stop_reason.txt` (atomically via `.partial` rename)
**only after** re-checking `DRT-0198` and succeeding with `SIGTERM` on a live matching `detail_route.tcl` process; if
signaling fails, it rechecks process and log state instead of quitting. Any unexpected watchdog exit is recorded in
`record/watchdog_exit.txt`. If `tpu` fails without a watchdog stop, `drt_watchdog.py --classify-stop` classifies by
phase (`DRT-0194`, `global_route -congestion_report_file`, and `[INFO GRT-0303]`) and records `session_deadline` (only
when remaining budget corroborates a deadline), `killed` (with rc when terminated with time left), `initial_grt_failed`
(any failure after `global_route -congestion_report_file` before `[INFO GRT-0303]`), `post_grt_failed` (failure after
`[INFO GRT-0303]` before `DRT-0194`, e.g. `estimate_parasitics`), `pre_drt_failed` (failures before initial
`global_route`, e.g. `pin_access`), or `drt_failed` (failure after `DRT-0194`, e.g. unrouted nets or signal crash),
capturing OpenROAD/Tcl errors as well as GNU time `Command terminated by signal N` / `Command exited with non-zero
status N` lines; any post-run RAM is kept only in the detail text and never enters the sampled peak.

`probe_lib.sh` installs the `finish_probe` EXIT trap before `lscpu` and `prepare_toolchain`/`prepare_pin3d`, keeps all
completed stage logs/reports/results (`flow_results.tgz.partial` atomic rename, `record_copy_failed.txt` on copy error),
seals `record/complete.txt`, and returns nonzero if the seal cannot be published. `summarize.py` treats missing
`steps.log`/`rc.txt`/`memory.log` in early-failure records as empty with an explicit warning instead of crashing.

## What it records

`summarize.py` prints three Markdown tables (reusing Probe 1's `summarize.py` and `drt_watchdog.py`):

### Summary table

| Column | Source |
|---|---|
| `design`, `rc`, `wall_s` | `rc.txt`, `steps.log` |
| `reached_route`, `drt_complete` | `[run] Probe 2 stop after ord-route` in `tpu_run.log`; `[INFO DRT-0198] Complete detail routing.` in `5_2_route.log(.tmp)` |
| `stop_reason` | `record/stop_reason.txt` (`ram_cap`, `projected_time`, `session_deadline`, `killed`, `initial_grt_failed`, `post_grt_failed`, `pre_drt_failed`, `drt_failed`, or `none`) |
| `machine_sampled_peak_MiB` | max over `memory.log` and `watchdog_memory.log` samples within `tpu`'s recorded start/end window (excludes pre/post-case samples) |
| `die_um`, `cut`, `area_ratio`, `std_cells_up_bot`, `cross_tier_nets`, `pg_check` | 3D floorplan, TritonPart, and master-suffix-only PDN check |
| `frontend_pdn_s`, `placement_s`, `placement_peak_MiB`, `cts_s`, `cts_peak_MiB`, `grt_s`, `grt_peak_MiB`, `drt_s`, `drt_peak_MiB` | Pin-3D `Elapsed: ... Peak: N KB` lines grouped by phase |
| `grt_usage_pct`, `grt_overflow_H_V_tot`, `grt_cong_warn_err` | `[INFO GRT-0096]` `Total` row and `GRT-0115` / `GRT-0116` count in `5_1_grt.log` |
| `drt_0073` | count of `[ERROR/WARNING DRT-0073]` lines across `5_1_grt.log` and `5_2_route.log` |
| `drt_iters_done`, `drt_last_markers`, `drt_log_peak_MB` | completed DRT iterations (`DRT-0195`..`DRT-0267`), latest `DRT-0199` violation count, peak RSS MB from `DRT-0267` |
| `partial_logs` | any stage left as `<log>.tmp` |

### Stages table & DRT Iterations table

- **Stages:** per-stage `stage`, `group`, `elapsed_s`, `peak_MiB`, `status` (`complete`, `partial`, or `interrupted`
  for `5_2_route.log` whenever `DRT-0198` is absent, regardless of log suffix) for every stage log present (including
  all 8 placement logs `3_*` and both CTS logs `4_0_cts.log`, `4_1_cts_post.log`).
- **DRT Iterations:** per-iteration `iter`, `kind`, `elapsed_s`, `violations`, `memory_MB`, `peak_MB`, `complete` parsed
  from OpenROAD's `[INFO DRT-0195]`, `[INFO DRT-0199]`, `[INFO DRT-0267]` (and 10% progress lines if interrupted).

## Commands

    python -B gates/m2/m2n/probe2/make_notebook.py gates/m2/m2n/probe2/runs/kernels m2n-probe2-v1-r1
    export KAGGLE_API_TOKEN="$(tr -d '\r\n' < ~/.kaggle/access_token)"; export WSLENV=KAGGLE_API_TOKEN
    MSYS_NO_PATHCONV=1 wsl -e bash -lc '~/kgl/bin/kaggle kernels push -p /mnt/d/Work/open3d-thermal/gates/m2/m2n/probe2/runs/kernels/open3d-m2n-probe2-v1-r1'
    # when COMPLETE:
    MSYS_NO_PATHCONV=1 wsl -e bash -lc '~/kgl/bin/kaggle kernels output rajulkabir/open3d-m2n-probe2-v1-r1 -p /mnt/d/Work/open3d-thermal/gates/m2/m2n/probe2/runs/m2n-probe2-v1-r1'
    python -B gates/m2/m2n/probe2/summarize.py gates/m2/m2n/probe2/runs/m2n-probe2-v1-r1

    python -B -m pytest gates/m2/m2n/probe2

Expected session wall time: ~13–25 min setup + 6.5 min frontend/PDN (measured in Probe 1) + ~1–1.7 h placement/CTS/GRT +
~1.2–2.5+ h for DRT iterations `0..4` (~2.5–4.5 h total if routing scales cleanly with `tpu`'s 2.1x Ibex cell count;
bounded by decision 22's RAM and projected-time stop rule inside the 10.5 h net budget).
