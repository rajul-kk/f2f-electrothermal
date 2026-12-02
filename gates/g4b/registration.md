# G4b: left-Perron margin sensitivity on two tiers (gated registration)

Protocol dated **24 November 2026** (zlow verdict rule updated **25 November 2026** per owner decision), after the
[draft](draft.md), dry probe (`record/2026-11-24_dry_v1/summary.json`, sha256 `68b2818a…`), and A15 identity/control
check (`record/2026-11-24_dry_v1/check_summary.json`, sha256 `9eb25e43…`), before any gated run. Bars fixed by the
owner on 24 Nov 2026 (decisions 5–8) and 25 Nov 2026 (can-fail control verdict).

## Question

At the runaway boundary `s*` of the two-tier Pin-3D Ibex stack (G4), do the top-`z` tiles (`z = R^T y`, with `y` the
left Perron vector of `M = R diag(D)`) cause a larger drop in `s*` under an equal-power perturbation than the
top-leakage tiles, does the first-order sensitivity law size that drop, and does G101's leakage-scaling law replicate
on two tiers?

## Seen before registration

Dry probe (`v3-tt`, 9 dry units × 2 ambients = 18 cases; `record/2026-11-24_dry_v1/`):
- All 18 cases certified (base + 10 perturbed brackets per case; 4/4 A15 identity check exact with `zlow` added).
- Equal power (`δ = 1%` of boundary power at `T*`, split over `K = 26` tiles): `drop(z) − drop(leak)` is `+2.96e-4`
  to `+6.54e-4` (tie `2e-5`); `drop(z) ≥ drop(set)` in 18/18 cases (`drop(z) − drop(hot)` is `0` to `+8.3e-6` on the
  16 workload cases and `+3.3e-5` / `+4.1e-5` on `default`).
- First-order law on `z`: `|drop − pred| / drop` is `0.007–0.042` (`0.042` on `default` nominal).
- Leakage `×1.1`: `w = z ⊙ P_leak(T*)` has the largest drop in 18/18 cases; relative error `≤ 0.0018` across the 5
  original sets (`0.005–0.023` on `zlow`).
- Can-fail control (`zlow`, 4 checked cases): loses to `leak` by `1.98e-3` to `3.42e-3`.
- Boundary `peak_T_K` at `s_lo`: `342.0 K` (`crc32/w000`) and `371.9 K` (`default`) at `300 K` (inside G92e's
  `398.15 K` table), versus `406.1 K` and `433.4 K` at `358.15 K` (end-segment extrapolation).

**Prediction: PASS** on all 16 gated `300 K` test windows across `(a1)`, `(a2)`, `(b)`, `(c)`, and the `zlow` control.

## Pinned inputs and settings

Every input, constant, and solver file hash below is hard-coded in `evaluate.py` (A9) and authenticated by SHA-256 in
both `run_gated.py` and `evaluate.py`:

