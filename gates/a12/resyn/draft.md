# a12-resyn-baseline: ReSynP3D on our stacks (draft, dry step 1, 5 Dec 2026)

Task `a12-resyn-baseline` (ambition a12). No bar: a baseline for the gate `a12-swap-resyn`.

## What the artifact is (read from a clone of github.com/shuoren-mike/ReSynP3D at 9abf369, 29 Nov 2026)

| Item | Finding | Matters because |
|---|---|---|
| Licence | BSD 3-Clause (`LICENSE`); third-party licences in `THIRD_PARTY.md` | We may build, run and patch it |
| OpenROAD | OpenROAD-Research 305d3ba2 plus a 30-line patch (`gpl-incremental-skip-cover-instances.patch`) | Same commit as our S1 build: only the patch differs |
| TaiWei-Pin-3D | base 9e8b632e plus a 2,395-line flow patch | Not our pin (51a19d6): the baseline flow differs from G1b's |
| Other tools | patched ABC (799ba632, 90-line patch), Mt-KaHyPar 6271a58c, ORFS-Research 568eb04d | Two extra builds |
| Image | Dockerfile, about 25 GB disk; 32 runs take about 30 h, the longest about 3 h, largest design about 16 GB RAM | Kaggle has no Docker: build natively in a session, as S2 was |
| Cases | 8 designs x {asap7_3D, nangate45_3D}; frozen inputs (netlist, floorplan, tier assignment) in `inputs/`; reference results in `expected/main_table.tsv`; checker `tools/compare_results.py` | A parity check is built in |
| Tier libraries | `resynp3d/itl/itl_platform.sh` strips `_upper`/`.upper` from library names: resynthesis maps with the base library | With a slow upper tier, the mapper does not see it; only the flow's timing analysis (net weights for repartitioning) does. This is the opening for `a12-swap-resyn` |

## Reading their results

Their baselines are far from timing closure: jpeg on asap7_3D has WNS -950.14 ps at a 620 ps clock, dynamic_node
-217.09 ps at 700 ps (`expected/main_table.tsv`). Large gains are easier there than on G1b's Ibex (-21.47 ps WNS
on S2, n3d v1 r2). Their average gain (+105 ps ASAP7) is not a gain we should expect on Ibex.

## Plan

1. Parity (one Kaggle CPU session, decision 28): build their OpenROAD patch on S1's source, patched ABC and
   Mt-KaHyPar, TaiWei 9e8b632e with their patch; run `dynamic_node asap7_3D both` (their smallest ASAP7 case:
   1,865 um^2); `compare_results.py` within its tolerance against `expected/` (pin3d -217.09 / resynp3d -178.43 ps).
2. Ours, unchanged ReSynP3D: Ibex (G1b's input, upper libraries 1.10) and tpu (M2n's input), arms pin3d default,
   M2g swap, ReSynP3D, swap + ReSynP3D. Their frozen-input format (netlist, floorplan, tier assignment) has to be
   produced from our runs: check `inputs/README` equivalents first.
3. Table: routed WNS/TNS, HBT count, area, power, runtime per arm and design.

Open: whether their TaiWei patch applies to 51a19d6 (else the comparison runs on their base, with a G1b replay on
it as the anchor); build time of the three tools on Kaggle (S2 took about 3 h).

## Check when the parity run returns (review, 5 Dec)

`run_parity.sh` (pinned, already running as resyn-par-v1-r1) exits 0 when `compare_results.py` passes, and that
script skips an arm whose `meta.json` is missing. The record must therefore show both `dynamic_node` rows (pin3d and
resynp3d) in the comparison output; one row only means the parity is not shown. The next runner passes the two
expected rows with `--require-all`.

## tpu (6 Dec)

`run_tpu.sh`, one Kaggle CPU session. TaiWei 9e8b632e (ReSynP3D's base) has no tpu, so the runner copies M2n's tpu
inputs (config, SDC with its 780 ps clock, RTL) from Pin-3D 51a19d6, pinned by sha256. ReSynP3D's tools come from
resyn-ibex-v1-r1's cached build (`resyn_openroad.tgz`, sha in that record), checked against its binary hashes. Arms
run one after another: pin3d 1.10, resynp3d 1.10, then pin3d 1.00 if 3.5 h remain (one tpu flow peaked at 22.5 GiB
in M2n Probe 2, so two at once would not fit). Caveat: 51a19d6's tpu config sets `PIN3D_SPLIT_PORT_DRIVEN_NETS` and
`PIN3D_INACTIVE_TIER_DONT_TOUCH`, which 9e8b632e's Ibex config does not; the flow may ignore them.
Its `DETAILED_ROUTE_END_ITERATION = 20` is changed to `?= $(PIN3D_DR_END_ITER)` after the hash check, as ReSynP3D's flow
patch does to every asap7_3D config, so tpu gets the same route budget as Ibex did (copy in `record/tpu_config.mk`).

**r1 (`rajulkabir/open3d-resyn-tpu-v1-r1`, runner 1bad7c48): all three arms stopped in `ord-grt-judge`, no result.**
Each arm failed in the same place: after `repair_design`, `detailed_placement` could not place 9,572 of 45,093 cells
(DPL-0036; pin3d 1.10's `5_0_grt_judge.log`, lines in `record/2026-12-06_resyn-tpu-v1-r1/pin3d_110_grt_judge_dpl.txt`;
the run's config and output hashes are in the same folder). That step runs only when `SKIP_INCREMENTAL_REPAIR = 0`. 51a19d6's tpu
config sets 0; all four design configs that ReSynP3D's flow patch touches (aes and ibex, asap7_3D and nangate45_3D)
have 1. In the base flow's tier view the step tries to place all 45,093 cells (5,427 um^2 of instances) in one
4,136 um^2 core (effective utilization 1.31), so it cannot succeed. The hooks still ran in the resynp3d arm before the failure (CEC equivalent, 2,617 new cells). Arms took 110,
69 and 80 min.

**r2 (`rajulkabir/open3d-resyn-tpu-v1-r2`, runner 09820f6c, pushed 6 Dec ~13:40):** the runner also sets
`SKIP_INCREMENTAL_REPAIR = 1` after the hash check, to match those configs; nothing else changed. After that change,
r2's tpu config differs from ReSynP3D's Ibex config only in design settings (`CORE_MARGIN` 0.2 against 2,
`PLACE_DENSITY_LB_ADDON` 0.08 against 0.10, no macro halos since tpu has no macros) and the two flags above.
All three arms finished (rc 0); results in README.md, "a12-resyn-baseline on tpu".
