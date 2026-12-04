# G5: sensors on the folded Ibex stack, the right-Perron peak as an early warning, and off-manifold shifts

Gated run 27 Nov 2026, once, under the [registration](registration.md) (queued before the run; its sha256 and the
code's are in `record/2026-11-27_gated/inputs.sha256` and match `registered.sha256`). Validity: no issues
(`verdict.json` `validity_issues: []`). Run: `bash gates/g5/run.sh gated v1`, fields 398 s, score 4.7 s, medium slot.

Population: 48 train windows (12 Embench programs), 16 cal windows (4 programs) for the offsets, and the 16 sealed test
windows (matmult-int, md5sum, nsichneu, qrduino) of G3 power v4. 8 `ring_osc` sensors (4 per tier), chips 16-25.

## Verdicts

| Q | Bar | Result | Verdict | Predicted |
|---|---|---|---|---|
| a | `field_cal` per-run mean RMSE below the average in >= 8/10 runs, per tier | 10/10 bottom, 10/10 upper | **PASS** | PASS |
| a | mean RMSE <= 0.5 K per tier | 0.054 K bottom, 0.058 K upper (average: 0.691 / 0.672 K) | | |
| a control | `mirrored` beats the average in < 8/10 runs | 0/10 | fails, as it must | |
| b1 | lead above the bisection tie in all 16 windows | lead 0.137-0.249%, tie <= 2.0e-5 | **PASS** | PASS |
| b2 | lead >= 2.83% in >= 14/16 windows | 0/16 | **FAIL** | FAIL |
| b control | `x_min` alarms after T_peak in every window | all 16 alarm, control lead <= -13.9% | fails, as it must | |
| c | sensor stuck at ambient dropped in >= 99% of cases | 100% (10 chips x 8 sensors x 16 windows) | **PASS** | PASS |
| d/leak50 | below average 8/10, <= 1.0 K, OOD >= 0.1 in 8/10 | 10/10 both tiers; 0.138 / 0.159 K; OOD 0.578-0.589 | **PASS** | PASS |
| d/leak90 | same | 10/10; 0.335 / 0.483 K; OOD 4.10-4.20 | **PASS** | PASS |
| d/hotspot | same | 10/10; 0.183 / 0.353 K; OOD 0.444-0.462 | **PASS** | PASS |
| d/tier_shift | same | 10/10 both tiers; 0.510 / 0.545 K; OOD 0.307-0.342 | **PASS** | **FAIL** |
| d/pattern/cva6, ihp, tpu | <= 1.0 K per tier | 0.125 / 0.069, 0.129 / 0.067, 0.088 / 0.052 K | **PASS** | PASS |
| d control | nominal test rows' OOD < 0.1 in >= 8/10 runs | 0.025-0.029 in all 10 | fails, as it must | |

Numbers: `record/2026-11-27_gated/verdict.json` (bars, per-question values) and `runs/gated_v1/scores.json`
(gitignored; sha256 in `record/2026-11-27_gated/outputs.sha256`).

## What it means

- **(a) The calibrated field estimate recovers both tiers to about 0.05 K on unseen programs**, 12x better than the
  train mean (per program 0.039-0.094 K, against 0.194-1.096 K for the average; `scores.json`, `ring_osc`, `both`).
  The G86b offset calibration does the work here: uncalibrated, the same sensors give 0.370 / 0.287 K, because each
  ring oscillator carries a 1 K offset (reported only). Calibration also works with fewer sensors on one tier: 8
  sensors on the bottom tier alone give 0.050 / 0.075 K, on the upper alone 0.084 / 0.040 K (reported).
- **(b) The runaway mode's peak does warn first, but only by 0.14-0.25% of the margin**, a quarter or less of what one
  sensor's 1% gain error moves the alarm. On this stack the right Perron vector is nearly flat over the bottom tier
  (probe: x(peak)/x(T-peak) 1.002), so placing a warning sensor at the Perron peak instead of the hottest tile buys
  nothing in practice. The same holds at 358.15 K (lead 0.138-0.250%, reported; every hot boundary certified).
- **(c)** A sensor stuck at ambient is always caught. A sensor frozen at its first reading is never caught (0%,
  reported): within one program the fields barely move between windows, so a frozen reading looks healthy.
- **(d) Off-manifold fields.** The estimator stays within 0.55 K on every shift, and the readings' OOD score flags
  each regime shift: 0.31-4.20 against 0.025-0.029 on the nominal test rows. The runaway approach (leakage at 0.9 of
  the boundary) is the clearest: OOD about 150x the nominal level, RMSE 0.335 / 0.483 K against the average's
  14.8 / 12.8 K.
  - **tier_shift passed against a FAIL prediction, and the reason is the baseline, not the estimator.** `field_cal`'s
    error on the tier-asymmetric split is about the same as in the dry run (0.510 / 0.545 K gated, 0.518 / 0.607 K
    dry). What changed is the average's error: the test programs sit further from the train mean than the cal
    programs, so the average misses by 1.588 / 0.923 K here against 0.758 / 0.524 K on cal. The rank-2 field model
    still does not represent a tier-asymmetric split well (its error is about 9x the nominal 0.054 / 0.058 K), and the OOD
    score sees it only weakly (0.31-0.34, the lowest of the regime arms).
  - **The pattern arms show the stack hides 2D floorplan shapes.** At matched tier totals the cva6, IHP Ibex and
    TPU patterns (power-shape cosine to the train mean 0.36-0.78) give fields the average already matches to
    0.03-0.12 K, and their OOD score is in-distribution (0.004-0.025). They test shape on this n16 stack, not
    robustness to a different 3D floorplan.

## Reported, not gated

- Sleep windows held out of the fit: `field_cal` 1.854 / 0.826 K against the average's 11.0 / 9.2 K (`holdouts`).
- Healthy-sensor drop rate 0 (the check is told 1.10 K noise; the calibrated readings' error is 0.115-0.134 K RMS).
- Per-tier power from the calibrated rises: mean absolute error 0.12 / 0.14 mW against 0.08 / 0.21 mW for the
  train-mean power, so power recovery is no better than the average on the bottom tier.
- Other profiles (`scores.json`): `field_cal` 0.05 / 0.04 K (`ideal_gauss`), 0.06 / 0.05 K (`bjt_trimmed`),
  0.11 / 0.13 K (`dts_1c`).

## Limits

- One stack (G4 n16, Ibex r1 layout), TT power, steady state, 300 K ambient for the bars.
- The 1.25x power spread of Embench (FYP G109) limits how far the test windows leave the train manifold; the shift
  arms are synthetic (scaled leakage, a fixed 0.5x / 2x tier split, one hotspot per unit, 2D patterns at matched
  totals).
- OpenTSense from a working-tree copy (HEAD `96e4b618` plus uncommitted G86b `fault.offsets`), hash list pinned.
