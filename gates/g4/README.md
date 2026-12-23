# G4: electrothermal fixed point and certified runaway margin on unseen workloads — PASS

Registered 23 Nov 2026 ([registration.md](registration.md)), run the same day on G3's 16 gated TT test-window maps
([G3 README](../g3/README.md)). Verdict and every number below: [record/2026-11-23_dry_v4/result.json](record/2026-11-23_dry_v4/result.json)
(`verdict: PASS`) and [results/margin_g3_summary.json](record/2026-11-23_dry_v4/results/margin_g3_summary.json.gz)
(`status=COMPLETE rc=0`).

## Verdict

| Bar | Limit | Worst observed | Result |
|---|---|---|---|
| B1 analytic control (`critical_scale` against `critical_scale_1tile`) | rtol 1e-4 | within 1e-4 | PASS |
| B2 Newton against Picard on converged fixed points | ≤ 1e-6 K | 6.3e-13 K | PASS |
| B3 brackets: width / rho(s_lo) / not_converged | ≤ 1e-4 / ≥ 0.97 / 0 | 7.0e-5 / 0.988 / 0 | PASS |
| B4 mesh stability, abs(s*_n16v2 / s*_n16 − 1) | ≤ 1% | 0.21% | PASS |
| Validity: pins, R ≥ 0, leakage curve monotone, certificates | | all hold (`validity.pass`) | PASS |

All 16 windows × 2 ambients × 2 meshes scored (`test_window_count`). Prediction (PASS) held.

## Margins (n16, `margin_g3_summary.json`)

| Ambient | Stack s*, test windows | By program | Bottom-tier peak (K) | Default arm s* (reported) |
|---|---|---|---|---|
| 300 K | 557.5-598.7 | matmult-int 585-587, md5sum 558-599, nsichneu 575-584, qrduino 569-581 | 315.1-317.7 | 244.5 |
| 358.15 K | 64.5-67.8 | 64.5-67.8 across programs | 373.4-376.0 | 32.5 |

- The bottom tier limits the stack in every unit, as in the dry runs.
- Measured activity gives 2.3-2.4× the vectorless default's margin at 300 K and about 2× at 358.15 K, because the
  default puts 11.6 of its 16.8 mW on the upper tier, 4.9-7.1× the workloads' upper-tier power (G3 README).
- The default arm at 358.15 K peaks at 403.2 K, past the end of G92e's leakage table (398.15 K); it is reported
  only. Every test window stays inside the table.

## Cost

17 units, 11.8-15.0 s each, 230 s total, peak container 0.05 GiB (`cost`).

## Scope

G4's thermal operator is G2's dry stack (G4 dry v1 operators, n16 and n16v2). G4's margins rest on the PACT
operator. G2's gated run on these same 16 maps passed (23 Nov, [G2 README](../g2/README.md)): PACT agrees with
3D-ICE and HotSpot within 0.049 K peak and 0.29% RMS. Steady state only; zero-delay power (G3); no silicon calibration.
