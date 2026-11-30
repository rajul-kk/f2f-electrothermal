# G1b: repeatability of the open Ibex flow across fresh CPU sessions

**Verdict: PASS** ([record/v1/result.json](record/v1/result.json), `verdict`, `problems: []`), under the registration queued before the runs ([registration.md](registration.md)). Evaluator sha `216758ff…`, which pins G1's evaluator `23aad95c…`.

## Question

Across three fresh Kaggle CPU sessions running S8's open flow, do the final `ibex/asap7_3D` metrics repeat within the fixed spreads? Unlike G1, G1b reports the CPU model and flags instead of requiring them to match (registration, "Verdict"). G1's own INCONCLUSIVE verdict stands ([../g1/README.md](../g1/README.md)).

## Bars (Ibex, spread across r1–r3)

| Metric | Value in all three | Spread | Limit | Pass |
|---|---:|---:|---|---|
| Core area (µm²) | 2,317.54932 | 0 | exact | yes |
| Std-cell area (µm²) | 2,521.87344 | 0 | 0.1% | yes |
| Total power (W) | 0.0213 | 0 | 1% | yes |
| Routed wirelength (µm) | 92,933.19 | 0 | 0.5% | yes |
| Setup WNS (ps) | −10.93 | 0 | 1 ps | yes |
| Setup TNS (ps) | −162.89 | 0 | 10 ps | yes |
| DRC markers | 99 | 0 | exact | yes |
| Failing endpoints | 44 | 0 | exact | yes |
| Bond vias | 399 | 0 | exact | yes |
| Cross-tier nets | 638 | 0 | exact | yes |

Source: `bars` and `replicates[*].cases.ibex.metrics` in result.json. `environment_check`: "matched observed environment excluding CPU model and flags".

## Replicates and diagnostics

| Slot | CPU (`reported_cpu`) | Session | Ibex wall (s) | gcd wall (s) | Sampled machine peak (MiB) |
|---|---|---|---:|---:|---:|
| r1 | Intel Xeon @ 2.20 GHz | 15ac2a264145 | 9,062 | 571 | 22,220 |
| r2 | AMD EPYC 7B12 | 4ac57a6436d7 | 5,311 | 360 | 17,084 |
| r3 | AMD EPYC 7B12 | b479c5fee374 | 5,731 | 361 | 23,365 |

Source: result.json `replicates[*]` (`reported_cpu`, `session_id`, `step_wall_s`, `sampled_peak_machine_mib`). Each run has `job_id …@v1`, `image_id` null (Kaggle exposes none; `runs_without_image_id`) and a session.json written by `gates/g1/runs/make_session.py` from the packaged launch.json and the push receipt.

- **Final files:** `6_final.odb`, `.def` and `.v` are byte-identical across the three, for both gcd and Ibex. `6_final.sdc` differs in all three (`final_outputs_sha256`). In G1 the SDC difference was only the timestamp comment (G1 README). For G1b this has not been checked.
- **gcd metrics** also repeat exactly (result.json `cases.gcd`).
- **Fresh sessions:** each session.json sets `fresh_cpu_session: true`. The evidence was checked: each replicate is its own kernel, pushed once at version 1 (`push_r*.log`), and the three container hostnames differ (`session_id` above, derived by the evaluator from each `record/machine.txt`).
- **The CPU mix** (one Intel, two AMD) came from Kaggle's allocation, as the registration expected.

## What it supports

From the registration: "A valid mixed-CPU PASS supports repeatability within these spreads on the workers observed under these controls." The allocation was observational. G1b cannot isolate a CPU effect, and it does not extend to unsampled CPUs. The bars concern printed metrics. Bitwise determinism, route cleanliness, timing closure, sign-off, paper parity and thermal accuracy stay outside the claim.

## Notes on the runs

- r2's output download needed three tries because of Kaggle read timeouts. The watcher marks a download done only when `download_gaps.py` finds nothing missing (gates/g1b/runs/watch_g1b.log).
- r3 was pushed when r2 ended, so at most two sessions ran at once (registration run plan).
