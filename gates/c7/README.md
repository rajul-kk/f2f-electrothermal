# C7: Backside heat-path runaway margin under G3 Ibex program power patterns

Design and bars: [draft.md](draft.md). Imports `dry/c6/c6.py`, `dry/c7/c7a.py`, `dry/c7/c7c.py`, and
`gates/g4c/coupled.py` unchanged.

## Files

- `run_c7.py`: thin runner. Loads G3 `maps_32x32.npz` (dynamic only = `bottom_internal_W + bottom_switching_W +
  upper_internal_W + upper_switching_W`, 2x2 summed 32->16 in row-major order, normalised to `c6.DYN_W_MM2` mean on
  the 1 x 1 mm die), pins every selected `maps_32x32.npz` and `receipt.json` by SHA-256 plus one combined sorted
  digest (`g3_files_sha256`), builds thermal operator `R` once per `(stack, solver)`, loops windows for
  `s_crit_thermal` (retrying once with 4x `max_it`/`picard_it` on non-convergence and recording `retried` plus
  `s_crit_thermal_reason` as `nonconverged`, `bracket_miss`, or `ceiling`) plus reported-only IR at `area_L50_p20`
  (`arm = 1.0`), reruns C7c's validity checks, and checks uniform reproduction against `dry/c7/runs/c7c_v3/c7c.json`
  to `1e-9` relative across every planned `solver x vt x ambient` on the designated stack. `--include-default` appends
  G3's vectorless `default` unit after either window-selection path; passing `default` directly to `--windows` is
  rejected.
- `evaluate.py`: requires explicit unique plan axes (`planned_stacks`, `planned_solvers`, `windows`, `vts`,
  `ambients_K`) whose Cartesian product matches observed case rows exactly; missing, extra, duplicate, malformed, or
  contradictory rows (both non-empty `s_crit_thermal_err` and populated `s_crit_thermal`) -> `INVALID`, never
  excluded. Computes per-BS-stack `s_crit_thermal(bs) / s_crit_thermal(c6.fs_of(bs))` ratios, classifies exclusions
  separately as `nonconverged`, `bracket_miss`, or `ceiling` (`s_crit_thermal >= c6.BRACKET[1] * (1 - rtol)`;
  `s_crit_thermal_hi` is diagnostic only), and substitutes an excluded cell's valid other-solver twin ratio into the
  per-stack max (reported in `twin_substitutions`); only unrecovered (both-solver or single-solver) failures count
  toward the 5% exclusion budget. Checks validity (nonzero `--runner-rc`, `--host-inputs-mismatch`, `> 5%` excluded,
  empty BS stack, incomplete reproduction or >`1e-9` relative diff, empty/missing `stacks`, or failed C7c check ->
  `INVALID`). Gate eligibility (`kind: "gate"`, `gate: "C7"`, `PASS` iff every BS stack max `<= 0.90` / `FAIL` /
  `INVALID`) requires all of: `power_manifest_sha256 == GATED_POWER_MANIFEST_SHA256`, `'default'` among windows, the
  8 C7c stacks, both solvers, 3 Vts, 2 ambients, `grid == 16`, full manifest window match, and complete provenance
  (`power_manifest_sha256`, `g3_files_sha256`, and per-window map/receipt digests matching planned windows; missing
  provenance -> `INVALID`). All other runs (including dry runs on `power_v5` and slices) emit `kind: "diagnostic"`
  (no `gate: "C7"`) and `DIAGNOSTIC_PASS` / `DIAGNOSTIC_FAIL` / `INVALID`.
- `run_c7.sh`: launcher mirroring `dry/c7/run_c7c.sh` (atomic `runs/c7_<tag>` reservation, SHA-256 input pinning
  before/after host PDN and container steps, pinned `opentsense:g93a` image with single-thread BLAS, then host
  verification of `host_inputs.sha256` BEFORE evaluation and `evaluate.py` with `--g3-manifest`, `--runner-rc`, and
  `--host-inputs-mismatch` when applicable so nonzero runner exit or host-input changes always record `INVALID` in
  `result.json` before the launcher exits nonzero).
- `test_c7.py`: host unit tests (map conversion, orientation, normalisation, `power_v5` tamper check and file
  digests, `--include-default` handling, evaluator PASS/FAIL/INVALID, diagnostic vs gate verdicts, ceiling and
  exclusion rules, reproduction completeness, wrapper fixture, launcher failure handling, flat-stage import).

## How to run

Unit tests (host):

```bash
pytest gates/c7/test_c7.py
```

Cost slice (one BS/FS pair, PACT only, 3 windows of `power_v5`):

```bash
bash gates/c7/run_c7.sh slice_v1 gates/g3/record/2026-11-26_power_v5 \
  --stacks fs_kbeol1.2,bs_kbeol1.2_tc50_kbs71 --solvers pact --max-windows 3
```

Full dry run (all 8 stacks, PACT + 3D-ICE, 56 `power_v5` windows; run under a medium slot):

```bash
C:/Users/rajul/.looptools/with_slot.sh D:/Work/open3d-thermal c7-dry medium 2 45 600 gates/c7/c7-dry.log \
  bash gates/c7/run_c7.sh dry_v1 gates/g3/record/2026-11-26_power_v5
```

Gated run (only after registration is queued; pass the gated G3 record dir and `--include-default` for the 16 test
windows + `default`):

```bash
C:/Users/rajul/.looptools/with_slot.sh D:/Work/open3d-thermal c7-gated medium 2 30 600 gates/c7/c7-gated.log \
  bash gates/c7/run_c7.sh gated_v1 <gated_g3_record_dir> --include-default
```

Re-evaluate an existing `c7.json` on host:

```bash
python -B gates/c7/evaluate.py gates/c7/runs/c7_<tag>/c7.json gates/c7/runs/c7_<tag>/result.json
```
