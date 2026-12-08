# M2g: PASS (recovery 1.002 against a bar of 0.50)

Run `m2g-v1-r1`, Kaggle CPU, pushed 30 Nov 2026 about 03:05 local under [the registration](../../m2g/registration.md)
(bar 0.50 and the one-run plan reusing M2f's control, the owner's: decision 14). Evaluated with the registered
`evaluate.py` on 30 Nov: [result.json](result.json), verdict **PASS**, no control failed (`problems` empty).

## Verdict

Periods are G4c's state runner at TT 25 C, vectorless, with the 1.10 upper-cell derate as registered (`result.json`).

| Quantity | Value |
|---|---|
| P_base: G1b layout, derate 1.00 | 1574.83 ps |
| P_m2a: G1b layout, derate 1.10 | 1725.61 ps |
| P_new: M2g run layout (orientation inverted), derate 1.10 | 1574.53 ps |
| Recovery `(P_m2a - P_new) / (P_m2a - P_base)` | **1.002** (bar 0.50) |

With the slow library on the partition that G1b placed on the bottom tier, the derated period equals G1b's
nominal period (0.30 ps below it).

## The controls

Every registered validity check passed (`problems` empty): M2b v2's download controls with the upper libraries
scaled, M2f's split pass-through checks, TritonPart's own result equal to G1b's, and the inversion seen three ways:
the patch line in `record/orientation_patch.txt` (line 897 wrapped in `swap_partition_labels`), the tier counts read
from the 3D floorplan netlist (`upper=10336 bottom=8734`, G1b's inverted), and the I/O log (label 0 on the upper
tier, 246 of 264 ports there).

## Reported, not barred (`result.json` `reported`)

| Layout | Derate 1.00 (ps) | Derate 1.10 (ps) | Cost of the derate (ps) | Recovery |
|---|---:|---:|---:|---:|
| G1b (standard flow) | 1574.83 | 1725.61 | 150.78 | 0 by definition |
| M2f control: G1b's orientation, split off | 1536.50 | 1685.75 | 149.25 | 0.264 |
| **M2g run: orientation inverted, split off** | 1544.22 | 1574.53 | 30.31 | **1.002** |
| M2f run: M2e's partition, split off | 1660.15 | 1714.35 | 54.20 | 0.075 |
| Swap probe: G1b layout, bottom slowed 1.10 (fixed layout) | - | 1610.96 | 36.13 | 0.76 |

Run: `reported.df_up_*`; control: `reported.control_m2f_ctl_*` and M2f's [record](../2026-11-30_m2f_v1/README.md);
M2f run: `reported.m2f_p_new_ps` and its record; probe: `reported.swap_probe_fixed_layout_ps` and
[its record](../2026-11-30_swap_v1/README.md). The costs are differences of each row's own periods. Gain over the
control at derate 1.10: 111.22 ps (`reported.gain_over_control_ps`).

`diag.py` at derate 1.00, worst path (run: `reported.diag_df_up_1.0`; control: M2f's `reported.diag_df_up_1.0.control`):

| Item | M2g run | M2f control |
|---|---:|---:|
| Cell delay upper / bottom (ps) | 0 / 1320.6 | 1388.1 / 0 |
| Wire delay same-tier / crossing (ps) | 90.5 / 0 | 62.7 / 0 |
| Tier crossings | 0 | 0 |
| Buffers on the path | 6 | 8 |
| Repair-buffer delay (`rebuffer`) (ps) | 70.7 | 26.4 |

The flow's own FF final metrics (`reported.flow_final_metrics_ff_run`; G1b and the control as in M2f's record):

| Metric | G1b | M2f control | M2g run |
|---|---:|---:|---:|
| Setup WNS (ps) | -10.93 | -105.97 | 0.00 |
| Setup TNS (ps) | -162.89 | -22,852.84 | 0.00 |
| Failing endpoints | 44 | 360 | 0 |
| DRC markers | 99 | 202 | 342 |
| Bond vias | 399 | 429 | 410 |
| Cross-tier nets | 638 | 638 | 630 |
| Std-cell area (um^2) | 2521.87 | 2530.50 | 2487.92 |
| Routed wirelength (um) | 92933.19 | 92128.34 | 89604.81 |

333 of the 342 markers are `Cut Spacing` on `hb_layer` (the inter-tier cut), read from the run's
`record/flow_reports/asap7_3D/ibex/openroad/5_route_drc.rpt`; the rest are 6 corner, 2 metal spacing and 1 recheck.

## What it means

- **The nominal worst path moved onto the fast tier, and the derate costs less.** Two observations: at derate 1.00
  the run's worst path has 1320.6 ps of bottom-tier cell delay and none on the upper tier (the control's had 1388.1
  ps on the upper tier and none on the bottom); separately, the measured cost of the 1.10 derate falls to 30.31 ps
  from 149.25 ps. The derated run's limiting path was not traced, so the first does not by itself establish the
  second.
- **The gain is the derate avoided, not a faster layout.** At derate 1.00 the run (1544.22 ps) is 7.72 ps slower
  than the control (1536.50 ps), both below G1b. Recovery near 1.0 comes from the smaller derate cost plus both
  re-runs starting about 30-40 ps under G1b's nominal period.
- **The flow re-placed better than the fixed-layout probe predicted** (0.76 on G1b's wires): the re-run let
  placement and repair work with the slow library where it now sits.
- **Prediction (registration, mine):** recovery 0.4 to 0.8; observed 1.002, above the range. The feared I/O cost of
  the pin-heavy partition on the upper tier did not show on the worst path.
- **Not shown:** one run, one seed; G1b's own rerun spread is the only noise figure (it reproduced its metrics across
  three sessions). The DRC count is higher than both references (342 against 99 and 202), almost all inter-tier cut
  spacing, which the period does not see.

## Run facts

| Item | Value |
|---|---|
| Flow time (`ibex_asap7_3D.time`) | 2:04:02 wall (7,442 s; the registration estimated about 8,800 s) |
| Exit status, seal | 0, sealed |
| Peak machine memory (`steps.log`) | 21,712 MiB |
| Evaluator | `gates/m2/m2g/runs/eval-v1`, local, heavy slot (2 GB) |

## Hashes of the download (gitignored, `gates/m2/m2g/runs/m2g-v1-r1/`)

| File | sha256 |
|---|---|
| `flow_results.tgz` | `787519d8741cac6cf75a9cbfaa8ea7aafedee30a6bdfeb410b40e5abc1ea9c4c` |
| `flow_logs.tgz` | `417d4f8c30e04d84b4cae3bca17bec1042099ab26e55076c3019caab833cfaa0` |
| `record/complete.txt` | `cc200650d7fd22379235476e757aaf15739d5c3fb17eac367553453686b79808` |
| `launch.json` | `7a605744ba0b913f68b30ed9fee694a232973341ac6fb3d48bf98184c0c1efa3` |

[result.json](result.json) is the evaluator's `gates/m2/m2g/runs/eval-v1/result.json`, byte-identical (sha256
`ac49a3da...`).
