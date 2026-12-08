# M2g: does putting the slow tier on the partition off the critical path win back M2a's loss?

Protocol dated 30 November 2026. Design [draft.md](draft.md); dry evidence
[../record/2026-11-30_swap_v1](../record/2026-11-30_swap_v1/README.md). The bar, 0.50, and the run plan (one run,
M2f's control reused) are the owner's: decision 14 in `goals.md` (30 Nov: "0.50 (Recommended)", "One run, reuse M2f
control (Recommended)").

## Question

With the upper tier's cells 1.10 slower (M2a: 1574.83 to 1725.61 ps at TT,
`gates/m2/record/2026-11-27_derate_v1/probe.json`), how much of the loss does Pin-3D's flow win back when the slow
upper tier gets the partition G1b put on the bottom, which holds none of the cells on G1b's worst paths?

## The change

`run_m2g.sh` is `run_m2f.sh` (36199c43) on its control path (`m2f-v1-ctl-...`: TritonPart's own partition, upper
libraries scaled 1.10, incremental routes allowed to finish with congestion, `PIN3D_SPLIT_NET_FLOW=off`) with one
flow change: line 897 of `scripts_openroad/generate_3d_views.tcl` (pinned clone 51a19d6) becomes

    set adjusted_part_map [::pin3d::swap_partition_labels [::pin3d::choose_partition_orientation ...]]

so the orientation Pin-3D chooses is inverted before instances are replaced. Its other edits (`diff` against
`run_m2f.sh`): the run-id rule (`m2g-v1-r<n>`), no partition sidecar and no partition copy, its own hash name, the
patch line recorded as `record/orientation_patch.txt`, and the log text. Read in the pinned clone for it:
`swap_partition_labels` (line 347) maps 0 to 1 and 1 to 0; instance replacement and constant bindings use the
adjusted map (lines 897-900); I/O placement infers the label-to-tier map from the generated 3D design
(`io_place_3d_helpers.tcl:73-124`), so the I/O pins follow.

## Run

| Run id | Orientation | Everything else | Purpose |
|---|---|---|---|
| `m2g-v1-r1` | inverted | as M2f's control | the measured run |
| `m2f-v1-ctl-r1` (done) | G1b's | | the control, reused: 1685.75 ps, recovery 0.264 (M2f's `result.json`, sha 3d846f7a..., read by the evaluator) |

## Fixed bar

    recovery = (P_m2a - P_new) / (P_m2a - P_base)       PASS if recovery >= 0.50, else FAIL

G4c's state runner at TT 25 C, vectorless, with M2a's upper-cell derate. P_base and P_m2a are df_up 1.00 and 1.10
on G1b's layout, re-measured and required to equal M2a's 1574.83 and 1725.61 ps and M2f's. P_new is df_up 1.10 on
`m2g-v1-r1`'s layout, whose upper-tier cells after the patch are G1b's bottom partition.

Reported, not barred: the run's layout at df_up 1.00; the control's period and recovery (from M2f); the gain over the
control and over M2f's run (1714.35 ps); the swap probe's fixed-layout figure (1610.96 ps); `diag.py`'s rows at
df_up 1.00; the flow's FF final metrics.

## Seen before registration

The swap probe (fixed layout): bottom slowed x1.10 gives 1610.96 ps (0.76), x1.05 1574.93 ps, x1.15 1668.10 ps
(0.38). M2f's control (same flow, G1b's orientation): 1685.75 ps (0.264); M2f's run 1714.35 ps (0.075). Not seen: any
flow run with the orientation inverted.

## Validity (INVALID, not FAIL)

M2b v2's download controls with the upper libs scaled (seal for the run id, runner and sidecar hashes, S1 build, exit
status 0, upper libs before and after scaling, lib_upper read, the route patch line, the pre-partition netlist equal
to G1b's, the S8 platform config, Ibex's clock); M2f's split pass-through checks; TritonPart's own result and summary
equal to G1b's and final. Plus, for the inversion, three ways:

