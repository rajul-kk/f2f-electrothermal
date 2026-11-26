# G1 — Repeatability of the open ibex flow

Protocol dated 21 November 2026. The [draft’s 20 November decision](draft.md) and [goals decision 6](../../goals.md)
fix the replicate count, bars and environment fallback before any G1 launch.

## Question

Across three fresh Kaggle CPU sessions running the S8 open `ord` flow, do the final `ibex/asap7_3D` physical-design
metrics repeat within the fixed spreads below? Run `gcd/asap7_3D` first in each session as a toolchain and setup control.

## Seen before registration

[S8 v1](../../dry/rs/record/2026-11-20_s8_v1/NOTE.md) is the sole observed comparison point. Its `ibex` run completed at
1.200 ns with WNS of −10.93 ps and 99 detailed-route markers, all Cut Spacing on `hb_layer`. The target is documented in
[S8’s setup comparison](../../dry/rs/published_ibex.md). The values come from
`flow_logs/asap7_3D/ibex/openroad/final_summary.txt` inside the [S8 logs archive](../../dry/rs/record/2026-11-20_s8_v1/flow_logs.tgz)
and the [S8 marker report](../../dry/rs/record/2026-11-20_s8_v1/route_drc/ibex_5_route_drc.rpt). S8 provides the setup and
metric definitions. One observation gives no estimate of replicate spread. The evaluator tests use synthetic bundles
built from S8 evidence. The paper’s Flexible 7+7 ORD row is literature context, as documented in the
[published comparison](../../dry/rs/published_ibex.md).

## Fixed bars

