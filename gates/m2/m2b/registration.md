# M2b: does the flow recover period lost to a 1.10-slower upper tier?

Protocol dated 27 November 2026. The bar, the factor and the scope come from [goals decision 9](../../../goals.md)
(owner, 27 Nov): factor 1.10 only, PASS if at least half of the loss is recovered. Code: this folder.

## Question

M2a ([record](../record/2026-11-27_derate_v1/README.md)) showed that slowing every upper-tier cell by 1.10 on G1b's
finished Ibex layout costs 150.78 ps of `period_min` at TT (1574.83 to 1725.61 ps), 0.957 of the full factor. If the
Pin-3D flow is re-run from the same partition with an upper Liberty that is 1.10 slower, how much of that loss does
its per-tier optimisation win back?

## What it measures (A19 read, before registration)

Synthesis and TritonPart read only the 2D `platforms/asap7` libs (G1b r1 `1_1_yosys.log`, `2_tritonpart.log`), so the
slower upper Liberty cannot move the partition. It reaches every 3D stage from `2_3_floorplan_3d` on
(`lib_upper/NLDM/*.upper.lib`), whose `repair_timing` resizes and buffers per tier (`3_5_lg_upper.log`: 403 resized,
117 inserted). M2b therefore measures the post-partition optimisation response to a slow tier, not Samal et al.'s
timing-aware partitioning; the draft's TA-M3D framing is replaced by this one (owner item in the handoff).

## Seen before registration

- M2a's probe ([probe.json](../record/2026-11-27_derate_v1/probe.json)): P_base 1574.83 ps, P_m2a 1725.61 ps.
- The equivalence control ([record](../record/2026-11-27_equiv_v2/README.md)) FAILED its pre-set rule: the 1.10-scaled
  upper libs time 1736.73 ps on G1b's layout, 11.12 ps slower than the derate, because OpenSTA's default delay
  calculator fits a slower driver model to scaled tables (slews grow); under `lumped_cap` the two agree to 0.0000 ps,
  so `scale_lib.py` is exact. The flow will optimise against a slowdown about 7% larger in ps (161.90 against 150.78)
  than the one the verdict measures. Its direction on the recovery is not measured.
- The flow runs at the FF corner (1200 ps clock, G1b final WNS -10.93 ps); the libs scaled are the five FF upper
  libs the flow reads. The verdict is measured at TT, as M2a.

## Fixed bar

    recovery = (P_m2a - P_new) / (P_m2a - P_base)       PASS if recovery >= 0.50, else FAIL

P_new is `period_min` at TT 25 C, vectorless, with M2a's upper-cell derate 1.10 (both edges, cell delay and checks)
on the M2b run's final ODB/SDC/SPEF, through G4c's state runner (`gates/g4c/sta_ir.py`) with G4c's pinned TT libs:
the same measurement as P_base and P_m2a.

Reported, not barred: (a) the scaled-lib recovery, `(1736.73 - P_s) / (1736.73 - 1574.83)` with P_s the M2b layout
timed underated with the 1.10-scaled TT upper libs; (b) P_new at derate 1.00; (c) the flow's own FF final metrics.

If (a) and the verdict straddle 0.50, the README says so in its first line and states that the verdict follows the
registered derate metric, with the 7% harsher slowdown the flow saw named as a possible reason for the gap.

## Validity (any failure: INVALID, no verdict; `evaluate.py` `controls`)

- **Completion and seal**: `exit_status` 0, the seal marker for the run ID, every sealed file matching disk, all
  needed entries sealed.
- **Pinned setup**: the kernel is the registered notebook with the S1 build attached; runner and sidecar hashes
  (`script.sha256`) as below; G1's build identity and source commits; the patched platform config hash
  (`e331a03a...`, S8's); `ibex` clock 1200 ps.
- **Scaling**: the five upper libs before scaling match the pinned Pin-3D clone (git `HEAD`, commit `51a19d6f`), and
  after scaling match `scale_lib.py`'s output on them; the stage logs read `lib_upper`.
- **Same partition**: `partition.txt` and `2_2_floorplan_io.v` in the results archive hash to G1b r1's.
- **Metrics**: G1's final-summary parser reads the run; P_new is finite.

## Prediction (mine, before the run)

Below the bar, about 0.2-0.4 of the loss. The baseline flow already ran `repair_timing` on the upper tier, so the
remaining resizing headroom is limited, and the partition (which put most of the critical path on the upper tier,
M2a's 0.957) cannot change. Low confidence: the flow sees a harsher slowdown and repairs against an FF target.

## Run plan

One Kaggle CPU session, private notebook `open3d-m2b-v1-r1` made by
[make_notebooks.py](../../../dry/rs/make_notebooks.py) `--m2b m2b-v1-r1`, S1 build attached. Cost from S8's
measured ibex run, about 9,063 s (Ibex only; no gcd). No GPU quota. One attempt; an INVALID attempt may be replaced
once under the same protocol as `m2b-v1-r1-a2`, a valid FAIL is not re-run.

After download, from the repo root:

    PYTHONPATH=gates/g5/runs/otsnap python -B gates/m2/m2b/evaluate.py <download> gates/m2/m2b/runs/eval-v1

The evaluator writes `result.json` and the stage hashes; the README cites it.

## Pins (SHA-256 of the committed LF bytes)

| File | SHA-256 |
|---|---|
| `evaluate.py` | 4cd1c795b424144645279b643c3152103a838fdbcf69308de1d9127cc0ccf6e6 |
| `scale_lib.py` | 796e31a15abf3707cca682102a45752b293eb2240f2d8fcc45333fe4e9b37564 |
| `run_m2b.sh` | ef292815d138a2f46c0b85b83933aee74c4c8e2c065e23ffacb59ec26b76e446 |
| `rs_lib.sh` (S8) | 43bddc33bf472264c177e2295fd810deaa7f908d143f0afb08108cbcb3920522 |
| `add_layers.py` (S8) | ee3ca9c1241ed36f9170bd3761009cb7712c344da79d7e5f21f42a4860a9a950 |
| `test_m2b_evaluate.py` | 118c6ab05de15cdf99707b5f19f2a69482814cdb1bcf6e4956e067e30ba79491 |
| `test_scale_lib.py` | 01d264f7e597c8cfae6e37665fc99dc0a11d81391ad7ea5a0ea36490991c6d75 |
| `dry/rs/make_notebooks.py` | d8878cdc0f00f4d4c67ebb6b9f314bfa027f6077917c32727a1243da286ba408 |
| notebook `run_m2b.ipynb` (generated, not committed; bytes as pushed) | 62a6d7ca04ce06ac84e5f09bed5dd88929c28fc3018d874715e777fae3781597 |
| M2a `probe.json` | f7d05536e9630a09e201165bdebef7e102b44610cc6823c2824a19cac66d8c6f |
| equiv `equiv.json` | 0c76359f0f0d18c35b6703c9bdd5778c3b6279f04db9a80426f60123f0090e43 |

**Lints checked**

| Lint | Application |
|---|---|
| A19 | Read how every flow stage uses the upper Liberty before registering; framing changed to match. |
| A17, A13 | Controls make a broken run INVALID, not a FAIL; partition identity is checked, not assumed. |
| A25 | Every number cites probe.json, equiv.json or a G1b log. |
| A14, L83 | Scripts and inputs pinned by hash; the evaluator rechecks them. |
| L102 | The verdict reuses G4c's state runner unchanged, so P_new is measured as P_base and P_m2a were. |
