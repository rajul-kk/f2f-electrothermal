# m3d-partition-min: how much timing a partition can still win on M3D Ibex (dry, no bar)

**Result (static timing, 9 Dec 2026): on D1's M3D Ibex layout with the upper tier 1.10x slower and TritonPart's
partition swapped (`m3d_slow`), the slow tier costs 1.85 ps of a 1201.26 ps period (0.15%). The same slowdown on the
bottom tier costs 113.7 ps (9.5%), the same as on both tiers: the critical paths lie entirely on the bottom tier.
So the swap already recovers about 98% of the loss, and a timing-driven re-partition has at most 1.85 ps to gain on
this layout.** The planned split solve and Kaggle flow run were not made (below).

## What ran

| Step | What | Output |
|---|---|---|
| Inputs | D1 r2's `m3d_slow` results archive, downloaded from its Kaggle output (`rajulkabir/open3d-miv-d1-v1-r2`), sha256 matches the run's own `flow_results.sha256` | `runs/d1r2/` (not committed) |
| Stage | `stage.py`: 6_final.odb, 6_final.sdc, the FF libraries as D1 read them before scaling (hashes match D1's `upper_libs_before.sha256`), Pin-3D's setRC without M7 and V6, and a SPEF written by `estimate_parasitics -global_routing` on 5_route.odb, as D1's final report estimated | `record/2026-12-09_stage_v1/parity.json` |
| Probe | `derate_probe.py`: minimum period with the 1.10x cell-delay derate on each tier | `record/2026-12-09_stage_v1/derate_probe.txt` |

| Derate 1.10x on | Min period (ps) |
|---|---|
| no tier (propagated clock) | 1201.26 |
| upper tier (the layout's slow tier) | 1203.11 |
| bottom tier only | 1315.00 |
| both tiers | 1315.00 |

Source: `derate_probe.txt` (`P none`, `P upper`, `P bottom`, `P both`, in seconds).

## Parity with the flow: not reached

The stage gives 1203.11 ps with the upper tier derated (`parity.json`, `stage.period_min_ps`; the SPEF round trip
equals the in-session estimate exactly), against the flow's own 1232.82 ps (D1 `summary_r2.json`); TNS is -19.83 ps
against the flow's -4,840.37 ps. The flow's final report ran OpenROAD 305d3ba with Pin-3D's cross-tier processing
loaded (`6_report.log`: "split topology", "cross-tier snapshot"); the stage runs the pinned ORFS image. The derate
filter was checked (it matches all 12,267 upper cells), the RC file covers every upper-tier layer, and both tiers'
libraries equal Pin-3D's platform files byte for byte (LF).

The gap is the wire parasitic estimate. On the flow's worst path (if_stage_i.instr_rdata_id_o[15] to
register_file rf_reg[158], all bottom-tier cells; `6_finish.rpt`), the clock arrivals agree within 2.6 ps, and the
data path is 33.7 ps longer in the flow, built up evenly over its 60 stages (median +0.36 ps per stage, largest
+2.62 ps), not at one cell. Net by net, the flow's load capacitance is 4.3% higher (median of 59 nets), its slews 3.2%
higher and its cell delays 1.7% higher. Both runs read the same per-layer RC values, so the two OpenROAD builds
estimate different wire parasitics from the same routing guides; which part of the estimate differs (length, layer
or via counts) was not checked. A ~2.8% longer data path on every path also explains the TNS: it pushes hundreds of
near-critical endpoints past the clock in the flow. A scale on every path changes neither which tier the critical
paths are on nor the order of the rows above, so the numbers describe this layout under the pinned image's
estimate, about 2.8% faster than the flow's timer.

The flow points the same way: `m3d_slow` (upper tier slow, swapped) closed at 1232.82 ps and `m3d` (no slow tier)
at 1244.78 ps (`gates/m2/miv/dry/record/2026-12-05_d1_v1/README.md`), so the slow tier cost nothing measurable there.

## Why the split solve and flow run stopped

The approved plan was: a12's cut-capped split solver on this stage, then a Kaggle flow run with its partition. With
1.85 ps of static loss left, the most the solver could recover is smaller than the flow's spread between runs of
the same arm pair (8.13 ps between `m3d` and `f2f`; F2F's a12 run turned a static 0.646 recovery into -1.44 in the
flow). Neither Kaggle session was used.

## Caveats

- One layout (D1 r2's seed partition and placement); the bottom-tier-only row moves the derate on a fixed placement,
  so it is not a flow run of the unswapped orientation.
- Setup checks are not derated in the probe, as D1's scaled libraries had no check tables scaled.
