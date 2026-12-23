# M2f: FAIL (recovery 0.075 against a bar of 0.50)

Runs `m2f-v1-r1` and `m2f-v1-ctl-r1`, Kaggle CPU, pushed 29 Nov 2026 about 18:05 local under
[the registration](../../m2f/registration.md) (bar 0.50 and the two runs, the owner's). Evaluated with the
registered `evaluate.py` on 30 Nov: [result.json](result.json.gz), verdict **FAIL**, no control failed (`problems`
empty).

## Verdict

Periods are G4c's state runner at TT 25 C, vectorless, with the 1.10 upper-cell derate as registered (`result.json`).

| Quantity | Value |
|---|---|
| P_base: G1b layout, derate 1.00 | 1574.83 ps |
| P_m2a: G1b layout, derate 1.10 | 1725.61 ps |
| P_new: M2f run layout (M2e's partition, split buffers off), derate 1.10 | 1714.35 ps |
| Recovery `(P_m2a - P_new) / (P_m2a - P_base)` | **0.075** (bar 0.50) |

The run won back 11.26 ps of M2a's 150.78 ps loss. With split buffers disabled, the re-run on M2e's partition had an
83.04 ps shorter period than M2e (1797.39 ps). That difference covers disabling the split buffers and re-running the
flow, layout and repair changes included. It remained 139.52 ps above nominal G1b.

## The controls

Every registered validity check passed on both downloads (`problems` empty): M2b v2's download controls with the
upper libs scaled; split off in `split_net.summary.rpt` (`mode disabled_pass_through`, `split_nets 0`), in
`2_4_floorplan_split.log` and in `6_final.v` (no `__SPLITBUF__` instance); the run's partition patch, TritonPart's
own result, the final `partition_m2e.txt` and the orientation `upper=8334 bottom=10736`; the control's absent patch,
G1b's final partition and orientation `upper=8734 bottom=10336`; and the re-measured G1b periods equal to M2a's. All
400 moved cells are in the run's final netlist (`moved_in_final_netlist` 400).

## Reported, not barred (`result.json` `reported`)

| Layout | Derate 1.00 (ps) | Derate 1.10 (ps) | Cost of the derate (ps) | Recovery |
|---|---:|---:|---:|---:|
| G1b (standard flow) | 1574.83 | 1725.61 | 150.78 | 0 by definition |
| Control: G1b's partition, split off | 1536.50 | 1685.75 | 149.25 | 0.264 |
| Run: M2e's partition, split off | 1660.15 | 1714.35 | 54.20 | **0.075** |
| M2e: M2e's partition, split on | 1725.87 | 1797.39 | 71.52 | -0.476 |
| M2b v2: G1b's partition, split on, re-run flow | - | 1719.89 | - | 0.038 |

Derate 1.00 and 1.10 on the run and control: `reported.df_up_*`; G1b: `p_base_ps`, `p_m2a_ps`; M2e:
[its record](../2026-11-29_m2e_v1/README.md); M2b v2: `reported.m2b_v2_p_new_ps`. The costs are differences of
the rows' own periods.

`diag.py` at derate 1.00 (`reported.diag_df_up_1.0`, worst path):

| Item | Run | Control |
|---|---:|---:|
| Paths read | 119 | 189 |
| Cell delay upper / bottom (ps) | 164.9 / 1353.4 | 1388.1 / 0 |
| Wire delay same-tier / crossing (ps) | 20.9 / 16.2 | 62.7 / 0 |
| Tier crossings | 9 | 0 |
| Buffers on the path | 23 | 8 |
| Repair-buffer delay (`rebuffer`) (ps) | 334.2 | 26.4 |
| Split-buffer cells | 0 | 0 |

The flow's own FF final metrics (`reported.flow_final_metrics_ff_*`; G1b from
[M2e's record](../2026-11-29_m2e_v1/README.md), except its cross-tier net count, which is
`reported.flow_final_metrics_ff_control.cross_tier_all` in [M2b v2's result](../2026-11-28_m2b_v2/result.json)):

| Metric | G1b | Control | Run |
|---|---:|---:|---:|
| Setup WNS (ps) | -10.93 | -105.97 | -105.17 |
| Setup TNS (ps) | -162.89 | -22,852.84 | -27,856.04 |
| Failing endpoints | 44 | 360 | 501 |
| DRC markers | 99 | 202 | 2356 |
| Bond vias | 399 | 429 | 883 |
| Cross-tier nets | 638 | 638 | 1087 |
| Std-cell area (um^2) | 2521.87 | 2530.50 | 2556.89 |
| Routed wirelength (um) | 92933.19 | 92128.34 | 98500.11 |

2294 of the run's 2356 markers are `Cut Spacing` on `hb_layer` (the inter-tier cut), read from its
`5_route_drc.rpt`, as in M2e (2364 of 2404).

## What it means

- **With split off on both, the moved-partition re-run is slower at both derates:** 123.65 ps at 1.00 (1660.15
  against 1536.50) and 28.60 ps at 1.10. Its nominal worst path has 1353.4 ps of bottom-tier cell delay, 164.9 ps
  of upper-tier cell delay, 9 tier crossings and 23 buffers in total; repair buffers contribute 334.2 ps.
- **The run's period rises less under the derate:** by 54.20 ps, against 149.25 ps for the control. The 95.05 ps
  smaller penalty leaves a 28.60 ps period gap. Why the penalty is smaller is not established from the nominal path
  alone.
- **The split-off control improved on G1b** by 38.33 ps and 39.86 ps at the two measured derates. Its recovery was
  0.264, the best of the M2 runs, and its derate penalty 149.25 ps, near G1b's 150.78 ps. G1b reproduced its
  reported baseline metrics across three sessions; each M2f configuration was run once.
- **Predictions (registration, mine):** recovery 0.2 to 0.6 for the run (observed 0.075, below the range) and 1700
  to 1730 ps for the control (observed 1685.75). The split-off control on G1b's partition beat its predicted period
  range. The moved-partition run fell below its predicted recovery range.

## Run facts

| Item | Run | Control |
|---|---|---|
| Flow time (`ibex_asap7_3D.time`) | 4:18:03 wall | 2:27:02 wall |
| Exit status, seal | 0, sealed | 0, sealed |
| Peak machine memory (`steps.log`) | 22,871 MiB | 23,292 MiB |
| Evaluator | `gates/m2/m2f/runs/eval-v1`, local, heavy slot (2 GB) | same |

The registration estimated about 13,500 s of flow each from M2e's 13,443 s; the run took 15,483 s and the control
8,822 s.

## Hashes of the downloads (gitignored, `gates/m2/m2f/runs/`)

| File | `m2f-v1-r1` | `m2f-v1-ctl-r1` |
|---|---|---|
| `flow_results.tgz` | `2e93540ac4ecb393c2db0b71139ed80df725277eaf201c9d766b7fae84e2e4db` | `910705e9163399a39ec2583cbacc45c26bf979b460e8c1d59efe17d4b46db64b` |
| `flow_logs.tgz` | `8f485daca8e30bc95935eb3386daf60e244c9eefd694eedee9296c2e9d9aeaaa` | `907e2edc0f9bc89f4acaf17a7d88a5d16ae1741b11ca5ece7e6dd4c4be6cc9d8` |
| `record/complete.txt` | `afb9798a178784b0f6d0c58727c8553aa403fce1e4e82577f228da6e0750c9c5` | `5194cb12db349dd6c2cfb825d05b9c9b11720af67b3900d92564d48d872c302e` |
| `launch.json` | `d8471b82db21bfd142eaa5fc4c5b95acc3b55ea5d1fb6d77a69ee5605c715d5a` | `64d2e2d4fe66fcf4ce7616dfa141ec6030f744f1a9292b9c83953b7503f682d5` |

[result.json](result.json.gz) is the evaluator's `gates/m2/m2f/runs/eval-v1/result.json`, byte-identical (sha256
`3d846f7a...`).
