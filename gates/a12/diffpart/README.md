# a12-diffpart-timing: static bound (dry, no bar)

**Question.** On tpu with a 1.10x slower upper tier, how much cell area can sit on the slow tier while the timing
loss is recovered, if cells are chosen by the paths they lie on instead of by array position? M2m's best split by
array row recovered 0.164 with 37% of cell area slow (`gates/m2/m2m/dry/record/2026-12-04_dry_v1`). M2n's
whole-partition swap recovered 0.094 in the flow (`gates/m2/m2n/gated/record/2026-12-04_gated-v1-r1`).

**Answer (static only).** With a cost of 21 ps per tier crossing, keeping 9,787 cells fast recovers **0.906** of the
loss, checked by static timing, with **76.8%** of cell area still on the slow tier. Without a crossing cost, the
program keeps only a scattered 191 cells fast and stops at 0.478 after 6 rounds. The crossing cost makes it keep
whole regions fast, which also covers paths it has not yet seen.

| Crossing cost (ps) | Target | Rounds | Fast cells | Slow share of cell area | Checked recovery |
|---|---|---|---|---|---|
| 0 | 0.5 | 6 | 191 | 99.67% | 0.478 |
| 0 | 1.0 | 1 | - | - | reported infeasible (see caveats) |
| 21 | 0.5 | 3 | 3,124 | 92.80% | 0.642 |
| 21 | 1.0 | 6 | 9,787 | 76.79% | 0.906 |

Source: `record/2026-12-05_milp_v2/lp_bound.json`, key `results[].rounds[-1]` (`fast_cells`, `checked_slow_share`,
`checked_recovery`). The solver's own upper bound on the slow share at 21 ps and target 1.0 is 92.4%
(`model_slow_share_bound`). The 120 s time limit stopped the solver before it proved the found split optimal.

What this means for a12: a split that follows the timing paths beats the array-row split by a wide margin
statically (0.906 against 0.164), and it leaves more than half the area slow. So a balanced split (about 50% slow)
has room to spare. Whether that survives placement, routing and real crossings is a flow question. The next step is
one flow run that passes this assignment to Pin-3D's partitioner as fixed cells (TritonPart `-fixed_file`), as
the task planned once the static bound beat M2m.

## Method

`lp_bound.py` is a mixed-integer program (scipy `milp`, HiGHS). Each cell on a known path is either slow or fast. A
path's delay grows by 10% of each slow cell's arc delay plus the crossing cost for each change of tier along the
path, from the launching flip-flop to the capturing one. Every known path must meet the target period, and the slow
area is maximised. The 2,000 worst paths of M2m's census (`census_v1/dry_1p10`, all cells derated) seed the
program. Each solution is checked by static timing on M2n's derated tpu stage (`tt-v2/stage_1p10`) with the
chosen cells set fast. The checker runs G4c's STA runner in its container. The 2,000 worst paths of each check are
added and the program is solved again, for up to 6 rounds or until the check meets the target within 0.01.

Run: `python -B gates/a12/diffpart/lp_bound.py gates/a12/diffpart/runs/milp_v2 --targets 0.5 1.0 --crossing-ps 0
21 --rounds 6 --paths 2000 --time-limit 120`, in a medium slot. It took 29 minutes, with a peak of 1.7 GB per STA
check. Hashes of the code, the census and each round's STA script and log: `record/2026-12-05_milp_v2/inputs.sha256`.
21 ps per crossing is M2e's measured cost of split buffers and crossing wires (`gates/m2/m2e/record/2026-11-29_diag`).

## Caveats

- Static what-if. The check changes only cell delays. Placement, wiring and the split buffers a crossing needs stay
  as they were, so the crossing cost lives in the program, not in the check. The checked recovery is an upper
  estimate of what a flow run would give.
- The program rebuilds each path's slack with every cell fast by undoing the derate on data-path cells only. Clock
  network and setup terms keep their derated values. Paths added from a check made with a fast set are therefore
  slightly too pessimistic. This is why the 0 ps, target 1.0 case was reported infeasible after the 0.5 target's
  rounds had added such paths. Recoveries in the table come from the full STA check, not from this model.
- Cells on no known path count as slow. No area balance between tiers is imposed; the slow share is what the
  timing allows, not a proposed die split.
- An earlier run (`runs/milp_v1`, stopped) did not charge the crossing into the capturing flip-flop. It was
  replaced by v2. Its 0 ps rounds match v2's to within 5 fast cells and 0.03 recovery.

## Toward a flow run: the split cuts too many nets

`make_partition.py` turns the best round (21 ps, target 1.0, round 5) into a Pin-3D partition. It starts from
TritonPart's tpu partition (M2n dry 1.10x arm), moves the fast cells it knows to the bottom tier, then moves
non-fast cells up, best cut gain first, until the area share is back at TritonPart's 0.488.
`o3dt/partition.py` reproduces TritonPart's own cut (423) and share (0.487786) for that partition.

| Partition | Cut nets | Bottom share of area |
|---|---|---|
| TritonPart (M2n) | 423 | 0.488 |
| Fast cells moved down, no rebalance | 6,018 | 0.605 |
| Fast cells moved down, then rebalanced | 15,357 | 0.488 |
| Only the fast set on the bottom tier | 11,150 | 0.233 |

Source: `record/2026-12-05_milp_v2/partition_c21_t1_r5.json` (first and last rows). The middle rows were computed
with the same functions in a one-off check and are not recorded. 1,474 of the 9,787 fast cells are buffers that
the flow adds after partitioning, so the partition does not know them.

