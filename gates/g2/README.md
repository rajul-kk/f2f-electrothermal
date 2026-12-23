# G2: three-solver agreement on the folded Ibex stack, on unseen workload maps — PASS

Registered 23 Nov 2026 ([registration.md](registration.md)) and run the same day on G3's 16 gated TT test-window maps
([G3 README](../g3/README.md)). The verdict and every number below come from
[record/2026-11-23_dry_v6/result.json](record/2026-11-23_dry_v6/result.json.gz) (`verdict: PASS`, `scored_windows: 16`
of `expected_windows: 16`).

## Verdict

| Check | Limit | Worst observed (window, die, pair) | Result |
|---|---|---|---|
| Peak source-layer rise difference | ≤ 1 K and ≤ 4% of the 3D-ICE peak rise | 0.049 K, 0.35% (qrduino w000, upper die, 3D-ICE vs PACT) | PASS |
| Die-field RMS difference | ≤ 2% of the 3D-ICE mean rise | 0.29% (nsichneu w003, upper die, 3D-ICE vs PACT) | PASS |
| Bar-can-fail control: matmult-int w000 × 1.10 in PACT only, must fail the peak bar | must fail | fails on both dies: 1.26 K / 9.7% (upper), 1.51 K / 9.8% (bottom) | PASS |
| Validity: finite fields, control peak at the expected cell, input hashes | | all hold (`validity.pass`); each solver's control peak at bottom tier, die cell (2, 1) | PASS |

All 16 windows × 2 dies × 3 pairs fall inside both bars. **The prediction (PASS) held.**

- **3D-ICE vs PACT gap:** the worst case on these maps, 0.049 K, is well below the 0.136-0.158 K that dry v3 saw on
  the placeholder map at the same mesh. The likely cause, not tested, is that the workload maps put 0.14-0.20× the
  default's power on the upper tier (G3 README).
- **Control peaks:** 3D-ICE 390.398 K, PACT 392.79 K, HotSpot 390.398 K (`validity.control_checks`).

## Reported only

- **Placeholder nominal map at n16v2: not available.** Its HotSpot unit was the run's last unit. It reached the run's
  8,400 s budget and was given a 70 s timeout (receipt `results/n16v2/nominal/hotspot/receipt.json`:
  `TimeoutExpired`). Its 3D-ICE and PACT units finished. The runner therefore exits `rc=1`, but the evaluator scores
  only the registered windows and the control, and the reported block is `null`. Dry v3 already covers this map.
- **n16v3 (3D-ICE and PACT):** skipped for budget (`reported.n16v3_status`).

## Cost and conditions

- **Units:** 54 verified units, 6,847 s of unit wall time:
  - 3D-ICE 1,308 s;
  - PACT 1,686 s;
  - HotSpot 3,854 s.
- **Peak container memory:** 3D-ICE 1.78 GB, PACT 2.29 GB, HotSpot 4.88 GB (`reported.cost`).
- **Elapsed:** 12:50-15:11, against a registered estimate of about 1.5 h.
- **HotSpot cost:** HotSpot averaged about 3.4× its 62.8 s per-unit projection (3,854 s over 18 units, about 214 s
  each). The run went ahead with your per-occasion yes ("just run it") below the 2 GB free-RAM margin, with 0.3 GB
  left. Free RAM fell to 1.9 GB during the run, which likely slowed it (not measured).

## Scope

- **Steady state only.** n16v2 mesh; G3's zero-delay TT power. No silicon calibration.
- **What G4 inherits:** G4's margins rest on the PACT operator. This result is their solver caveat: PACT agrees with
  3D-ICE and HotSpot to within 0.05 K peak on these maps.
