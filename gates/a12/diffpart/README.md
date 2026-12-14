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
