# Architecture

How the code of this repository is laid out, where shared code lives, and the rules for adding to it.

## Summary

The repository is a set of registered experiments (gates). Each experiment folder holds its runner, evaluator,
tests and `record/`. Every registered file is pinned by sha256 in its registration, so it never changes after its
run. Code that several experiments need lives in the package `o3dt/`, and the command line `o3dt` is its entry
point. New experiment code calls the package rather than another experiment's files; the exceptions left are listed
in step 5 of the migration order.

## Layout

| Folder | What it holds | Changes? |
|---|---|---|
| `o3dt/` | The package: Kaggle kernels and jobs, tech views, run summaries, the command line | Yes: reviewed, tested, one place per job |
| `tools/f2fet/` | The F2F electrothermal command line (stack, power, operator, margin, sweep) | Yes |
| `gates/<id>/` | One experiment: `draft.md`, `registration.md`, runner, `evaluate.py`, tests, `record/` | Frozen once registered and run |
| `dry/` | The early studies and the Kaggle build sessions (`dry/rs/`) | Frozen |
| `docs/` | This file, the untangle log, cited parameter tables | Yes |

## Shared code before the package (found 5 Dec 2026)

Experiments reached shared code by file path (`sys.path.insert` or `importlib.util.spec_from_file_location`).
The hubs and their path callers:

| Hub file | Job | Callers by path |
|---|---|---|
| `dry/rs/make_notebooks.py` | Kaggle notebook and kernel folder, pinned sidecar hashes | 8 `make_notebook.py` copies (m2j, m2n x4, miv, n3d, grid64) |
| `dry/rs/rs_lib.sh` | Kaggle session shell library (toolchain, S1 build, Pin-3D steps, save and finish) | the 15 Kaggle runners under `gates/m2/` (local runners such as m2i's do not use it) |
| `dry/rs/add_layers.py`, `gates/m2/m2b/scale_lib.py` | F2F tech view; upper-tier Liberty scaling | m2b, m2c, m2e, m2h, m2j, m2n, n3d tests |
| `gates/m2/miv/m3d_view.py` | M3D tech view (MIV cut layer) | miv |
| `gates/g1/evaluate.py`, `gates/g1/check_download.py` | Download checks for a flow run | g1b, m2b, m2c, m2n, miv |
| `gates/g4c/sta_ir.py` | G4c's state runner (STA with temperature and IR) | m2 dry probes, m2b, m2e, m2m, m2n, c7 |
| `gates/g4/dry_loop.py`, `gates/g2/dry_stack.py`, `gates/g3/power.py` | Thermal loop, stack, power maps | g4b, g4c, g5, g6, m2d, f2fet |
| `gates/m2/m2n/probe2/drt_watchdog.py`, `gates/m2/m2n/dry/dry_control.py` | Detailed-route watchdog; dry control | m2n, miv |
| `gates/m2/n3d/summarize.py` | Stage logs and final reports of a run | miv |

What was wrong with this, in the untangle skill's terms:

- **Hidden links.** A gate folder that another gate imports by path cannot be moved or renamed, and nothing but a
  failing import says so. The 8 notebook builders differ only in the run-id rule, the script and the sidecars.
- **Copies.** `gates/m2/n3d/run_n3d2.sh` is `run_n3d.sh` plus three arm modes, kept as a copy because
  `run_n3d.sh` is pinned.
- **Manual steps.** Kaggle push, status polling and download were shell one-liners typed per run (WSL, token
  export), not code.

## The rule from now on

1. Frozen files are never edited. Since decision 31 (5 Dec), a closed gate's code that no live code or open task
   reaches leaves `main`; its README, registration and record stay, and git history keeps the bytes its sha256
   pins name (`git log --diff-filter=D -1 -- <file>` names the removing commit; its parent has the file).
2. A hub moves into `o3dt/` the first time new code needs it. New code calls the package, never the gate file. A
   parity test shows that the package gives byte-identical output to the frozen file on recorded data.
3. One command per job: `o3dt kernel`, `o3dt push`, `o3dt status`, `o3dt watch`, `o3dt pull`. `o3dt --help`
   lists them. Run summaries stay gate-specific (each gate's own `summarize.py` or evaluator); there is no generic
   `o3dt summarize`.
4. Pins: a runner that a registration pins is pinned as the bytes the package writes, so a kernel built by
   `o3dt kernel` carries the same `script.sha256` as one built by the old builder.

## Migration order

| Step | Moves | Done when | Status (5 Dec) |
|---|---|---|---|
| 1 | Kaggle kernel builder (`dry/rs/make_notebooks.py` core) into `o3dt/kaggle.py`; push, status, pull and watch as code | `o3dt kernel` rebuilds M2g's recorded kernel folder byte-identically | done (`o3dt/test_kaggle.py`); the frozen builders stay |
| 2 | Tech views (`add_layers.py`, `scale_lib.py`, `m3d_view.py`) into `o3dt/views.py` | Each view's output sha equals the recorded one | deferred: no new caller yet |
| 3 | Run summaries (n3d and miv `summarize.py`) | - | dropped: summaries are gate-specific (rule 3) |
| 4 | f2fet into the package | G2's n16 stack sha and G4 dry v4 margins reproduced | partial (5 Dec): the parts of G2 `dry_stack.py`, G4 `dry_loop.py` and G4b `dry_perron.py` that f2fet uses are in `tools/f2fet/_g2.py`, `_g4.py`, `_g4b.py` (887 of 2,514 lines); `o3dt smoke` reproduces the G2 stack sha and G4 margins and the same operator bytes. Since 6 Dec `pip install -e .` installs f2fet beside o3dt (its own package, source in `tools/f2fet`, command `f2fet`) |
| 5 | STA state runner and thermal hubs | Parity with G4c `sta_ir.py` | partial (5 Dec): the delay-temperature curve is `o3dt/derate.py` (`o3dt/test_derate.py`); the part of `sta_ir.py` the a12 scripts use is `o3dt/sta.py` (138 of 399 lines), giving a12's recorded 1076.65 ps period. M2n's evaluator (used by a12's `evaluate_flow.py`) still loads `sta_ir.py` by path |