Score the sealed loose `record/flow_logs/asap7_3D/ibex/openroad/final_summary.txt` in each of the three replicates.
Exact means numeric equality at the printed precision. Relative spread is `100 × (max − min) / mean`, with the mean
across all three values. Absolute spread is `max − min` in ps, including for negative or near-zero setup slacks.
The limits are inclusive. The [draft’s bar table](draft.md#proposed-bars) gives the rationale for each limit.

| Metric | Fixed bar |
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

- **V1 — Independent runs.** Supply one valid attempt for each of the three planned run IDs, from three distinct jobs
  and three separately allocated, fresh CPU sessions with fresh working trees. Check the [runner’s](run_g1.sh) preflight
  and the launch evidence. Require distinct job IDs from the push receipts and distinct in-session container
  hostnames from the `uname -a` lines in the sealed `record/machine.txt` files.
- **V2 — Pinned setup.** Use the registered [runner](run_g1.sh), S8 [source commits](../../dry/rs/record/2026-11-20_s8_v1/commits.txt),
  [sidecars](../../dry/rs/record/2026-11-20_s8_v1/script.sha256), and
  [S1 install archive and OpenROAD/Yosys binary hashes](../../dry/rs/record/2026-11-20_s8_v1/build_identity.txt).
  Require four available threads and four in the stage logs that report OpenROAD’s effective thread count. Keep the
  S8 [direct-view config and extraction settings](../../dry/rs/record/2026-11-20_s8_v1/NOTE.md), with no flow overrides.
  Require the S8 config hash, the 15-layer RCX verification in both `6_report.log` files, ps timing units in each
  floorplan log, and a 1.200 ns `core_clock` in the sealed `ibex` final SDC.
- **V3 — Environment.** Compare distro and release, kernel signature excluding hostname, CPU model and flags, thread
  availability, package inventories before and after setup, and the library hash listing across the three G1 runs.
  The S8 [machine record](../../dry/rs/record/2026-11-20_s8_v1/machine.txt) identifies Ubuntu 24.04 and the thread count.
  If Kaggle exposes immutable image IDs, require the visible IDs to agree. If an ID is unavailable, label the accepted
  comparison **matched observed environment**. S8 lacks an immutable image ID and the G1 package and library inventories,
  so the match does not establish identical userspace with S8. Record total machine memory as a diagnostic.
- **V4 — Completion and artifact integrity.** Both cases must finish with a positive final Pin-3D status and a subsequent
  `All experiments completed` line. Require zero runner and notebook exit codes, the correct completion marker, matching
  shipped-script and archive hashes, and the eight listed final files in the results archive. Reuse
  [check_download.py](check_download.py). It checks the sealed loose flow evidence against the archived copies and rejects
  missing or differing copies in either direction. A prior failed check stays failed. A partial download with no failed
  receipt can be completed and checked again.
- **V5 — Metrics.** Each case has one complete summary with positive finite area, power and routed wirelength, finite
  setup slacks and nonnegative integer counts for the registered metrics. Reconcile the DRC count across the summary,
  `final_route_drc.tsv`, the final route-log count and the complete report markers. When the final route-log iteration
  provides a per-rule table, reconcile its rule totals with the report. A zero-marker run needs explicit zeros in both
  the summary and route log, with the report absent or empty of markers.

## Verdict

- **INCONCLUSIVE** if any required replicate or validity evidence is missing, invalid or mismatched.
- **PASS** if all three replicates are valid and every bar passes.
- **FAIL** if all three replicates are valid and at least one bar is exceeded. Keep every valid attempt in its comparison
  slot. A failed bar identifies the metric that exceeded the registered spread. Stage evidence is needed to assign a cause.

Report `gcd` metrics, DRC rule/layer histograms, the last logged route iteration, unrouted-warning counts, setup WNS sign,
cross-tier breakdown, step wall times, sampled machine peak memory, environment evidence and final output hashes. These
are diagnostics. G1 measures repeatability of the reported metrics. Route cleanliness, timing closure, sign-off,
paper parity and thermal accuracy remain outside the claim.

## Run plan and evaluation

Make three private notebooks with [make_notebooks.py](../../dry/rs/make_notebooks.py) and run IDs `g1-v1-r1`, `g1-v1-r2`
and `g1-v1-r3`. Launch each in a fresh Kaggle CPU session with the pinned S1 attachment. Run at most two sessions in
parallel and launch the third when a slot frees. Check the registered payload, available launch evidence and image
identity before launch. The draft’s estimate is 2 h 56 min per replicate, or about 8 h 48 min in aggregate, from
[S8’s step log](../../dry/rs/record/2026-11-20_s8_v1/steps.log). Keep every attempted job, its artifacts and its outcome.
Replace only an invalid attempt, under the same protocol, using `-a2`, `-a3`, and so on after its original run ID.

After download, preserve each archive and the `record/` and `notebook/` directories. Copy the original packaged
`launch.json` to the corresponding download root. Add an owner-captured `session.json` in that root, binding the Kaggle
launch evidence to the downloaded `record/complete.txt`. Form `job_id` as `<kernel>@v<N>` using the exact
`launch.json` kernel reference and the positive version number printed by `kaggle kernels push`. Confirm the job
with `kaggle kernels status` and retain the original launch evidence alongside the receipt. Set `fresh_cpu_session`
only after checking that evidence. Record the image ID when available and use JSON `null` otherwise. The evaluator
reads the session identity from the sealed machine record. The receipt has the following fields.

```json
{
  "run_id": "g1-v1-r1",
  "kernel": "<owner>/open3d-g1-v1-r1",
  "job_id": "<owner>/open3d-g1-v1-r1@v1",
  "image_id": null,
  "fresh_cpu_session": true,
  "complete_sha256": "<SHA-256 of record/complete.txt>"
}
```

From the repo root, supply the three download roots or their `record/` children. Save stdout as a new result file.

```text
python -B gates/g1/evaluate.py <r1-download> <r2-download> <r3-download>
```

[evaluate.py](evaluate.py) SHA-256 `23aad95cf885454b1e0a20b71a10d4265243b4750f5928fd1be80e0418ac1d56`.
[check_download.py](check_download.py) SHA-256 `d1712009bd70254f3f6d45891fddaf578cf57298ca6a9cf70bb2d9c11f4a8c1d`.
The evaluator rechecks the downloads, writes JSON to stdout and records both code hashes on every verdict.

**Lints checked** A5, A7, A13, A14, A17, A25, L76, L83, L85.

| Lints | Application |
|---|---|
| A5, A14 | Bind job, session and run identity to the completion marker and keep attempts append-only. |
| A7, L85 | Reuse the package checker and hash the guarded file bytes. |
| A13, A17 | Require both cases, positive completion and all sealed evidence before evaluating spread. |
| A25 | Cite S8’s recorded values and distinguish observed evidence from the registered limits. |
| L76 | Exercise failures and the inclusive limits with resealed S8-based synthetic replicates. |
| L83 | Pin the scripts, record the evaluator hash on every result and use the runner’s preflight for the pins it can check before launch. Compare the three measured environments after download. |
