# M2e: does a tier-aware partition win back the period a slow upper tier costs?

Protocol dated 28 November 2026. Design [draft.md](draft.md), estimate [README.md](README.md) (probe v2). The owner said
"go ahead" on 28 Nov after M2b v2's FAIL; the bar below, 0.50, is the owner's (28 Nov: "do those items", accepting the recommended 0.50).

## Question

With the upper tier's cells 1.10 slower, how much of M2a's period loss (1574.83 to 1725.61 ps at TT,
`gates/m2/record/2026-11-27_derate_v1/probe.json`) does Pin-3D's whole flow win back when the partition puts probe
v2's 400 most critical upper cells on the bottom tier? M2b v2 answered the same question with G1b's own partition:
recovery 0.038 ([record](../record/2026-11-28_m2b_v2/README.md)).

## The change

`run_m2e.sh` is M2b v2's run (`run_m2b.sh` 26c7d521: G1b's Ibex flow from synthesis, the five FF upper Liberty files
scaled by 1.10, the incremental global routes allowed to finish with congestion) with one more edit. Line 193 of
Pin-3D's `scripts_openroad/tier_partition.tcl`, the copy of TritonPart's best result to `partition.txt`, gets a second
copy after it: the shipped `partition_m2e.txt` over `partition.txt`. TritonPart still runs, and its own result stays in
`partition_sweep/`. `generate_3d_views`, the first step that reads `partition.txt` (draft, step 5), runs after it.

`partition_m2e.txt` is G1b r1's `partition.txt` with the 400 cells of probe v2's `k400/moved.txt` relabelled from 1
(upper) to 0 (bottom), written by [make_partition.py](make_partition.py); only those 400 label bytes change, and no
port label changes. On the partition-time netlist (G1b's `2_2_floorplan_io.v`, the one TritonPart read), with Pin-3D's
own cut rule (`calc_cut_nets_from_solution`: ports count on partition 0):

| | G1b (TritonPart) | `partition_m2e.txt` | Flow limit |
|---|---:|---:|---|
| Cut nets | 329 | 776 | `CUT_NET_BUDGET` 2,205 (`2_tritonpart.log`) |
| Bottom area share | 0.5243 | 0.5440 | TritonPart's sweep spans ub 1.0 to 6.0 (`PAR_BAL_LO`/`HI`), so shares up to 0.56; it picked ub 2.5 |
| Instances bottom / upper | 10,336 / 8,734 | 10,736 / 8,334 | |

The G1b column is recomputed by `make_partition.py` and equals TritonPart's own numbers (`partition.result.tcl`: cut
329, ratio 0.5243139899561975), or the script stops. Record: [make_partition.json](record/2026-11-28_partition/make_partition.json),
[moved_k400.txt](record/2026-11-28_partition/moved_k400.txt).

No area swap: probe v2's `k400swap` state kept the period (1626.35 ps either way) and its 248 swapped cells were
chosen inside the probe's Tcl and not saved, and the unswapped share stays inside the sweep's range above.

## Fixed bar

    recovery = (P_m2a - P_new) / (P_m2a - P_base)       PASS if recovery >= 0.50, else FAIL

All periods are G4c's state runner at TT 25 C, vectorless, as M2b. P_base and P_m2a are df_up 1.00 and 1.10 on G1b's
layout (G4c's stage), re-measured by the evaluator, which requires them to equal M2a's 1574.83 and 1725.61 ps. M2b
v2's control showed the route flag leaves G1b's flow byte-identical, so G1b's layout is the flagged flow's own
baseline. P_new is df_up 1.10 on the run's layout.

Reported, not barred: P_new at df_up 1.00; the gain over M2b v2's run (1719.89 ps, the same flow with G1b's
partition); the scaled-lib recovery (G4c's TT upper libs scaled by 1.10, underated, against the equiv control's
1736.73 ps); the flow's own FF final metrics; how many moved cells are still in `6_final.v`.

## Seen before registration

