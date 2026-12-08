# M2h v1: M2g's recovery holds under a different placement seed — PASS

Run `m2h-v1-r1` (Kaggle CPU, private notebook `open3d-m2h-v1-r1`), evaluated 30 Nov 2026 with the pinned
`gates/m2/m2h/evaluate.py` (sha256 9dfbfd6f..., as [registration.md](../../m2h/registration.md)). Every number below is
from [result.json](result.json) (`verdict: PASS`, `problems: []`).

## Verdict

| Measure | Value | Bar / reference |
|---|---|---|
| Recovery = (P_m2a - P_new) / (P_m2a - P_base) | **0.988** | PASS if >= 0.50 (owner, decision 15) |
| P_new, upper derate 1.10, TT 25 C | 1576.60 ps | P_base 1574.83, P_m2a 1725.61 (re-measured, equal) |
| Difference from M2g | +2.07 ps (M2g 1574.53, recovery 1.002) | — |
| Gain over M2f's control (G1b orientation, split off) | 109.15 ps (control 1685.75, recovery 0.264) | — |

The prediction (recovery 0.75-1.05, PASS) held. The seed moved the period by 2 ps, far less than the 75 ps margin
over the bar.

## Reported, not barred

| Measure | M2h | M2g |
|---|---|---|
| Period at upper derate 1.00 | 1535.15 ps | 1544.22 ps |
| Worst path at derate 1.00 | wholly bottom tier: 49 cells, 0 crossings, 3 buffers (`reported.diag_df_up_1.0`) | wholly bottom tier |
| Flow FF signoff (`flow_final_metrics_ff_run`) | setup WNS 0, 0 failing endpoints | same |
| DRC markers | 321 | 342 |
| Bond vias | 414 | 410 |
| Placed components | 21,841 | 21,885 |
| Final ODB / placement digest | afa68182... / 96803553... (both differ from M2g's, as the validity check requires) | 3334bf43... / 0d188ed9... |

## What it means

M2g's gain does not depend on one placement: with the partition and orientation unchanged and a new detailed-
placement seed (`improve_placement -random_seed 2`), the layout differs (other digests, 44 fewer cells after repair)
and the period is within 2.07 ps. The gain comes from the orientation, as M2g's record argued. The bond-layer DRC
count stays in the 300s (321), so M2j's realistic-pitch work is still needed.

Not shown: one more seed is one sample, not a spread; temperature, IR and the SS corner are M2i's.

## Run notes

The watcher stalled after its 12:04Z poll (a hung Kaggle status call) and was stopped by hand at 22:50 local; the
output was downloaded by hand with the same commands and `download_gaps.py` reported nothing missing. Evaluation ran
under a heavy slot.
