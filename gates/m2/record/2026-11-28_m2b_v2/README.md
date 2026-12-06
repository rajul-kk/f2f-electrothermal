# M2b v2: FAIL (recovery 0.038 against a bar of 0.50)

Runs `m2b-v2-r1` (upper libs 1.10) and `m2b-v2-ctl-r1` (control, libs unscaled), Kaggle CPU, pushed 27 Nov 2026
18:00 UTC under [the v2 registration](../../m2b/registration_v2.md). Both ran with `-allow_congestion` on the
incremental global routes. Evaluated with the registered `evaluate.py`: [result.json](result.json), verdict
**FAIL**, no control failed (`problems` empty).

## Verdict

Periods are G4c's state runner at TT 25 C, vectorless, with the 1.10 upper-cell derate as registered (`result.json`).

| Quantity | Value |
|---|---|
| P_base: control layout, derate 1.00 | 1574.83 ps |
| P_m2a: control layout, derate 1.10 | 1725.61 ps |
| P_new: M2b layout, derate 1.10 | 1719.89 ps |
| Recovery `(P_m2a - P_new) / (P_m2a - P_base)` | **0.038** (bar 0.50) |

The flow re-run against a 10% slower upper tier won back 5.72 ps of the 150.78 ps loss.

## The control

| Check | Result |
|---|---|
| Control's final ODB equals G1b's (`f9eca7d7...`) | **yes** (`control_final_odb_equals_g1b`) |
| Control's P_base and P_m2a equal M2a's on G1b's layout | yes: 1574.83 and 1725.61 ps both |
| Control's FF final metrics against G1b r1 | identical: WNS -10.93 ps, TNS -162.89 ps, 99 DRC, 44 failing endpoints |

On the unscaled flow `-allow_congestion` changed nothing in the final layout: the recovery loop and guide handling
it alters (registration, "The change and why") had no effect on the outcome there, which is consistent with them
never being reached (not logged). The v2 comparison is therefore also a comparison
against G1b itself. My registered prediction was that the control would differ; it did not.

## Reported, not barred (`result.json` `reported`)

| Item | Value |
|---|---|
| Scaled-lib recovery (G4c's TT upper libs scaled by 1.10 with `scale_lib.py`, the method the flow's FF libs used; underated, on both layouts) | 0.040: 1736.73 -> 1730.19 ps. It agrees with the verdict; no straddle |
| M2b layout at derate 1.00 | 1604.07 ps, 29.24 ps slower than the control's 1574.83 ps |
| M2b final ODB equals the replay's phase B (`6ead70cd...`) | yes (`final_odb_equals_replay_b`) |
| Flow's own FF metrics, M2b run | WNS -140.99 ps, TNS -61,184.36 ps, 52 DRC, 1152 failing endpoints, std-cell area 2543.76 um^2 (control 2521.87) |

## What it means

- M2a's loss (+9.57% of `period_min` for a 10% slower upper tier) is not undone by re-running Pin-3D's flow from
  the same partition on this design: the whole flow recovers 3.8% of it. With the partition fixed (A19 read, v1
  registration), the slow tier's cost passes through almost whole. Which stages contributed is not isolated.
- The M2b layout is 29.24 ps slower than the control at nominal speed (derate 1.00), and has 21.88 um^2 more cell
  area. Whether the added cells cause the nominal slowdown is not measured.
- The registered prediction (FAIL, recovery 0 to 0.2) held.

## Run facts

| Item | Run `m2b-v2-r1` | Control `m2b-v2-ctl-r1` |
|---|---|---|
| Flow time (`steps.log`) | 9,932 s | 8,283 s |
| Exit status, seal | 0, sealed | 0, sealed |
| Route patch line (`global_route_patch.txt`) | line 177, as registered | same |
| Peak machine memory (`steps.log`) | 19,656 MiB | 6,324 MiB |
| Evaluator | 6 states (`eval-v2/sta/`); about 2 min wall in the evaluating shell (not saved) | |

The first download of the run was partial (no `steps.log`; not kept) and was replaced by a full second download before
evaluation; the hashes below are of the evaluated copy.

## Hashes of the downloads (gitignored, `gates/m2/m2b/runs/`)

| File | SHA-256 |
|---|---|
| `m2b-v2-r1/flow_results.tgz` | `baecfd9c7eb55a467ed4d0448ee9a8122028f9662762278497f8ff57d87eccc7` |
| `m2b-v2-r1/flow_logs.tgz` | `3d0a712c11dec6be595684e3c73b1858a5fc029e31765a26b3cad7e4eb93344b` |
| `m2b-v2-r1/record/complete.txt` | `bb5c7d6c861934cdaa8d314f842847afa13740d5c161587dfdf07f3f4cc5fd0a` |
| `m2b-v2-ctl-r1/flow_results.tgz` | `623569f9095c7ffc5df54a2ffd31d604aafd4b3aa4cd4f264393c3ba459e71fa` |
| `m2b-v2-ctl-r1/flow_logs.tgz` | `184f7752b47228c8c89bedef852f3c9c280d0b0bdadc8fc3d914173b8e0c90c3` |
| `m2b-v2-ctl-r1/record/complete.txt` | `4ba5315122353c9be5bf754d93ffbcc01c5ef9fe5ea4ccd8e8902520d8ff65f5` |

[result.json](result.json) here is the evaluator's `gates/m2/m2b/runs/eval-v2/result.json` with its line endings
converted to LF (the evaluator writes CRLF on Windows; content otherwise identical): sha256 `c39203a8...` (LF),
`e27fdbb3...` (as written).
