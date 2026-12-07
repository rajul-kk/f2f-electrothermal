# M2f draft: M2e's partition without Pin-3D's split buffers

Draft, 29 Nov 2026. Registered in [registration.md](registration.md) (bar 0.50, the owner's). Task `m2-miv`. Follows M2e's FAIL (`../record/2026-11-29_m2e_v1`) and its diagnosis
(`../m2e/record/2026-11-29_diag`). **Result, 30 Nov: FAIL**, recovery 0.075 against 0.50
([record](../record/2026-11-30_m2f_v1/README.md)).

## Question

With the upper tier 1.10 slower and probe v2's 400 critical upper cells on the bottom tier (M2e's partition), how much
of M2a's period loss does Pin-3D's flow win back when its `split_net` stage leaves crossing nets unbuffered?

## Why (from the diagnosis, all at derate 1.00)

| | G1b | M2e |
|---|---:|---:|
| `period_min` | 1574.83 ps | 1725.87 ps |
| Upper-tier cell delay on the critical paths | 1385.21 ps | 506.60 ps |
| Cost of the 1.10 derate | 150.78 ps | 71.52 ps |
| Tier crossings per critical path | 0 | 10 |
| Split-buffer cells per path, their delay | 0 | 10, 214.31 ps |
| Wire delay on the crossing nets | 0 | 12.74 ps |

M2e's partition did what it was meant to: the slow tier costs half as much. The extra cost is the split buffers.
Pin-3D's `split_net` stage puts a pair of `BUFx2` cells on every crossing net with sinks on both tiers. That was all
289 crossing nets in M2e and all 178 in G1b (`split_net.summary.rpt`).

## The change (read 29 Nov in the pinned clone, TaiWei-Pin-3D 51a19d6f)

`run_m2f.sh` is `run_m2e.sh` with one flow change, `export PIN3D_SPLIT_NET_FLOW=off` before the flow (plus the run-id,
self-hash, evidence and control edits listed in the registration).

- `placement_utils.tcl:513` reads the variable (`_or_pin3d_flow_switch_mode`, default `on`; `off` is a listed
  value). `split_net_stage.tcl:68` then takes its `disabled_pass_through` branch (line 99). That branch writes an empty split
  manifest and a summary with `split_nets 0`.
- Later stages read the manifest through `pin3d_validate_and_repair_split_topology`, which returns zero records for
  an empty manifest (`placement_utils.tcl:1493-1496`). They do the same for `tier_local_tree.tcl:421`.
- The variable reaches OpenROAD: `run_experiments.py:691` passes `os.environ.copy()`, and `env.sh` does not set it.
  Only `experiment_scripts/ORD_CI_REGRESSION.sh` sets it, to its own default, `on`.
- Unsplit crossings already exist and route: M2e's worst path has direct crossings (`_34871_` upper to `_37275_`
  bottom).

## Runs

| Run id | Partition | Upper libs | Split buffers | Purpose |
|---|---|---|---|---|
| `m2f-v1-r1` | M2e's `partition_m2e.txt` | scaled 1.10 | off | the measured run |
| `m2f-v1-ctl-r1` | G1b's (TritonPart's own) | scaled 1.10 | off | attribution: split-off alone, on G1b's partition (compare M2b v2's 1719.89 ps) |

Both runs use one Kaggle CPU session each. M2e's flow took 13,443 s, so each run needs about 3.7 h plus about 830 s
of setup. They run in parallel. No GPU.

## Proposed bar (the owner's decision)

Same formula and number as M2e, so the two are comparable:

    recovery = (P_m2a - P_new) / (P_m2a - P_base)       PASS if recovery >= 0.50

P_base and P_m2a are G1b's layout at derate 1.00 and 1.10 (1574.83, 1725.61 ps). P_new is `m2f-v1-r1` at derate
1.10. G1b's layout is not the split-off flow's own baseline, so the bar asks whether the slow-tier design comes back
to the standard flow's nominal period. It does not ask whether the split-off flow recovers its own loss.
Reported, not barred:

- the control's period and its recovery by the same formula;
- both layouts at derate 1.00;
- the diagnosis rows for both layouts (`diag.py`);
- the flow's FF metrics.

Can it fail on the data? M2e's P_new is 1797.39 ps (recovery -0.48). Taking out all 214.31 ps of split-buffer delay,
with nothing added back, gives about 1583 ps (recovery 0.95). Paying the probe's 1626.35 ps estimate gives 0.66. The
bar sits between M2e's result and these optimistic estimates.

## Validity (INVALID, not FAIL)

- All of M2e's download controls, with `run_m2f.sh` pinned in place of `run_m2e.sh`. For the control, the final
  `partition.txt` must equal TritonPart's own result, and must not be the M2e file.
- `split_net.summary.rpt` reads `mode disabled_pass_through` and `split_nets 0`, and the `2_4_floorplan_split.log`
  line reads `PIN3D_SPLIT_NET_FLOW=off`.
- `6_final.v` has no `__SPLITBUF__` instance.
- The orientation and the moved cells' tiers are checked as in M2e (run only).

## Prediction (mine, before any bar)

Recovery of 0.2 to 0.6 for `m2f-v1-r1`; the bar's PASS or FAIL is a coin flip. Unbuffered crossings put both tiers'
sink load on the driver. Per-tier repair may then add its own buffers back. So I expect about half of the 214 ps to
come back, not all of it. For the control I expect 1700 to 1730 ps, near M2b v2's 1719.89: its critical paths
crossed no tier in G1b's layout.

## Lints checked

| Lint | What this design does |
|---|---|
| A19 | The switch, its pass-through branch, every later reader of the split manifest and the variable's path into OpenROAD were read in the pinned clone |
| A13, A17 | Split-off is checked in the summary, the log and the final netlist, so a flag that did not take is INVALID |
| A29 | One added flag; the control separates its effect from the partition's |
| A10 | Cost from M2e's measured 13,443 s |
| A25 | Every number cites the diagnosis or a record |
