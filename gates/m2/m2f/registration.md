# M2f: does M2e's partition win back the slow tier's period without Pin-3D's split buffers?

Protocol dated 29 November 2026. Design [draft.md](draft.md), diagnosis
[../m2e/record/2026-11-29_diag](../m2e/record/2026-11-29_diag/README.md). The bar, 0.50, is the owner's (29 Nov:
"0.50 (Recommended)"), and so is the run plan (29 Nov: "Both runs (Recommended)": the run and its control, two
Kaggle CPU sessions in parallel).

## Question

With the upper tier's cells 1.10 slower and probe v2's 400 critical upper cells on the bottom tier (M2e's partition),
how much of M2a's period loss (1574.83 to 1725.61 ps at TT, `gates/m2/record/2026-11-27_derate_v1/probe.json`) does
Pin-3D's flow win back when its `split_net` stage leaves crossing nets without buffer pairs? M2e, the same flow with
the split buffers, gave recovery -0.476 ([record](../record/2026-11-29_m2e_v1/README.md)).

## The change

`run_m2f.sh` is `run_m2e.sh` (34e89caa) with one flow change, `export PIN3D_SPLIT_NET_FLOW=off` before the flow. The
pinned clone (TaiWei-Pin-3D 51a19d6f) was read for it on 29 Nov:

- `placement_utils.tcl:513` reads the variable (default `on`; `off` is a listed value), and `split_net_stage.tcl:99`
  then takes its `disabled_pass_through` branch: an empty split manifest, and a summary with `split_nets 0`.
- Later stages read the manifest through `pin3d_validate_and_repair_split_topology`, which returns no records for an
  empty manifest (`placement_utils.tcl:1493-1496`).
- `run_experiments.py:691` passes `os.environ.copy()` to OpenROAD, and `env.sh` does not set the variable.

The control run id (`m2f-v1-ctl-r<n>`) skips the partition copy, so TritonPart's own partition (G1b's) is used. The
runner's other edits (`diff` against `run_m2e.sh`): the run-id rule accepts `m2f-v1-r<n>` and `m2f-v1-ctl-r<n>`; it
hashes itself as `run_m2f.sh`; its final evidence check also requires `2_4_floorplan_split.log` and
`split_net.summary.rpt`; and the log text names M2f.

## Runs

| Run id | Partition | Upper libs | Split buffers | Purpose |
|---|---|---|---|---|
| `m2f-v1-r1` | M2e's `partition_m2e.txt` | scaled 1.10 | off | the measured run |
| `m2f-v1-ctl-r1` | TritonPart's own (G1b's) | scaled 1.10 | off | split-off alone, on G1b's partition (against M2b v2's 1719.89 ps) |

## Fixed bar

    recovery = (P_m2a - P_new) / (P_m2a - P_base)       PASS if recovery >= 0.50, else FAIL

All periods are G4c's state runner at TT 25 C, vectorless, as in M2e. P_base and P_m2a are df_up 1.00 and 1.10 on
G1b's layout, re-measured by the evaluator, which requires them to equal M2a's 1574.83 and 1725.61 ps. P_new is df_up
1.10 on `m2f-v1-r1`'s layout. G1b's layout is the standard flow's baseline, not the split-off flow's own, so the bar
asks whether the slow-tier design comes back to the standard flow's nominal period.

Reported, not barred: the control's period and its recovery by the same formula; both layouts at df_up 1.00; the
change from M2e's run (1797.39 ps) and, for the control, from M2b v2's run (1719.89 ps); `diag.py`'s rows for both
layouts at df_up 1.00; the flow's FF final metrics; how many moved cells are in the run's `6_final.v`.

## Seen before registration

- M2e's diagnosis: on M2e's critical paths, 10 split-buffer cells per path cost 214.31 ps at derate 1.00, and the
  crossing wires 12.74 ps. Taking out all 214.31 ps with nothing added back gives about 1583 ps (recovery 0.95).
  Probe v2's fixed-layout estimate for the move set gives 1626.35 ps (0.66).
- M2e: 1797.39 ps (recovery -0.476). M2b v2: 1719.89 ps (0.038). Not seen: any flow run with split-off.

## Validity (INVALID, not FAIL)

On both downloads, M2b v2's download controls with the upper libs scaled: seal for the run id, runner and sidecar
hashes (the five below), S1 build, exit status 0, upper libs before (pinned clone) and after (`scale_lib.py` at 1.10),
lib_upper read in `3_5_lg_upper.log` and `6_report.log`, the route patch line, the pre-partition netlist equal to
G1b's, the S8 platform config, Ibex's clock. Plus, on both:

