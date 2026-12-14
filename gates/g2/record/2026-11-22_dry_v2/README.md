# G2 dry v2: coarse three-solver slice (16 cells across each die)

Status: `COMPLETE rc=0` ([status.txt](status.txt)). Report only: no bars exist yet ([comparison.json](results/comparison.json), `"bars": null`). Draft: [../../draft.md](../../draft.md).

The run is v2 because [dry v1](../2026-11-22_dry_v1/run.log) failed in `prepare`, before any solver ran. Its `git archive` of the Pin-3D kit inherited `core.autocrlf=true` and wrote CRLF LEFs, which the pinned cell-LEF digest refused. v2 exports with `-c core.autocrlf=false`. The v1 record is kept unchanged.

## Setup

| Item | Value | Source |
|---|---|---|
| Payload | G1 r1 archive `afa5157f…`, members DEF/ODB/V/SPEF/SDC | [stage.sha256](stage.sha256), `bundle/model.json` |
| Power | 0.0213 W over LEF footprint area: bottom 0.010679 W, upper 0.010621 W | `bundle/model.json` `grids.16.tier_power_W` |
| Grid | 48×48 package cells (16 per die edge, 3.272 µm pitch), 32 thermal planes | `bundle/model.json` `grids.16` |
| Source planes | sublayer index from the adiabatic face: bottom 8, upper 12 | receipts, `source_layer_indices_from_adiabatic_face` |
| Image | `sha256:76e26852…` | [provenance.txt](provenance.txt) |
| OpenTSense | worktree snapshot of HEAD `2180de83`, 20 dirty or untracked package paths, retained | [opentsense_pkg.tgz](opentsense_pkg.tgz), [opentsense_status.txt](opentsense_status.txt) |

## Cost per unit (private cgroup peak)

| Unit | Wall (s) | Peak (GiB) | Solver nodes |
|---|---:|---:|---:|
| 3D-ICE | 8.8 / 9.0 | 0.62 / 0.56 | 73,728 |
| PACT | 18.3 / 21.1 | 0.85 / 0.82 | 76,032 |
| HotSpot | 34.8 / 34.8 | 1.67 / 1.67 | 78,336 |

Each cell shows control / nominal. Source: `results/{control,nominal}/*/receipt.json` (`wall_s`, `peak_container_bytes`, `solver_grid_nodes`). The six recorded unit wall times sum to about 127 s (126.7 s), inside the 600 s slice budget (receipts; [run.log](run.log) holds only the return codes).

## Mapping control

A single 0.0213 W bottom-tier cell at die (row 2, col 1) peaks at package cell (18, 17) in all three solvers, with no ties: 3D-ICE 393.104 K, PACT 396.63 K, HotSpot 393.1035 K. Source: the receipts' `mapping_check`.

## Nominal agreement (die support, 3D-ICE reference)

| Die | Pair | Peak-rise diff (K) | Relative to 3D-ICE peak rise | Field RMS / 3D-ICE mean rise |
|---|---|---:|---:|---:|
| upper | 3D-ICE–PACT | 0.3950 | 0.00759 | 0.00707 |
| upper | 3D-ICE–HotSpot | 0.0002 | 0.00000 | 0.00001 |
| upper | PACT–HotSpot | 0.3948 | 0.00758 | 0.00707 |
| bottom | 3D-ICE–PACT | 0.3290 | 0.00556 | 0.00611 |
| bottom | 3D-ICE–HotSpot | 0.0000 | 0.00000 | 0.00000 |
| bottom | PACT–HotSpot | 0.3290 | 0.00556 | 0.00611 |

Source: [comparison.json](results/comparison.json) `pairwise`.

## Reading it

- **3D-ICE and HotSpot coincide:** their die peak temperatures differ by less than 0.0002 K, and their largest pointwise die-field difference is 0.0005 K (`results/nominal/{ice,hotspot}/source_fields_K.npz`; checked by review run 83). The draft predicts this: here they share a closely matched discretization. The pair adds little independent evidence. PACT is the independent arm, about 0.33–0.40 K (0.6–0.8%) from both.
- **The rise is TIM-dominated.** The 3D-ICE upper-die peak rise is about 52.0 K (0.3950 K / 0.00759). A hand estimate gives 48.6 K: 25 µm of TIM at 4 W/(m·K) under a 52.352 µm square is 2,280 K/W, times 0.0213 W. Bottom-die heat also crosses the BEOL and hybrid films, about 7.2 K by hand, which puts the bottom peak about 7 K higher (3D-ICE crop max 359.189 K against 352.065 K upper). The hand estimates are mine, from the draft's priors. They are not solver output. The 0.5 K/W cooler adds about 0.01 K. Before the owner fixes bars, they should know that the borrowed package priors on a 52 µm die make the TIM the whole story.
- **The air beside the die can be hotter than the die's own source plane.** In the upper source plane, the 3D-ICE maximum (352.945 K) sits in air just outside the die footprint, above the die's own maximum (352.065 K) (`results/nominal/ice/source_fields_K.npz`, upper field). The cause is not established here. Scores use only the die crop, as the draft specifies.
- **Not yet measured:** the mesh floor (32 cells per die and doubled sublayers), the replay floor and the material and boundary sensitivities. The proposed bars (≤ 1 K, ≤ 4%, ≤ 2%) cannot be set against a floor until those exist. v2's receipts predate the `bundle_sha256` binding (review run 82). Its summary ran inside the launcher, which checks the bundle manifest before and after ([bundle.sha256](bundle.sha256)).
