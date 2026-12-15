# Untangle decision log

Additions (asked once for this repository): Comments and Tests both run, as in the sibling OpenTSense repository.

## 19 Nov 2026: dry/rs (add_layers.py, s6_add.sh, make_notebooks.py, rs_lib.sh)

**Fix: derive each session's lib files, kernel slug and title instead of listing them.**
`make_notebooks.py` reads the lib files from the script itself (every `"$(dirname "$0")/<file>"` it sources or runs),
names the kernel `open3d-rs-<stem>`, and keeps only the attached earlier sessions per entry.
- Hidden link: each SESSIONS entry's `libs` had to match the files its script calls, and nothing checked it; a missed
  `add_layers.py` would only show up as a missing file on Kaggle.
- Surplus: `title` always equalled `slug`, `internet` was always True, `slug` always followed from the stem.
Behaviour unchanged: checked by hand on 19 Nov by building all six sessions' kernel folders before and after and
comparing them with `diff -r` (no difference); the folders and the output were not kept.

**Fix (code review round 1): add_layers.py computes every output before writing, and writes config.mk last.**
- Hidden order: `config.mk.orig` and the outputs were written as they were computed, so a failed step left a
  half-patched clone that a re-run refused.

**Kept:**
- `CONFIG_EDITS` replacements follow from `OUT`, so there is no copy of a path.
- `patch_lef` and `append_lines` each have one caller per output kind; inlining them would only lengthen `build`.
- `s5_add.sh` and `s6_add.sh` repeat a few lines of setup. s5 is a run record and must stay as it ran.
- `rs_lib.sh` was read only for its links: it calls no file from its own folder, which `make_notebooks.py` now
  checks. It was not changed or reviewed for anything else here.

