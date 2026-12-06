# M2e draft: a tier-aware partition step (move critical cells off the slow upper tier)

Draft, 27 Nov 2026. No bars, no verdict. Follows M2b, which could not answer its question: v1 is INVALID
(`gates/m2/record/2026-11-27_m2b_v1`), and by design it could never move the partition (A19 read in
`gates/m2/draft.md`).

## Question

With the upper tier 1.10 slower, how much of M2a's period loss (1574.83 to 1725.61 ps at TT,
`gates/m2/record/2026-11-27_derate_v1/probe.json`) is won back by moving timing-critical cells to the bottom tier,
within the flow's area-balance and inter-tier cut budgets? This is the idea behind Samal et al.'s TA-M3D (ISLPED 2016,
commercial tools), which no open flow implements (`ambitions.md` 9, novelty checks).

## Why the existing partition step cannot do it (read 27 Nov in the pinned clone)

- `scripts_openroad/tier_partition.tcl` and `tier_partition_helpers.tcl:491-503` call
  `triton_part_design -num_parts 2 ... -timing_aware_flag true`. It is timing-aware, but it times the netlist with the
  2D `platforms/asap7` libs (G1b r1 `2_tritonpart.log`), and a min-cut partitioner with timing weights only avoids
  cutting critical nets. It has no notion that one side is slower, so it cannot prefer the bottom tier for them.
- Its cut budget comes from the inter-tier via pitch: `estimate_max_hb_cuts_from_pitch` over the die area at
  `HB_LAYER_WIDTH_UM + HB_LAYER_SPACING_UM`, divided by `CUTS_PER_NET`.
- The result is `partition.txt`: one line per instance or port, `name label`, label 0 or 1 (G1b r1 Ibex: 10,582 and
  8,752). `generate_3d_views.tcl:407-456` then chooses which label becomes the upper tier from an area and pin-count
  heuristic ("original" or "swapped" orientation, logged in `2_3d_views.log`).

## The tool (`gates/m2/m2e/`, about 300 lines of Python plus one OpenSTA script)

1. **Timing under the slow tier.** On G1b r1's finished layout, G4c's state runner (`gates/g4c/sta_ir.py`) with
   M2a's 1.10 derate on upper cells writes every endpoint's slack and the cells on each failing or near-failing path
   (`report_checks -group_path_count N -format json`, or per-pin slack via `report_slack`).
2. **Score each upper cell.** For every upper cell on a reg-to-reg path within a slack window W of the worst: the
   delay it adds under the derate, arc delay x (1 - 1/1.10), summed over the paths it sits on (unweighted). Cells
   shared by many critical paths rank first. Only **partition instances** are movable (`partition.txt`, label 1):
   G1b's final layout has 10,910 upper instances against 8,734 upper partition instances; the rest are buffers the
   flow adds after partitioning (placement, rebuffer, split and local-tree buffers), which it re-makes on whichever
   tier needs them. Selection is iterative (move 50, re-time, re-score), so the next bottleneck is seen. Cost: one
   STA pass per step, then O(paths x path length).
3. **Pick a move set under constraints.**
   - Area: the bottom tier must stay within the flow's balance target (`PAR_SCALE_FACTOR` / `base_balance`). Each
     area moved down is paid back by moving the least critical bottom cells up (a swap). Those cells then run 1.10
     slower, so they must carry slack above W under the derate.
   - Cuts: after the moves, the cut-net count stays at or under `CUT_NET_BUDGET` from `tier_partition.tcl`. Moving a
     whole critical path rather than single cells keeps the cut count down; this is the main design choice, and it
     makes the selection a greedy over path clusters.
   - Shape: a budget sweep of 50 / 100 / 200 / 400 moved cells, since the right size is unknown.
4. **Write `partition.txt`.** Same format, labels flipped for the move set; names keep the file's escaping. On this
   homogeneous kit `generate_3d_views.tcl:422-461` orients by port count, not area (G1b `2_3d_views.log:112-113`:
   partition 0 has 246 ports, 1 has 18, so 0 became the bottom). Keep all 264 port labels unchanged, which keeps the
   orientation, and still make the run INVALID if that log line shows another mapping.
5. **Re-run the flow from `ord-pre`** (`generate_3d_views`, the first step that reads `partition.txt`;
   `make ord-3d-flow`, `Makefile:541-546`), with G1b's `2_2_floorplan_io.{def,v,odb}` staged and the 1.10-scaled
   upper libs as in M2b. `2_3_floorplan_3d` itself reads the generated `*_3D.fp.{def,v}`, so restarting there would
   ignore a new partition. Kaggle CPU, about 1.1-2.5 h per run (M2b reached `5_1_grt` in 3,991 s; S8's full Ibex
   run was 9,063 s). Archive `reports/.../congestion*.rpt`.
6. **Measure** as M2b registered: `period_min` at TT under the 1.10 upper derate through `sta_ir.py`, recovery
   against M2a.

## Zero-Kaggle probe first (bounds the answer before any bars)

`probe.py` (results in `README.md`): on G1b's finished layout only, remove the 1.10 derate from the cells step 3
would move, as if they sat on a nominal bottom tier with unchanged wires, and re-time. G4c's runner is unchanged; the
probe inserts a per-instance `set_timing_derate 1.0` after the tier derates. That bounds recovery for the chosen move
set only (no re-placement or re-route; another set of the same size could do better). One container per state,
about 20 s and 0.5 GB each (probe v1). If the bound at 400 cells is under the bar the owner would set, the Kaggle runs
are not worth spending.

## Risks

| Risk | Effect | What the design does |
|---|---|---|
| The re-run re-enters the incremental route that stopped M2b (GRT-0116 at `5_1_grt`) | INVALID again | First read why M2b congested: add `reports/.../congestion_*.rpt` to the archive list, then decide with the owner whether a route setting changes (a new registration either way) |
| Swapped orientation in `generate_3d_views` | Critical cells end up on the slow tier | Step 4 check; fail the run as INVALID if the log shows the wrong mapping |
| Moving cells lengthens wires (the move ignores placement) | The probe overstates recovery | The probe is labelled an upper bound; the verdict comes from the re-run flow only |
| The 1.10 factor is an assumption, not device data | Results show sensitivity, not M3D behaviour | The probe runs 1.10 only (its controls are M2a's 1.10 numbers); a 1.05 / 1.15 sweep needs M2a's matching rows as controls. Kaggle runs only at factors the owner approves |

## Not verified yet

- Whether the pinned OpenROAD's `triton_part_design` takes a fixed-vertex file (which would let TritonPart refine
  around pinned critical cells instead of a hand-made move set). Check its help in the pinned image before relying
  on it.
- Whether `make ord-3d-flow` runs cleanly from staged `2_2_floorplan_io` files and an external partition without
  re-running synthesis and TritonPart (read, not run).
- TritonPart's cut headroom is wide (G1b `2_tritonpart.log`: cut 329 against `CUT_NET_BUDGET` 2,205) and its area
  balance tight (0.5243 / 0.4757), so area, not cuts, is the likely binding limit.

## Lints checked

| Lint | What this design does |
|---|---|
| A19 | The partition step, its cut budget, the orientation heuristic and the first step that reads `partition.txt` (`ord-pre`) were read before designing |
| A10 | Probe first (seconds per state), Kaggle runs costed from M2b and S8 |
| A13, A17 | Orientation and same-netlist checks make a broken run INVALID, not a FAIL |
| A25 | Every number cites a record or log; unverified items listed above |
| L102 | The measurement reuses G4c's runner unchanged; the probe adds its per-instance lift in its own Tcl |
