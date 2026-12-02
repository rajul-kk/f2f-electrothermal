# G4b: Left-Perron Margin Sensitivity on Two Tiers — **PASS**

- **Date:** 25 Nov 2026
- **Verdict:** **PASS**. `complete: true`, 34/34 unit files found, 16/16 gated cases scored, 0 validity issues. Every
  pinned input was re-hashed on disk by the evaluator (G3 maps, operator `R.npz`, G92e `result.json`). Bars (a1), (a2),
  (b) and (c) hold, and the `zlow` can-fail control failed as designed.
- **Registration:** [registration.md](registration.md), queued with the runner and evaluator (`#290`) and the tests
  (`#291`) before the single gated run.
- **Record:** [record/gated/result.json](record/gated/result.json) (sha256 `c0e705df…`),
  [record/gated/manifest.json](record/gated/manifest.json), [record/gated/run.log](record/gated/run.log).
  `summary.json` (226 KB, sha256 `5d7a7427…`) stays local in `runs/gated/`; the manifest pins it.
- **Run:** `python -B -u gates/g4b/run_gated.py gates/g4b/runs/gated --g92e …`, once, heavy slot, pinned image
  `sha256:76e26852…` (Python 3.14.4, NumPy 2.3.4, `manifest.json`), OpenTSense mounted read-only, `OMP_NUM_THREADS=2`,
  `rc=0`. 34 cases, 20.7–39.0 s each, 848 s in total (`result.json` `cost`). Container memory peaked at 49.6 MiB
  (14 one-minute samples, `runs/gated-mem.log`).
- **Evaluation:** `python -B gates/g4b/evaluate.py gates/g4b/runs/gated --g3-dir … --ops-dir … --g92e …` on the host.
  The runner (`f42033da…`) and evaluator (`5f7ddcb1…`) hashes in the record equal the queued files.

All numbers below come from `record/gated/result.json` and cover the 16 gated test windows (4 programs × 4 windows) at
300 K. A drop is the fall in the runaway boundary `s*` after a perturbation; the tie is 2e-5 (2 × bisection rtol).

## 1. Bars

| Bar | Rule (registration) | Result over 16 cases | Holds |
| --- | --- | --- | --- |
| (a1) z beats leak | `drop(z) ≥ drop(leak) + 2e-5` | `drop(z) − drop(leak)` = +1.98e-4 to +5.52e-4 | yes, 16/16 |
| (a2) z non-inferior | `drop(z) ≥ drop(set) − 2e-5`, set ∈ {hot, w, slope, leak} | smallest margin 0.0 | yes, 16/16 |
| (b) first-order law | `drop(z) > 2e-5` and rel. error ≤ 0.10 | `drop(z)` 0.01684–0.01801; error 0.0090–0.0132 | yes, 16/16 |
| (c) G101 leak law | `drop_leak(w) ≥ drop_leak(set) − 2e-5`, set ∈ {z, leak, hot, slope} | smallest margin +5.81e-5 | yes, 16/16 |
| `zlow` control | `drop(zlow) < drop(leak) + 2e-5` (must fail a1) | `drop(zlow) − drop(leak)` = −2.42e-3 to −1.85e-3 | failed as designed, 16/16 |

Under equal added power, the tiles ranked by the left-Perron weight `z` lower the runaway boundary more than the
tiles ranked by leakage, in every test window, by about 10 to 28 ties (9.9–27.6). The first-order sensitivity law sizes the drop to
within 1.4% (largest error 0.0132). G101's leakage-scaling result replicates on two tiers: `w` = `z` ⊙ leakage has the largest drop under
1.1× leakage in every window.

## 2. Why z beats leak here

