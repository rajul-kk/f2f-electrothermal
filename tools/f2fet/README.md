# `f2fet` — Face-to-Face Electrothermal Chain CLI

Command line for building folded face-to-face (F2F) two-tier stacks, preparing two-tier power maps,
building content-addressed linear thermal operators, and computing certified electrothermal runaway
margins. Uses `_g2.py`, `_g4.py` and `_g4b.py` (the parts of G2's `dry_stack.py`, G4's `dry_loop.py` and
G4b's `dry_perron.py` it needs, copied unchanged) and installed `opentsense` modules.

## Running

Installed with the repository (`pip install -e` of an OpenTSense checkout, then `pip install -e .` at the root):

```bash
f2fet <command> [options]
```

Without installing, put `tools` and the OpenTSense checkout on `PYTHONPATH` and run `python -B -m f2fet`.
OpenTSense's data files are read from `OPENTSENSE_ROOT` if set, else from the checkout `opentsense` is imported
from.

Host launcher (runs inside the pinned solver image `sha256:76e2685256694157a3b1937008377de4f8554be7b712776f88dbbde878716e98`,
stages code read-only, mounts `--in` paths read-only, writes `inputs.sha256` and `status.txt` beside
outputs, and enforces private cgroup RAM measurement):

```bash
bash tools/f2fet/f2fet.sh \
  --out <host_out_dir> \
  [--opentsense <opentsense_repo>] \
  [--in <name>=<host_path>]... \
  [--cache <host_cache_dir>] \
  [--memory 6g] [--cpus 4] [--timeout 900] \
  [--slot <job>:<class>:<gb>:<min>] \
  -- <command> [container_args...]
```

`--opentsense` defaults to the same checkout as above. `--slot` needs `SLOTS_PY`, the path of the `slots.py`
job-slot tool.

Inside the container, `--out` is mounted at `/out`, `--cache` at `/cache`, and each `--in <name>=<path>`
read-only at `/in/<name>`. Pass container paths (`/out`, `/cache`, `/in/<name>`) to the subcommand.

---

## Commands

### `f2fet stack`

Builds a folded F2F two-tier stack via `_g2.py` (`build_stack`, `StackParams`) and
`opentsense.stack.model`.

- **Inputs**:
  - `--out <dir>` (required): output directory.
  - `--n <16|32|64>` (default `16`): die grid cells per side (64 is the n16 stack on a finer grid).
  - `--variant {f2f,m3d}` (default `f2f`): `m3d` swaps the upper die and hybrid bond for a 100 nm silicon film
    (k 65) on a 100 nm ILD (k 1.38), values from `docs/m3d-params.md`; the F2F-only options below are refused.
  - `--miv-fraction <float>` (`m3d` only, default `0`): copper MIV area fraction mixed into the ILD's k.
  - `--sublayer-factor <int>` (default `1`): vertical sublayer multiplier (`1` = G2 `n16`, `2` = G2 `n16v2`).
  - `--die-side-um <float>` (default `52.352`): square die side in um.
  - `--beol-thickness-scale <float>` (default `1.0`): BEOL thickness scale.
  - `--beol-k <float>` (default `2.0`): BEOL conductivity in W/(m K).
  - `--hybrid-r <float>` (default `1.2`): hybrid bond area resistance in mm^2 K/W (mutually exclusive with `--bond-metal-fraction`).
  - `--bond-metal-fraction <float>`: Cu area fraction in `[0, 1]` via `opentsense.stack.model.bond_material`.
  - `--si-thickness-scale <float>` (default `1.0`): silicon thickness scale.
  - `--tim-r-scale <float>` (default `1.0`): TIM resistance scale.
  - `--lid-widths <int>` (default `3`): lid side as an integer multiple of die side (`>= 2`).
  - `--cooler-r <float>` (default `0.5`): cooler thermal resistance in K/W.
  - `--name <str>`: optional stack name override.
  - `--package-root <dir>`: OpenTSense root containing `configs/stacks/g71_3d.yaml` and `gates/g93/stacks.py`.
- **Outputs** (in `--out`):
  - `stack.yaml`: serialized OpenTSense stack (LF, verified by `model.load` round-trip).
  - `stack.yaml.sha256`: SHA-256 sidecar.
  - `stack_meta.json`: stack digest, grid, dimensions, plane count, and parameters.

### `f2fet power`

Builds conservative `n x n` two-tier power maps from an authenticated G3 power record or a uniform
power density specification.

- **Inputs**:
  - `--out <dir>` (required): output directory.
  - `--n <int>` (default `16`): target die grid cells per side. Above 32 (G3's map grid) it must be a multiple of
    32; each G3 cell's power is then split evenly over its sub-cells (`power_meta.json` `grid_resample`).
  - Source (mutually exclusive, one required):
    - `--g3-dir <dir>`: G3 power record directory (`power_manifest.json` + `results/<unit>/{receipt.json,maps_32x32.npz}`).
      - Single-unit mode (`_g4.load_g3_unit_power`): `--unit <unit_id>` plus `--power-source {v2-ff,v3-tt,v4-tt-test}` and/or `--manifest-sha <64-hex>`.
      - All-units mode (`_g2.load_g3_workload_maps`): `--all-units [--corner tt] [--manifest-sha <64-hex>]`.
    - `--uniform-density <W/mm^2>`: uniform total stack power density over `die_side_um^2`.
      - `--die-side-um <float>` (default `52.352`), `--bottom-fraction <float>` (default `0.5`), `--leak-share <float>` (default `0.0`).
- **Outputs** (in `--out`):
  - Single-unit / uniform: `power.npz` (`bottom_dyn_W`, `upper_dyn_W`, `bottom_leak_W`, `upper_leak_W`, `bottom_total_W`, `upper_total_W`, `n`), `power.npz.sha256`, `power_meta.json`.
  - `--all-units`: `power_index.json` and `<case_id>/power_total.npz{,.sha256}` per unit.

### `f2fet operator`

Builds or retrieves a linear two-tier thermal operator `R` (`R[i, j] = dT_i / dP_j`) via PACT capture
(`_g4.build_operator` / `opentsense.thermal.response.build`) or 3D-ICE (`opentsense.thermal.run.run_3dice`,
with exact D4 symmetry on centered square stacks unless `--no-d4`).

Uses a content-addressed cache keyed by `SHA-256(stack_sha256 + "\n" + solver + "\n" + image_digest + "\n")`.
Every cached entry is hash-verified against `receipt.json` and `R.npz.sha256`; any hash mismatch or
corruption is refused rather than silently rebuilt.

- **Inputs**:
  - `--stack <path>` (required): `stack.yaml` or directory containing `stack.yaml`.
  - `--solver {pact,ice}` (default `pact`).
  - `--out <dir>` and/or `--cache-dir <dir>` (at least one required).
  - `--stack-sha <64-hex>`: optional expected SHA-256 of `stack.yaml` (refuses on mismatch).
  - `--timeout <sec>` (default `900`).
  - `--no-d4`: disable D4 symmetry reduction for 3D-ICE.
- **Outputs** (in `--cache-dir/<cache_key>/` and/or `--out`):
  - `R.npz` (`R`, `dies`, `die_n`, `ambient_K`), `R.npz.sha256`, `receipt.json` (hashes, matrix diagnostics, L88 cost projection, wall time, container peak RAM, `cache_key`, `cache_hit`).
- **Memory budget**: the projected peak (the solver's own G2 cost prior, plus the dense `R`) is checked against the
  container's cgroup `memory.max`, i.e. `f2fet.sh --memory`; over it, the build is refused (`refused-by-budget`,
  exit 2). Set `--memory` above the printed projection (an n64 PACT operator projects about 20 GiB, 3D-ICE about 14).
  The 3D-ICE projection is low at n64: one steady solve measured 0.53 GiB at n16 and 3.75 GiB at n32 (x7), and n64
  failed to allocate its system matrix on a 32 GiB Kaggle machine (`gates/grid64/record/2026-12-04_grid64-v1-r1`).
  n16 is within 0.37% of n32 on every die peak there, so n16 stays the working grid.

### `f2fet margin`

Computes nominal fixed points (with Newton-vs-Picard B2 check and upper-solution certificate) and
certified runaway scale brackets (`stack`, `bottom`, `upper`) per ambient via
`_g4.compute_mesh_margins` / `two_tier_margins` and `opentsense.thermal.{runaway,electrothermal}`.

- **Inputs**:
  - `--operator <path>` (required): operator directory (`R.npz` + `receipt.json`) or `R.npz` file.
  - `--power <path>` (required): power directory (`power.npz` + `power_meta.json`) or `power.npz` file.
  - `--leak-curve <path>` (required): G92e `result.json` (verified against `G92E_ASAP7_RESULT_SHA` by default) or custom `{"temps_C": [...], "rel_curve": [...]}` JSON.
  - `--out <dir>` (required): output directory.
  - `--ambients <spec>` (default `nominal=300.0,hot=358.15`): comma-separated `name=K` pairs or bare `K` values.
  - `--rtol <float>` (default `1e-4`): bisection relative tolerance.
  - `--operator-sha`, `--stack-sha`, `--power-sha`, `--leak-curve-sha`: optional explicit SHA-256 pins (refuse on mismatch).
- **Outputs** (in `--out`):
  - `margin.json`, `margin.json.sha256`, `receipt.json`.

### `f2fet perron`

Computes left-Perron margin sensitivity (`z`, `w`, `leak`, `hot`, `slope`, `zlow` sets; equal-power and
1.1x leakage perturbations; first-order predictions and tie-margin summaries) per ambient via
`_g4b.py` (`unit`).

- **Inputs**:
  - `--operator <path>` (required): operator directory (`R.npz` + `receipt.json`) or `R.npz` file.
  - `--power <path>` (required): power directory (`power.npz` + `power_meta.json`) or `power.npz` file.
  - `--leak-curve <path>` (required): G92e `result.json` or 5-point (`25..125 C`) curve JSON.
  - `--out <dir>` (required): output directory.
  - `--ambients <spec>` (default `nominal=300.0,hot=358.15`).
  - `--operator-sha`, `--stack-sha`, `--power-sha`, `--leak-curve-sha`: optional explicit SHA-256 pins (refuse on mismatch).
- **Outputs** (in `--out`):
  - `perron.json`, `perron.json.sha256`, `receipt.json`.

### `f2fet sweep`

Runs the Cartesian product of a YAML/JSON sweep specification's `axes` through `stack -> power -> operator
(cached) -> margin` (and optionally `perron`), writing one JSON line per cell tagged with its axes.

- **Inputs**:
  - `--spec <path>` (required): YAML/JSON file with `power` (`mode: uniform|g3`, base power fields),
    `axes` (mapping of axis name to non-empty value list), optional `fixed`, `solver`, `n`, `sublayer_factor`,
    `ambients`, `rtol`, `timeout`, `include_perron`.
  - `--leak-curve <path>` (required): G92e `result.json` or custom `{temps_C, rel_curve}` JSON.
  - `--out <dir>` (required): output directory.
  - `--cache-dir <dir>` (default `<out>/operator_cache`): shared content-addressed operator cache.
  - `--g3-dir <dir>`, `--power-source <name>`, `--manifest-sha <64-hex>`: required when `power.mode == "g3"`.
  - `--package-root <dir>`: OpenTSense root.
  - `--spec-sha`, `--leak-curve-sha`: optional explicit SHA-256 pins (refuse on mismatch).
  - `--include-perron`: also compute `perron` per cell.
- **Outputs** (in `--out`):
  - `cells.jsonl`: one JSON record per cell (`cell_id`, `axes`, `status`, hashes, `cache_hit`, wall times, per-ambient margins).
  - `cells.jsonl.sha256`, `sweep_receipt.json`, `cells/<cell_id>/{stack,power,operator,margin}/`.

## Tests

```bash
python -m pytest tools/f2fet   # pyproject.toml puts tools on the path; OpenTSense installed or on PYTHONPATH
```
