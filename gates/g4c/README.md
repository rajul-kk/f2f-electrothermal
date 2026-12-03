# G4c: Coupled Electro-Thermal Loop on Two Tiers — **PASS**

- **Date:** 26 Nov 2026
- **Verdict:** **PASS**. Bars B1, B2 and B3 hold on all 16 sealed test windows at both ambients. Every 10× arm stayed
  in scope, so all 32 arms were scored (`verdict.json`: `gated_arms` 32, `x10_reported_only` []). Controls C0–C5 and the
  linearity check pass. The prediction in the registration was PASS.
- **Registration:** [registration.md](registration.md) (sha256 `adaa7355…`), queued as open3d `#321` before the run,
  after the runner (`#319`) and the evaluator (`#320`) (commit-queue ids). The run manifest records the same registration sha256.
- **Record:** [record/2026-11-26_gated/](record/2026-11-26_gated/): `verdict.json`, `manifest.json`, `controls.json`,
  `summary.json`, `run.log`, and `summarize_verdict.py` with its output `summarize_verdict.txt`. Per-case results
  and OpenROAD call logs stay local in `runs/gated_v1/`.
- **Run:** `python gates/g4c/run_gated.py gates/g4c/runs/gated_v1`, run once through `with_slot.sh` (heavy slot,
  2 GB; slot `256e770c` in the event log), `rc=0`. The run log starts at 02:37:06 and the controls start at
  04:04:42 (87.6 min). The log has no end timestamp; `summary.json` was written at 04:06:29 (file time), so the run
  took about 89 min for 17 units, 51 cases and the controls. Peak RAM was not sampled for this run (A15 rerun: 0.68 GB).
- **Evaluation:** `python gates/g4c/evaluate.py gates/g4c/runs/gated_v1`. The evaluator sha256 in `verdict.json` is
  `7337d167…`, the one pinned in the registration.

Unless a row says otherwise, all numbers come from `record/2026-11-26_gated/verdict.json`, via
`summarize_verdict.txt`.

## 1. Bars

| Bar | Rule (registration) | Result | Holds |
| --- | --- | --- | --- |
| B1 convergence | `converged` (max abs ΔT ≤ 1e-4 K and max abs ΔV ≤ 1e-5 V) within 10 iterations, at both ambients | 64 of 64 loops on gated arms `converged`, 3–5 iterations each | yes, 32/32 arms |
| B2 monotone response | 25 °C < 300 K < 358.15 K, strictly, on the single pass and the converged final state: `period_min` moves in the pinned delay sign (+1); per-tier worst VDD + worst VSS sum rises | every arm monotone on both points; `period_min` (ps) base 1574.83 → nominal 1600.97–1623.99 → hot 1696.98–1722.70 | yes, 32/32 arms |
| B3 asymmetry observable | 1× single pass vs the uniform bound at the hotter tier's mean, both at `V_nom`: abs(Δ`period_min`) > 0.1 ps | gap 3.40–4.67 ps; the hotter tier is the bottom tier in all 32 window-ambients | yes, 32/32 |

The `period_min` ranges are from `summarize_verdict.txt` (§6). The smallest B3 gap, 3.40 ps, is 34 times the
0.1 ps bar.

## 2. Controls and validity

| Check | Rule | Result | Source |
| --- | --- | --- | --- |
| C0 host thermal = G4 | max abs ΔT ≤ 1e-6 K on every case | all pass | `summary.json` `c0_all_ok`; recomputed by the evaluator |
| C1 25 °C timing | base timing equals the reference | all pass | `summary.json` `c1_all_ok`; recomputed |
| C2 resistance doubling | `wf = 2` scales its own tier's IR by 2 ± 0.002 and leaves the other at 1 ± 0.001 (bot, up, both) | 1.99925–2.00002 on the doubled tier, 1.0 on the other | `controls.json` |
| C3 tier derate | ×1.10 on one tier's cells or nets moves only the matching rows | max error 1.4e-4 ps over 117–133 rows | `controls.json` |
| C4 PG hookup | PDNSim node rows per net equal the pinned counts (BOT 11316, TOP 10910) on every call | held on every call: the runner raises on a mismatch, and no case is missing | per-call guard; `summary.json` `missing` [] |
| Linearity | IR ratio / tier power ratio within 1e-3, power cut by at least 25% | power ratio 0.50010 / 0.50016, IR ratio 0.50009 / 0.50018 (bottom / upper) | `controls.json` |
| C5 single pass = own uniform bound | relative deviation ≤ 1e-9; the other bound at least 1e-4 away | max deviation 2.2e-16; other bound at least 7.1e-3 away | `summarize_verdict.txt` |
| Validity | no `thermal_*`, `out_of_grid` false, tier peak ≤ 398.15 K | no failures; hotter-tier peak over gated iterations 314.77–376.00 K | evaluator; peaks in `summarize_verdict.txt` |
| 10× scope | worst node ≤ 70 mV and supply ≥ 0.63 V | worst node 44.9–45.6 mV (largest on `md5sum/w002`); no arm excluded | `summarize_verdict.txt` |

