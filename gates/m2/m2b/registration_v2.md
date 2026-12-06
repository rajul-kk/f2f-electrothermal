# M2b v2: the same question, with the incremental global routes allowed to finish with congestion, and a control

Protocol dated 28 November 2026. The owner approved v2 with a control run (option A) on 28 Nov. The question,
factor, bar and validity controls are those of [registration.md](registration.md) (v1, goals decision 9), with the
changes below. v1 is INVALID: it stopped at `5_1_grt` with GRT-0116
([record](../record/2026-11-27_m2b_v1/README.md)). It is not re-run.

## The change and why

`run_m2b.sh` edits one line of Pin-3D's `scripts_openroad/global_route.tcl` before the flow starts. It adds
`-allow_congestion` to `global_route -end_incremental`, the incremental route after each tier's `repair_design` and
`repair_timing`. The first full global route, detailed routing and every other setting are as in v1.

The flag does more than turn GRT-0116 into a warning. In the pinned OpenROAD source (`OpenROAD-Research` 305d3ba2,
`src/grt/src/GlobalRouter.cpp`), it also skips the incremental route's overflow-recovery loop (line 5953: reroute the
nets crossing the congested area up to 30 times, then legalise placement). It also changes how congested guides are
saved (line 2773). It may therefore change the unscaled flow too, which is why v2 has a control.

The replay diagnosis ([record](../record/2026-11-27_m2b_grt_replay/README.md)) motivates the change. From v1's saved
stage, the same edit let the flow finish, with 52 detailed-route violations against G1b's 99.

## Two runs

| Run ID | Upper libs | Route patch | Role |
|---|---|---|---|
| `m2b-v2-r1` | scaled by 1.10 (as v1) | yes | the M2b run: P_new |
| `m2b-v2-ctl-r1` | unscaled (as G1b) | yes | the control: P_base and P_m2a on the flagged flow's own layout |

Both use the same runner, `run_m2b.sh`. A run ID starting `m2b-v2-ctl-` skips the scaling, and the runner then
checks the libs still match the pinned clone.

## Fixed bar (the owner's, unchanged)

    recovery = (P_m2a - P_new) / (P_m2a - P_base)       PASS if recovery >= 0.50, else FAIL

All three periods are G4c's state runner at TT 25 C, vectorless, as in v1. P_base and P_m2a are df_up 1.00 and 1.10
on the control's final ODB/SDC/SPEF. P_new is df_up 1.10 on the run's. Both layouts come from the same flagged flow,
so the flag's own effect cancels.

If the flag leaves G1b's flow unchanged, the control's final ODB equals G1b's (`f9eca7d7...`, identical in G1b r1-r3),
and P_base and P_m2a equal M2a's 1574.83 and 1725.61 ps. The evaluator reports both comparisons; neither is a
control.

Reported, not barred: the run's df_up 1.00 period; M2a's G1b-layout numbers; the scaled-lib recovery on both
layouts; both flows' FF final metrics; `control_final_odb_equals_g1b`; `final_odb_equals_replay_b`.

## Seen before registration (from the replay's phase B, the same flow resumed at `ord-route`)

- The flow's own FF final metrics: `period_min` 1340.99 ps, WNS -140.99 ps, TNS -61,184.36 ps, 52 DRC. G1b r1 had
  1210.93 ps, -10.93 ps, -162.89 ps and 99 DRC (replay record).
- **Not measured:** P_new, or any TT period through G4c's state runner on the replay's output.
- `6_final.odb`, `.def` and `.v` (not `.sdc`) were byte-identical across G1b's three runs (`gates/g1b/README.md`).
  The run's final ODB is therefore expected to equal phase B's (`6ead70cd...`).

## Validity (v1's controls on both downloads, plus)

- **Patch:** each record's `global_route_patch.txt` is exactly the registered line (line 177 with
  `-end_incremental -allow_congestion`). The runner stops before the flow if the original line is not found exactly
  once.
- **Run IDs:** the run matches `m2b-v2-r<n>`, and the control `m2b-v2-ctl-r<n>` (an optional `-a2`). A v1 download
  or a swapped pair is INVALID.
- **Libs:** the run's upper libs after the step equal `scale_lib.py`'s output at 1.10. The control's equal the
  pinned clone's.
- **Loss:** the control's P_m2a is above its P_base, and all three periods are finite.
- Any control failing on either download makes the verdict INVALID.

## Prediction (mine, before the run)

FAIL, with a recovery of about 0 to 0.2. The replay's FF `period_min` is 10.7% above G1b's, which is about the full
factor, so the repairs won back little. Medium confidence: the verdict is measured at TT with a derate, not at FF
with scaled libs, and the two differ (the equivalence record). I also expect the control's final ODB to differ from
G1b's, but with low confidence: whether G1b's incremental routes ever entered the recovery loop is not logged.

## Run plan

Two Kaggle CPU sessions, pushed together: private notebooks `open3d-m2b-v2-r1` and `open3d-m2b-v2-ctl-r1`, made by
[make_notebooks.py](../../../dry/rs/make_notebooks.py) `--m2b m2b-v2-r1 m2b-v2-ctl-r1`, each with the S1 build
attached. Each runs the full flow from synthesis. Cost each: about 10,240 s of flow (v1's 2,934 s before `5_1_grt`
plus the replay's 7,306 s from `ord-route` to the end), plus about 830 s of setup. No GPU quota. One attempt each;
an INVALID download may be replaced once (`-a2`). A valid FAIL is not re-run.

    PYTHONPATH=gates/g5/runs/otsnap python -B gates/m2/m2b/evaluate.py <run download> <control download> gates/m2/m2b/runs/eval-v2

## Pins (SHA-256 of the committed LF bytes)

| File | SHA-256 |
|---|---|
| `evaluate.py` | 70cae1c762951046fb31738a379af754b317a39bad585cdab01a2075915eab54 |
| `run_m2b.sh` | 26c7d521a90f3f8c1209a0c8e3a8c63343887c8725c320fe4e14f5f42a644b8c |
| `test_m2b_evaluate.py` | 014de341c9499e25f9e2f3f0fe1ed6a095e85f7c814d93ea36df914826aef6d7 |
| `scale_lib.py`, `rs_lib.sh`, `add_layers.py`, `test_scale_lib.py`, `dry/rs/make_notebooks.py`, M2a `probe.json`, equiv `equiv.json` | as v1 |
| notebook `open3d-m2b-v2-r1/run_m2b.ipynb` (generated, not committed; bytes as pushed) | bd22159b8cc0bfe8bdc71e6ca5a379697d8b96b439a14dc0f7c60e53f08fe732 |
| notebook `open3d-m2b-v2-ctl-r1/run_m2b.ipynb` (same) | ee428f21304252c7a23d1df66d1139dbe4bb6697cf0526e0066dc458adab852e |

**Lints checked:** A27 (the edited `global_route.tcl` is first read at `5_1_grt`, and both runs start from
synthesis), A13/A17 (the control is a measured baseline, not an assumed one; a wrong patch, wrong libs or a swapped
pair make the result INVALID, not a FAIL), A25 (every seen number cites the replay record or the pinned source),
A14/L83 (runner, evaluator and notebooks pinned by hash), A10 (cost from v1's and the replay's measured times).
