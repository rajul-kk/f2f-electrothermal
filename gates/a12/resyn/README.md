# a12-resyn-baseline: ReSynP3D parity (dry, no bar)

**Question.** Does ReSynP3D (github.com/shuoren-mike/ReSynP3D at 9abf3695, BSD-3) reproduce its published numbers
on our toolchain? It is a resynthesis step for Pin-3D's face-to-face flow, built on the same ORFS-Research (568eb04)
and OpenROAD-Research (305d3ba2) commits as our S1 build. Parity has to hold before its numbers can be compared
with ours on Ibex and tpu.

**Answer: yes, exactly.** One Kaggle CPU session (`resyn-par-v1-r1`) ran its smallest ASAP7 case,
`dynamic_node`. Both of its arms match the repository's expected table with zero difference in every column
ReSynP3D's own comparator checks:

| Arm | Sign-off WNS (ps) | TNS (ps) | Power (W) | Hybrid-bond terminals | Difference from the published table |
|---|---|---|---|---|---|
| pin3d (Pin-3D's flow) | -217.0877 | -5218.0527 | 0.01490 | 1028 | 0 |
| resynp3d | -178.4287 | -4009.7425 | 0.01500 | 1029 | 0 |

Source: `record/2026-12-05_resyn-par-v1-r1/compare.log`, the output of ReSynP3D's `tools/compare_results.py`
("compared 2, outside tolerance or unreadable 0"). The other 30 rows of its table are designs this run did not
attempt; they are listed as missing.

ReSynP3D improves this case's WNS by 38.7 ps (18%) for one extra bond terminal. Its hook resynthesised a cone of
689 cells (4.7% of the design) into 778 new cells, all checked equivalent (`run_cell.log`, `[itl_hook] SUMMARY`).

## How it ran

`run_parity.sh` restores S1 (the pinned ORFS and OpenROAD build that every flow runner uses) and clones ReSynP3D at
its pin. It then applies ReSynP3D's one OpenROAD patch (`src/gpl/src/replace.cpp`, 9 lines in, 2 out), rebuilds
OpenROAD with ORFS's `Build.sh` over S1's install, builds ReSynP3D's patched ABC and Mt-KaHyPar with its own
script, and runs `run/run_cell.sh dynamic_node asap7_3D both`. Kernel built and pushed with `o3dt`.

| Step | Wall time | Peak RAM |
|---|---|---|
| OpenROAD rebuild | 2 h 11 min | 2.6 GB |
| ABC and Mt-KaHyPar | 11 min | 0.8 GB |
| Both arms of `dynamic_node` | 1 h 07 min | 2.8 GB |

Source: `record/2026-12-05_resyn-par-v1-r1/step_times.txt`. The binaries' hashes are in `binaries.sha256`, the
commits in `commits.txt`, and the record's own hashes in `complete.txt`. Machine: 4 threads, Intel Xeon 2.20 GHz,
Ubuntu 24.04.

## Next

The OpenROAD rebuild takes over half the session, so the next runs should cache the patched build as a Kaggle
output (as S1 is) and attach it. Then run ReSynP3D unchanged on Ibex F2F with the 1.10x slower upper tier and on
M2n's tpu, beside Pin-3D's default flow and the M2g swap (the table this task promises). Its resynthesis drops the
`_upper` library suffix (`draft.md`), so on a slow upper tier it does not see the slowdown. That is the gap
a12-swap-resyn targets.
