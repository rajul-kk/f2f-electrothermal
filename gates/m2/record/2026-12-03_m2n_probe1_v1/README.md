# M2n Probe 1: tpu and jpeg reach the 3D power grid in minutes; swerv_wrapper stops at its SRAM macro grid

Run `m2n-probe1-v1-r1`, one Kaggle CPU session pushed 2 Dec 2026 (owner decision 19: session 1 of at most 3), runner
`gates/m2/m2n/probe1/run_probe1.sh` (how it works and every column: [probe1 README](../../m2n/probe1/README.md)).
Feasibility only, no bar. Every number below is from [summary.md](summary.md) (made by `python -B
gates/m2/m2n/probe1/summarize.py gates/m2/m2n/probe1/runs/m2n-probe1-v1-r1`) or [steps.log](steps.log); the record's
149 files were checked against their seal [complete.txt](complete.txt) after download (all match; the archive and
logs stay local).

## Result

| Design | Reached 3D PDN | Wall (s) | Stage time (s) / stage peak (MiB) | Machine peak (MiB) | 3D die (um) | TritonPart cut | Std cells upper / bottom | Power checks |
|---|---|---|---|---|---|---|---|---|
| tpu | yes | 391 | 358 / 698 | 11,120 | 65.86 x 65.86 | 521 | 18,956 / 20,914 | 4 of 4 PASS |
| jpeg | yes | 480 | 473 / 850 | 12,590 | 78.514 x 78.514 | 1,531 | 27,399 / 25,581 | 4 of 4 PASS |
| swerv_wrapper | no (rc 3) | 1,411 | 1,376 / 1,648 | 13,726 | 222.301 x 222.301 | 485 | not reached | not reached |

For scale, Ibex in M2g: 52.323 um die, cut 329, 19,070 cells after the split (`gates/m2/record/2026-11-30_m2g_v1`).
tpu is about 2.1x Ibex's cell count and jpeg about 2.8x. Neither has macros, so the macro power-pin columns are 0
by design. Cross-tier nets with pins on both tiers: tpu 292, jpeg 1,530.

The whole session took 38 min of flow after 13 min of setup (steps.log 07:14 to 08:05 UTC), far inside the caps
(4 + 3 + 3 h); peak machine memory 14,324 MiB of 30 GiB.

## swerv_wrapper: why it stopped

The bottom-tier PDN failed with `PDN-0233` ("Failed to generate full power grid") after 8 of the macro grids it
inserted for the SRAM instances held no shapes or vias (`PDN-0232`, for `ic_data` and `ic_tag` banks;
`record/flow_run_logs/asap7_3D/ord/run/swerv_wrapper_run.log`). Those macro grids are the ones Probe 1 enabled
(`pin3d_add_macro_grids`, commented out in Pin-3D's shipped grid files, draft section 1 "Gap"). So swerv_wrapper
needs macro-grid work (strap pitch or layer against the FakeRAM pin layer `M4`) before its power pins can be proven
connected. Under decision 19, a memory-bearing design is a later stretch, not required for M2n.

## What it means

- tpu and jpeg are viable M2n designs: both partition, build 3D views, floorplan and pass all four supply-net checks
  on both tiers, each in under 8 min and 11-12 GiB of machine memory.
- Probe 1 measures nothing past the PDN: placement, CTS and especially detailed routing (Ibex's S3 bottleneck) are
  Probe 2's job; the cheap front end says nothing about whether DRT fits a session.
- Open before Probe 2 (probe1 README): the per-tier cell count trusts Pin-3D's instance-name-first tier helper; no
  instance in these designs is named `*_upper`, so the counts above stand, but Probe 2's checks must use the master
  suffix only.