**Comments:** none removed (the comments in these files point at outside facts: Pin-3D's stages, FlexPA, Kaggle).
**Tests:** `test_lef_refuses_a_second_application` removed. It tested a guard `main` could never reach, which was
deleted. The config tests that only checked `CONFIG_EDITS` against itself are now backed by tests on the real
checkout.

## 19 Nov 2026: dry/rs S7 (add_layers.py --drop-gcell, s7_grt.sh)

**Kept: a separate `--drop-gcell` flag instead of adding the edit to `CONFIG_EDITS`.** It looks like a parameter for
one caller (S7), but each session's record must stay rebuildable as it ran: with the edit folded into `--config`, a
rebuilt S6 notebook would no longer reproduce S6's STA-0562 (code review round 1). `--config` alone still prints
the same hashes as S6's recorded `add_layers.py` (checked by hand on 19 Nov, not kept).
**Kept:** `s7_grt.sh` repeats `s6_add.sh` except for the flag and the header; both are run records.
**Tests:** none removed; the real-checkout test now runs with and without `--drop-gcell`.

## 20 Nov 2026: dry/rs S8 (add_layers.py --view, s8_direct.sh)

**Changed: the two tech views are data.** `VIEWS` (file suffix) and `a7_files(view, add)` name every input and
output, and `CONFIG_EDITS` holds one edit list per view in file order. The S5-S7 `SRC`/`OUT` tables and the
`edits.insert(4, ...)` index are gone; the `-gcell_size` edit sits in the hbrdl list and is filtered unless
`--drop-gcell`. `--config` and `--config --drop-gcell` on hbrdl print S6's and S7's recorded config.mk hashes
(bb9d5dff, b6a4df9c) byte for byte, now also on Windows (outputs written with LF).
**Kept:** the added layers are still copied from the hybrid platform's LEF, not from the kit's own
`rc_extract/input/asap7_tech_1x_2A6M7M.lef`: S5-S7 used that source, and a real-checkout test proves the two give
identical `*_add` blocks and the same 15 routing layers in order.
**Kept:** `s8_direct.sh` repeats `s7_grt.sh` except for the arguments and the header; both are run records.
**Tests:** none removed; the real-checkout test runs on hbrdl (with and without `--drop-gcell`) and direct.

## 20 Nov 2026: dry/c6 v3 (run_c6.sh, c6.py, test_c6.py; Amendment 1)

**Changed: one integrity check, run three times.** `manifest()` makes the staged tree's full sorted hash list, and
`staged()` compares it with `stage.sha256` before the run, after it and after the summary. The per-path
`sha256sum -c` (which missed added files) and the record-folder copy of the check are gone. The wrapper writes its
own final rc after every check, apart from Docker's rc.
**Changed: check c's population is recorded, not inferred.** `run()` writes `planned` (the stacks it will attempt),
and `check_rows` counts against it and the end marker, instead of against the stacks that happen to be in c6.json.
**Kept: `run(..., only=)`**, used by `measure_c6.sh` for the one-stack timing run.
**Kept: `check_rows` falls back to the stacks keys when `planned` is absent**, so v1/v2 records can still be
summarised as they ran.
**Tests:** none removed; added test_check_c_fails_on_a_stack_that_left_no_case_rows and
test_check_c_fails_on_an_interrupted_run.

## 20 Nov 2026: G1 packaging (dry/rs/make_notebooks.py, gates/g1/check_download.py, gates/g1/test_g1_package.py)

One pass for gate G1 over the code the packager task touched (Comments and Tests chosen earlier, not re-asked).
- **Kernel folders written in one place.** The rs sessions and the G1 replicates both go through `write_kernel`
  (notebook, kernel-metadata.json, and a new launch.json naming what was shipped), so a change to the Kaggle metadata
  lands once. Before, the session loop in `main` wrote the files inline.
- **Kept special cases, with reasons.**
  - G1 lists its sidecars explicitly (`G1_LIBS`), while rs sessions find theirs with the `"$(dirname "$0")/..."`
    regex. run_g1.sh reads them as `"$bundle/<name>"` with a fallback to `dry/rs`, so the regex cannot see them.
    The list is tied to the runner twice: each name must appear as `"$bundle/<name>"`, and its hash must equal the
    one run_g1.sh pins.
  - `notebook(notes=...)` exists for one caller. The rs sessions' only hash record is the notebook's
    `record/script.sha256`, while run_g1.sh must create `record/` itself (L81). Unifying them would move the rs
    sessions' record layout.
- **Download check separate from scoring.** `check_download.py` only decides whether a download may be scored. It
  writes check.json and never lets a failed attempt pass later (A14, L67). Scoring stays in the future evaluator.
- **Comments:** none restate code. **Tests:** each test changes one piece and checks one outcome. The text-match
  test for record/ is noted as weak (review nit, declined).
- Behaviour of existing rs sessions: their notebooks gain `import os` and `os.environ.update({})`, and nothing
  else (the same files, paths and exit handling). Sessions that have run are not rebuilt.

## 20 Nov 2026: G1 packaging, round 2 (review part C: G1P-1..4)

- One identity for a replicate: complete.txt now binds the run id to the digests of both archives and
  final_outputs.sha256 (run_g1.sh). This one fix replaces checking each sidecar on its own, which a swapped
  archive-plus-sidecar pair passed (G1P-2).
- check_download reads small files through text() (None when missing or not UTF-8) and listings through read_hashes
  (None on a malformed line or a repeated name), so bad input becomes a recorded problem, never a crash (G1P-4).
- Archive contents are read once each in archive_problems, after the cheap checks pass (G1P-1). FINALS, CASES and
  EVIDENCE are the runner's outputs, listed once.
- Kept special case: the folder preflight lives in g1_kernels, not write_kernel; rs-session kernels are regenerated
  on purpose (G1P-3).

## 20 Nov 2026: G1 packaging, rounds 3-4 (review G1P-5..10)

- One identity: the end marker binds both archives and every record file (run_g1.sh). It replaces checking
  sidecars and evidence one by one.
- The download state (not_downloaded: marker-bound files absent, exit 2, nothing recorded) is kept apart from the
  run's state (problems: recorded in check.json). A cut download is never recorded as a failed run.
- read_tgz is the one archive reader (whole gzip stream, duplicate members refused). DRC evidence uses the flow's
  own formats in one place: SUMMARY_DRC, ROUTE_DRC, DRC_HEAD and DRC_BLOCK.
- Kept special case: a zero-marker case may lack its DRC report, matching run_g1.sh, which requires the report only
  when the count is not zero.

## 21 Nov 2026: G2 draft helper (inspect_tiers.py)

- Checked for hidden links, needless links and surplus: none found. One job per function (LEF sizes, DEF
  inventory, CLI); no module state; inputs are hashed in the CLI only. The raw DEF name stays the inventory key;
  the cross-format canonical name is the dry adapter's job, stated once in draft.md (review G2-R1), not a second
  key in this helper.
- Kept special case: `+ SOURCE` is the only component attribute accepted before the placement; anything else is
  refused, so an unexpected DEF field cannot pass silently.
- Tests: each case changes one record and checks one refusal.

## 21 Nov 2026: G3 draft helper (inspect_netlist.py)

- Checked for hidden links, needless links and surplus: none worth changing. Parsing (instances, model_ports),
  tier naming (model_name) and the inventory (inspect) are separate; no module state. model_name is the one place
  that maps a tier master to its base model, used for counts, pins and split buffers alike.
- Review G3-4: one_group refuses a statement whose port list closes early, so two instances in one statement can no
  longer pass as one cell. Real-netlist replay byte-identical before/after.
- Kept special case: declarations (assign/input/inout/output/wire) are skipped by keyword; anything else that is
  not one instance is refused.

## G4b dry probe (24 Nov 2026)

Files: `gates/g4b/dry_perron.py`, `gates/g4b/test_g4b_dry_perron.py` (new). No module-level state beyond constants;
no mode flags; `unit` holds one case (boundary, sets, two perturbations), `main` holds I/O, pins and resume.
Physics and loaders are imported from OpenTSense and `gates/g4/dry_loop.py`, not copied. One review fix moved the
settings into a single dict used both for the header and for the per-case resume check (one source, A9). The test
checks one behaviour (first-order laws plus rankings on one synthetic case). No change to existing code.

## G4b gated runner and evaluator (25 Nov 2026)

Files: `gates/g4b/run_gated.py`, `gates/g4b/evaluate.py` (new, reviewed over two rounds).
- `run()` did five jobs. Request validation, solver-setting reconciliation and manifest writing are now
  `_check_request`, `_solver_settings` and `_write_manifest`. `run()` keeps preflight, the unit loop and completeness.
- `evaluate()` (about 270 lines) did six jobs. The summary.json pin checks are now `_check_summary` and the gated
  scoring loop with its five failure lists is now `_score_gated`. `evaluate()` keeps reading, the verdict rule and
  the result layout.
- No mode flags or module-level mutable state. The registered constants are module constants, kept hard-coded in
  the evaluator on purpose (A9 independence from the runner).
- Kept: the evaluator still calls `rg.build_settings` to get the expected pin dict. It shares the settings layout
  with the runner, but every value comes from the evaluator's own constants.
- Behaviour unchanged: 52/52 tests pass before and after, including the synthetic end-to-end run plus evaluate.
  There is no real-data run yet (the gated run comes after queueing), so the check is the end-to-end synthetic test.

## G4c source refactor, gated runner and evaluator (26 Nov 2026, registration pass)

Files: `gates/g4c/dry_probe.py`, `gates/g4c/run_gated.py` (new), `gates/g4c/evaluate.py` (new), both test files.
- Removed the implicit dry/gated mode: the stage, power, VCD and C0 directories, which had been module constants
  read in five places, are now one frozen `Source` dataclass (DRY, GATED) passed explicitly through
  `build_context`, `run_unit`, `summarize` and `main`. No mode flag, and no module-level mutable state.
- `run_gated.py` does one job: refuse without registration, refuse any other output directory, then call
  `main(source=GATED)`.
- Evaluator: one function per check (load_run, check_controls, delay_sign, gated_arms, check_validity, b1, b2,
  b3_case), each tested on its own. `score` only composes them. The 10x screen is split into `x10_iterations`
  (empty means INCONCLUSIVE), `worst_node_x10` and `x10_low_supply` after the second review.
- Kept: the evaluator holds REG_SETTINGS as a literal (A9 independence from the runner).
- Behaviour unchanged: A15 rerun of crc32/w000 plus controls, 870 leaves, 0 differ. evaluate_on_dry on dry v2 gives
  byte-identical output before and after the review fixes. 75/75 tests pass.

## G5 sensors gate (26 Nov 2026, registration pass)

Files: `gates/g5/g5.py`, `gates/g5/evaluate.py`, `gates/g5/run.sh` (replaces `run_dry.sh` and `run_gated.sh`),
`gates/g5/test_g5.py`, `gates/g5/run_g5_data.sh`; touched data tables in `gates/g3/smoke.py` and `gates/g3/dry_adapter.py`.

- One `estimates()` (average, field, field_cal and the calibrated posterior) used by `score_fold`, `score_shifts` and
  `holdouts`.
  - Hidden link: the same three-estimator block was copied in all three; an estimator change had to be made three times.
- One `placed()` (sites, then the told noise at them).
  - Hidden link: `score_main` and `holdouts` each repeated the sites-then-noise sequence.
- `score_fold` does one job (estimators and the control on the scored rows). The G86b check is `fault_check`, power is
  `power_recovery`; `score_main` calls them for the registered profile and layout.
  - Tangled function: an `extras` boolean switched three jobs on and off.
  - Hidden link: the offsets reached `score_shifts` through the JSON list `r["offsets_K"]`; now passed as the array.
- One ambient table `AMBIENTS` (name, K, whether the bars rest on it) drives `alarms_for`; `alarm_row` computes every
  ambient's certified boundary the same way.
  - Special cases removed: `if amb == "hot"` inside `alarm_row` and a hot-only `try` in its caller.
- One `SCORED` map (dry: cal, gated: test), read by `fields_main` and the evaluator.
  - Hidden link: the same mode-to-split expression was written twice.
- One runner `run.sh dry|gated vN`.
  - Hidden link: `run_dry.sh` and `run_gated.sh` repeated the arguments, refusal, environment and snapshot check.
- Surplus removed: `tier_scaled` (one caller), the `DIES` alias, the `population` guard for an unpinned v5 sha (now
  pinned) and its test branch.
- Kept on purpose: the evaluator lists its own shift arms and recomputes the sites itself (A9 independence from the
  runner); `TRAIN_V5`/`CAL` copy G3's `smoke.py` tables because G5 must not import G3's container script, and a test
  ties the copies together; the hot-ambient error record (a reported row must not void the gated run).
- **Comments:** removed one that restated the code (stuck/frozen values); kept the ones that point outside the code
  (G86b, G75 unplaced instances, the 1% rule, dry floors behind each bar).
- **Tests:** the synthetic test that checked sites, estimators and the fault check at once is now three tests; the
  population test lost its branch for the removed guard. 11 tests pass.
- Behaviour unchanged: dry v4 (after) against dry v3 (before), both on the cal programs: the same fields.npz sha256,
  identical alarm records (alarm scales, rise grids, boundaries), shift records, every score run and the holdouts;
  same verdicts. Cost: fields 372 s against 344 s (+28 s, the nominal boundary is now recomputed by the same certified
  bracket instead of passed in; accepted for a one-off stage to keep one code path). Score stage 2.5 s.

## M2a and G6 V0 (27 Nov 2026), dry scripts

- `gates/m2/dry/derate_probe.py` reuses G4c's runner (`sta_ir.render/state_body/docker_runner`, `dry_probe.verify_stage`,
  `TIMING_REF`) instead of copying it; the control now uses G4c's own exact check (was a private 0.01 ps tolerance:
  a hidden second definition of "matches the reference"). No other links.