- `record/orientation_patch.txt` (sealed) is exactly the registered line 897.
- `2_3d_views.log` (sealed) shows the chooser's line `Selected swapped partition orientation: pin-heavier cluster
  moved to bottom tier.` and `Summary: ... upper=10336 bottom=8734 ...`; `2_4_floorplan_io.log` (sealed) shows
  `TritonPart label 0 -> upper, label 1 -> bottom` and `ports upper=246 bottom=18 total=264`.
- In `2_3_floorplan_3d.v` from `flow_results.tgz`, every partitioned cell with label 0 has an `_upper` master and every
  one with label 1 a `_bottom` master: 10336 and 8734 (names unescaped as Pin-3D's `normalize_name`; on M2f's control
  this count gives G1b's 10336 bottom / 8734 upper, equal to Pin-3D's own `IO-PARTITION` line, and on M2f's run
  10736 / 8334, equal to its line).

## Prediction (mine, before the run)

Recovery 0.4 to 0.8, so PASS slightly more likely than not. The probe's 0.76 kept G1b's wires; re-placing with the
slow library on the other partition lets repair work on the paths that now matter, but the pin-heavy partition on the
upper die and 1600 more cells there (10336 against 8734) may lengthen the I/O paths.

## Run plan

One Kaggle CPU session: private notebook `open3d-m2g-v1-r1`, made by
[make_notebooks.py](../../../dry/rs/make_notebooks.py) `--m2g m2g-v1-r1`, the S1 build attached. Cost: about 8,800 s
of flow (M2f's control, the same flow, took 2:27:02) plus setup. No GPU quota. One attempt; an INVALID download may
be replaced once (`-a2`). A valid FAIL is not re-run.

    PYTHONPATH=gates/g5/runs/otsnap python -B gates/m2/m2g/evaluate.py gates/m2/m2g/runs/m2g-v1-r1 gates/m2/m2g/runs/eval-v1

## Pins (SHA-256 of the committed LF bytes)

| File | SHA-256 |
|---|---|
| `run_m2g.sh` | 5e4f543042f4f08170d4f36bdef2440c6bfb49e770a05e1868b2225bb4655fe1 |
| `evaluate.py`, `test_m2g.py` | d831fc33e94db48a4cd055c7f6e625d55ac440569c2fd9e2467b715cc1f22aaa, 235fc2b38a9c66b3d12f868d80a8f25c62d6732d3468947657dde8e8d4ce5178 |
| M2f `evaluate.py`, M2e `evaluate.py`, M2e `diag.py`, M2b `evaluate.py` (imported; as M2f's registration) | 391782da566900c2b772ef297be1ec82862d894b5988be863c8227442b70ac83, 03c8542f7de90c61164ed82fb9caf9406173062c229508e5cfafe562454bef92, db82d5f47b75b236e8ffe2b40d67d68e6a784d9cd2e84163b23bef7685001222, 70cae1c762951046fb31738a379af754b317a39bad585cdab01a2075915eab54 |
| M2f `result.json`, M2a `probe.json` | pinned in `evaluate.py` and M2b's evaluator |
| `rs_lib.sh`, `add_layers.py`, `scale_lib.py` | as M2b v2 |
| `dry/rs/make_notebooks.py` (the `--m2g` kernel path) | a395bef3ad20777cfe0e8527353275dc5a25e94389aad42f59e0950ac3680cbb |
| notebook `open3d-m2g-v1-r1/run_m2g.ipynb` (generated, not committed; bytes as pushed) | 66ba342cbdfef5a84649a6568bb4a04ef870648b5a02ecead9ec8dfc351413f2 |

**Lints checked:** A19 (the orientation call, the swap procedure, the instance replacement and the I/O mapping read in
the pinned clone), A13/A17 (the inversion checked in the patch, two logs and the netlist itself, so a patch that did
not take is INVALID, not a FAIL), A29 (one flow change against a control that differs by it alone), A14/L83 (runner,
evaluator, imported evaluators and notebook pinned), A10 (cost from M2f's control's measured time), A25 (every seen
number cites its record).
