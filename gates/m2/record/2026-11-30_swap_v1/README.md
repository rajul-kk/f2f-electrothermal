# M2 swap probe: slow the other partition instead (dry, no bars)

Run 30 Nov 2026, `gates/m2/dry/swap_probe.py` (heavy slot, 5 containers, 23.3-49.0 s and 0.55-0.57 GiB each), on G4c's
verified stage (G1b's routed F2F Ibex) with vectorless activity, through G4c's state runner unchanged
(`gates/g4c/sta_ir.py`). All numbers: [probe.json](probe.json); inputs by sha256: [inputs.sha256](inputs.sha256).
Control: the un-derated state reproduces G4c's TT reference exactly (`period_min` 1574.83 ps, WNS -374.8321 ps;
`control_matches_g4c_ref: true`).

## Why

M2b v2, M2e and M2f all missed M2's recovery bar (0.50) by moving critical cells off the slow upper tier
(records in this folder's siblings). On G1b's layout the worst paths run wholly through upper-tier cells: on the 46
paths within 10 ps of the worst, 172 cells are in the upper partition file and none in the bottom one (probe v2's k0 dump,
`gates/m2/m2e/runs/probe-v2/k0.log`, against `gates/m2/m2e/runs/g1b/partition.txt`). So before moving cells, this
asks the first-order question: what if the slow process were on the other partition?

## Result

Recovery uses M2's formula with M2a's upper-slowed period as the loss: (1725.61 - P) / (1725.61 - 1574.83), where
1725.61 ps is M2a at upper x1.10 (`gates/m2/record/2026-11-27_derate_v1/probe.json`).

| State | `period_min` (ps) | WNS (ps) | Recovery vs M2a |
|---|---:|---:|---:|
| control (no derate) | 1574.83 | -374.83 | 1.00 |
| bottom x1.05 | 1574.93 | -374.93 | 1.00 |
| bottom x1.10 | 1610.96 | -410.96 | 0.76 |
| bottom x1.15 | 1668.10 | -468.10 | 0.38 |
| both x1.10 | 1725.07 | -525.07 | 0.004 |

At M2's factor (1.10), slowing the bottom partition costs 36.1 ps against 150.8 ps for the upper one: 0.76 of the
loss is gone without moving a cell, against 0.075 for M2f's flow run (`../2026-11-30_m2f_v1/README.md`). At x1.05
the period moves 0.1 ps (the slowed bottom paths stay below the un-slowed upper ones); at x1.15 recovery falls to 0.38, so the
gain shrinks as the slowdown grows. Slowing both tiers gives 0.54 ps below M2a's number, as expected when the
critical path is all upper-tier cells.

## What it does not show

- **Same wires and placement.** A flow that puts the slow process on the other partition re-places, re-routes and
  repairs; this probe does not. It is a fixed-layout sensitivity, not a bound: re-placement and repair can move
  the period either way.
- **Which partition goes on top is a flow choice with side effects.** Pin-3D picks the orientation (by tier area for
  two libraries, by top-level pins for one; `scripts_openroad/generate_3d_views.tcl`, local clone 51a19d6). In G1b's flow,
  Pin-3D matched 246 top-level pins to TritonPart's partition 0 and 18 to partition 1 and put partition 0 on the
  bottom (`gates/g1b/runs/g1-b-v1-r1/record/flow_logs/asap7_3D/ibex/openroad/2_3d_views.log`, lines 111-113); swapping puts the pin-heavy partition on the slow
  tier, and whether the I/O, area per tier and hybrid-bond count still close is a flow question.
- **One layout, vectorless activity, TT corner.** Power is unchanged by a timing derate.

## Next

M2g (`../../m2g/draft.md`): a flow run with Pin-3D's orientation inverted (slow library on G1b's bottom partition),
before TritonPart's fixed or grouped clusters (approach A), which this result makes the second option.