- `gates/g6/dry/run_v0.sh` and `gates/g6/v0_exact.py`: one runner, one checker. Hidden link kept: the checker holds
  its own copy of L, k, q, h and T_amb (the case files hold the same values); a fixed validation case, so a change to one
  without the other fails V0 loudly rather than silently. Follow-ups declined as nits: the checker's
  latest-start-time pick and the optional cold face; V1 should share the runner pattern, not a generic wrapper yet
  (one more caller does not justify one).
- Behaviour check: probe.json control re-evaluated under the exact rule (True); V0 not re-run (script change only
  affects the timeout path).

## G6 V1 (27 Nov 2026), dry scripts

- `gates/g6/dry/run_v1.sh` is a near copy of `run_v0.sh` (hidden link: the image digest, the cwd fix and the timeout
  cleanup must change in both; the timeout guard was in fact missing from the V1 copy and added by hand). Kept as two
  files for now: both are recorded by hash in their records, and the chip case (third caller, different region set and
  checker) decides the shared shape. Fold into one `run_case.sh <case> <checker> vN` when the chip case is written.
- `gates/g6/v1_check.py` holds its own copy of the case's properties (rho, mu, Cp, Pr, U, L, depth); same decision as
  V0 (a fixed validation case; a drift fails the check loudly). Reads back the BC temperatures from the run.
