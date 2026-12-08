# M2g draft: put the slow tier on the partition that is off the critical path

Status: draft, 30 Nov 2026. Owner's decisions (30 Nov): bar 0.50 ("0.50 (Recommended)"); one run, M2f's control reused ("One run, reuse M2f control (Recommended)"). Registered 30 Nov: [registration.md](registration.md) (the runs table below is superseded by it).

## Why

M2b v2 (0.038), M2e (-0.476) and M2f (0.075) moved critical cells off the slow upper tier and all missed M2's bar
(0.50; records in `../record/`). The dry swap probe (`../record/2026-11-30_swap_v1/README.md`) asked the simpler
question on G1b's fixed layout: if the slow process sat on the other partition, slowed by the same 1.10, the period
is 1610.96 ps, recovery 0.76 against M2a's 1725.61 ps. G1b's worst paths run wholly through its upper partition, so
the cheapest tier-aware choice is the orientation, not moving cells.

## The change

`run_m2g.sh` is M2f's control (`run_m2f.sh` with `m2f-v1-ctl-...`: TritonPart's own partition, the five FF upper
libraries scaled by 1.10, incremental routes allowed to finish with congestion, `PIN3D_SPLIT_NET_FLOW=off`) with one
flow change: Pin-3D's chosen orientation is inverted.

- `generate_3d_views.tcl:897` (pinned clone 51a19d6) sets `adjusted_part_map` from
  `::pin3d::choose_partition_orientation`; the patch wraps that call in `::pin3d::swap_partition_labels` (line 347,
  which maps 0 to 1 and 1 to 0 and leaves other labels). The runner checks the line occurs once, applies it with
  `sed` and records the patched line, as M2f does for its partition copy.
- A relabelled `partition.txt` would not work: with one library per tier Pin-3D picks the orientation by top-level
  pins (`choose_partition_orientation_by_pins`, lines 422-461), which would move the pin-heavy cluster back to the
  bottom.
- I/O placement follows: `io_place_3d_helpers.tcl:73-124` infers the label-to-tier map from the generated 3D design,
  not from `partition.txt` alone, so the 246 top-level pins go to the upper die with their partition. Expected in
  `2_4_floorplan_io.log`: `TritonPart label 0 -> upper` and `ports upper=246 bottom=18` (G1b: `0 -> bottom`,
  `upper=18 bottom=246`, `gates/g1b/runs/g1-b-v1-r1/record/flow_logs/asap7_3D/ibex/openroad/2_4_floorplan_io.log`).
- Expected in `2_3d_views.log`: the same "Selected swapped partition orientation" line as G1b, then
  `Summary: ... upper=10336 bottom=8734` (G1b: upper=8734 bottom=10336; `../m2f/evaluate.py` `G1B_VIEWS_LINES`).

## Runs (proposal)

| Run id | Orientation | Everything else | Purpose |
|---|---|---|---|
| `m2g-v1-r1` | inverted | as M2f's control | the measured run |
| control | G1b's | M2f's control, already run: `m2f-v1-ctl-r1`, 1685.75 ps (recovery 0.264) | the same flow without the patch; reused, pinned by its sealed `complete.txt` |

Reusing M2f's control saves one Kaggle CPU session. It is the exact control only if the runner differs from
`run_m2f.sh`'s control path by the patch alone (`diff` checked at registration) and the flow is repeatable; M2 has no
repeat of one run id, so run-to-run noise is unmeasured. A fresh control is the alternative (two sessions in parallel,
as M2f).

## Bar (proposal: owner)

    recovery = (P_m2a - P_new) / (P_m2a - P_base)       PASS if recovery >= 0.50, else FAIL

As M2f: G4c's state runner at TT 25 C, vectorless; P_base and P_m2a re-measured on G1b's layout and required to equal
M2a's 1574.83 and 1725.61 ps; P_new is df_up 1.10 on the run's layout (the evaluator derates the upper tier's cells,
which after the patch are G1b's bottom partition).

## Risks seen before the run

| Risk | Why | What the run shows |
|---|---|---|
| The 246 top-level pins' cluster now sits on the upper die | Pin-3D prefers it on the bottom; I/O placement or bond count may suffer | `2_3d_views.log`, hybrid-bond count, DRC |
| The upper die holds 10336 cells instead of 8734 | utilisation per die changes; placement may not fit | flow completes, final metrics |
| The flow repairs differently | the probe kept wires and placement fixed | P_new against 1610.96 ps |
| The probe bound is optimistic | x1.15 already drops to 0.38 | reported only |

## Validity (INVALID, not FAIL)

M2f's control checks with the orientation check replaced by the expected lines above, the patch line sealed in the
record, TritonPart's own partition final, and split pass-through as M2f.

## Not done yet

Runner, evaluator (M2f's with the orientation check changed), tests, review, registration, Kaggle push.
