# G5 draft: sensors on the folded Ibex stack, and the right-Perron peak as a runaway early warning

Draft, 26 Nov 2026. Task `g5-sensors` (`goals.md` row D). Proposed bars below; the dry run on cal sets them.

## Questions

- **(a) Recovery.** With a few realistic sensors on the two-tier Ibex (G1 r1 layout, G2's n16 stack, G4's leakage
  loop), how well is each tier's temperature field recovered on programs the estimator never saw, and does the
  offset calibration without true temperature that FYP G86b introduced help or hurt here?
- **(b) Early warning.** Does a sensor at the right Perron vector's peak (the runaway mode) warn earlier, as leakage
  scales up toward the runaway boundary, than a sensor at the hottest tile? G4b found the peak-x tile differs from
  the peak-T tile in 15 of 16 gated windows (`gates/g4b/README.md` section 4).
- **(c) Failed sensors.** Does G86b's check (offsets on cal, then leave-one-out z with a Bonferroni threshold) keep
  false drops low and catch a sensor stuck at ambient on this stack?

## Free probe (`dry/probe.py`, `dry/probe-v1.json`; the 8 G3 v3-tt dry windows, 300 K, 34 s)

| Quantity | Value | What it means |
|---|---|---|
| Within-tier spread of T, compute windows | 0.22-0.23 K bottom, 0.09 K upper | the tiers are nearly isothermal (Ibex is small) |
| Peak rise over ambient | 17.3-18.0 K compute, 5.4 K idle sleep | the signal is the tier level |
| Between-window std of T per tile | median 5.59 K bottom, 4.67 K upper | mostly compute vs sleep |
| x-peak vs T-peak tile | different tiles (138 vs 164 compute; 54 vs 138 sleep), both on the bottom tier | as G4b |
| x(peak) / x(T-peak) | 1.0019-1.0022 | the runaway mode is nearly flat over the bottom tier |
| Rise since s = 1 at 0.99 s*, x-peak vs T-peak site | 21.382-21.383 vs 21.336-21.340 K (compute windows) | a 0.2% difference |

So (a) is mostly a tier-level estimation problem, and the size of (b)'s effect (about 0.2% of the rise) is far below a
ring-oscillator sensor's gain error (1% sigma per sensor in G102's `ring_osc` profile, `opentsense/estimate/sensor.py`).
(b) is therefore registered with "no practically earlier warning" as a legitimate, predicted outcome: the tie (b1) comes
from the bisection's tolerance, the practical bar (b2) from the sensor's gain error.

## Populations (L23, A4)

| Split | Programs (G84 `programs_by_split`) | Windows | Power source | Used for |
|---|---|---|---|---|
| train | aha-mont64, crc32, edn, huffbench, idle, nettle-aes, nettle-sha256, picojpeg, sglib-combined, statemate, tarfind, ud | 48 | crc32/idle: G3 power v3 (TT); others: G3 power v5 (TT), new | field model, sensor sites, warning sites |
| cal | depthconv, slre, wikisort, xgboost | 16 | G3 power v5 | offsets; the dry run's scored set (2 programs to 2, both ways) |
| test | matmult-int, md5sum, nsichneu, qrduino | 16 | G3 power v4 (sealed) | the gated run only |

Four windows per program by G3's rule (`dry_adapter.schedule_crc32_windows`, evenly spaced in the marked compute
interval; idle by its phase rule). The new windows come from G3's own simulation and TT power stages, unchanged, run
on the 14 extra programs (`run_g5_data.sh`; G3's `smoke.py` and `dry_adapter.py` gained the programs' hex pins, G81b
marker spans and cost priors, nothing else). The vectorless `default` unit is used nowhere. The Embench programs on Ibex
are similar workloads (mean dynamic power 5.66-7.06 mW over 20 programs, a 1.25x spread; FYP G109 `draft.md`, dry build
on TT activity), so the train/test split is a split of programs, not of very different workloads.

## Thermal model (unchanged from G4)

n16 PACT operator `R` (G4 dry v1, `R_sha256 e96fa5bc…`), dyn = G3 internal + switching, leakage = G3 TT leakage x
G92e's RVT curve, scale s, ambient 300 K (358.15 K reported only for (b), as G4b). Fields T are the fixed points at
s = 1; total power P = dyn + leakage at T. 512 tiles, bottom tier first.

## Estimators and sensors (a, c)

- Field model: `opentsense.estimate.field_model.GaussianField`, energy 0.9999, fitted on train fields.
- Sites: `placement.greedy_a` on the train field, 4 per tier (`both`, primary); also 8 on the bottom only and 8 on
  the upper only (reported: can one tier's sensors read the other?).
- Sensors: `sensor.Chip` draws per (salt 5, profile/layout, chip): profiles `ring_osc` (primary), `ideal_gauss`,
  `bjt_trimmed`, `dts_1c`; noise told = the profile's datasheet total at the sites over train (G102's rule).