- Behaviour check: none needed (no code moved).

## M2d / M2b / G6 solver patches (27 Nov 2026)

- Hidden link: `gates/m2/m2b/run_m2b.sh` is a near copy of `gates/g1/run_g1.sh` (pinned 52d72ebb, G1b's sealed runner; it must not change). Kept as a copy on purpose; the header names the source and the one change. Fold both into one runner with a pre-flow hook only if a third Kaggle flow variant appears.
- Needless link removed: `dry/rs/make_notebooks.py` `g1_kernels` hard-coded run_g1.sh and its two sidecars; it now takes the runner, sidecar paths and run-id rule (G1 defaults unchanged, 59 G1 packaging tests pass), so M2b reuses it instead of a second packager.
- Hidden link, made explicit: run_m2b.sh pins the before/after upper-lib digests that `evaluate.expected_libs()` computes; a scale_lib.py change must update both (the runner stops with exit 2 before the flow if they drift).
- Follow-ups (m2d.py, run after the v1 record, so not changed now to keep its inputs.sha256 valid): enforce the f2f control (raise on control_max_rel != 0 / R_sha256 != pin); load dry_loop/g5 by path (L101); public operator builder instead of g4._build_pact_operator (L46); argparse (L37); read_text encoding (L31); hash otsnap and $PKG into inputs.sha256 (A14).
- G6 solver patches: three dormant-by-default patches in one derived image; PACT's patch spans GridManager (r_amb array) and SuperLUSolver (per-cell ambient term). shortcut: PACT's SPICE solvers still read a scalar r_amb, so PACT_TOP_HTC_FACTOR works with the SuperLU solver only (the one OpenTSense runs); guard SPICE if it is ever used.

### M2b registration pass (27 Nov 2026, 04:45)
- evaluate.py: build_stage gained `scaled` (one function builds both stages; the stage name prefixes the sta outputs so they cannot collide); `_finite` nulls non-finite reported floats at the one write site instead of guards at each assignment.
- patch_check.py: `inputs(htc_scale, power_scale)` and `solve(cases, power, solvers, out, label)` split out of run_main so amp_probe.py reuses them instead of copying the stack/power setup (was a hidden-link risk: probe and check must use the same stack).
- No special cases added; the 3D-ICE/PACT tolerances are data (TOL by solver print step), not branches.

## M2e probe pass (27 Nov 2026)

- `gates/m2/m2e/probe.py` keeps G4c's runner unchanged and adds its lift in its own Tcl (`lift_body`), inserted at
  the one report marker; it raises if the marker is missing, so a changed TIMING_BODY fails loudly (no silent order).
- Kept as is: `run_state` repeats `derate_probe.main`'s per-state write/run/parse loop (about 10 lines); a shared
  helper would couple M2a's frozen record code to a draft probe. Follow-up only if a third probe copies it.
- `rescore.py` reuses `probe.pick`/`score_cells`/`parse_paths`, so the recomputed share cannot drift from the run's.
- v1's `kall` special case (an empty-list branch) was replaced by the `*` line in moved.txt, read by the same lift.

## M2b v2 pass (28 Nov 2026)

- One runner, one evaluator for run and control: the control is a run id (`m2b-v2-ctl-*`) of the same `run_m2b.sh`, not a copied script, so run and control cannot drift. The id branch is the one special case left; it is the experiment's arm, not a workaround.
- evaluate.py: `controls(run, kind)` with the expected lib digests chosen by kind (no boolean flag); `build_stage` takes the stage name, so four stages (run, control, and their scaled copies) share one builder; a shadowed loop name (`name`) renamed after ruff PLR1704.
- Declined: the v1 test's seal case edits the last seal line (3_5_lg_upper, not 6_report); pre-existing, still exercises a seal mismatch.

## M2e gated-run pass (28 Nov 2026)

- Scope: gates/m2/m2e (evaluate.py, run_m2e.sh, make_partition.py, test_m2e.py) and dry/rs/make_notebooks.py's `--m2e` path. codegraph: hidden 0, needless 0, volatile 0, cycles 0.
- One run id rule now in all three places (runner, notebook maker, evaluator); the evaluator reuses M2b's controls through a private module instance, so no copied control code.
- Kept: `pinned()` in both evaluate.py and make_partition.py (5 lines each); sharing it would tie the frozen partition generator to the evaluator. Kept: make_partition.py's UP_TXT path (its pinned record reproduces moved_up=0).
- Debt: probe.py's one `shortcut:` (flop arcs stay derated) names its limit; unchanged, not used by the gated run.
- No code changed in this pass; tests 18 passed before and after.

## M2c gated-run pass (28 Nov 2026)

- Scope: gates/m2/m2c (evaluate.py, run_m2c.sh, test_m2c.py) and dry/rs/make_notebooks.py's `--m2c` path. codegraph: hidden 0, needless 0, volatile 0, cycles 0; no `shortcut:` comments.
- Reuse, no copies: the evaluator loads a private instance of G1's evaluator (pinned, and its checker now pinned too) and adds only the M2c controls; the runner is run_g1.sh plus one LEF patch block, and the run id rule is the same in runner, notebook maker and evaluator.
- Removed a hidden call order: m2c_controls returned early when a LEF record was unsealed, so later checks ran only when the first group passed. Each check now guards on its own file (lint L127).
- One table drives the four LEF-record checks (pin, problem text), instead of three separate branches; the via floor comes from the run's own cross-tier breakdown, not a constant copied from G1b.
- Tests: 11 before, 30 after (each case and log checked alone, checker pin, missing tar member through main). Real-data check on G1b r1 after the change: only the four M2c-only record files flagged, every other control passed.

## G6 v6 solver-patch pass (28 Nov 2026)

- Scope: gates/g6/solvers (three patches, Dockerfile, build.sh); the checker gates/g6/dry is unchanged (pinned, same hashes as v5).
- Removed a hidden call order in the HotSpot patch: the map load and the perimeter scaling ran as a side effect of the first per-cell `sink_rz` call. Now `sink_htc_load` runs explicitly at the top of `direct_SLU`, `sink_htc_scale_pack` re-applies the scaling after each `populate_package_R` (the one writer of those fields in the grid path), and `sink_rz` only reads (lint L128).
- Special cases kept, each a real limit of the patch, not a workaround: transient and iterative paths refuse the variable (HotSpot), non-uniform grids refuse it (3D-ICE), PACT refuses it outside steady SuperLU / NoPackage.
- Guards and readers now agree on an empty variable (unset) in all three solvers.
- Behaviour with the variable unset: rebuild and unit rules 0 K against the base image in the v6 run, as in v5.

## M2f gated-run pass (29 Nov 2026)

- Scope: gates/m2/m2f (evaluate.py, run_m2f.sh, test_m2f.py), the reused gates/m2/m2e/evaluate.py and diag.py, and dry/rs/make_notebooks.py's `--m2f` path. codegraph: hidden 0, needless 0, volatile 0, cycles 0; no `shortcut:` comments.
- One runner and one evaluator for run and control (M2b v2's pattern); the role branch (`ctl-` id: no partition copy, TritonPart's partition expected) is the experiment's arm.
- Reuse, no copies: a private M2e evaluator instance supplies M2e's run controls and its private M2b instance; diag.py supplies the reported path rows.
- Removed two hidden copies: the M2b run-id rule is now built from the evaluator's two role rules, and the control's expected partition reads M2e's pinned TritonPart winner instead of repeating its digest.
- A run whose partition patch is unsealed now reports that alone instead of letting m2e_controls read the unsealed file (L127 widened).
- Tests: 16 before, 19 after; M2e's 24 unchanged. Real-data check on the M2e download: the three split checks and the two control-partition checks flag it, as expected.

## G6 re-scope screen pass (30 Nov)

Scope: gates/g6/dry/scale_screen.py, run_scale_screen.sh, test_scale_screen.py, and what they import (patch_check.py, gates/g4/dry_loop.py).
- Hidden link, kept: `power()` repeats patch_check.inputs()'s die placement (n:2n slice, dies concatenated in g4.DIES order). patch_check.py's bytes are pinned by record 2026-11-28_patch_check_v6, so it is not refactored; scale_screen imports its STACK, UNIT, SOLVERS, tilt() and solve() instead of copying them. Fold both into one helper when patch_check is next re-versioned.
- Special case, kept: `size_um[0] / 3` (G2's lid is three die widths); the test asserts the scaled die is 5 mm, so a G2 bundle with another lid width fails the test, not the screen silently.
- Runner: run_scale_screen.sh is a cut of run_patch_check.sh (one image, no build). Near copy of the docker/timeout block now in run_v0/run_v1/run_patch_check/run_scale_screen (logged before at the chip case); fold into one sourced function when the chip-case runner is written.

## M2 swap probe and C7a pass (30 Nov)

Scope: gates/m2/dry/swap_probe.py (imports gates/g4c/dry_probe.py, sta_ir.py); dry/c7/c7a.py, run_c7a.sh, test_c7a.py (imports dry/c6/c6.py); gates/g6/dry/run_a10.sh.
- swap_probe.py reuses G4c's stage check, renderer, runner and parser unchanged; no copy of the state runner. Near copy, kept: its loop over states matches gates/m2/dry/derate_probe.py's (pinned by record 2026-11-27_derate_v1); fold both into one helper if a third probe appears.
- Hidden link, kept: P_M2A_UP_1_10 (1725.61) repeats M2a's probe.json value; M2f's evaluator reads it pinned by sha. A probe with no bar keeps the literal with its source cited.
- c7a.py imports c6's stacks, workloads and json helpers instead of copying them. Special case, kept and named: `solver_safe()` renames dotted material names for 3D-ICE's grammar; c6.py stays unchanged because record c6_v3 pins it. Move it into OpenTSense's 3D-ICE writer when OpenTSense is next released (that repo is not edited from here).
- Runners: run_c7a.sh and run_a10.sh repeat the docker/timeout/cleanup block of the G6 and c6 runners (logged before); both now clean up by trap on any exit (review finding), which the older runners do not.
- Tests: c7a 3 (compare ratios/gaps/PACT check with distinct k_beol peaks, incomplete run refused, solver_safe).

## M2g gated-run pass (30 Nov)

Scope: gates/m2/m2g/run_m2g.sh, evaluate.py, test_m2g.py; touched dry/rs/make_notebooks.py (--m2g).
- run_m2g.sh is run_m2f.sh's control path plus one patch; `diff` against run_m2f.sh is the change list in registration.md. Near copy, kept: both are pinned runners of registered gates; the shared flow body lives in rs_lib.sh already.
- evaluate.py loads a private instance of M2f's evaluator and overrides its private M2b's RUN_ID, SCRIPT_SHA256 and READ, as M2f does to M2e's. Implicit state, kept and named: the overrides sit at module top in one block and a test asserts the resulting pins against the generated launch.json; a shared registration object would fix all four evaluators and is logged for the next M2 gate.
- New: tier_counts() reads the 3D netlist's masters against partition.txt with Pin-3D's name normalisation; checked on both M2f downloads against Pin-3D's own IO-PARTITION counts (exact).
- The control is not re-measured: its period comes from M2f's sealed result (pinned), per decision 14.
- Tests: 11 (pins, valid download, five single breaks, tier counts, kernel pins, early stop). M2f's 19 unchanged.

## C7b (30 Nov 2026): dry/c7/c7b_def.py, c7b.tcl, run_c7b.sh, c7b_unlump.py, c7b_sources.py, test_c7b.py; touched dry/c4/pgspice.py
- Copied sign rule and solve in c7b_unlump: replaced by pgspice.solve_network, split out of solve_spice (one source; c4 tests unchanged).
- c7b_unlump and c7b_sources both re-solve PDNSim's exported network, one change each (TSV landing, sources). Kept as two scripts: each is one question; both use pgspice.read_spice/solve_network, no copied code.
- Hidden link: dry/c5/gen is rewritten by every c5 run. Now checked in `write` against the record (cells, current) and hashed in inputs.sha256.
- Output parsed back (insts from COMPONENTS text): removed, built from sorted(power).
- compare took statistics over whatever v_<net>.csv held: now requires the record's cell count and finite values (L136).
- Deferred, logged: one shared docker_run_capped for the five dry runners (review finding 6), at the next runner.
- Behaviour: v1 and v2 compare.json byte-identical on all 10 cases; tests 35 pass (dry/c7, dry/c4).

## M2h (30 Nov 2026): gates/m2/m2h/*, dry/rs/make_notebooks.py (--m2h)
- Written by a delegated agent, reviewed by the main agent and a second model. run_m2h.sh is run_m2g.sh plus one seed patch; near copy kept (pinned runners of registered gates), diff is the change list.
- evaluate.py reuses M2g's evaluator as a private instance (same pattern as M2g over M2f); module-level overrides named at the top, as before.
- Review fixes: DEF records all counted (malformed extras fail), the seed check reads the whole improve_placement block (results table, no error), the L127 claim narrowed to match the shared controls' early return.
- Tests: 25 M2h + 11 M2g pass; seed check accepts M2g's real logs with seed 2 substituted and rejects them as they are.
- 30 Nov C7c: one pass over dry/c7/c7c.py, run_c7c.sh, test_c7c.py. Reuses c6 (stacks), c7a (solver runs), g4c coupled (loop constants), c4 pgspice.solve_network, c7b_sources.bump_nodes; no copies of their logic found. Special cases kept: thermal_bracket shortcut (measured cost), damped retry only for not_converged probes. Tests: 25 pass; v3 output sha in record/2026-11-30_c7c_v3/outputs.sha256.

## M2i / M2l (1 Dec 2026)
codegraph over gates/m2/m2i gates/m2/m2l: hidden 0, needless 0, volatile 0, cycles 0; no `shortcut:` comments.
Second-model scan + review triage:
- Fix (delegated): resume verifies an existing complete.sha256 before reuse; finalization rechecks every artifact
  before COMPLETE; a rejected receipt is deleted before its unit reruns; ACTIVE_CONTAINER kept on build failure;
  M2l port_policy generated from the classification layer sets.
- Declined: OVERALL_CAP_S also bounding staging/verification (the cap is a runaway stop, not a correctness claim;
  per-unit deadlines bound the Docker work). G1b stage/power-manifest pins copied from G4c into M2i: kept on
  purpose, M2i pins the inputs it was run with and G3/G4c files are frozen (draft "Code needed").
- Test bug fixed: resume fixture hashed a __pycache__ its own import wrote (runner stages under python -B).

## C7 (1 Dec 2026)
codegraph over gates/c7: hidden 0, needless 0, volatile 0, cycles 0; no `shortcut:` comments.
Kept on purpose: `run_stack_solver_windows` and `failed_planned_solvers` in run_c7.py restate parts of c7c.py's loop
(c7c hardcodes its workloads, PDNs and solver set, and c7c.py is pinned by the C7c v3 record, so it is not edited).
Two review rounds (second reviewer) fixed 13 findings; dry_v3 ran the final code end to end (DIAGNOSTIC_PASS).

## M2j arm A (1 Dec 2026)
codegraph over gates/m2/m2j: hidden 0, needless 0, volatile 0, cycles 0; no `shortcut:` comments.
Kept on purpose: `route_hb_markers` walks the final Viol/Layer table again after G1's `route_rules` (which sums rows,
not columns); G1's check_download.py is pinned by its records, so it is not edited. Second-reviewer round: 4 fixed
(strict marker blocks, exactly two TSV fields, bond-layer column reconciled, draft's HB_LAYER_SPACING_UM line);
declined the double-parse nit (one parse per control, cheap). Real-data check on M2g's logs: 342 markers, 333
hb_layer, route column 333.

## C7d (2 Dec 2026)
codegraph over dry/c7/c7d.py, summarize_c7d.py: as printed at the time (hidden/needless/volatile/cycles 0); no `shortcut:` comments.
Kept on purpose: c7d swaps run_c7.g3_dynamic_map_to_tiles by name instead of adding a density option to run_c7.py, because run_c7.py is pinned by the C7 gate record. Second-reviewer round: 5 fixed (no manifest so never a gate verdict, evaluator/missing-output exit status, special-file stage check, stage re-check before evaluation, finite densities), 1 declined (per-config rc: one container). Launcher wrapped in main() after an L20 incident.

## 2026-12-02 M2n Probe 1 (gates/m2/m2n/probe1)
- Hidden link, kept: run_probe1.sh overrides rs_lib.sh's left() and save_flow() (rs_lib.sh is hash-pinned, so it cannot take a cap or an atomic archive); each override's comment names the original. Same pattern as run_m2j.sh.
- Pin-3D patches live in one place (patch_once + the macro-grid sed), each checked to match once and listed in record/probe_patches.txt; no copies of Pin-3D files in the repo.
- summarize.py reads every value from the record (rc.txt, steps.log, memory.log, stage logs, PROBE1 lines); the PROBE1 line format is written by run_probe1.sh's heredoc and parsed only by summarize.py, tested both ways (fixture + real M2g record).
- No special cases removed; none found worth fixing.

## 2026-12-03 M2i x2.5 and C7e (gates/m2/m2i, dry/c7)
codegraph over gates/m2/m2i and dry/c7: hidden 0, needless 0, volatile 0, cycles 0; no `shortcut:` comments.
- Kept on purpose: c7d.py swaps run_c7's map converter and caches c6.operator / build_ice_operator by monkeypatching inside main(), restoring all three in `finally` (run_c7.py and c6 are pinned by gate records, so they take no option).
- summarize_c7d.py serves both C7d (byte-identical to its record) and C7e (chosen by run folder names); validity is judged per stack because the evaluator's verdict is run-wide.
- compare_power.py reads only the run summaries and refuses a pair whose verdicts, controls or power scales disagree; one test covers the gap and both refusals.
- No special cases removed; none found worth fixing.

## 2026-12-03 G6 coarse (gates/g6/coarse: make_case.py, run_coarse.sh, post.py, compare_screen.py, run_screen.sh, test_coarse.py)
- codegraph --paths gates/g6/coarse: hidden 0, needless 0, volatile 0, cycles 0; no shortcut: comments.
- run_screen.sh reuses compare_screen.py's run/compare modes and the image pinned by the scale screen; no copied logic.
- Behaviour: 8 tests pass; coarse_v3 outputs unchanged (record inputs.sha256 holds the map's sha256).

## 2026-12-03 M2n Probe 2 (gates/m2/m2n/probe2)
- codegraph --paths gates/m2/m2n/probe2: hidden 0, needless 0, volatile 0, cycles 0; no shortcut: comments.
- Shared Probe 1/2 shell functions live once in probe_lib.sh; run_probe1.sh stays byte-identical to its pinned record (5c4b0dd9).
- Behaviour: 21 probe tests pass; DRT end iteration set to 4 (5 passes, decision 22) after checking real logs: -droute_end_iter 20 ran 21 passes.

## 2026-12-03 M2n dry (gates/m2/m2n/dry)
- codegraph --paths gates/m2/m2n/dry: see receipt; reuses frozen probe2 parsing/signalling via import, no copied logic; frozen probe files byte-identical.
- One packaging deadline for both archive attempts (review finding); 38 M2n tests pass.

## 2026-12-04 f2fet grid64/m3d/memory, gates/m3d (a9-m3d-stack), gates/m2/n3d, gates/g6/ref
- Hidden link removed: gates/m3d/compare.py hard-coded STACKS that run_dry.sh also lists; it now compares every stack found against f2f (output byte-identical on runs/dry_v1, sha dc20d1e8).
- Copy removed: build_power_g3 and build_power_g3_all each needed the G3 load grid and the n>32 split; one _g3_load_n and _split_to now serve both (n16 power.npz unchanged, ab313ba8; F2F stack 9dd5b6a7 unchanged).
- Special case removed: ICE took G4's PACT-only budget on centered-third stacks; the G4 path is now PACT-only, ICE always goes through the general builder with its own projection.
- Kept: container_mem_cap_bytes default fallback (needed outside a container, e.g. tests).

## 2026-12-04 G6 gated (gates/g6/ref: evaluate.py, run_eval.sh, run_gated.sh, run_dry.sh, make_ref.py, test_evaluate.py)
- codegraph --paths gates/g6/ref: hidden 0, needless 0, volatile 0, cycles 0; no shortcut: comments. 8 tests pass; PINS.sha256 all OK.
- Behaviour: the pinned verdict re-run on a copy of runs/eval_gated gives result.json sha 35c17c3c..., byte-identical to the record.
- Hidden link, kept (pinned by the gated record): run_gated.sh judges the mesh run by grepping ref-dry.log for `full_v3 rc=0`, a log line written before that run was re-posted, while the flow run is judged by its own ref.json in the evaluator. This caused the set-aside INVALID (record README). The next G6 runner judges every validity run by its ref.json in the evaluator only and drops the log grep.
- Special case, kept: make_ref.post waives residual limits when second_order or refine > 1 (a registered amendment; the checkpoint-map and energy checks remain).

## 2026-12-04 M2n gated (gates/m2/m2n/gated: run_gated.sh, evaluate.py, make_notebook.py, test_gated.py)
- codegraph --paths gates/m2/m2n/gated: hidden 0, needless 0, volatile 0, cycles 0; no shortcut: comments; 55 M2n tests pass.
- No code changed (runner and evaluator are pinned by the registration, sha 68693e53 / 9ef9030b, both match), so no before/after run was needed; the gated result.json is 3d3c1eae.
- Reuse, kept: evaluate.py loads the dry summarize.py as a private module (no copied parsing); run_gated.sh is the dry runner plus M2g's one orientation line, diff is the registered change list.

## 2026-12-04 M2m dry + MIV D0 (gates/m2/m2m/dry: cone_census.py, cone_whatif.py, pe_rows_whatif.py, pe_overlap.py, run_census.sh, test_cone_census.py; gates/m2/miv: m3d_view.py, test_m3d_view.py)
- codegraph --paths gates/m2/m2m/dry gates/m2/miv: hidden 0, needless 0, volatile 0, cycles 0; no shortcut: comments; 6 tests pass.
- Reuse, kept: every script reaches G4c's state runner through cone_census.si (one loader, no copied Tcl or parsing); cone_whatif and pe_rows_whatif share cone_census.parse/summarize.
- Hidden link, made explicit: pe_rows_whatif reads its derated period from M2n's tt_periods.json instead of measuring it, so it refuses any stage but tt-v2/stage_1p10. Kept: the record's splits.json comes from this code; a new study measures the derated state itself, as cone_whatif does.
- Behaviour after the review fixes (parser truncation check, stage guard, run_census output root): pe_overlap.json sha 64aef16b reproduced; parser reads 2000 paths per layout as recorded.
- MIV D1 runner (gates/m2/miv/dry: run_d1.sh, make_notebook.py, summarize.py, test_d1.py): codegraph hidden 0, needless 0, volatile 0, cycles 0. Reuse, kept: the runner sources rs_lib.sh and M2n's probe_lib.sh, the notebook builder calls dry/rs/make_notebooks.g1_kernels, and summarize.py loads G1's, n3d's and M2l's parsers (no copies). Fixed: a missing stage log crashed summarize.py (g1.text hides the error) instead of marking the arm incomplete; test added.
- MIV D1 r1 fixes (m3d_view.py, run_d1.sh, summarize.py, tests): codegraph unchanged (0/0/0/0). m3d_view gains one helper (_drop) and a closing guard that no M7/V6 reference remains; run_d1 patches the tracks/RC lines through the existing patch_once and checks the archive from the arm folder (L131). summarize.py: END DESIGN anchored with re.M (every DEF was read as truncated). Behaviour: the r1 F2F arm now summarizes with no invalid fields (hb_layer cuts 399).
- n3d v2 (gates/m2/n3d: run_n3d2.sh new, summarize.py, make_notebook.py, test_n3d.py): run_n3d2.sh is a copy of run_n3d.sh (pinned by the r1/r2 records) with make_ord shared by cts3d and post_repair; arms and required arms now come from the run id in one table (summarize.RUNS) and the runner per version from make_notebook.SCRIPTS. Hidden link kept: the two runners share the build, seed and finish code by copy, because r2's record pins run_n3d.sh.

## 2026-12-05 a12 (o3dt/, gates/a12/{heat,diffpart,resyn}, README layout section, docs/architecture.md)
- codegraph --paths o3dt gates/a12: hidden 0, needless 0, volatile 0, cycles 0. One shortcut: comment (lp_bound.py reaches G4c's STA runner through M2m's cone_census by path), logged as architecture step 5.
- Hub moved, not copied: the Kaggle kernel builder is o3dt/kaggle.py; the frozen builders stay and test_kaggle.py proves byte-identical kernels for M2g and n3d v2. The delay-temperature curve is o3dt/derate.py (parity with G4c at 9 temperatures).
- Reuse: probe.py loads operators through f2fet's verified loader (stack sha checked) instead of np.load; output byte-identical on runs/probe_v1.
- Review fixes (second model, 8 findings): CLI args shell-quoted and a failed push raises (1, 6); a kernel missing any pinned sidecar is refused (5); capture flip-flop now in the crossing model (3; MILP rerun as milp_v2); probe operator/stack mismatch refused (7); README run id (8). Kept as stated limits: the MILP holds clock and setup terms at their derated values, recoveries come from STA (2); the running parity kernel is pinned, both arms checked at evaluation (4).
- Special cases left: find_sidecars prefers non-record paths among equal bytes (the shipped bytes are the same either way).
- 2026-12-05 a12-heat-tiled: gates/a12/heat tier_shares.py, tiled.py; lp_bound.verify gains fb (default 1, callers unchanged, 30 tests). No hidden links added: scripts reuse lp_bound.verify, lp_cut.CELL, f2fet operators.
- 2026-12-05 e2e-smoke and a12-dpf: o3dt/smoke.py (+ cli `smoke`, test_smoke.py), gates/a12/diffpart/evaluate_flow.py. codegraph --paths o3dt gates/a12/diffpart: hidden 0, needless 0, volatile 0, cycles 0. Reuse, no copies: smoke drives f2fet's own CLI and launcher and checks against G4's record; evaluate_flow imports M2n's gated evaluator (controls, stage builder, STA, scoring, DRC split) and keeps only what differs (seal header, partition pin, no orientation patch); M2n's path rule is restated, not imported, because its function hard-codes M2n's header and that file is frozen. Second-model review: 5 findings fixed (strict check types, Git Bash by name, seal path rule, partition inside the timed archive, BSIM-CMG compile-time switch).
