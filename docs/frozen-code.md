# Frozen gate code outside main

Decision 31 (owner, 5 Dec 2026): code of closed gates and finished dry runs that no live tool or open task reaches
leaves `main`. Each gate keeps its README, registration, draft and `record/` in `main`; git history keeps every
removed file byte for byte, so the sha256 pins in registrations and records still name real bytes.

## Getting a removed file back

```bash
c=$(git log --diff-filter=D --format=%h -1 -- gates/g4/dry_loop.py)   # the commit that removed it
git show "$c^:gates/g4/dry_loop.py" > dry_loop.py                    # its bytes before removal
git checkout "$c^" -- gates/g4/                                       # or the whole folder as it was
```

`git log --diff-filter=D --name-only --format= -- gates/ dry/` lists every removed path.

## What left main

162 files, 35,867 lines (code and tests: `.py`, `.sh`, `.tcl`):

| Folder | Files | Lines |
|---|---|---|
| `gates/g1`, `gates/g1b` | 5 | 979 |
| `gates/g2` | 8 | 2,834 |
| `gates/g3` | 12 | 4,241 |
| `gates/g4`, `gates/g4b`, `gates/g4c` | 18 | 6,922 |
| `gates/g5` | 6 | 990 |
| `gates/g6` | 28 | 4,731 |
| `gates/c2` | 14 | 1,317 |
| `gates/m2` (m2b-m2n, n3d, dry probes; not miv) | 53 | 11,337 |
| `dry/c3`-`dry/c6` | 18 | 2,516 |

## What stayed, and why

A frozen file stays while live code or an open task reaches it, by path, by import, or as a `$bundle/` file that
`o3dt kaggle` ships:

| File | Reached by |
|---|---|
| `gates/m2/m2b/run_m2b.sh`, `m2c/run_m2c.sh`, `m2e/run_m2e.sh`, `m2f/run_m2f.sh`, `m2h/run_m2h.sh` | `dry/rs/make_notebooks.py` (the frozen kernel builder) |
| `gates/m2/m2g/run_m2g.sh`, `gates/m2/m2b/scale_lib.py` | `o3dt kaggle` (M2g's kernel rebuild, a12's flow runner) |
| `gates/m2/m2n/probe2/probe_lib.sh`, `drt_watchdog.py`, `gates/m2/m2n/dry/dry_control.py` | a12's and miv's flow runners (`$bundle/`) |
| `gates/m2/m2n/gated/evaluate.py`, `run_gated.sh`, `m2n/dry/summarize.py`, `m2n/probe1/summarize.py`, `m2n/probe2/summarize.py`, `gates/g1/evaluate.py`, `gates/g4c/sta_ir.py` | `gates/a12/diffpart/evaluate_flow.py` (M2n's evaluator and what it loads) |
| `gates/g1/check_download.py`, `gates/m2/m2l/check_bonds.py`, `gates/m2/n3d/summarize.py` | m2-miv |
| `gates/g4c/coupled.py`, `dry/c4/pgspice.py`, `irmesh.py`, `export.tcl`, `dry/c6/c6.py` | C7 and C7f |
| `gates/m2/n3d/make_notebook.py`, `run_n3d.sh`, `run_n3d2.sh` | `o3dt/test_kaggle.py` (builder parity) |

The code f2fet and the a12 scripts used from G2, G4, G4b and G4c now lives in `tools/f2fet/_g2.py`, `_g4.py`,
`_g4b.py` and `o3dt/sta.py` (`docs/architecture.md`, steps 4 and 5).