- **Split off:** `split_net.summary.rpt` reads `mode disabled_pass_through` and `split_nets 0`;
  `2_4_floorplan_split.log` reads `INFO(OR): split_net_mode=disabled_pass_through PIN3D_SPLIT_NET_FLOW=off`; and
  `6_final.v` has no `__SPLITBUF__` instance. Both files are sealed.
- **Roles:** the run's id is `m2f-v1-r<n>` and the control's `m2f-v1-ctl-r<n>` (optional `-a2`).

On the run, M2e's controls: the sealed partition patch is the registered line; TritonPart's own result and summary
equal G1b's; the final `partition.txt` is `partition_m2e.txt`; `2_3d_views.log` shows `upper=8334 bottom=10736`; no
moved cell is on the upper tier in `6_final.v`. On the control: no partition patch; TritonPart's own result and
summary equal G1b's, and so does the final `partition.txt` (`ae0505e4...`); `2_3d_views.log` shows G1b's
`upper=8734 bottom=10336`. Finally, the re-measured G1b periods equal M2a's.

## Prediction (mine, before the run)

Recovery 0.2 to 0.6 for `m2f-v1-r1`, so PASS or FAIL is close to even. Without split pairs, each crossing driver sees
both tiers' load, and per-tier repair may add its own buffers back, so I expect about half of the 214 ps to come back.
The control: 1700 to 1730 ps, near M2b v2's 1719.89, because G1b's critical paths cross no tier.

## Run plan

Two Kaggle CPU sessions in parallel: private notebooks `open3d-m2f-v1-r1` and `open3d-m2f-v1-ctl-r1`, made by
[make_notebooks.py](../../../dry/rs/make_notebooks.py) `--m2f m2f-v1-r1 m2f-v1-ctl-r1`, the S1 build attached. Cost:
about 13,500 s of flow each (M2e's run took 13,443 s) plus about 830 s of setup. No GPU quota. One attempt each; an
INVALID download may be replaced once (`-a2`). A valid FAIL is not re-run.

    PYTHONPATH=gates/g5/runs/otsnap python -B gates/m2/m2f/evaluate.py gates/m2/m2f/runs/m2f-v1-r1 gates/m2/m2f/runs/m2f-v1-ctl-r1 gates/m2/m2f/runs/eval-v1

## Pins (SHA-256 of the committed LF bytes)

| File | SHA-256 |
|---|---|
| `run_m2f.sh` | 36199c43f6dd341b40a9f8996e5d897ec1da739bceb16069363cd04962e1efdb |
| `partition_m2e.txt` (shipped, as M2e) | 3a3ea6dc6daf2a1c20ed7523da9b903f5c65e8501e58f92ef311c57797ff9188 |
| `evaluate.py`, `test_m2f.py` | 391782da566900c2b772ef297be1ec82862d894b5988be863c8227442b70ac83, b75d14600b55dd57a961a95625950071091d200078d6ff2ec5c84169b3a79c69 |
| M2e `evaluate.py`, M2e `diag.py`, M2b `evaluate.py` (imported) | 03c8542f7de90c61164ed82fb9caf9406173062c229508e5cfafe562454bef92, db82d5f47b75b236e8ffe2b40d67d68e6a784d9cd2e84163b23bef7685001222, 70cae1c762951046fb31738a379af754b317a39bad585cdab01a2075915eab54 |
| M2e `result.json`, M2b v2 `result.json`, `moved_k400.txt`, M2a `probe.json` | pinned in `evaluate.py` and M2e's evaluator |
| `rs_lib.sh`, `add_layers.py`, `scale_lib.py` | as M2b v2 |
| `dry/rs/make_notebooks.py` (the `--m2f` kernel path) | b621d69a7e1cd2d712898ef9d582c4ac43733e07ac5c98200b92b3f63ec157a0 |
| notebook `open3d-m2f-v1-r1/run_m2f.ipynb` (generated, not committed; bytes as pushed) | 7994d5391360714dfc7f723ea1eb561b6b0e561d80d56a4e4c1800129913cc38 |
| notebook `open3d-m2f-v1-ctl-r1/run_m2f.ipynb` (generated, not committed; bytes as pushed) | eda343452a504a2aeca04a867658f46e82d4658496a5c6a6b05b276aa531caa4 |

**Lints checked:** A19 (the switch, its pass-through branch, the manifest's later readers and the variable's path into
OpenROAD read in the pinned clone), A13/A17 (split-off checked in the summary, the log and the final netlist, and each
role's partition checked, so a flag or copy that did not take is INVALID, not a FAIL), A29 (one added flag; the
control separates it from the partition), A14/L83 (runner, evaluator, imported evaluators, diag and notebooks pinned),
A10 (cost from M2e's measured time), A25 (every seen number cites its record).
