# G1: Does the folded Ibex flow repeat across fresh CPU sessions? · INCONCLUSIVE (run 21 Nov 2026)

Registration: `registration.md` (queued before the launches). Run: three private Kaggle CPU notebooks, `g1-v1-r1`,
`g1-v1-r2` and `g1-v1-r3`, each checked by `check_download.py` and given a `session.json` receipt. Scored by
`python gates/g1/evaluate.py gates/g1/runs/g1-v1-r1 gates/g1/runs/g1-v1-r2 gates/g1/runs/g1-v1-r3` (evaluator
sha256 `23aad95c…`, checker `d1712009…`). Downloads in `runs/` (git-ignored); record: `record/result.json`.

## Verdict: INCONCLUSIVE

All three replicates are individually valid: each download passed `check_download.py`, and each replicate passed
the evaluator's single-replicate checks (V1, V2, V4, V5). The set fails validity check V3: the registration requires a
matched observed environment, and the CPU model and flags differ across replicates (`result.json`, `problems`). Under
the registered verdict rule, mismatched validity evidence makes the result INCONCLUSIVE, so the evaluator did not
score the bars.

| Replicate | Session (container host) | CPU model | Threads | Memory (GiB) | `ibex` step (s) |
|---|---|---|---:|---:|---:|
| g1-v1-r1 | 43b59b21eeb4 | Intel Xeon @ 2.20 GHz | 4 | 31 | 7,892 |
| g1-v1-r2 | 15a8680951fd | AMD EPYC 7B12 | 4 | 31 | 5,822 |
| g1-v1-r3 | c0faa51daa0c | Intel Xeon @ 2.20 GHz | 4 | 31 | 7,682 |

r1 and r3 match on CPU model and flags; r2 differs. Only the CPU fields differ; distro, kernel signature, threads,
package inventories and library hashes match (`result.json`, `observed_environment`). Kaggle assigned the CPU type;
the launches did not choose it.

## Reported (diagnostics, not a verdict)

The registered metrics are identical in all three replicates, for both cases (`result.json`, `cases`):

| Case | Core area (µm²) | Std-cell area (µm²) | Power (W) | Wirelength (µm) | WNS (ps) | TNS (ps) | DRC markers | Failing endpoints | Bond vias | Cross-tier nets |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| ibex | 2,317.54932 | 2,521.87344 | 0.0213 | 92,933.19 | −10.93 | −162.89 | 99 | 44 | 399 | 638 |
| gcd | 35.92512 | 55.75392 | 0.000778 | 1,000.43 | −7.1 | −15.47 | 72 | 3 | 42 | 94 |

Six of the eight final files in the sealed inventory (DEF, ODB and Verilog for both cases) have identical sha256 in
all three replicates (`result.json`, `final_outputs_sha256`). The two final SDC files differ only in line 3, the generation
timestamp comment, for both cases in all three replicates. The SPEF files are outside the inventory; their raw
hashes differ, and their contents match once the `*DATE` line is excluded. These are the same `ibex` metrics as the
S8 dry run. The reported metrics and the six final-file hashes matched across the three observed sessions, but G1
did not register a mixed-CPU comparison, so this does not settle repeatability across CPUs.

## Next

G1b (`gates/g1b/draft.md`, a dated draft made after this result, awaiting owner confirmation of its bars) would
report the CPU instead of requiring it to match. It would repeat the measurement with fresh replicates, without
changing G1's rule or reusing its replicates to pass. Until G1b runs, G2 and G3
use the r1 layout as a fixed input, not as a repeatability claim.