`z`, `hot` and `zlow` are pure tier picks: `z` and `hot` take all 26 tiles from the bottom tier and `zlow` takes none
(`bottom_share` 1.0, 1.0 and 0.0 in all 16 cases). `leak` and `slope` take 77–92% of their tiles from the bottom tier.
The mean `z` of the upper tier is 0.858–0.863 of the bottom tier's (`z_tier_ratio`, a ratio of tier means). On
average, then, a bottom-tier tile carries about 1/0.86 ≈ 1.16 times the z weight of an upper-tier tile, and leakage
ranking sends 2–6 of the 26 tiles to the upper tier. Per-tile `z` is not stored, but `z` looks nearly flat within the
bottom tier: `z` and `hot` share only 4–17 tiles yet tie within 1.65e-5 (§4). So the separation from `leak` is most
likely a tier effect. That is an inference: no all-bottom-tier leakage set was run to separate it directly.

## 3. Dry predictions vs the gated run

| Prediction (registration, dry `v3-tt` units) | Gated test windows | Matched |
| --- | --- | --- |
| PASS on (a1), (a2), (b), (c) and `zlow` | PASS on all five | yes |
| `drop(z) − drop(leak)` +2.96e-4 to +6.54e-4 (all 18 dry cases, both ambients) | +1.98e-4 to +5.52e-4 | yes (all above the 2e-5 tie; lower end smaller) |
| `drop(z) − drop(hot)` 0 to +8.3e-6 on workload cases | 0 to +1.65e-5 | yes (inside the tie; reported only) |
| First-order error 0.007–0.042 (all 18 dry cases; 0.042 is `default` nominal) | 0.0090–0.0132 | yes |
| `zlow` loses to `leak` by 1.98e-3 to 3.42e-3 (4 checked dry cases) | by 1.85e-3 to 2.42e-3 | yes |
| 300 K boundary inside the G92e table | `peak_T_K` 339.7–342.3 K (table ends 398.15 K) | yes |

The `default` arm at 300 K is a dry unit and repeats the dry values: the run log shows the same drops to 5 decimals
(`z` 0.02808, `leak` 0.02747).

## 4. Reported, not gated

- **z vs hot (owner decision 5):** `drop(z) − drop(hot)` is 0 to +1.65e-5 on the 16 gated cases, inside the 2e-5
  tie. Both sets take only bottom-tier tiles, so this run cannot separate z from the hottest tiles, although `z` and `hot`
  share only 4 to 17 of their 26 tiles (`overlap_z`). On `default` at 300 K the gap is +3.26e-5.
- **Peak tile:** the peak-`x` tile differs from the peak-temperature tile in 15 of 16 gated cases (all but
  `md5sum/w001`). This is the G5 question and is not tested here.
- **358.15 K (owner decision 7):** all 17 hot-ambient cases are certified, and all 17 put the boundary past the G92e
  table end (403.8–406.4 K on the 16 windows, 433.4 K on `default`), so they rest on end-segment extrapolation. On
  these cases `drop(z) − drop(leak)` is +2.72e-4 to +6.28e-4, the first-order error is 0.0083–0.0139, and `zlow`
  still loses to `leak`. Reported only.
- **Picard iterations** at the boundary: 0 in all gated cases.

## 5. Caveats

- One stack (the Pin-3D Ibex) on one mesh (G4's `n16` operator; `n16v2` not re-run here), and one leakage table
  (G92e ASAP7 RVT). The linear thermal operator `R` comes from PACT (via G2's dry stack, `gates/g4/README.md`);
  OpenTSense solves only the nonlinear electrothermal loop on that `R`.
- The tie (2e-5) is set by bisection resolution, not by physical noise. The a1 margins are 10–28 ties, so they do not
  depend on its exact size.
- The z advantage over leak is most likely the tier split (§2). This run does not show that `z` ranks tiles better
  within one tier.
- 1% equal-power perturbations only, and the 1% is of total power at the runaway boundary (`s*` = 557.5–598.7, where
  leakage exceeds dynamic power), not of nominal power. First-order accuracy at larger perturbations is not tested.
