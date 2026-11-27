# G1b draft – Repeatability of the open Ibex flow across fresh CPU sessions

Draft protocol dated **21 November 2026**, after the [G1 verdict](../g1/record/result.json) and before any G1b launch. Owner confirmation and registration are pending.

## Question and reason for a new gate

Across three fresh Kaggle CPU sessions running S8's open `ord` flow, do the final `ibex/asap7_3D` physical-design metrics repeat within the same spreads used in G1? Run `gcd/asap7_3D` first in each session as the toolchain and setup control. The execution and scoring population follow the [G1 registration](../g1/registration.md).

G1 is **INCONCLUSIVE** under its registered V3. Its sole recorded problem was `observed environments differ across replicates`: r1 and r3 used Intel Xeon @ 2.20 GHz, and r2 used AMD EPYC 7B12. The CPU model and flags were the only differences in `observed_environment`. The session allocations returned different CPUs under the same launch recipe, so G1b proposes matching the rest of the environment and reporting CPU model and flags without requiring their equality. G1's registration and verdict stand. No G1 job, session, or output can fill a G1b comparison slot. [G1 record](../g1/record/result.json) · [G1 V3](../g1/registration.md#validity)

## Seen before registration

[S8 v1](../../dry/rs/record/2026-11-20_s8_v1/NOTE.md) supplied the fixed setup and the metric definitions. G1's three `ibex` metric vectors matched each other, as did its three `gcd` vectors. The G1 evaluator stopped on validity before applying the bars. These outcomes informed this follow-up and its resource estimate. Only newly allocated G1b sessions enter the G1b result. [G1 metrics and step times](../g1/record/result.json)

## Proposed bars for owner confirmation

