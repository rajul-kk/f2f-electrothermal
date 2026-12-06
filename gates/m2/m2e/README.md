# M2e zero-Kaggle probe: moving critical cells off the slow tier (no bars)

27 Nov 2026. Code [probe.py](probe.py) (+ [test_probe.py](test_probe.py)), design [draft.md](draft.md). Record
[record/2026-11-27_probe_v2/](record/2026-11-27_probe_v2/): `probe.json` (v2), `probe_v1.json`, `inputs.sha256`.

On G1b's finished Ibex layout, under M2a's 1.10 upper-tier derate, the probe lifts the derate from a growing set of
critical upper cells, as if they sat on a nominal bottom tier with their wires unchanged. It estimates what a tier-aware
partition could win back for the sets it picks; it moves no cell or wire.

## Result (v2)

| Moved partition cells | `period_min` (ps) | Recovery | Moved area (um^2, of 1,293.95 upper) | Nets joining both tiers | Score on unmovable buffers |
|---:|---:|---:|---:|---:|---:|
| 0 (control) | 1725.61 | 0 | 0 | 374 | 0.31 |
| 50 | 1689.70 | 0.24 | 5.37 | 488 | 0.40 |
| 100 | 1666.49 | 0.39 | 10.96 | 598 | 0.49 |
| 200 | 1652.66 | 0.48 | 22.53 | 766 | 0.53 |
| 250 | 1645.84 | 0.53 | 28.77 | 856 | 0.62 |
| 300 | 1632.88 | 0.62 | 34.41 | 904 | 0.71 |
| 400 | 1626.35 | 0.66 | 45.31 | 1,031 | 0.76 |
| all upper (control) | 1574.83 | 1 | 1,293.95 | 0 | - |
| 400 + area swap | 1626.35 | 0.66 | 45.31 (+45.53 moved up) | 1,564 | - |

Recovery is `(1725.61 - period) / (1725.61 - 1574.83)`, M2a's numbers. Both controls are exact (`controls` in
`probe.json`). "Score on unmovable buffers" is the share of the derate's extra delay on the scored paths, over cells
still derated, that sits on upper cells the flow added after partitioning, which a new partition cannot place
directly. It was recomputed from the saved logs by [rescore.py](rescore.py) after review (the run's own figure also
counted the lifted cells; picks unchanged).

- Returns shrink: by 400 cells, 76% of what is left of the slowdown on near-critical paths sits on post-partition
  buffers, which only the flow itself (re-buffering on the bottom tier) can remove.

- Moving 250 partition cells (2.2% of the upper area) gives an estimated recovery above 0.50; 400 cells reach 0.66.
- Paying the area back leaves `period_min` and WNS unchanged (1626.35 ps, -426.3531 ps) and costs 30.69 ps of TNS
  (-525,622.25 against -525,591.56 ps, `k400swap.log`, `k400.log`). The 248 bottom cells were chosen by their
  output-pin slack before the swap (at least 977 ps, `SWAP ... min_slack=977.333801`); that ignores flops' setup
  checks, which the 1.10 check derate also slows, hence the TNS cost.
- Inter-tier nets grow from 374 to 1,031 (2.8x), and to 1,564 (4.2x) with the swap. This count is on the finished
  netlist, so compare rows with each other; the flow's partition-time budget (2,205) counts a different netlist,
  where G1b used 329. Cell-by-cell picks fragment paths across the tiers; a real partition step should move whole
  paths and contiguous bottom clusters, and it pays via, wire and routing pressure the estimate leaves out, on a design
  whose M2b run already stopped at routing congestion.
- Only combinational data-path arcs are scored: OpenSTA's path points start at the launch flop's output, so no flop
  is scored or moved (its clock-to-output delay and setup check stay derated).

## Why it is an estimate, not a bound, and for these sets only

- No cell or wire moves: a cell placed on the bottom tier reaches its upper neighbours through added inter-tier vias
  and longer wires (63 ohm per via in the final SPEF), and the flow then re-places, re-buffers and re-routes. Those
  costs pull a full-flow result below the estimate; the flow's re-placement and re-buffering can also fix paths the
  probe left alone, so a full run can land above it too (second review, 28 Nov).
- Up to 76% of the remaining extra delay on the scored paths sits on buffers the flow adds after partitioning; it will
  re-make them, on whichever tier it chooses.
- The pick is greedy (50 cells, re-time, re-score); another set of the same size could do better, so this is not a
  bound over all sets.

## v1 (superseded)

v1 scored any upper cell on paths within 160 ps of the worst, in one pass, including I/O paths. Controls were exact,
and 400 cells gave 0.44 (`probe_v1.json`), but 226 of its 400 picks were post-partition buffers that a partition
cannot move (checked against G1b r1's `partition.txt`, 27 Nov), so v2 restricts the pool, scores reg-to-reg paths only
and picks iteratively.

## What it means for M2e

The estimate clears 0.50 with a few hundred cells, so a tier-aware partition is worth one real flow run. Two things
stand before it: the re-run passes the `5_1_grt` incremental route that stopped M2b
([M2b v1](../record/2026-11-27_m2b_v1/README.md)), and the estimate leaves out the via and wire cost the probe leaves out.
