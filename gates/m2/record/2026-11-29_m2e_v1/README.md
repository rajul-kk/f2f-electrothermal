# M2e: FAIL (recovery -0.48 against a bar of 0.50)

Run `m2e-v1-r1`, Kaggle CPU, pushed 28 Nov 2026 about 18:15 local under [the registration](../../m2e/registration.md)
(bar 0.50, the owner's). Evaluated with the registered `evaluate.py`: [result.json](result.json), verdict **FAIL**, no
control failed (`problems` empty).

## Verdict

Periods are G4c's state runner at TT 25 C, vectorless, with the 1.10 upper-cell derate as registered (`result.json`).

| Quantity | Value |
|---|---|
| P_base: G1b layout, derate 1.00 | 1574.83 ps |
| P_m2a: G1b layout, derate 1.10 | 1725.61 ps |
| P_new: M2e layout, derate 1.10 | 1797.39 ps |
| Recovery `(P_m2a - P_new) / (P_m2a - P_base)` | **-0.476** (bar 0.50) |

Moving probe v2's 400 critical upper cells to the bottom tier and re-running the flow did not win back any of M2a's
150.78 ps loss: the period is 71.78 ps longer than with G1b's partition under the same derate.

## The controls

Every registered validity check passed (`problems` empty): the M2b v2 download controls (seal, runner and sidecar
hashes, build, exit status 0, upper libs before and after scaling, lib_upper read, route patch line, pre-partition
netlist, platform config, clock), the partition patch line, TritonPart's own result unchanged, the final
`partition.txt` equal to `partition_m2e.txt`, the orientation, and the re-measured G1b periods equal to M2a's. All
400 moved cells are in the final netlist (`moved_in_final_netlist` 400), none on the upper tier.

## Reported, not barred (`result.json` `reported`)

| Item | Value |
|---|---|
| M2e layout at derate 1.00 | 1725.87 ps, 151.04 ps slower than G1b's 1574.83 ps |
| Gain over M2b v2 (same flow, G1b's partition, 1719.89 ps) | -77.50 ps |
| Scaled-lib recovery (G4c's TT upper libs scaled by 1.10, underated) | -0.396: 1736.73 -> 1800.92 ps. Same sign as the verdict; no straddle |

The flow's own FF final metrics:

| Metric | G1b | M2b v2 | M2e |
|---|---:|---:|---:|
| Setup WNS (ps) | -10.93 | -140.99 | -177.08 |
| Setup TNS (ps) | -162.89 | -61,184.36 | -57,449.68 |
| Failing endpoints | 44 | 1152 | 705 |
| DRC markers | 99 | 52 | 2404 |
| Bond vias | 399 | 414 | 888 |
| Std-cell area (um^2) | 2521.87 | 2543.76 | 2557.39 |
| Routed wirelength (um) | 92933.19 | 92522.42 | 97233.25 |

G1b and M2b v2 columns: `../2026-11-28_m2b_v2/result.json`. 2364 of M2e's 2404 markers are `Cut Spacing` on
`hb_layer` (the inter-tier cut), read from the run's `5_route_drc.rpt`. The rest are Corner Spacing 21, Short 7,
Lef58EolKeepOut 6, Metal Spacing 5 and Lef58SpacingEndOfLine 1. The run used G1b's 1.0 um cut pitch, not M2c's.

## What it means

- The layout got slower at nominal speed. At derate 1.00 the M2e layout is 151.04 ps slower than nominal G1b, close
  to the 150.78 ps derate penalty measured on G1b. This compares the resulting layouts, including the flow re-run
  with scaled upper libraries, so it is not the partition change alone.
- Probe v2's fixed-layout estimate (1626.35 ps, recovery 0.66) left out the added inter-tier nets (776 cut nets
  against 329, 888 bond vias against 399) and the re-placement. Which of these caused the slowdown is not isolated.
- My registered prediction was FAIL with recovery 0.1 to 0.4. The verdict held; the range did not (observed -0.48).

## Run facts

| Item | Value |
|---|---|
| Flow time (`ibex_asap7_3D.time`) | 3:44:03 wall (13,443 s), against the registration's estimate of about 10,000 s |
| Exit status, seal | 0, sealed |
| Peak machine memory (`steps.log`) | 23,333 MiB |
| Evaluator | `gates/m2/m2e/runs/eval-v1`, run locally in a heavy slot |

## Hashes of the download (gitignored, `gates/m2/m2e/runs/m2e-v1-r1/`)

| File | SHA-256 |
|---|---|
| `flow_results.tgz` | `9ac7943adf3040d3e5ef91fafc7805330d687627c07e491fdac77fc7e5ee2e36` |
| `flow_logs.tgz` | `62ba32fa941173d4e490174ef5097f7bc48984768b8b407422732a0c7a38a122` |
| `record/complete.txt` | `e5e5415829b1a580d5bde162d0f3f3dc1f780d54006f8fdb32fe6e64ba337c22` |
| `launch.json` | `07a3b6150045977f71c9329f1f375d0ff159485b8743457dd66e222437c80d94` |

[result.json](result.json) is the evaluator's `gates/m2/m2e/runs/eval-v1/result.json`, byte-identical (sha256
`21d8002e...`).
