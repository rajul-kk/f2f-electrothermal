# G5: sensors on the folded Ibex stack, the right-Perron peak as an early warning, and off-manifold shifts (gated registration)

Protocol dated **26 November 2026**, written after the [draft](draft.md), the free probe (`dry/probe-v1.json`) and dry
runs v1-v4 on the cal programs (`runs/dry_v{1,2,3,4}/`, gitignored; dry v4 ran the registered code and its verdict and
input hashes are copied to `record/2026-11-26_dry/`). No gated run has started and no test window has been read by G5.

**Who set the bars.** The owner delegated the task graph on 23 Nov (`goals.md` decision 7, owner: "do the rest and
finish the task graph without me having to prompt you") and, on 26 Nov, asked that G5 also gate manifold-breaking regime
and floorplan shifts. The bars below were set by the agent from the dry floors under that delegation; they are recorded
as `goals.md` decision 8. Changes after this date are dated amendments with their reason; the gated run is done once.

## Questions

- **(a) Recovery.** With 8 `ring_osc` sensors (4 per tier) on G4's n16 stack, how well is each tier's temperature
  field recovered on the 16 sealed test windows (matmult-int, md5sum, nsichneu, qrduino) by the G86b-calibrated
  field estimator?
- **(b) Early warning.** As leakage scales toward the runaway boundary, does a sensor at the train-mean right Perron
  vector's peak alarm earlier than one at the train-mean hottest tile?
- **(c) Failed sensors.** Does G86b's check catch a sensor stuck at ambient?
- **(d) Off-manifold shifts.** Do the estimator and the readings' OOD score hold up on fields the model never saw: the
  runaway approach (leakage at 0.5 and 0.9 of s_lo), a tier-asymmetric power split, a localized hotspot, and three 2D
  designs' power patterns placed on this stack (power-pattern shifts on the n16 stack, not new 3D stacks)?

## Inputs (pinned)

| Input | Pin |
|---|---|
| Train: crc32, idle | G3 power v3 (TT), `power_manifest.json` sha `g4.G3_POWER_SOURCES["v3-tt"]` |
| Train: 10 more programs; cal: depthconv, slre, wikisort, xgboost | G3 power v5 (TT), `record/2026-11-26_power_v5/power_manifest.json` sha `08774ef6e293487be9f3b722891fcb22a53c9ae51c5e0e049a514b512713909a`; same archive, Liberty, image and corner as v3; simulation record `2026-11-26_dry_v3` COMPLETE rc=0 |
| Test (gated only) | G3 power v4, the 16 sealed windows, sha `g4.G3_POWER_SOURCES["v4-tt-test"]` |
| Thermal operator | G4 dry v1 n16 R, `R_sha256` pinned in `g4.G4_DRY_V1_OPERATOR_PINS`; leakage curve FYP G92e (`G92E_ASAP7_RESULT_SHA`) |
| OpenTSense | working-tree copy `runs/otsnap` (49 files; hash list `runs/otsnap.sha256` sha `47f02f79e445cb34cf5c076b13e0f8507c0458eea82a62825ed52baba88f00c7`; HEAD `96e4b6189f9d388d016489b912a30ede3a530e05` at copy time), because G86b's `fault.offsets` is not in a commit |
| Pattern arms | FYP G75 cva6 / IHP Ibex per-instance power with G52 / G53 placements, G100 TPU maps; gated windows cva6 k2, k4 (k3 refused by the 1% unplaced-power rule, 1.01%), ihp k2-k4, tpu W2-W3; every file's sha256 is written to `fields.json` |
| Code | `registered.sha256` (g5.py, evaluate.py, run.sh, gates/g4/dry_loop.py), checked by `run.sh gated` before any test window is read |

Chips 16-25 (dry used 1-5), salt 5, sensor profile `ring_osc` (offset 1 K, gain 1%, step 0.25 K, noise 0.1 K), field
model `GaussianField(energy=0.9999)` on the 48 train windows (rank 2 in the dry runs), sites `greedy_a` 4 per tier.
Offsets from the 16 cal windows; scored rows: the 16 test windows (one fold, 10 runs).

## Bars (primary profile `ring_osc`, layout `both`; `evaluate.py` BARS)

| Q | Bar | Dry value (cal; v2) | Predicted |
|---|---|---|---|
| a | `field_cal` per-run mean RMSE (over the run's programs) below the train-mean average's in >= 8 of 10 runs, per tier | 10/10 both tiers | PASS |
| a | `field_cal` mean RMSE per tier <= 0.5 K | 0.067 / 0.056 K; train leave-one-compute-program-out largest single chip 0.342 K (aha-mont64, upper) | PASS |
| a control | the `mirrored` readings beat the average in < 8 of 10 runs, else INCONCLUSIVE | 0/10 | fails, as it must |
| b1 | lead = 1 - m(x_peak)/m(T_peak), m = s_alarm - 1, above the bisection tie (2 rtol s/m) in every nominal-ambient test window | lead 0.145-0.232% on all 16 cal windows; tie <= 2.4e-5 | PASS |
| b2 | lead >= 2.83% (two independent 1% gain errors at 2 sigma) in >= 14 of 16 windows | 0 of 16 | **FAIL** (predicted: the runaway mode is nearly flat over the bottom tier, probe x ratio 1.002) |
| b control | the `x_min` site alarms later than T_peak (or never) in every window, else INCONCLUSIVE | control lead <= -14% | fails, as it must |
| c | a sensor stuck at ambient is dropped by G86b's check in >= 99% of (chip, sensor, window) cases | 100% | PASS |
| d (beat) | `leak50`, `leak90`, `hotspot`, `tier_shift`: `field_cal` below the average per tier in >= 8 of 10 runs | 10/10 except `tier_shift` upper 5/10 | PASS; **`tier_shift` FAIL** |
| d (abs) | every arm, `field_cal` mean RMSE per tier <= 1.0 K (the profile's offset sigma; a no-blow-up bar, the only bar on the level-matched pattern arms) | max 0.523 K (`leak90`), 0.607 K (`tier_shift` upper) | PASS |
| d (OOD) | `leak50`, `leak90`, `hotspot`, `tier_shift`: mean `mahal2/m` >= 0.1 in >= 8 of 10 runs | 0.45-4.37 (`tier_shift` 0.30-0.41) | PASS |
| d control | the nominal test rows' mean `mahal2/m` < 0.1 in >= 8 of 10 runs, else the OOD part is INCONCLUSIVE | 0.010-0.023 per run (cal) | fails, as it must |

`mahal2/m` sits far below 1 in distribution (0.006-0.026 per program on cal) because the told noise (1.10 K, offset
term included) is several times the reading error left after calibration; the 0.1 threshold is about 4x the largest
cal value, and the control above checks it on the test rows themselves.

Reported, not gated: the uncalibrated `field` estimator (dry: worse than the average, 0.278 / 0.250 K, because of the 1 K
offsets); the other three profiles and the one-tier layouts; peak-tile errors; the healthy-sensor drop rate (dry 0;
the check uses the told 1.10 K noise on calibrated readings, as G86b's `run.py` does, so it cannot fail); a sensor frozen
at its first reading (dry: 0% detected; the fields barely move between windows of one program); per-tier power
recovery; the 358.15 K alarms (a failed solve there is recorded, not raised); the train holdouts (sleep windows held
out: `field_cal` 1.90 / 0.87 K vs the average's 11.0 / 9.2 K); each arm's power-shape cosine to the train mean.

## Validity (any failure makes the affected verdicts INCONCLUSIVE, never FAIL)

`evaluate.py validity()` recomputes from the files: the fields.npz hash chain; settings against the pins (ambient,
rtol, delta, R and G92e shas); salt and chip list; units, their order and power manifests against `population("gated")`;
alarms for every test unit at both ambients exactly once; the score runs exactly profiles x layouts x chips x folds with
the fold's programs; warning sites and primary sensor sites recomputed from the train fields; row counts and finiteness
of T, x and the shifted fields; the pattern sources against `PATTERN_WINDOWS["gated"]` with <= 1% unplaced power; every
shift arm with its expected row count in every primary run; holdouts for every chip and group. Empty or partial data
cannot pass a bar (a, c and d require the full run count).

## Run

`with_slot.sh ... g5-gated medium 2 60 240 gates/g5/gated-v1.log bash gates/g5/run.sh gated v1`, once, after this
registration and the code it names are queued. Cost from the dry runs: fields about 6 min, score under 1 min.