| Input / setting | Pinned value |
|---|---|
| Power source | `v4-tt-test` (`gates/g3/record/2026-11-23_power_v4`) |
| `power_manifest_sha256` | `bb25013aa2dee34294f772afbd39897d5d777a27f4d28df3823e24de19c32b9b` |
| Gated units (16 test windows) | `matmult-int/w000..w003`, `md5sum/w000..w003`, `nsichneu/w000..w003`, `qrduino/w000..w003` |
| Reported-only unit | `default` (vectorless activity, as in G4) |
| Gated ambient | `nominal` (`300.0 K`) only |
| Reported-only ambient | `hot` (`358.15 K`), run and reported with the out-of-table extrapolation caveat |
| Thermal operator mesh | `n16` (`gates/g4/record/2026-11-22_dry_v1/operators/n16`) |
| `stack_sha256` | `9dd5b6a708cfc7697f9cc127d486031d744fecf1d2dec4bed1c89c58035ab291` |
| `R_sha256` | `e96fa5bc3c1e1e92f1966894ed6d3474c19a176fdba9d75b378608cd6886ab13` |
| Leakage curve (`g92e_result_sha256`) | `383d07de2689dbbaa07bfe167102f50204ce3570469be54ac9ffade6a6b15919` (ASAP7 RVT TT 0.7 V, 25–125 °C) |
| Solver constants (`dry_perron.py` + `check_summary.json`) | `K = 26`, `scale = 1.1`, `power_frac = 0.01`, `rtol = 1e-5`, `tie = 2e-5` (fixed), `max_it = 400`, `t_cap = 1000.0`, `base_bracket_bounds = [1e-2, 1e6]`, `rebracket_factors = [0.5, 1.5]` |
| `dry_perron_sha256` (`gates/g4b/dry_perron.py`) | `1b24f203b0fd9d717840549b33c95ae02cdf475bb799da3f014ffa5ee2387afd` |
| `dry_loop_sha256` (`gates/g4/dry_loop.py`) | `56ad517ce41d19b07562c1643989ae2a4fb037d0e5dcca39eb60ed5eab43cbca` |
| `opentsense_solver_sha256` (sorted `relpath + NUL + bytes`) | `0ba30a2036ff128060a03f7ce9802867b92f781600253a6da47598f1dc99d7aa` covering `opentsense/__init__.py`, `opentsense/thermal/__init__.py`, `opentsense/thermal/electrothermal.py`, `opentsense/thermal/runaway.py` (all transitive `opentsense` modules imported by `runaway` and `LeakModel`) |
| `opentsense_git_head` | Recorded in `settings` per unit and in `summary.json` (checked identical across resume and evaluation; HEAD at registration: `9987e5c53ebe341dc2ae94af0df81d703ec71768`). At registration the working tree's `electrothermal.py` (docstrings only, AST-equal to HEAD) and `runaway.py` (code: `operator`, `upper_solution`, `lowest_fixed_point`, the Picard check) are ahead of that HEAD by queued, not yet landed opentsense commits (blobs `ba0fdff1…`, `fb5c8a19…`). Both files were last changed 24 Nov 02:08, before the dry probe (24 Nov, about 18:30–19:07), so the dry and gated runs use the same solver bytes. The solver sha above pins them; HEAD is recorded for provenance only |
| Execution environment | G4 pinned image `sha256:76e2685256694157a3b1937008377de4f8554be7b712776f88dbbde878716e98`. `opentsense` is **not baked into this image**; as in `gates/g4/run_g4_dry.sh`, `opentsense` is staged/mounted into the container on `PYTHONPATH` (and its solver files are authenticated by `opentsense_solver_sha256`). |

## Fixed bars (every gated test window at `300 K`, 16 cases)

| # | Check | Bar |
|---|---|---|
| `(a1)` | Inter-tier separation from leakage (equal power) | `drop(z) ≥ drop(leak) + 2e-5` in all 16 gated cases |
| `(a2)` | Non-inferiority (equal power) | `drop(z) ≥ drop(set) − 2e-5` for every baseline set `set ∈ {hot, w, slope, leak}` in all 16 gated cases |
| `(b)` | First-order law on `z` (equal power) | `drop(z) > 2e-5` and `|drop(z) − pred(z)| / drop(z) ≤ 0.10` in all 16 gated cases |
| `(c)` | G101 replication on two tiers (leakage `×1.1`) | `drop_leak(w) ≥ drop_leak(set) − 2e-5` for every baseline set `set ∈ {z, leak, hot, slope}` in all 16 gated cases |
| `zlow` | Can-fail control (equal power, A15 / L92) | Bottom-26 `z` set (`zlow`) must miss bar `(a1)`: `drop(zlow) < drop(leak) + 2e-5` in all 16 gated cases (owner, 25 Nov: a can-fail control that does not fail gives `INCONCLUSIVE`) |

## Validity (else `INCONCLUSIVE`, checked before bars per L59/L94)

1. **Completeness and end marker:** `summary.json` carries `complete == true`, `end_marker == "G4B_GATED_COMPLETE"`,
   and a `units` dict whose exact key set equals the 34 expected keys (`17` units × `2` ambients). `evaluate.py`
   independently verifies that all 34 per-unit JSON files exist on disk, parse as JSON objects, and match
   `summary.json`.