## 3. What it shows

Coupling power, temperature and supply through OpenROAD STA and PDNSim converges in 3 to 5 iterations on every
sealed window, even at 10× activity. The response is monotone in ambient temperature. The per-tier temperature
split is visible in timing: the bottom tier runs 2.34–2.59 K hotter than the upper tier at the single pass (§6). Using
one uniform temperature for both tiers (the hotter tier's) shifts `period_min` by 3.40–4.67 ps against the per-tier
single pass. A uniform-temperature model therefore misstates the two-tier timing by about 0.2–0.3% of the period,
in the same direction in every window.

The final-state gap (1.18–3.13 ps) is smaller than the single-pass gap, because the 1× final period is 1.27–2.23 ps
longer than the single-pass one in each window-ambient (B3 gap minus final gap, per row of `verdict.json` `B3`). The likely cause is the IR-lowered supply in the loop, which slows both
tiers; this is an inference, since no run separates the supply effect from the temperature change. The gap is
reported only (owner, 26 Nov).

## 4. Dry predictions vs the gated run

| Prediction (registration, dry v2 on `v3-tt` units) | Gated test windows | Matched |
| --- | --- | --- |
| PASS on B1, B2, B3 | PASS on all three | yes |
| B1: all loops converge, 3–5 iterations | 64/64 converged, 3–5 iterations | yes |
| B2: no failing arm, delay sign +1 | 0 failing, sign +1 | yes |
| B3 single-pass gap 1.00–4.85 ps | 3.40–4.67 ps | yes (inside the dry range, smallest gap larger) |
| Final-state gap 0.05–3.03 ps | 1.18–3.13 ps | close (upper end 0.10 ps above the dry range; reported only) |
| C5 deviation 0.0, other bound ≥ 2.0e-3 | 2.2e-16, ≥ 7.1e-3 | yes |
| 10× worst node 45.5 mV, none excluded | 44.9–45.6 mV, none excluded | yes |

## 5. Reported, not gated

- **`default`** (a dry unit) repeats its dry values: B3 gap 5.78 ps nominal and 4.25 ps hot. Both loops converged,
  and the final `period_min` is 1659.61 ps nominal and 1746.66 ps hot. Its final-state gap is negative (−4.69 and
  −8.01 ps): its final period passes the hot bound, unlike the workload windows.
- **x10 single pass equals x1 single pass:** at k = 0 both arms are at `V_nom`, so timing is the same (§6
  `single_pass` rows). The arms separate only through the supply in the loop (final `period_min` up to 1722.70 ps
  at 10× against 1702.93 ps at 1×).

## 6. Numbers computed from the run directory

`python record/2026-11-26_gated/summarize_verdict.py runs/gated_v1` gives `summarize_verdict.txt`. It covers the
verdict, the 10× worst nodes, B1 iterations, the B3 gaps, C5, and the ranges below. It reads the `B2` rows of
`verdict.json` for `period_min` and the local `results/<unit>/<ambient>.json` for temperatures:

| Quantity | Range |
| --- | --- |
| `period_min` x1 single pass (ps) | nominal 1600.97–1605.29, hot 1696.98–1700.70 |
| `period_min` x1 final (ps) | nominal 1602.31–1607.17, hot 1698.57–1702.93 |
| `period_min` x10 final (ps) | nominal 1613.62–1623.99, hot 1711.98–1722.70 |
| Hotter-tier peak over gated iterations (K) | 314.77–376.00 |
| Bottom − upper tier mean, single pass (K) | 2.34–2.59 |
