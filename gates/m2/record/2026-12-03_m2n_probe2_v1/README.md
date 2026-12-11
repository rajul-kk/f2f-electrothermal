# M2n Probe 2: tpu runs the whole 3D flow through 5 detailed-route passes in 1.8 h, under the RAM cap

Run `m2n-probe2-v1-r1`, one Kaggle CPU session pushed 3 Dec 2026 (owner decision 22: `tpu` only, session 2 of at most
3 under decision 19), runner `gates/m2/m2n/probe2/run_probe2.sh` (how it works, the stop rule and every column:
[probe2 README](../../m2n/probe2/README.md)). Feasibility only, no bar. Every number below is from
[summary.md](summary.md) (made by `python -B gates/m2/m2n/probe2/summarize.py gates/m2/m2n/probe2/runs/m2n-probe2-v1-r1`)
or [steps.log](steps.log); the record's 179 files were checked against their seal [complete.txt](complete.txt) after
download (all match; the archive and logs stay local).

## Result

| Measure | tpu | Source |
|---|---:|---|
| Flow finished, exit code | yes, 0 | `rc`, steps.log |
| Detailed route stopped by the watchdog | no (`stop_reason` none) | summary.md |
| Detailed-route passes done (of 5) | 5 | `drt_iters_done` |
| DRC markers after pass 0 / pass 4 | 17,634 / 101 | DRT Iterations table |
| Whole flow wall time | 6,392 s (1.8 h) | `wall_s` |
| Global route / detailed route time | 1,963 s / 2,953 s | `grt_s`, `drt_s` |
| Detailed route peak (router's own log) | 6,171 MB | `drt_log_peak_MB` |
| Machine memory in use, sampled peak | 22,518 MiB, against the 28,672 MiB (28 GiB) cap | `machine_sampled_peak_MiB` |
| Global route overflow (H / V / total) | 0 / 0 / 0, usage 14.06% | `grt_overflow_H_V_tot`, `grt_usage_pct` |
| Power checks | PASS | `pg_check` |

Per pass (s): 833, 730, 683, 445, 188; markers 17,634, 1,995, 1,582, 264, 101. The front end matches Probe 1 exactly
(die 65.86 um, cut 521, 18,956 / 20,914 cells upper / bottom, 292 cross-tier nets; `gates/m2/record/2026-12-03_m2n_probe1_v1`).

For scale, Ibex in M2g (`gates/m2/m2g/runs/m2g-v1-r1`, its own `5_2_route.log`, kept locally): 11,224 markers after pass
0 and 357 after pass 4, and 4,220 s for all 21 passes. tpu, with about 2.1x Ibex's cells, ends pass 4 with fewer
markers (101).

## What it means

- tpu fits a Kaggle CPU session with room to spare: 1.8 h of flow after 16 min of setup (steps.log 20:21 to 22:23
  UTC), and the machine peak stays 6.0 GiB under the cap. The stop rule never fired, so it is untested on a real
  stop; its tests cover that (probe2 README).
- 101 markers after 5 passes is not a clean route. A gated M2n run would need more passes (tpu's own config sets end iteration 20, i.e. 21 passes);
  passes 3 and 4 already take 445 and 188 s, so more passes look cheap, but that is a guess, not measured.
- So tpu is a usable M2n design for a gated run in one session. The bars (what M2n measures, and the decision 21
  trigger for reviving M2m: a tier swap recovering well under 1.0) are the owner's.
- The third Kaggle session of decision 19 is unused.
