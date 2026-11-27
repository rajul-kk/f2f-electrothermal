# G1b — Repeatability of the open Ibex flow across fresh CPU sessions

Protocol dated **22 November 2026**, following the [21 November draft](draft.md) and before any G1b launch.
This registration fixes three fresh slots, G1's unchanged Ibex bars, the CPU-diagnostic V3 below, and the run plan.
G1's [registration](../g1/registration.md), evaluator and [INCONCLUSIVE verdict](../g1/record/result.json) stand.

## Question and dated reason

Across three fresh Kaggle CPU sessions running S8's open `ord` flow, do the final `ibex/asap7_3D` physical-design
metrics repeat within the fixed spreads below? Run `gcd/asap7_3D` first in each session as the toolchain and setup control.

**Change dated 22 November 2026.** G1 was INCONCLUSIVE because its registered V3 required equal CPU models and flags:
r1 and r3 received Intel Xeon workers and r2 received an AMD EPYC worker. CPU model and flags were the only differences
in `observed_environment`; all three runs were individually valid. Kaggle allocates the CPU and the launch interface
cannot pin its model. G1b therefore reports CPU model and flags instead of matching them. All other V3 requirements,
the metric bars, and V1, V2, V4 and V5 carry forward. This is a new prospective gate, not a rescore of G1.
[G1 evidence and interpretation](../g1/README.md) · [G1 result](../g1/record/result.json)

## Seen before registration and prediction

[S8 v1](../../dry/rs/record/2026-11-20_s8_v1/NOTE.md) supplied the fixed setup and metric definitions.
G1's three Ibex metric vectors were identical, as were its three `gcd` vectors; G1 stopped on validity before scoring
the bars. These observations informed this follow-up and its budget. **Prediction: PASS**, conditional on three valid
fresh G1b sessions, because G1's observed Ibex metrics had zero spread across its three sessions, including the mixed
CPU allocation. This is a prediction, not a G1b result or a change to G1's verdict.
[Recorded vectors, CPU evidence and resource receipts](../g1/record/result.json)

No G1 job, session or output may fill a G1b comparison slot. Only the newly allocated G1b attempts below enter scoring.

## Fixed bars

