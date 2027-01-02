# Registration v3: `a29_25d_contracts` on a converged mesh, with proven limits and sound baselines

**Date:** 2026-12-23. Queued before the gated run. v1 and v2 records stay as they are.

## Question

Does exchanging 16 zone powers per chiplet keep most of the true runaway margin, once the three faults found in v1 and v2
are fixed: a coarse mesh, a true limit set too low, and a baseline that was not safe?

## What changed from v2

| Item | v2 | v3 |
|---|---|---|
| Mesh | 1 cell per 0.5 mm tile | 4x4 cells per tile, 1 per layer; tile powers and tile-mean temperatures |
| True limit | undecided scales counted as runaway | checked upper solution below, ambient chain past 1000 K above, at most 1% apart; no proof stops the run |
| Contract rounds | up to 20 | up to 100, chosen knowing it raised v2's median from 85.0% to 91.1%. Rounds are reported at the accepted scale and summed over every scale tried |
| Vendor solve | fixed-point steps | Newton, accepted only by the same outward-rounded check |
| Baselines | neighbours at 125 C, unchecked | only sound ones: every chiplet must obey the limit it is assumed to hold |

## Packages

Twelve: {2x2 mixed, 2x2 all-TPU, 1x4 mixed} x gap {1.5, 2.5 mm} x lid {0.75, 1.5 mm}. TPU 20 W (maps W2, W3), Ibex 12 W
(maps `crc32__w001`, `idle__w003`, `default`). Gaps, lids and powers were not used in v1 or v2.

These are new packages, not independent chips. W2 and W3 correlate at 0.99 with v2's W1 map. `default` was in v1 and v2; it
stays in the 1x4 packages because its hotspot (peak 50 times the mean tile) is far sharper than in the new Ibex maps (2 to 4).

## Bars

The thresholds are the owner's, unchanged from v2. The baseline set is replaced.

| Bar | Pass when |
|---|---|
| B1 | 12 packages, 0 unsafe, median kept >= 85%, min >= 75%, and median above every baseline: `contract_1x1`, `single_4x4`, `single_full`, `per_chiplet_4x4` |
| B2 | ngspice converges on the first 4 packages, within 0.05 K, no tile above the contract bound |
| B3 | CalculiX peak rise within 5% on the first and last package |
| B4 | 4 k(T) packages, all converged, median kept >= 80%, min >= 70% |

PASS needs all four. Kept = contract scale / proven runaway scale.

- `single`: one temperature limit for all chiplets. `per_chiplet`: one each. `4x4`: zone powers disclosed. `full`: all 256 tiles.
- `per_chiplet_full` is excluded by choice, because it discloses all 256 tiles per chiplet. It is the strongest static
  baseline; its median is reported beside the verdict, and a PASS does not claim to beat it.
- B2 uses the unrefined network: it checks the nonlinear solve only.
- B3 compares the gate's 4x4x1 mesh with CalculiX at 4x4x2, at equal tile powers.
- B4 is v2's study with new power maps (seed 3301), on its 1 mm mesh. Its safety rests on the full-package k(T) check.

## Validity

A crash, a missing two-sided proof, or an external solver that does not run is INVALID, not FAIL. An INVALID run may be
replaced once, after a dated amendment. A valid FAIL is not re-run.

## Seen before registering

The v1 and v2 records, their post-hoc diagnosis, and a dry run on two v2 packages (`contracts_v3.py dry`):

| Kept | `contract_4x4` | `contract_1x1` | `single_4x4` | `per_chiplet_4x4` | `single_full` | `per_chiplet_full` | rounds | CalculiX |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| `dry_mix` | 84.9% | 39.6% | 33.9% | 51.9% | 40.7% | 62.2% | 22 | 2.3% |
| `dry_tpu` | 94.7% | 72.5% | 88.9% | 89.3% | 93.5% | 93.9% | 49 | 0.7% |

`dry_mix` alone is below 85%, so the median bar can fail. An earlier dry run used a vendor solver that gave up at kinks in the
leakage table and understated the baselines; the fixed solver matches v2's diagnosis within 0.3% on two packages.
Record: [result.json](record/2026-12-23_dry_v3/result.json).

No gate package was run before this file was queued; only the correlations and peaks of its input maps were read.

## Review

One pre-run review in a separate session, but not independent of the author, so not a second
opinion. It found no solver error. Its three required fixes (tool check, baseline wording, total rounds) are in.

## Plan

`python -B gates/a29_25d_contracts/contracts_v3.py gate gates/a29_25d_contracts/record/2026-12-23_gate_v3/result.json`, once,
one medium slot. The evaluator is `evaluate` in the same file.

Prediction: PASS, most at risk on B1. Median kept 88-94%, lowest on the 1x4 packages with `default` (80-88%); `single_full` is the
closest baseline on the all-TPU packages, where it may win, but its median over all twelve stays below the contract.

## Pins (SHA-256, LF bytes)

- `gates/a29_25d_contracts/contracts_v3.py` `e4c5e166ebe391b50a0022d388e1c44ab83bc18d1acbd095718a53f71360d4fa`
- `gates/a29_25d_contracts/contracts_validate_v2.py` `708be1caad1e2a2df663de42fcabd850a74031d429e756bf0915541a9b562225`
- `gates/a29_25d_contracts/contracts_gate.py` `9fb5170f16bcb698a4a15141462eb10a27084aa9a520c3c9b3bd17bcd8ec6427`
- `gates/a29_25d_contracts/diagnose_v2.py` `9a42b0c98fefab622ae9fce2b22639a05a0637b5ec9d675b312597ff70f1026d`
- `tools/f2fet/kt.py` `936bfceb7e830f42b2befa112b0b66a908f2c8add1dfbb59c658dcbfe5083af2`
- `gates/rq1/runs/tpu_prog_v2/power/W2/power.npz` `851939648d177e3cf9d8c875a081f96b870e77c614500e49b26c41fe9c0fe513`
- `gates/rq1/runs/tpu_prog_v2/power/W3/power.npz` `5eca26360d5952ee155c609c044860358246dabf0bacbc579f97bf07becb7676`
- `gates/m3d/runs/dry_v2/power/crc32__w001/power.npz` `ab313ba8d4032cbb658f83f54fad4bf1bd0d80e2974ab6fc7e9d24da429ea029`
- `gates/m3d/runs/dry_v2/power/idle__w003/power.npz` `e215c8af71364fc54989c8c549110b191e26c3717dcac8fd82218fbafea4b74e`
- `gates/m3d/runs/dry_v2/power/default/power.npz` `ccce2f76c1c89f5b8f9cf2ec79596d0795a7a13e1d47bd1e98da62f666df7b6d`
