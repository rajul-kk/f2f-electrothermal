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

# a12-resyn-baseline on Ibex: ReSynP3D unchanged with a 1.10x slower upper tier (dry, no bar; 5 Dec 2026)

**ReSynP3D recovers about half of the slow tier's timing loss on Ibex: worst register-to-register slack goes from
-456.05 ps (Pin-3D, upper tier 1.10x slower) to -405.49 ps, against -350.90 ps with no slowdown, a recovery of
0.48. It does so on the worst paths only: total negative slack gets worse (-499,910 to -544,752 ps) and failing
endpoints rise from 1,655 to 1,688 of 1,937.** One Kaggle CPU session (`resyn-ibex-v1-r1`, runner `run_ibex.sh`).

| Arm | Upper tier | Sign-off WNS (ps) | TNS (ps) | Failing endpoints | Min period (ps) | Cross-tier nets (final DEF) | Wall time |
|---|---|---:|---:|---:|---:|---:|---|
| pin3d | 1.00 (no slowdown) | -350.90 | -401,676 | 1,632 / 1,936 | 1,200.90 | 258 | 1 h 29 min |
| pin3d | 1.10 | -456.05 | -499,910 | 1,655 / 1,937 | 1,306.05 | 279 | 1 h 44 min |
| resynp3d | 1.10 | -405.49 | -544,752 | 1,688 / 1,937 | 1,255.49 | 298 | 2 h 01 min |

Sources: `record/2026-12-05_resyn-ibex-v1-r1/<arm>/signoff.txt` (WNS, TNS, endpoints), `<arm>/hbt.json`
(`6_final_def_scan.cross_tier_nets`), `steps.log` (wall time). Minimum period is the 850 ps clock of ReSynP3D's
Ibex setup (`create_clock -period 850` in the seed's `2_floorplan.sdc`) minus WNS. Recovery = (1306.05 - 1255.49)
/ (1306.05 - 1200.90) = 0.48.

What ReSynP3D did (`resynp3d_110/hook_summary_iter1.json`): it took the cells on the 500 worst paths, 890 cells
(4.3% of the design, 864 of them on the upper tier), and resynthesised them into 1,257 cells with 21 logic levels
instead of 54 and 36% more area. Cross-tier nets rose from 279 to 298.

## Caveats

- **Not comparable with M2's numbers.** This is ReSynP3D's own Ibex setup (its seed, its 850 ps clock, its sign-off
  script), not the Pin-3D flow M2g and G1b ran (G1b's period 1236.65 ps). M2g's 1.002 is a recovery in that other
  flow. The comparison that holds is within this table.
- **One run per arm**, Ibex only, no seed spread. The two 1.10 arms ran side by side on the session's 4 threads,
  so their wall times are not a clean cost comparison.
- **ReSynP3D does not see the slowdown.** Its resynthesis maps with the 2D libraries (`draft.md`), so it shortened
  the worst paths without knowing which tier is slow. That is the gap a12-swap-resyn targets.

# a12-resyn-baseline on tpu: ReSynP3D unchanged with a 1.10x slower upper tier (dry, no bar; 6 Dec 2026)

**On tpu ReSynP3D more than recovers the slow tier's loss: worst register-to-register slack goes from -871.41 ps
(Pin-3D, upper tier 1.10x slower) to -585.73 ps, better than Pin-3D with no slowdown (-762.15 ps), a recovery of
2.61. Unlike Ibex, total negative slack also improves (-497,834 to -262,089 ps) and failing endpoints fall from
1,486 to 1,197.** One Kaggle CPU session (`resyn-tpu-v1-r2`, runner `run_tpu.sh`; r1 stopped, `draft.md` "tpu").

| Arm | Upper tier | Sign-off WNS (ps) | TNS (ps) | Failing endpoints | Min period (ps) | Cross-tier nets (final DEF) | Wall time |
|---|---|---:|---:|---:|---:|---:|---|
| pin3d | 1.00 (no slowdown) | -762.15 | -514,581 | 1,381 / 3,881 | 1,542.15 | 291 | 2 h 23 min |
| pin3d | 1.10 | -871.41 | -497,834 | 1,486 / 3,877 | 1,651.41 | 295 | 2 h 56 min |
| resynp3d | 1.10 | -585.73 | -262,089 | 1,197 / 3,883 | 1,365.73 | 323 | 2 h 00 min |

Sources: `record/2026-12-06_resyn-tpu-v1-r2/<arm>/signoff.txt` (WNS, TNS, endpoints), `<arm>/hbt.json`
(`6_final_def_scan.cross_tier_nets`), `steps.log` (wall time). Minimum period is tpu's 780 ps clock (M2n's SDC, see
`draft.md`) minus WNS. Recovery = (1651.41 - 1365.73) / (1651.41 - 1542.15) = 2.61.

What ReSynP3D did (`resynp3d_110/hook_summary_iter1.json`): its 5% cone budget cut the 500 requested worst paths to
320, holding 1,928 cells (4.4% of the design, 1,318 of them on the upper tier). It resynthesised them into 2,617
cells with 28 logic levels instead of 30 and 26% more area, all checked equivalent. Its own timing check picked the
placement-aware mapping (WNS -284.34 ps at the hook) over the plain one (-483.59 ps). Cross-tier nets in the final
DEF rose from 295 to 323.

## Caveats (tpu)

- **One run per arm is below the flow's sensitivity.** The flow repeats exactly on identical inputs, but in
  a12-swap-resyn (`../swap_resyn/draft.md`, s4) moving 3 cells to the bottom tier changed tpu's WNS by +373 ps and
  moving 14 by -320 ps. Gains of the size reported here (Ibex 50.56 ps, tpu 285.68 ps) are within that range.
- **Recovery above 1 does not mean the slow tier was handled.** ReSynP3D was not run at 1.00, so its gain at 1.10
  (286 ps) mixes its general improvement with any recovery of the slowdown's 109 ps. Like on Ibex it maps with the
  2D libraries and does not see which tier is slow.
- **One run per arm.** Pin-3D at 1.00 has slightly worse TNS than at 1.10 (-514,581 against -497,834 ps). These
  runs do not separate variation between runs from the flow's response to the derate; a12-swap-resyn's dry run
  repeats two arms to measure it.
- **Not comparable with M2n's numbers.** Same inputs as M2n's tpu (config, SDC, RTL from Pin-3D 51a19d6), but run in
  ReSynP3D's base flow (TaiWei 9e8b632e) with `SKIP_INCREMENTAL_REPAIR = 1` and its route budget, so M2n's swap
  recovery of 0.094 belongs to another flow.
- Arms ran one after another, so wall times are a fair cost comparison; peak machine memory was 20,739 MiB (`steps.log`).

## Next

a12-swap-resyn closed on 13 Dec without a gated run: few-cell tier moves shift WNS by more than any gain seen
(`../swap_resyn/draft.md`). A claim about ReSynP3D under a slow tier would need several runs per arm.