2. **Pinned inputs and settings (A2, A9, L85, L93):** `source`, `power_manifest_sha256`, `stack_sha256`, `R_sha256`,
   `g92e_result_sha256`, `dry_perron_sha256`, `dry_loop_sha256`, `opentsense_solver_sha256`, `opentsense_git_head`,
   and registered constants (`K`, `scale`, `power_frac`, `rtol`, `tie`, `max_it`, `t_cap`, `base_bracket_bounds`,
   `rebracket_factors`, `mesh`) match the hard-coded registration constants in `evaluate.py`, in `summary.json`, and
   in every per-unit JSON (plus on-disk re-hashing of G3 `receipt.json["maps_sha256"]` and `maps_32x32.npz`,
   operator `R.npz`, and G92e `result.json` when `--g3-dir`/`--ops-dir`/`--g92e` are supplied). Every unit carries a
   valid `maps_sha256`, `len(tiles) == K` per set, and `delta_W == power_frac * total_power_W / K`.
3. **Positivity and table domain (gated `300 K` cases only):** `R_min ≥ 0` (finite); on every gated `300 K` case,
   `D_min ≥ 0` (finite) and `peak_T_K ≤ 398.15 K` (strictly inside G92e's leakage table). Any `D_min < 0`, table
   exceedance, or uncertified bracket on reported-only cases (`hot` `358.15 K` and `default`) is recorded under
   `reported_only_cases[key]["issues"]` and does not void the `300 K` gate.
4. **Certificates and finiteness (L78, L94):** On every gated `300 K` case, the base bracket (`s_lo` upper solution,
   `s_hi` Tarski runaway, `not_converged_probes == 0`) and all 12 perturbed brackets (`6` sets × `{power, leak}`) are
   certified, and all primary metrics (`s_star`, `drop`, `pred`, `D_min`, `peak_T_K`, `z_tier_ratio`, `bottom_share`)
   are finite.
5. **Can-fail control precedence (owner, 25 Nov):** If `zlow` fails to miss bar `(a1)` on any gated `300 K` case, the
   verdict is `INCONCLUSIVE` (checked ahead of `(a1)`–`(c)`).

## Reported only (not gated)

- `drop(z) − drop(hot)` on every gated `300 K` case (and `pred(z) − pred(hot)`).
- Set overlaps (`overlap`), per-set `bottom_share`, `z_tier_ratio`, `peak_x_tile` vs `peak_T_tile` (G5 question),
  `picard_it`, and per-unit `wall_s`.
- All 16 test windows at `hot` (`358.15 K`), with `exceeds_g92e_table_398_15K` and any per-case `issues` recorded
  explicitly (end-segment extrapolation caveat).
- The `default` (vectorless) arm at `300 K` and `358.15 K`, as in G4.

## Cost (A10)

Dry probe measured `66.8–336.6 s` per case (`2,017 s` for 18 cases; `96–136 s` with `zlow` on the 4-case check,
`record/2026-11-24_dry_v1/run.log`). Projected for 17 units × 2 ambients = 34 cases with `zlow`: **~60–90 min wall**,
`< 0.2 GiB` RAM (light/CPU-only Python + NumPy).

## Lints checked

- **A2 / A9 / L85 / L93:** Every input SHA, solver file SHA (`dry_perron.py`, `dry_loop.py`, `opentsense` thermal
  solver files), and registered constant is checked by both `run_gated.py` (pre-flight and on cached resume) and
  `evaluate.py` (independently against hard-coded registration constants).
- **A4 / L58:** Equal `δ`, bracket bounds, and `rtol` across all sets in a case; `358.15 K` and `default` excluded from
  gating cleanly with matching validity scope and explicit disclosure.
- **A6 / A8:** `run_gated.py` and `evaluate.py` import only public symbols from `gates/g4/dry_loop.py` and
  `gates/g4b/dry_perron.py` without duplicating physics; `dry_perron.py` itself calls `dry_loop._certified_bracket`
  (unchanged from the dry probe and pinned by `dry_perron_sha256` and `dry_loop_sha256`).
- **A14 / A17 / L42 / L67:** Per-unit atomic JSON writes with settings/solver-SHA/maps pin check on resume;
  `summary.json` rewritten atomically after every unit; positive end marker written only after full completion.
- **L59 / L77 / L83 / L94:** Validity, finiteness, and `zlow` control checked before bars; `complete` computed from
  verified units (never hard-coded); `evaluator_sha256` recorded on every result including early `INCONCLUSIVE`;
  `manifest.json` written by the runner.