Score the sealed loose `record/flow_logs/asap7_3D/ibex/openroad/final_summary.txt` in each of the three replicates.
Exact means numeric equality at printed precision. Relative spread is `100 × (max − min) / mean` across all three
values. Absolute spread is `max − min` in ps, including for negative or near-zero setup slacks. Limits are inclusive.
The bars and definitions are unchanged from the [G1 registration](../g1/registration.md#fixed-bars).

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

- **V1 — Independent runs.** Require one valid attempt per G1b slot, three distinct job IDs (`<kernel>@v<N>`) from
  launch receipts and three distinct container hostnames from the sealed `record/machine.txt`. Require separately
  allocated fresh CPU sessions and fresh working trees. Bind each receipt to its original `launch.json` and the
  SHA-256 of that job's `record/complete.txt`. G1 identities and artifacts are excluded.
- **V2 — Pinned setup.** Use the byte-identical G1 runner, S8 source commits and direct-view config, sidecars, S1
  install archive and OpenROAD/Yosys binary pins. Require four available threads and four in each OpenROAD stage log
  that reports effective thread count, with no flow overrides. Require the matching S8 config and 15-layer RCX
  verification in both designs, ps timing units in both floorplan logs, and a 1.200 ns `core_clock` in the sealed
  Ibex final SDC. Check available payload pins before launch and recheck the downloaded evidence. Preserve the
  prelaunch attachment-hash limitation described below.
- **V3 — Matched remaining environment.** Require equal recorded distro and release, kernel signature excluding
  hostname, thread availability, package inventories before and after setup, and linked-library hash listing.
  Require agreement among all visible immutable Kaggle image IDs, including when another ID is missing. If any ID
  is unavailable, report **matched observed environment excluding CPU model and flags** and identify those runs.
  If all IDs are available and agree, report **matched image and observed environment excluding CPU model and flags**.
  Continue to require the sealed CPU inventory and report every CPU model and flag set; report total machine memory.
  A CPU difference neither invalidates a slot nor triggers a replacement. This retains G1's observed-environment
  fallback and does not establish identical userspace with S8, which lacks the corresponding inventories and image ID.
- **V4 — Completion and artifact integrity.** Both cases must finish with a positive final Pin-3D status and a
  subsequent `All experiments completed` line. Require zero runner and notebook exit codes and a successful download
  check. Preserve both archives and the complete evidence tree. Recheck the run-identified completion marker and its
  seals for both archives and every required record file, shipped-script hashes, and the eight listed final files
  in the results archive. Open the scored archive members and require loose and archived scoring evidence to agree
  in both directions. Reject missing, corrupt, unsealed, malformed or substituted evidence. A failed check receipt
  stays failed; a partial download with no failed receipt may be completed and checked again.
- **V5 — Metric validity.** Require one complete summary per case, positive finite area, power and routed wirelength,
  finite setup slacks and nonnegative integer counts. Reconcile DRC counts across the summary, `final_route_drc.tsv`,
  final route-log count and complete report markers. Reconcile any per-rule table in the final route iteration with
  the report. Zero-marker runs require explicit zero evidence in the summary and route log, with the report absent
  or empty of markers, as in G1.

## Verdict and claims

- **INCONCLUSIVE** if a required replicate or any V1–V5 evidence is missing, invalid or mismatched. Do not score bars
  for an invalid comparison set.
- **PASS** if all three replicates are valid and every Ibex bar holds, including equality at a limit.
- **FAIL** if all three replicates are valid and any Ibex bar is exceeded. Identify the metric and spread. An exact
  count difference is a FAIL. Retain each valid slot regardless of CPU type or spread; stage evidence is needed to
  assign a cause.

Report `gcd` metrics, DRC rule/layer histograms, final route iteration, unrouted warnings, setup WNS sign, cross-tier
breakdown, final artifact hashes, step wall times and sampled machine peak memory as diagnostics. List CPU models and
flag sets beside the metric vectors. A valid mixed-CPU PASS supports repeatability within these spreads on the workers
observed under these controls; an all-same-CPU PASS supports fresh-session repeatability for that observed CPU
configuration. The allocation is observational and cannot isolate a CPU effect or generalise to unsampled CPUs.
The bars concern printed metrics. Bitwise determinism, route cleanliness, timing closure, sign-off, paper parity and
thermal accuracy remain outside the claim. [G1 scope](../g1/registration.md#verdict)

## Run plan and cost

Make three private CPU notebooks with [make_notebooks.py](../../dry/rs/make_notebooks.py), under owner `rajulkabir`,
using run IDs **`g1-b-v1-r1`, `g1-b-v1-r2`, `g1-b-v1-r3`** and kernels `open3d-<run_id>`. Attach the S1 output specified
below. Run one flow at a time per worker, `gcd` then `ibex`. Launch at most **two Kaggle CPU sessions in parallel**;
launch the third when a slot frees. Keep the runner's **39,600 s** whole-job deadline budget and **1,800 s** save reserve.

Retain every attempt, job, original launch evidence, failed receipt and outcome. Replace only an invalid attempt with
a fresh job for the same slot, using `-a2`, `-a3`, and so on (`-aN`, integer N ≥ 2, without leading zeros). Never
replace a valid attempt to improve a metric spread, obtain a preferred CPU or turn a FAIL into a PASS. Replacement
notebooks retain the same payload scripts, S1 attachment and protocol; preserve their identity-specific payload hashes
before launch. Require one distinct valid attempt per slot.

Plan **2 h 45 min per replicate**, about **8 h 15 min of aggregate CPU-session time**, and about **5 h 30 min** for two
waves, plus queueing and downloads. This is session occupancy, not summed core time, and excludes any invalid-attempt
replacements. It is an estimate with headroom over G1's longest observed first-step-to-archive span, 2:32:22.
G1's corresponding three spans total about 6 h 55 min; the [draft cost table](draft.md#run-plan-and-cost) links each
step log and reports sampled peak machine memory. Sample memory and report step times for each G1b worker.

## Code, build and launch pins

The following local SHA-256 values were computed from the files' actual bytes on 22 November 2026; no local source
pin was copied from a stored hash string. Keep G1's registered evaluator and runner byte for byte.

| Local file | SHA-256 |
|---|---|
| [G1b evaluator](evaluate.py) | `216758ffb00154d442f3ff0a73bdff79618d99f11358b3da1ceb8989dbf851dc` |
| [G1 evaluator](../g1/evaluate.py) | `23aad95cf885454b1e0a20b71a10d4265243b4750f5928fd1be80e0418ac1d56` |
| [Download checker](../g1/check_download.py) | `d1712009bd70254f3f6d45891fddaf578cf57298ca6a9cf70bb2d9c11f4a8c1d` |
| [Runner](../g1/run_g1.sh) | `52d72ebbe66c493999b9040cde3d8684b51e06e50213da1879dc2b630aef5c70` |
| [rs_lib.sh](../../dry/rs/rs_lib.sh) | `43bddc33bf472264c177e2295fd810deaa7f908d143f0afb08108cbcb3920522` |
| [add_layers.py](../../dry/rs/add_layers.py) | `ee3ca9c1241ed36f9170bd3761009cb7712c344da79d7e5f21f42a4860a9a950` |
| [Notebook generator](../../dry/rs/make_notebooks.py) | `df1dbe2e90238edaf049b2886184fa000dec678456a6b07383fa4d9be8ec5e30` |
| [G1b tests](test_g1b_evaluate.py) | `0ed2f375b11d3336b2a3fcd8a211cada97090b1788783520148e4513a4d0ee1f` |

G1b imports a private instance of G1's evaluator and refuses evaluation if its computed SHA-256 differs from the G1
pin above. It changes only that instance's run-ID rule and replicate wrapper: CPU fields remain required and are
reported as `reported_cpu`, while every other environment check, parser and spread calculation is reused.

**S1 attachment:** Kaggle kernel source **`rajulkabir/open3d-rs-s1-build`**, **version 2**, as identified by the
[S1 v2 record](../../dry/rs/record/2026-11-18_s1_v2/NOTE.md) and used for G1's build. G1's
[notebook metadata](../g1/runs/kernels/open3d-g1-v1-r1/kernel-metadata.json) lists this kernel source without an immutable
version selector; preserve that recipe and require the v2 content pin at runtime. For `orfs_install.tgz`, the
[S1 tarball receipt](../../dry/rs/record/2026-11-18_s1_v2/tarball.sha256) supplies
`b003f6fcf73a5d96ee38bc14124d44976a8b47e69b1444f823d631e76ec78fed` — **recorded digest, not re-hashed from bytes in this registration**.
This attachment entry uses the recorded S1 evidence as its registration source.

Retain S8's source commits `ORFS-Research 568eb04da9173695d6bfc1b10ba868e0b6b8a9fa` and
`TaiWei-Pin-3D 51a19d6ffa8e4483a1a3357fb69c5038d720b0b8` from the
[S8 commit record](../../dry/rs/record/2026-11-20_s8_v1/commits.txt). Retain the recorded executable pins from
[S8's build identity](../../dry/rs/record/2026-11-20_s8_v1/build_identity.txt): OpenROAD
`5dacbf4700823c5ef87186910ab97d1f921c925245f32c8ced02161916801e3b`, Yosys
`af7339bae0527cdb4ca9d70895eadca8e0e133e05f78e21cdbf6e496136abc75`. These are recorded build pins, checked against
the actual executable bytes by `rs_lib.sh` before and after setup; they are not new hashes of local executable files.
The S8 direct-view config SHA-256, recomputed from G1 r1's sealed `record/asap7_3D_config.mk`, is
`e331a03addecde361252cb46d6a0bc4333559a1416270062762eba79bb5f40c5`.

**Known L85 gap before launch:** the mounted S1 tarball has no independently captured launch-time hash in this
registration; the kernel-source reference and recorded digest do not themselves hash the mounted bytes. This gap
is retained for G1b because `run_g1.sh` and its sidecar recipe must remain byte-identical to G1's. At runtime,
`rs_lib.sh` does hash the mounted tarball before extraction and records the comparison in `build_identity.txt`;
it checks the actual OpenROAD/Yosys binary hashes before and after setup. The runner hashes its shipped scripts into
`script.sha256` and hashes the resolved linked-library files into `linked_libraries.sha256`. Preserve these runtime
receipts, check them after download, and compare the library listing across replicates. These checks do not supply
the missing prelaunch observation.

The initial launch payload hashes below were computed on 22 November from bytes produced **in memory** by the pinned
generator's `g1_kernels`/`write_kernel` path for the owner and IDs above. No kernel folders were created. They describe
the generator's Windows UTF-8 text output, with CRLF JSON/notebook formatting and no added final newline; embedded
script contents are LF and were checked byte for byte against the local scripts. Materialise and hash the actual
payload files before any push; require these hashes and inspect the embedded scripts and CPU/private/attachment
metadata. A mismatch stops launch. A replacement changes identity-specific JSON and needs its own saved hashes;
it must retain the script pins and attachment above.

| Kernel slot | `run_g1.ipynb` SHA-256 | `kernel-metadata.json` SHA-256 | `launch.json` SHA-256 |
|---|---|---|---|
| `g1-b-v1-r1` | `6b58e65981e4fc4438af880a0edf9676d8eed24308cebc07a0d9513ee71688d9` | `f65725246b5d8de549baa691efa79adc00901e1d9093402978ad0c86021f9ebc` | `28907b48f31f96c6684a9b35b120773035cb95df337aa9255f5e69713cd21939` |
| `g1-b-v1-r2` | `8f351e5018634c6fae2002e3bafea90c14a5a4bd999dbea92de179e2960611b8` | `5484a22242e74bb8384dcf31fc1d14710affaf429676984dab17c8c8d1c63f9f` | `938c46a16cdfa2e0945cc866d33ed6c7ff6a13340f4d63a56ee1b94506ba3d5e` |
| `g1-b-v1-r3` | `0e3fc319a609184ade01c9d1bd9c55f6a7a31345eca1ceef2ec49adf48bb2ef8` | `f07d4369bb0b392ad1acc558a838a5f87a196ad072f31ec211f1c5d373269702` | `27801bb4d0b0d732ad1f8c4157e021d4e8c08a4ddbc8e292517bba21db7e5bfe` |

## Evidence and evaluation

Before launch, verify all available code/payload pins, the requested attachment, four-thread CPU launch settings and
the fresh-output recipe. The generator checks the sidecar hashes; the runner checks fresh directories, four available
threads, sidecars, build identity and patched config before the flows. Cross-session equality is evaluated after all
three downloads. Reuse the same S1-built tools and S8 recipe; no rebuild or new offload toolchain is introduced.
A different build or execution platform requires solver tests and a small-case parity comparison with the pinned
reference before a separately registered gated run; hash agreement and a completed `gcd` control do not prove parity
for a changed toolchain.

Keep separate `gates/g1b/runs/<run_id>/` download roots, both archives, `record/`, `notebook/`, original `launch.json`
and original launch evidence. Add an owner-captured `session.json` with `run_id`, `kernel`, `job_id`, `image_id`,
`fresh_cpu_session` and `complete_sha256`. Use the exact kernel and positive version from the push receipt for
`job_id`; set `fresh_cpu_session` only after checking that job's allocation evidence. Record an unavailable image ID
as JSON `null`. The evaluator derives the container hostname independently from the sealed machine evidence.

From the repo root, supply three download roots or their `record/` children and save stdout to a new versioned G1b
result, initially `gates/g1b/record/v1/result.json`. Preserve every earlier attempt and result. Any amendment is dated
with its reason before new work; never overwrite G1's registration, evaluator, runner or results, or rerun to pass.

```text
python -B gates/g1b/evaluate.py <r1-download> <r2-download> <r3-download>
```

Every PASS, FAIL and INCONCLUSIVE result records `evaluator_sha256`, `g1_evaluator_sha256` and `checker_sha256`.
A G1 evaluator pin mismatch refuses evaluation before scoring. Retain that refusal as a provenance error and do not
substitute an unpinned evaluator or interpret it as a metric FAIL.

The [G1b tests](test_g1b_evaluate.py) exercise CPU-only acceptance, retained V3 and visible-image rejection, G1-ID
rejection, exact-count FAIL, a just-outside metric FAIL, inclusive at-limit PASS, hashes on each verdict and reproduction
of G1's recorded verdict. All 26 tests passed with no skips on the pinned evaluator and test bytes
([pre-registration test receipt](record/prereg-tests.txt)). The pre-registration review also reported that an
in-memory mutation changing the inclusive limit to an exclusive comparison was caught (reviewer-reported; no saved
receipt). The passing tests establish that the bars can reject
a valid perturbed bundle; it does not add G1 artifacts to the G1b scoring population.

| Lint | Application |
|---|---|
| L76 | Keep the unchanged bars, an explicit PASS prediction, failing synthetic perturbations and an inclusive-boundary check. |
| L82 | Bind every scoring artifact to its own run and completion seal; open archive members and reconcile scoring copies. |
| L83 | Check available pins before spending attempts, retain runtime preflight evidence, refuse drift and record code hashes on every verdict. |
| L85 | Hash local source and generated payload bytes; distinguish recorded build pins and retain the explicit prelaunch mounted-tarball gap. |
| A14 | Keep G1 frozen, G1b attempts/results separate and versioned, and amendments dated; never replace a valid run to pass. |
| A18 | Reuse the pinned S1 tools and S8 control; require tests and small-case parity before using a changed build/platform. |

**Lints applied:** L76, L82, L83, L85, A14, A18.
