# a12-vt-whatif: faster cells on the slow tier instead of moving cells (dry, static, no bar; 5 Dec 2026)

**Question.** tpu loses 102 ps when its upper tier is 1.10x slow (1040.50 to 1142.58 ps on M2n's unswapped stage).
Moving cells between tiers did not win it back in the flow (M2n swap 0.094; the a12 split -1.44,
`../diffpart/README.md`). Can the slow tier's critical cells be made faster in place, with ASAP7's low-threshold
(LVT) cells, and how many are needed?

**Answer (static only): yes, with few cells.** Swapping 1,273 upper-tier cells (5.1% of the 24,779) recovers 0.94
of the loss; 4,232 recover 1.03. No cell changes tier, so no crossing is added. The leakage price is small in
absolute terms: about 0.9 uW extra at TT 25 C for the 0.94 point, on a design that draws 178.2 mW (M2n's
vectorless power).

| Upper-tier cells swapped to LVT | How chosen | Period (ps) | Recovery | Extra leakage, TT 25 C (uW) |
|---|---|---|---|---|
| none (control) | - | 1142.58 | 0 | 0 |
| 158 | upper cells on paths within 25 ps of the worst, round 1 | 1097.70 | 0.44 | 0.12 |
| 730 | same, round 2 | 1070.73 | 0.70 | 0.53 |
| 1,273 | same, round 3 | 1047.00 | **0.94** | 0.93 |
| 1,776 | same, round 4 | 1045.60 | 0.95 | 1.29 |
| 2,517 | within 50 ps, round 4 | 1044.38 | 0.96 | 1.86 |
| 4,232 | within 100 ps, round 4 | 1037.40 | **1.03** | 3.13 |
| 24,779 (all upper cells) | - | 1012.90 | 1.27 | 15.96 |

Source: `record/2026-12-05_vt_v2/vt_whatif.json`, key `rows[]` (`swapped`, `period_ps`, `recovery`,
`extra_leakage_uW`). Recovery = (1142.58 - P) / (1142.58 - 1040.50), as in `../diffpart/`. The control reproduces
M2n's derated period. The upper tier's RVT leakage is 1.85 uW in all (`upper_rvt_leakage_uW`), so the 0.94 point
adds half of it again. M2n's tier power: `gates/m2/m2n/gated/record/2026-12-04_gated-v1-r1/README.md`.

Several arms stop at 1047.00 ps. The path that sets it (`record/.../w25_r2_worst_path.txt`) runs through the upper
tier and then through a long chain of bottom-tier cells, which no arm touches; 1047.00 is 6.5 ps from the period
with no derate.

## How it was computed

`vt_whatif.py`: G4c's TT 25 C state runner on M2n's dry 1p10 stage through `../diffpart/lp_bound.py`'s `verify`
(bottom cells nominal, upper cells 1.10). A swapped instance gets 1.10 times its master's LVT/RVT delay ratio
(`verify`'s `override`). The ratio is the mean of every `cell_rise` and `cell_fall` table entry of the LVT master
over the RVT one, from ORFS's shipped ASAP7 TT libraries (LVT copied from the pinned ORFS image; sha256 in
`inputs.sha256`, equal to OpenTSense G103's copies). Over the upper tier's cells the ratio is 0.770-0.828 (median
0.793); leakage is 8.7-9.8 times RVT (mean of the leakage states). Cells are chosen as the upper-tier cells on the
2,000 worst paths that the previous run reports (the control's first), within a window of the worst reported
slack; each round adds the new ones and re-times. Each run took about 42 s and at most 1.7 GB.

## Caveats

- **A model of the swap, not a swap.** Each swapped instance's delay is scaled by one ratio per master. Real LVT
  cells differ a little in input capacitance and slew, which this ignores. The layout is fixed: no resizing or
  re-buffering follows.
- **A 2D design can do this too.** LVT on critical paths is standard practice in 2D. The finding is that on this
  heterogeneous stack a few percent of the slow tier's cells in LVT close the slow tier's gap, which partitioning
  could not do. It is not a 3D-specific method.
- **Leakage at temperature.** The leakage figures are at 25 C. LVT leakage grows with temperature like RVT's, and
  more leakage lowers the runaway margin (G4); at these powers the extra is microwatts against 178 mW.
- **Flow step not done.** In the flow this needs upper-tier LVT libraries (scaled 1.10 like the RVT ones) and LEF
  masters with Pin-3D's `_upper` names, so the flow's own repair can swap thresholds. That is a Kaggle run.