The program charges crossings only along the paths it has seen, so it never counts the other nets that a scattered
fast set cuts. With 15,357 cut nets instead of 423, Pin-3D would need about 36x the bond vias, each with the split
buffers M2e measured. That would undo the static gain, so no Kaggle run is made from this split. The next version
puts the cut into the program: every cell starts at TritonPart's label, every net gets a cut variable, and the cut
is capped at a small multiple of TritonPart's. This is the bond-aware cut term of the differentiable partitioner,
which the plan already names.

## With the cut capped: 0.646 at a balanced split (cut_v4)

`lp_cut.py` keeps the cut in the program. Every cell starts at TritonPart's label, and the cells on known paths
(optionally their net neighbours too) may change tier. The cut is capped, and the bottom tier's area share must stay
within 0.01 of TritonPart's. The program minimises the worst known path's delay. Repair buffers (the cells the flow
adds after partitioning, which the partition does not list) may take either tier, as re-inserted buffers would.
Each round is checked by static timing like lp_bound's and adds the 2,000 worst paths. The next round starts from
the best split so far. The solver is HiGHS (scipy's bundled copy), started at that split, with a 15 min (paths) or
30 min (neighbours) limit per solve.

| Cells free | Cut cap (TritonPart: 423) | Best round | Cut | Cells moved | Bottom area share | Checked recovery |
|---|---|---|---|---|---|---|
| on known paths | 846 (2x) | 3 of 4 | 846 | 328 | 0.495 | 0.283 |
| on known paths | 2,115 (5x) | 2 of 4 | 2,115 | 1,268 | 0.498 | **0.646** |
| and their net neighbours | 2,115 (5x) | 0 of 3 | 2,115 | 8,871 | 0.498 | 0.625 |

Source: `record/2026-12-05_cut_v4/lp_cut_paths.json` and `lp_cut_neighbours.json`, key `results[].rounds[]`.
Every solve stopped at its time limit, so these splits are good, not proven best. The program's own lower bound
on the period stays near 1040 ps (recovery 1.0 under the model). The best split's partition is
`runs/cut_v4/paths/cap2115_r2/partition.txt` (sha256 in `inputs.sha256`).

Two earlier runs are superseded. cut_v2 held repair buffers at their layout tier, and every setting stopped at
0.013: a buffer left on the slow tier makes each neighbour that moves pay a 21 ps crossing. cut_v3 restarted each
round from TritonPart's split, and one round fell back to it.

What this means: a split that keeps the tiers balanced and cuts five times TritonPart's nets recovers 0.646 of the
loss statically, against 0.164 for M2m's best array-row split and 0.094 for M2n's whole-partition swap in the flow.
Doubling the cut only gives 0.283. The static check leaves placement and routing as they are and assumes repair
buffers sit on whichever tier helps, so a flow run is the test: this partition in place of TritonPart's on M2n's
1.10x tpu (M2e's partition-replace step).

# a12-dpf: the 0.646 split in the flow (dry, no bar; 5 Dec 2026)

**Answer: it does not survive the flow.** With the cut-capped split forced in place of TritonPart's on M2n's tpu
at 1.10x upper-tier derate, the routed design is slower than with no change at all: recovery **-1.44**, against
0.646 predicted statically and 0.094 for M2n's whole-partition swap. No gate follows.

| Measure | M2n unswapped (dry 1p10) | a12 split (`a12-dpf-v1-r1`) | Source |
|---|---|---|---|
| TT 25 C period, upper tier 1.10x | 1142.58 ps | 1277.32 ps | `result.json` `p_derate_ps`, `p_new_ps` |
| TT 25 C period, upper tier 1.00x | 1049.24 ps | 1244.04 ps | `p_base_ps`, `p_new_at_df_up_1p00_ps` |
| Recovery (P_derate - P_new) / (P_derate - P_base) | 0 | -1.44 | `recovery` |
| Cross-tier nets | 866 | 2,545 | `final_summary.txt` |
| Bond vias | 661 | 2,338 | `arm_summary.bond_vias` |
| DRC markers (on the bond layer) | 11 (11) | 6,982 (6,764) | `drc` |
| Wirelength | 120,318 um | 138,860 um | `arm_summary.wirelength_um` |
| Detailed routing | 4,034 s | 15,856 s | `arm_summary.drt_s` |

Baseline column: M2n's dry run `gates/m2/m2n/dry/runs/m2n-dry-v1-r1`, arm `1p10`, read with M2n's own summarizer.
The a12 column: `record/2026-12-05_dpf_v1/result.json` (`evaluate_flow.py`, run twice with identical output).

Checks before timing: TritonPart's own pick in the run (`partition_sweep/part.ub1.5`) is M2n's split (sha256
8829d29a...); the flow's final `partition.txt`, both in the sealed list and inside the timed archive, is
`partition_a12.txt` (9a58257f...); Pin-3D mapped label 0 to the bottom (fast) tier, as in M2n's baseline
(`2_4_floorplan_io.log`: `TritonPart label 0 -> bottom`, ports upper 111, bottom 278 in both).

Why the static number did not hold: the split nearly triples the nets that cross tiers. The static model priced a
crossing at 21 ps with placement fixed; in the flow every crossing is a bond via that placement must reach, and
2,338 of them on a 64 um die crowd the bond layer (6,764 bond-layer markers, so the route is not clean). The cost
shows even without the derate: at 1.00x the period is 195 ps longer than the baseline's. Gains from putting
critical cells on the fast tier are smaller than what extra crossings cost here.

Caveats: one run, one seed. The route ends with 6,982 DRC markers, so the STA is on an unclean layout; a clean
route would need either fewer crossings or a finer bond pitch, and would likely be slower still, not faster.

Consequence for a12: a partition-only change on tpu does not beat M2n's swap. What is left is the local fix-up
track (`a12-swap-resyn`: ReSynP3D-style moves that change tier only for new cells) and its baseline
(`a12-resyn-baseline`).
