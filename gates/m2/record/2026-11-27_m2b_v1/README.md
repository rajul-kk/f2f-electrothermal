# M2b v1: INVALID (the flow stopped at global routing; no verdict)

Run `m2b-v1-r1`, Kaggle kernel `open3d-m2b-v1-r1`, pushed 26 Nov 2026 20:43 UTC under
[the registration](../../m2b/registration.md). Evaluated with the registered `evaluate.py`:
[result.json](result.json), verdict **INVALID**, recovery null.

## What happened

| Item | Value | Source |
|---|---|---|
| Flow status | `ibex failed in 1 of 1 techs`, `exit status 1`, after 3,991 s | [grt_excerpt.log](grt_excerpt.log) (`steps.log`, `exit_status.txt`) |
| Failing step | `5_1_grt`, the incremental global route after the upper tier's post-route `repair_timing`: `[ERROR GRT-0116] Global routing finished with congestion` | [grt_excerpt.log](grt_excerpt.log) (`5_1_grt.log` line 1192) |
| Evaluator | INVALID at the completion and seal control: no `complete.txt` (the seal is written only after a finished flow) | [result.json](result.json) |
| Routing use before that step | 16.58% overall, 0 overflow on every layer (G1b r1: 16.46%, 0) | `5_1_grt.log` layer tables of both runs |

Upper-tier repairs, this run against G1b r1 (same partition and settings; only the upper Liberty differs):

| Stage | G1b r1 resized / inserted | M2b resized / inserted |
|---|---|---|
| `3_5_lg_upper` | 403 / - | 561 / - |
| `4_0_cts` | 18 / 11 | 113 / 54 |
| `4_1_cts_post` | 76 / 47 | 179 / - |
| `5_1_grt` upper `repair_timing` | 222 / 114 | 67 / 42 |

**Cause: not established.** The run repaired more in the earlier stages and less at the failing step, so "more
buffering at the last step" does not explain it. The congestion report the error names
(`congestion_post_repair_timing_upper.rpt`) is not in the downloaded archives, so where the overflow sits is unknown.

## No replacement run

The registration allows one INVALID attempt to be replaced under the same protocol (`m2b-v1-r1-a2`). It is not
spent: G1b's three runs gave byte-identical final ODB, DEF and Verilog (`gates/g1b/README.md`), and their
`5_1_grt.log` resize counts match (222 and 29 in each). With the same inputs a replacement would most likely stop at the same step. Any
change that lets the flow pass this step (allowing congestion, another clock, other route settings) changes the
protocol, so it needs a new registration and the owner's approval.

## Hashes of the download (gitignored, `gates/m2/m2b/runs/m2b-v1-r1/`)

| File | SHA-256 |
|---|---|
| `flow_results.tgz` | 4479d110d26f537899279d634cf4d2c54e5ebfe71f72ba31906f5ca95eab92e7 |
| `flow_logs.tgz` | 229bcf2378d6846b6dc6d1e5b2219ad75795bf9f1c9be6d2ab03b90fb1886273 |
| `open3d-m2b-v1-r1.log` | 5f5b5d4e543b0052fe5bade29189cbf14a09ef355ed158f4693ed09d4bdd1c5f |