Use the sealed loose `record/flow_logs/asap7_3D/ibex/openroad/final_summary.txt` from each of the three replicates. Exact means numeric equality at printed precision. Relative spread is `100 × (max − min) / mean` across the three values. Absolute spread is `max − min` in ps, including for negative or near-zero setup slack. Limits are inclusive. [G1 fixed bars and definitions](../g1/registration.md#fixed-bars)

| Metric | Proposed bar |
|---|---:|
| Core area (µm²) | Exact |
| Std-cell area (µm²) | ≤0.1% relative |
| Total power (W) | ≤1.0% relative |
| Routed wirelength (µm) | ≤0.5% relative |
| Setup WNS (ps) | ≤1 ps absolute |
| Setup TNS (ps) | ≤10 ps absolute |
| Detailed-route DRC marker count | Exact |
| Failing endpoint count | Exact |
| Physical bond-via count | Exact |
| Cross-tier net count, `All` | Exact |

## Validity

V1, V2, V4 and V5 carry forward from the [G1 registration](../g1/registration.md#validity). The change to V3 is limited to removing the equality test for CPU model and flags.

- **V1 – Independent runs.** Require one valid attempt per G1b slot, three distinct job IDs (`<kernel>@v<N>`) from launch receipts and three distinct container hostnames from the sealed `record/machine.txt`. Require fresh CPU sessions and working trees. Bind the receipt to the original `launch.json` and to the SHA-256 of that job's `record/complete.txt`.
- **V2 – Pinned setup.** Keep the G1 runner, S8 source commits and direct-view config, sidecars, S1 install archive and OpenROAD/Yosys binary pins. Require four available threads and four in the OpenROAD stage logs where effective thread count is reported, no flow overrides, the matching config and 15-layer RCX verification in both designs, ps timing units, and a 1.200 ns `core_clock` in the sealed `ibex` SDC. Check payload pins before launch and verify them again from the downloads.
- **V3 – Matched remaining environment.** Require equal recorded distro and release, kernel signature excluding hostname, thread availability, package inventories before and after setup, and linked-library hash listing. Require agreement among visible immutable Kaggle image IDs. If any image ID is unavailable, report **matched observed environment excluding CPU model and flags**, and identify the missing IDs. Continue to require the sealed CPU inventory and report each CPU model and flag set. Report machine memory. A CPU difference neither invalidates a slot nor triggers a replacement. This comparison retains G1's observed-environment fallback and does not infer identical userspace with S8.
- **V4 – Completion and integrity.** Require both cases' positive Pin-3D completion and subsequent `All experiments completed` markers, zero notebook and runner exit codes, and the download check. Preserve the full evidence tree and both archives, recheck the `complete.txt` seal and SHA-256 hashes for the shipped inputs and eight listed final files, and require loose and archived copies of scoring evidence to be identical. Keep failed download receipts; a partial download without a failed receipt can be completed and checked again.
- **V5 – Metric validity.** Require one complete summary per design, finite metrics with G1's numeric domains and consistent DRC evidence. Reconcile the summary, `final_route_drc.tsv`, the last route-log count and complete report markers, and the per-rule table when the final route iteration prints one. Require explicit zero evidence for a zero-marker result, as in G1.

## Verdict and claims

- **INCONCLUSIVE** if a required replicate or any validity evidence is missing, invalid or mismatched under G1b's V1–V5.
- **PASS** if all three runs are valid and all Ibex bars hold.
- **FAIL** if all three runs are valid and any Ibex bar is exceeded. Identify the metric and spread. Use stage evidence to investigate a cause.

Report the `gcd` metrics, DRC rule and layer histograms, final route iteration, unrouted warnings, setup WNS sign, cross-tier breakdown, final artifact hashes and resource receipts as diagnostics. List the CPU model and flags per replicate beside the metric vectors. A valid mixed-CPU PASS supports repeatability within the stated spreads across the particular workers observed under these controls. An all-same-CPU PASS supports fresh-session repeatability for the observed CPU configuration. The allocation is observational. A mixed set cannot isolate an effect of CPU model on runtime or metrics, establish bitwise determinism, or generalise to CPU configurations that were not sampled. The bars concern repeatability of printed metrics. Route cleanliness, timing closure, sign-off, paper parity and thermal accuracy remain outside the claim. [G1 diagnostic inventory and scope](../g1/registration.md#verdict)

## Run plan and cost

Propose three private notebooks with run IDs `g1-b-v1-r1`, `g1-b-v1-r2` and `g1-b-v1-r3`. These IDs fit the [existing runner](../g1/run_g1.sh) and [notebook generator](../../dry/rs/make_notebooks.py). Use the same pinned S1 attachment. Run one flow at a time per worker, `gcd` then `ibex`. Launch at most **two Kaggle CPU sessions in parallel**, and launch the third as soon as one slot frees. Keep the G1 runner's 39,600 s deadline budget and 1,800 s save reserve. Record every attempt. Replace only an invalid attempt with a fresh job under the same slot and a new `-a2`, `-a3`, etc. suffix. Include every valid slot regardless of CPU type or metric spread. [Runner and deadline settings](../g1/run_g1.sh)

| G1 observation | `gcd` step (s) | `ibex` step (s) | Sum of recorded steps (s) | First logged step to results tar (h:mm:ss) | Sampled peak machine RAM (MiB) |
|---|---:|---:|---:|---:|---:|
| [r1](../g1/runs/g1-v1-r1/record/steps.log) | 481 | 7,892 | 9,101 | 2:32:22 | 20,167 |
| [r2](../g1/runs/g1-v1-r2/record/steps.log) | 361 | 5,822 | 6,770 | 1:53:22 | 22,249 |
| [r3](../g1/runs/g1-v1-r3/record/steps.log) | 480 | 7,682 | 8,893 | 2:29:05 | 21,246 |

The sum includes clone, checkout, setup, versions, Pin-3D clone, layer setup, `gcd` and `ibex`. The elapsed column includes gaps between steps and the results archive. It excludes queueing, work before the first logged step, and downloads. The three observed spans total **6 h 55 min** rounded. For planning, allow **2 h 45 min per replicate**, **8 h 15 min** in aggregate, and about **5 h 30 min** of execution for two waves, plus queueing and downloads. These are estimates from G1, with headroom over its longest logged span. Sample and report machine RAM and per-step time on each new worker. [G1 result, `step_wall_s` and `sampled_peak_machine_mib`](../g1/record/result.json)

## Evidence and evaluation before launch

Keep `launch.json`, the owner-captured `session.json` with `run_id`, `kernel`, `job_id`, `image_id`, `fresh_cpu_session` and `complete_sha256`, and the original launch evidence. Keep the sealed `record/` and `notebook/` evidence, including `machine.txt`, `cpu.txt`, package inventories, library and input digests, step and route logs, DRC reports, metrics, and both archives. Use separate G1b run directories and a versioned G1b result.

Reuse the [G1 download checker](../g1/check_download.py), summary parsing and spread calculation. The [G1 evaluator](../g1/evaluate.py) accepts only G1 run IDs and applies the original V3. Before registration, pin a separate G1b evaluator that accepts only the G1b slots and implements the environment comparison above, leaving the registered G1 evaluator available byte for byte. Pin the actual checker, evaluator and launch payload hashes in registration. Exercise the recorded G1 verdict as a regression check, with G1 artifacts excluded from G1b scoring. Use synthetic G1b bundles to show that a CPU-only change is accepted, changing any retained V3 field or a visible image ID is rejected, G1 identities are rejected, and an exact-count difference and a metric just outside its bar each lead to FAIL. An at-limit case must pass. Record the evaluator SHA-256 on every outcome.

**Owner decisions.** Confirm three fresh slots, the unchanged Ibex bars, and the CPU-diagnostic V3 with G1's visible-image fallback. Confirm the planning budget and the launch order before registration.

## Lints checked

| Lints | Treatment |
|---|---|
| A1–A5, A23, L23 | Distinguish invalid evidence from a valid miss. Reconcile the DRC sources, preserve run and case identity, and gate the three Ibex summaries at printed precision in the registered units. |
| A6–A9, A15, A24 | Reuse G1's checker, metric logic and pinned notebook inputs. Keep G1's evaluator intact and check it against its recorded result. Test the G1b interface before registration. |
| A10–A13, A18, L41 | Budget from G1 step logs on the same Kaggle CPU setup, retain the whole-job deadline and save reserve, and sample RAM with one flow per worker. Validate the payload and shared build identity and cap concurrency at two sessions. |
| A14, A16–A17, L67, L77, L82 | Keep attempts and results append-only. Bind outcomes to their own sealed inputs, identity and positive completion markers. A replacement must occupy the invalid slot with a new job. |
| A19, A21, L72 | Keep S8's exact direct-view and extraction settings. Check both cases' stage evidence, without relying on a wrapper exit code alone. |
| A25, L57, L76 | Cite the observations and label the cost forecast and bars as proposals. G1 remains pre-registration context. Demonstrate before launch that the proposed bars can fail. |
| L5, L48, L83, L85 | Refuse corrupt evidence, hash bytes at preflight and evaluation boundaries, and record the evaluator and checker hashes on every result. |