- Probe v2's estimate for this move set: 1626.35 ps at TT under the derate, recovery 0.66, with no cell or wire moved
  ([README](README.md)). It is a fixed-layout estimate (derates lifted on G1b's placement and wiring), not a bound:
  re-placement, buffering and re-routing can land above or below it, and the added inter-tier nets are not in it.
- M2b v2: the same flow with G1b's partition gives 1719.89 ps (recovery 0.038), and its final ODB equals the replay's
  phase B.
- The cut and area numbers above. Not seen: any flow run with this partition.

## Validity (INVALID, not FAIL)

M2b v2's download controls on this run: seal for the run id (`m2e-v1-r<n>`, optional `-a2`), runner and sidecar
hashes (the five below), S1 build, exit status 0, upper libs before (pinned clone) and after (`scale_lib.py` at 1.10),
lib_upper read in `3_5_lg_upper.log` and `6_report.log`, the route patch line, the pre-partition netlist equal to
G1b's, the S8 platform config, Ibex's clock. Plus:

- **Partition patch:** `record/tier_partition_patch.txt` is exactly line 193 with the second copy.
- **TritonPart unchanged:** its own result (`partition_sweep/part.ub2.500000.seed1.txt`) and `partition.result.tcl`
  equal G1b's (`ae0505e4...`, `755d9769...`).
- **Partition used:** the final `partition.txt` equals `partition_m2e.txt`.
- **Orientation:** `2_3d_views.log` shows G1b's "swapped" orientation and `upper=8334 bottom=10736`.
- **Cells moved:** no moved cell sits on the upper tier in `6_final.v` (Pin-3D's `_upper`/`_bottom` masters).
- **Baseline:** the re-measured G1b periods equal M2a's.

## Prediction (mine, before the run)

FAIL against a 0.50 bar, recovery about 0.1 to 0.4. Probe v2's 0.66 is a fixed-layout estimate that leaves out the added cut
(776 against 329 nets) and wire length, and in M2b v2 the flow's own repair won back almost nothing. Low confidence:
the estimate is far above that range, and a different partition changes placement everywhere.

## Run plan

One Kaggle CPU session: private notebook `open3d-m2e-v1-r1`, made by [make_notebooks.py](../../../dry/rs/make_notebooks.py)
`--m2e m2e-v1-r1`, the S1 build attached. Cost: about 10,000 s of flow (M2b v2's run took 9,932 s, `steps.log`) plus
about 830 s of setup. No GPU quota. One attempt; an INVALID download may be replaced once (`-a2`). A valid FAIL is not
re-run.

    PYTHONPATH=gates/g5/runs/otsnap python -B gates/m2/m2e/evaluate.py gates/m2/m2e/runs/m2e-v1-r1 gates/m2/m2e/runs/eval-v1

## Pins (SHA-256 of the committed LF bytes)

| File | SHA-256 |
|---|---|
| `run_m2e.sh` | 34e89caa07d5e75d769598aedebed8cb0ca73c0c3fced14513636b34f2f40453 |
| `partition_m2e.txt` (shipped; `make_partition.py` output, not committed) | 3a3ea6dc6daf2a1c20ed7523da9b903f5c65e8501e58f92ef311c57797ff9188 |
| `record/2026-11-28_partition/moved_k400.txt` | 244f96bebb21b54a7a4506a508e1bb09d4107dfde9c202cb21dc2a87079f7351 |
| `evaluate.py`, `make_partition.py`, `test_m2e.py` | 03c8542f7de90c61164ed82fb9caf9406173062c229508e5cfafe562454bef92, f7366c32ac29d825242a3389652a43574926cc1a55a191c78bd02b5fffef4883, 639e3cf96ae612bc89e54f470070f0aca3ea82c3ce275186aceec46119fe0dc1 |
| `rs_lib.sh`, `add_layers.py`, `scale_lib.py`, M2b `evaluate.py` (imported), M2a `probe.json`, equiv `equiv.json` | as M2b v2 |
| `dry/rs/make_notebooks.py` (the `--m2e` kernel path) | 63f3b4ee3bc781a79a12f004abbc94ddf530e379f4ad2e37f84eb930c560c248 |
| notebook `open3d-m2e-v1-r1/run_m2e.ipynb` (generated, not committed; bytes as pushed) | 8bb9f35269efee63608befb07c13f8ece3d4542aefaf26bdd4d189b17dfcfaab |

**Lints checked:** A19 (the partition step, its cut rule and the first reader of `partition.txt` read in the pinned
clone before designing), A17/A13 (TritonPart's own output, the used partition, the orientation and the moved cells'
tiers are checked, so a patch that did not take is INVALID, not a FAIL), A25 (every seen number cites its record),
A14/L83 (runner, partition, evaluator and notebook pinned), A10 (cost from M2b v2's measured time), A29 (the patch
adds one file copy and changes no flag).
