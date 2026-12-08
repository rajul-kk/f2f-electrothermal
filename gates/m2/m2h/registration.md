# M2h: does M2g's recovery hold under a different placement seed?

Protocol dated 30 November 2026. Design [draft.md](draft.md) (the perturbation, the knobs rejected, the limitations).
The bar, 0.50, and the run plan (one run, M2f's control reused) are the owner's: decision 15 in `goals.md` (30 Nov:
"Recovery >= 0.50 (Recommended)", "One run, reuse M2f control (Recommended)").

## Question

M2g inverted Pin-3D's tier orientation and recovered 1.002 of M2a's loss from one run
([record](../record/2026-11-30_m2g_v1/README.md)). G1b reproduces bit for bit across sessions, so a plain rerun would
repeat it. Does the recovery still clear 0.50 when the same partition and the same inversion are placed and routed
under a different detailed-placement random seed?

## The change

`run_m2h.sh` is `run_m2g.sh` (5e4f5430) with one flow change: line 57 of `scripts_openroad/opt_lg_design.tcl`
(pinned clone 51a19d6) becomes `[catch { improve_placement -random_seed 2 } ]` (OpenROAD's default seed is 1). The
file is sourced by `opt_lg_bottom.tcl:55` and `opt_lg_upper.tcl:55`, after partitioning, the 3D views and I/O
placement, so the partition and orientation are M2g's; placement optimisation, CTS, timing repair and routing see the
new seed. Its other edits (`diff` against `run_m2g.sh`): the run-id rule (`m2h-v1-r<n>`), its own hash name, the
patch recorded as `record/placement_seed_patch.txt`, the two placement logs required at collection, and log text.
Why this knob and not another: draft.md, "The perturbation and why" (source lines in OpenROAD-Research 305d3ba2).

## Run

| Run id | Orientation | Placement seed | Purpose |
|---|---|---|---|
| `m2h-v1-r1` | inverted (as M2g) | 2 | the measured run |
| `m2f-v1-ctl-r1` (done) | G1b's | 1 | the control, reused: 1685.75 ps, recovery 0.264 (M2f's `result.json`, sha 3d846f7a..., read through M2g's evaluator) |

## Fixed bar

    recovery = (P_m2a - P_new) / (P_m2a - P_base)       PASS if recovery >= 0.50, else FAIL

As M2g: G4c's state runner at TT 25 C, vectorless, M2a's 1.10 upper-cell derate; P_base and P_m2a re-measured on
G1b's layout and required to equal 1574.83 and 1725.61 ps; P_new is df_up 1.10 on `m2h-v1-r1`'s layout.

Reported, not barred: df_up 1.00 on the run's layout; the difference from M2g's 1574.53 ps and 1.002; the control's
period and recovery; `diag.py` at df_up 1.00; the flow's FF final metrics including DRC markers; the final ODB and
placement digests.

## Seen before registration

M2a 1574.83 -> 1725.61 ps; M2f control 1685.75 ps (0.264), M2f run 1714.35 ps (0.075); swap probe 1610.96 ps (0.76);
M2g 1574.53 ps (1.002), 1544.22 ps at derate 1.00, 342 DRC markers. Sources: draft.md, "Seen before registration".
Not seen: any run with `improve_placement -random_seed 2`.

## Validity (INVALID, not FAIL)

Every M2g check (M2b v2's download controls with the upper libraries scaled, M2f's split pass-through checks,
TritonPart's result equal to G1b's, the orientation patch, logs and netlist tier counts), plus, as draft.md
"Validity" states in full:
- `record/placement_seed_patch.txt` (sealed) is exactly line 57 with `-random_seed 2`.
- Each of `3_4_lg_bottom.log` and `3_5_lg_upper.log` (sealed) has exactly one `[INFO DPL-0401] Setting random seed to
  2.` and the random improver's end line `DPL-0328` (the call is inside `catch`, so a rejected option would
  otherwise pass silently).
- The final layout differs from M2g's: `6_final.odb` sha256 differs from 3334bf43...; `6_final.def` parses with a
  complete COMPONENTS block (count declared equals parsed, unique names, placed) and its sorted (name, master, x, y,
  orient) digest differs from M2g's 0d188ed9... (21,885 components).

If M2b's shared download controls fail (they include the seal), evaluation stops and reports those alone, as in M2g;
otherwise every M2g and M2h check runs and every failure is reported (L127). The seed check reads the whole
`improve_placement` block of each log (its `puts` line to `optimize_mirroring`): seed 2 once, the random improver's
end, the `Detailed Improvement Results` table, and no `[ERROR`/`[CRITICAL` line. The DEF check counts every
component record, so a malformed or unplaced extra fails it.

## Prediction (mine, before the run)

Recovery 0.75 to 1.05, PASS very likely. M2g's gain came from the slow tier no longer holding the critical
partition, which a detailed-placement seed does not change; the seed moves the period by repair and routing noise,
which I expect to be tens of picoseconds against a 75 ps margin over the bar (1574.53 against the 1650.22 ps that
recovery 0.50 allows). The DRC count may move more than the period.

## Run plan

One Kaggle CPU session: private notebook `open3d-m2h-v1-r1`, made by
[make_notebooks.py](../../../dry/rs/make_notebooks.py) `--m2h m2h-v1-r1`, the S1 build attached. Cost: about 7,400
to 8,800 s of flow (M2g 7,442 s, M2f's control 8,822 s) plus setup. No GPU quota. One attempt; an INVALID download
may be replaced once (`-a2`). A valid FAIL is not re-run.

    PYTHONPATH=gates/g5/runs/otsnap python -B gates/m2/m2h/evaluate.py gates/m2/m2h/runs/m2h-v1-r1 gates/m2/m2h/runs/eval-v1

## Pins (SHA-256 of the committed LF bytes)

| File | SHA-256 |
|---|---|
| `run_m2h.sh` | 11da43f20e9c208852b460572f3b46bdc1c3ea1bc7cb056d9046a3bc8a60b775 |
| `evaluate.py`, `test_m2h.py` | 9dfbfd6fbfc631f6ba512a2594058486dcfec8906783148b1ceba7d336089926, 7bf9962107c2d97855d546314b77010b782e97898126f51e255aa0ae9e17c7ef |
| M2g `evaluate.py` (imported) and what it imports | d831fc33e94db48a4cd055c7f6e625d55ac440569c2fd9e2467b715cc1f22aaa; as M2g's registration |
| `dry/rs/make_notebooks.py` (the `--m2h` kernel path) | d2d14bcb5239f4e621ab7561236e5fb2bbf14ceb7d04164858b71714a4325de5 |
| notebook `open3d-m2h-v1-r1/run_m2h.ipynb` (generated, not committed; bytes as pushed) | 0608a466c5ec5fb41797f0840594677d7ae3ace6626ceca9dac040474bd1ac28 |

**Lints checked:** A19 (the seed option, its default and its log line read in OpenROAD-Research 305d3ba2; the call
site in the pinned clone), A13/A17 (the seed checked in the patch and both placement logs, so a seed that did not
take is INVALID), A29 (one flow change from M2g), A14/L83 (runner, evaluator, imported evaluator and notebook
pinned), A10 (cost from M2g's measured time), A25 (every seen number cites its record), L127, L136.
