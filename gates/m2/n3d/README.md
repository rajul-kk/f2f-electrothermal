# n3d: Pin-3D's 3D clock tree on G1b (probe, decision 25)

Does Pin-3D's own 3D useful-skew clock tree (`ord-cts-3d`, TaiWei-Pin-3D 51a19d6 `scripts_3dcts/`) change Ibex's
final timing, power, DRC or clock tree compared with Pin-3D's default clock tree, from the same placement? No bar.

## Result (run n3d-v1-r2, 4 Dec; `record/2026-12-04_n3d-v1-r2/README.md`)

At its shipped defaults the 3D clock tree makes Ibex's timing much worse: WNS -155.72 ps against -21.47 ps for the
default tree on the same S2 build (period +11.0%), with 450 clock-tree cells against 114, area +4.3% and power
+1.9%. The S2 build alone costs 10.54 ps against S1, and arm a (S1) reproduces G1b r1 exactly. Run r1 failed at the
S2 build (PATH), `record/2026-12-03_n3d-v1-r1`.

Run n3d-v2-r1 (5 Dec, `run_n3d2.sh`, `record/2026-12-05_n3d-v2-r1/README.md`): post-CTS repair does not rescue
the 3D tree (arm e, WNS -159.12 ps), and arm b repeats r2's -21.47 ps exactly. The two arms with all 3D knobs on
stopped in Pin-3D's `cts_3d_finalize_tier.tcl`, which rejects a tie-high cell as not `CORE`.

## Why a new OpenROAD build

`ord-cts-3d` calls C++ commands in the `dcts::` namespace (`scripts_3dcts/cts_3d.tcl:503`). They live in
OpenROAD-Research `src/3dcts`, which our pinned build S1 (`305d3ba2`) lacks; it arrived in `e8455f47` (13 Oct) and
the branch head `c3dc7342` (3 Nov, "S2") is 12 commits on. Those commits also change `drt`, `grt`, `rsz` and `cts`,
so the probe separates the build's effect from the clock tree's.

## Arms (one Kaggle CPU session, `run_n3d.sh`)

| Arm | Build | Clock tree | Compared with |
|---|---|---|---|
| b | S2 | default (`ord-cts`, `ord-cts-post`) | a: the build's own effect |
| c | S2 | 3D (`ord-cts-3d`, `cts_params.env` defaults) | b: the clock tree's effect |
| a | S1 | default | G1b r1's record (should reproduce it) |

All three start from G1b r1's placement: its archive (`gates/g1/runs/g1-v1-r1/flow_results.tgz`, sha256 pinned) is
attached from the `open3d-g1-v1-r1` kernel, and every ibex result up to legalisation is copied into each arm; clock
tree and later outputs are dropped. Arm a runs last and is skipped if fewer than 7,800 s remain (G1b r1 took 1.75 h
from `ord-cts` to the end: stage `Elapsed` lines, `4_0_cts` to `6_report`).

Session plan: S1 restore and `setup.sh` about 10 min (G1 r1 steps.log), S2 OpenROAD build about 3 h (S1's full
build was 3.2 h with yosys, `dry/rs/record/2026-11-18_s1_v2`, peak 25 GB), arms about 1.75 h each: about 9 h of the
11.5 h budget.

Failure handling: the S2 build may use all but one arm's share of the budget, so arm a (S1) still runs if S2 fails
or is slow; the session exits nonzero if arm b or c fails or is skipped, and the archive is kept for diagnosis
either way. `summarize.py` marks an arm `incomplete` when a required file is missing or a metric is not a number.

The 3D clock tree's optional buffer-insertion path calls Python scripts that are not in Pin-3D's repository
(`buffer_insertion.tcl:545,778`); it is off unless `ENABLE_BUFFER_INSERTION` is set (`cts_3d.tcl:1052`), and the
probe leaves it off.

## Files

| File | Does |
|---|---|
| `run_n3d.sh` | the session: S1 restore (`dry/rs/rs_lib.sh`), S8 direct view (`add_layers.py`, config hash checked), S2 build, `dcts::` check, three arms, sealed archive |
| `make_notebook.py` | kernel folder via `dry/rs/make_notebooks.py`, attaching S1's build and G1b r1's output |
| `summarize.py` | per arm: WNS, TNS, `period_min`, power, DRC, bond vias, cross-tier nets, area, clock nets and the cells driving them (from `6_final.def`) |
| `test_n3d.py` | the summarizer on G1b r1's real files, the runner's pins, syntax, the notebook's attachments |

Not measured: clock skew and clock power (the flow reports neither); the 3D clock tree's own reports in
`objects/.../3dcts` are archived for reading by hand.