- Estimators on the scored rows: `average` (train mean), `field` (uncalibrated), `field_cal` (G86b offsets from the
  cal rows subtracted), and the can-fail control `mirrored` (readings reflected about the train mean at the sites;
  its error is about twice the average's by construction).
- Faults (primary profile and layout): `fault.repair` at alpha 0.01 over 8 sensors on calibrated readings; healthy
  drop rate; each sensor in turn stuck at ambient and frozen at its first scored reading.
- Power (reported only): Gaussian power prior from train P, readings = R p + noise; per-tier power error.
- Chips: dry 1-5, gated 16-25. OpenTSense: a copy of the working-tree package taken 26 Nov 16:3x
  (`runs/otsnap`, 49 files hashed in `runs/otsnap.sha256`, HEAD in `runs/otsnap.head`), because `fault.offsets`
  (G86b) is not in a commit yet; the record carries the hashes (c6 v3 precedent).

## Early warning (b)

- Sites from train only: `x_peak` = argmax of the mean right Perron vector at s = 1; `T_peak` = argmax of the mean
  T; control `x_min` = argmin of the mean x. Per-window sites would be oracle placement and are not used.
- Per test window: alarm scale s_a(site) = the smallest s with a noise-free rise at the site over its s = 1 value of
  delta = 1 K, bisected to rtol 1e-5 on [1, s_lo]. Lead in margin above nominal, m = s_a - 1 (a sensor's gain error
  moves the alarm in m, not in s): lead = 1 - m(x_peak) / m(T_peak); tie = 2 rtol s_a / m per window. A site that
  never alarms below s_lo counts as alarming at infinity; a missing x_peak alarm makes the window INCONCLUSIVE.
- Calibrated readings keep the profile's full told noise (offset term included) in the posterior and the fault check,
  as G86b's `run.py` does (`chip()`, one `noise` for raw and calibrated readings); not re-tuned here.
- Reported per chip: the alarm with each sensor's gain error (rise x (1 + g) reaches delta), from a 40-point rise
  curve per window.
- An absolute-temperature alarm (reading above a limit) favours the hottest tile by construction; reported only.

## Shift arms (d): fields off the Embench manifold (owner directive relayed 26 Nov)

The Embench programs span only 1.25x in power (FYP G109, above), and on this stack the compute windows' tier means sit
within 14.7-18.4 K (bottom) of ambient (dry v1, `runs/dry_v1/fields.npz`). So the Embench test windows alone do not test
the estimator off that manifold. G5 adds arms the estimator was not fitted on, scored with the same chip, sites and offsets:

| Arm | What | Scored on (dry / gated) |
|---|---|---|
| `leak50`, `leak90` | the same window at leakage scale 0.5 and 0.9 of its s_lo (the runaway approach) | cal units / test units |
| `tier_shift` | bottom-tier dynamic power x0.5, upper x2 (a tier-asymmetric power split) | cal / test |
| `hotspot` | +30% of the unit's dynamic power in a 3x3-tile cluster, tier and place fixed by the unit name (crc32 seed) | cal / test |
| `pattern/cva6`, `pattern/ihp`, `pattern/tpu` | a 2D design's 16x16 power pattern (FYP G75 cva6 / IHP Ibex per-instance power on the G52 / G53 placements; G100 TPU maps) put on both tiers at the train-mean tier totals, with Ibex's train-mean leakage. **Power-pattern shifts on this n16 stack, not new 3D stacks**; never pooled with the Ibex windows | dry: cva6 k0-k1, ihp k0-k1, tpu W1; gated: cva6 k2 and k4 (k3 refused: 1.01% of its power on unplaced instances, over the 1% rule), ihp k2-k4, tpu W2-W3 |
| `holdouts` (reported; dry: the (a) bar's floor) | the field model and sites refitted without idle's two `wfi` sleep windows, and without each train program in turn, scored on the held-out windows | both (train windows only) |

Reported per arm: RMSE per tier of average / field / field_cal and the readings' out-of-distribution score
(`Posterior.mahal2 / m`). It is far below 1 in distribution here (0.006-0.026 on the cal rows, dry v2): the told noise
(1.10 K, offset term included) is several times the reading error left after calibration, so the OOD bar is set
against the cal rows, not against 1. Real floorplan changes (M2's monolithic variant, a Pin-3D TPU) are
separate gates.

**Group count.** The calibration offsets need cal windows from programs outside train and test, not a group
bootstrap: with sign bars over chips and programs (as G102/G106), four cal programs (16 windows) are enough, and the
14 extra programs (one G3 simulation pass, `run_g5_data.sh`) give train 12 programs and cal 4. Running all 20 windows
per program is not needed for that.

## Bars

Set from dry runs v1-v4 on the cal programs and the train holdouts; registered in `registration.md` with the dry
values and the predicted verdicts.

## Lints checked

| Lint | What this design does |
|---|---|
| L23, A4 | One population table; field model, sites and warning sites from train only; offsets from cal only; test read only in `gated` mode (`population`) |
| L110 | Every threshold (delta, the alarm's tie, the RMSE bar) is fixed on cal or from the sensor profile, never on test |
| A2 | The new power units are checked like G3's (V1-V5 in G3's own runner and power stages) before G5 reads them |
| A10 | Probe cost 34 s for 9 units; data generation from G3's measured per-unit cost |
| A15 | The free probe's T at s = 1 is the G4 model; the gated fields reuse the same functions |
| A17 | fields and scores are separate stages; each writes atomically with a `complete` marker and a hash chain (fields.npz sha in fields.json, checked by score) |
| L94, L107 | `population("dry")` cannot return test rows; the gated run is one call |
| L108 | The evaluator recomputes the controls and bars from scores.json and fields.json |
