# M2m dry v1 (4 Dec 2026): can tier assignment recover tpu's 1.10x slow-tier loss? (no bar)

**On tpu, none of the tier splits tried here that keep the two dies' cell areas near balance recovers much of the
loss: the best, by array row, recovers 0.164 statically with 37% of cell area on the slow tier. The one split that
recovers fully (rows 0-2 slow, 24.7% of the area) puts 100.06% of the fast die's core area in cells.** M2n's swap
recovered 0.094: tpu is 64 identical processing elements (PEs), Pin-3D's partition spreads the PEs' critical paths
over both tiers, and the swap changed which PEs are slow (section 1). So M2m-cones gets no gated run on tpu. All
numbers are static timing on M2n's own layouts (G4c's TT 25 C state runner, unchanged): placement and routing are
fixed, so a real flow would move them (the static swap, 0.287, overstated M2n's measured 0.094), and only the splits
listed were tried (no area-constrained optimiser, no other placer).

## 1. Census: where the worst paths run (`census_dry_1p10.json`, `census_gated_1p10s.json`)

Worst path per endpoint for the 2,000 worst endpoints, upper tier derated 1.10. Both runs reproduce M2n's measured
periods (1142.58 ps dry unswapped, 1133.79 ps gated swapped), which checks the setup. A path is assigned to the PE of
its capture register; some launch in a neighbouring PE (systolic data passes from PE to PE).

| | Dry 1p10 (unswapped) | Gated 1p10s (swapped) |
|---|---|---|
| Paths all bottom / all upper / mixed | 1016 / 606 / 378 | 530 / 841 / 629 |
| Tier crossings per path, mean (max) | 0.19 (2) | 0.32 (2) |
| Capture PEs by where their worst path runs: bottom / upper / mixed | 24 / 20 / 20 | 12 / 24 / 28 |

## 2. Static what-if: cells left underated, same layout (`whatif.json`, run `runs/whatif_v2`)

Recovery = (1142.58 - P) / (1142.58 - 1040.50), against this layout with no derate (1040.50 ps).

| Cells exempt from the derate | Upper cells freed | Recovery |
|---|---|---|
| Random non-path upper cells (control) | 2,080 | 0.000 |
| None, bottom derated instead (static swap) | - | 0.287 |
| Worst path per endpoint, endpoints within 25 / 50 / 100 ps of the worst | 158 / 305 / 1,151 | 0.336 each |
| Same, within 150 ps | 2,080 | 0.402 |
| Whole fan-in of each endpoint within 25 ps (9 endpoints, 1,752 cells) | 1,720 | 0.440 |
| Within 50 ps (29 endpoints, 3,598 cells) | 3,360 | 0.494 |
| Within 100 ps (202 endpoints, 14,027 cells) | 12,112 | 1.000 |

From 25 to 100 ps the worst-path-only sets stop at 1108.25 ps; at 100 ps the limiting path is a sibling into the
same register (`psum_south[31]` of PE (5,7), launched from `w_south[3]` instead of `w_south[4]`;
`runs/whatif_v1/diag_cone_100ps/whatif.log`). Cones have to be whole fan-ins (`get_fanin`, which includes the launch
registers and stops there), as the M2m task defines them.

## 3. Do the critical capture PEs carry over to another layout? (`pe_overlap.json`)

| Capture PEs within N ps of the worst | Dry | Gated | Both |
|---|---|---|---|
| 25 ps | 3 | 3 | 0 |
| 50 ps | 6 | 8 | 0 |
| 100 ps | 22 | 19 | 4 |
| 150 ps | 33 | 38 | 30 |

On these two layouts the overlap is zero at 25 and 50 ps and low at 100 ps, so the 100 ps cones of section 2 were not
predictable from the other layout. The broad pattern is shared: the closest any PE of rows 0 / 1 / 2 comes to the
worst is 283.8 / 203.3 / 168.8 ps (dry) and 259.2 / 224.5 / 148.8 ps (gated; PE (2,2)).

## 4. Fan-ins of whole PE rows or columns (`splits.json`, run `runs/pe_rows_v1`)

Every cell in the fan-in of the named PEs' registers (and those registers) derated 1.10, every other cell not,
whatever tier it is on now. Fan-ins can reach registers outside the named PEs (a neighbour's launch register, an
input skew register), so these are fan-in sets, not exact PE partitions.

| PEs whose register fan-ins go on the slow tier | Slow share of cell area | Recovery |
|---|---|---|
| Rows 0-2 (24 PEs) | 24.7% | 1.000 |
| Rows 0-3 (32 PEs) | 37.3% | 0.164 |
| Rows 4-7 (control: the critical rows) | 52.6% | 0.000 |
| Columns 0-3 (control: blind to the row pattern) | 43.6% | 0.013 |

Area (Liberty cell area, `runs/pe_rows_v1/*/split.log` SPLIT lines): rows 0-2 slow leaves 4,138.58 um^2 on the fast
tier and rows 0-3 slow 3,447.09 um^2, against a core area of 4,136.288 um^2 per die
(`gates/m2/m2n/gated/runs/m2n-gated-v1-r1/record/arm_1p10s/flow_logs/asap7_3D/tpu/openroad/3_4_lg_bottom.log:74`):
100.06% and 83.3% of the core in cells, before any placement overhead. M2n's own dies run at 65% and 63%
(`3_4_lg_bottom.log:1131`, `3_5_lg_upper.log:580`).

## Reading

- Whole fan-in cones are the right unit (section 2), but on tpu the near-critical logic is a large share of the
  design and its exact location moved between these two layouts (section 3).
- A split that follows the array's slack pattern beats a blind one (0.164 against 0.013 at similar area), and full
  recovery came only from the split that overfills the fast die.
- Hypothesis, not shown: the limit comes from the design (replicated datapaths) with equal-area tiers rather than
  from Pin-3D's partitioner, so another placer would meet the same area constraint. Testing it needs an
  area-constrained assignment or a different placer, not done here. M2g's 1.002 on Ibex is consistent with
  concentrated critical logic there (`gates/m2/record/2026-11-30_swap_v1`: 172 upper partition cells and 0 bottom on
  the 46 paths within 10 ps), which does not prove it.

## Caveats

- Static: one layout per estimate, placement and wiring fixed; vectorless TT 25 C; 1.10x derate on cell delay and
  checks only (nets underated), as in M2n.
- Cell area from Liberty, logic only (no fill or white space).
- No bar, no verdict: a dry study (`gates/m2/m2m/draft.md`).

## Files

`files.sha256` pins the stages and outputs. Code: `gates/m2/m2m/dry/cone_census.py`, `cone_whatif.py`,
`pe_rows_whatif.py`, `pe_overlap.py`, `run_census.sh` (now takes a fresh output root; the recorded outputs come from
`runs/census_v1`, `runs/whatif_v2` and `runs/pe_rows_v1`), tests in `test_cone_census.py`.
