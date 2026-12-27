# rq9-cooling-bs: G6 cooling map and backside power on the folded n-tier M3D stacks (dry, no bar; 15 Dec 2026)

**Question** (`ambitions.md` a17). On rq9 split's folded 2-4 tier M3D stacks (total power held; per-tier density held within 0.032%, grid rounding), does
G6's uneven cooling map or backside power delivery move the tier count at which the certified margin s* reaches 1?

**Answer: the backside build moves the margin a lot, mostly through its carrier (Caveats). The G6 map hardly
moves it. Neither case reaches 1 by 4 tiers.**
- The backside build cuts s* by 21.5-73.1% (48 rows: 4 variants x 3 tier counts x 4 unit-ambient columns, uniform cooling, against frontside uniform).
- The worst case is 4 tiers with a 200 um carrier and bspdn k 10. There, s* at 358.15 K is 1.14 on the default unit,
  against 4.26 frontside.
- The G6 map moves the reported s* by at most 0.13% (0.06% on the backside stacks; the bracket width at rtol 1e-3 is 0.06%).

## Results (s*, fixed k; `cooling_bs.json` keys `tiers.<n>.cases.<case>.units.<unit>@<ambient>K.s_star`)

| Tiers | Case | default 300 K | default 358.15 K | crc32 w000 300 K | crc32 w000 358.15 K |
|---|---|---|---|---|---|
| 2 | frontside, uniform (control) | 279.82 | 36.93 | 629.10 | 71.80 |
| 2 | frontside, G6 map | 279.47 | 36.89 | 629.10 | 71.75 |
| 2 | backside, carrier 50 um, k_bs 71 / 10 | 181.79 / 176.91 | 24.44 / 23.74 | 483.57 / 480.53 | 56.35 / 56.03 |
| 2 | backside, carrier 200 um, k_bs 71 / 10 | 124.62 / 121.20 | 16.75 / 16.30 | 378.83 / 376.44 | 45.08 / 44.82 |
| 3 | frontside, uniform (control) | 90.84 | 12.21 | 308.64 | 37.43 |
| 3 | frontside, G6 map | 90.78 | 12.20 | 308.64 | 37.43 |
| 3 | backside, carrier 50 um, k_bs 71 / 10 | 52.80 / 50.77 | 7.10 / 6.82 | 225.97 / 224.97 | 28.02 / 27.89 |
| 3 | backside, carrier 200 um, k_bs 71 / 10 | 32.40 / 31.22 | 4.36 / 4.20 | 171.30 / 170.65 | 21.56 / 21.48 |
| 4 | frontside, uniform (control) | 31.63 | 4.26 | 168.50 | 21.22 |
| 4 | frontside, G6 map | 31.61 | 4.25 | 168.40 | 21.21 |
| 4 | backside, carrier 50 um, k_bs 71 / 10 | 16.34 / 15.62 | 2.20 / 2.10 | 118.32 / 117.95 | 15.22 / 15.18 |
| 4 | backside, carrier 200 um, k_bs 71 / 10 | 8.88 / 8.50 | **1.19 / 1.14** | 85.43 / 85.16 | 11.21 / 11.18 |

The backside rows are uniform cooling. With the G6 map they move by at most 0.06% (in `cooling_bs.json`). Every
bracket is certified, 120 of 120 rows.

## Controls

- **Frontside, uniform:** equal to rq9 split's rows at 2, 3 and 4 tiers, relative difference 0. The stack sha256
  values are equal too (`../2026-12-15_split/split_t23.json`, `split_t4.json`).
- **Kaggle against local:** a local 2-tier run gives the same 40 rows exactly (`local_t2.json`; run 12f0bf6d, `python -I -B cbs_kaggle.py run` (`gates/rq9/cbs_kaggle.py`) on bundle v1, whose code equals v2's, docstring aside; launch in the shared context log, 15 Dec 06:20).
- **Bundle:** the kernel's `sha256sum -c bundle.sha256` returned rc=0 and the kernel exited 0 (Python 3.13.18, numpy
  2.1.3, scipy 1.16.3, 4 CPUs).

## Method

`gates/rq9/cooling_bs.py` builds every stack through split's path: `split.side_um`, `split.lid_widths`,
`build_m3d_stack` and `ntier.ntier`.

- **Cooling:** G6's coarse lid-top map (`gates/g6/runs/coarse_v3/h_eff_n16.npy`, sha 7552e899, the map C7f used) is
  applied as a shape only. C7f's mean-1 resample puts it on each lid grid (factor 0.157-7.341), and it multiplies
  the stack's own htc, so the cooler's total conductance is held.
- **Backside:** C6's backside build (`dry/c6/c6.py` `stacks()`, `dry/c6/DESIGN.md`) on the bottom tier:
  - the bottom silicon is thinned from 100 to 0.5 um (source 0.1 um, top);
  - a 2 um bspdn layer sits below it (k 71 or 10), with the bottom face adiabatic;
  - a silicon carrier (50 or 200 um) on a 1 um oxide bond sits between the TIM and the top tier.
- **Run:** Kaggle CPU, kernel `rajulkabir/open3d-rq9-cbs-r1` v1 on dataset `rajulkabir/open3d-rq9-cbs-bundle-v1` v2 (pushed 10:02, per `D:/Work/kaggle_job_scheduler.md`; cooling_bs.py sha 18de8c02 in `bundle.sha256`).
  It took 5 h 10 min on 4 CPUs (about 18,584 s in the kernel log, notebook conversion included). The slowest operator, 4 tiers with the 200 um carrier, took 1,591 s. The local
  2-tier peak was 4.08 GB (event log, run 12f0bf6d `end` event).

## Caveats

- **The G6 map is a shape transplant** at the same total conductance, as in C7f. It is not G6's cooler level. The
  500 um copper lid (148-171 um wide) may smooth the cooling variation; no lid-thickness comparison tests that. A different cooler level
  is untested.
- **The backside variants come from C6, not a process kit.** Over the tested ranges, carrier thickness has a larger effect than k_bs: 50 to 200 um cuts s* by 20-46%, k_bs 71 to 10 by 0.25-4.4%. No zero-carrier case isolates the carrier's full share. A 1D estimate over the die footprint puts 140-281 K/W (50 um) and 561-1,122 K/W (200 um) of carrier silicon in series, at 2 to 4 tiers.
- **Only the bottom tier gets backside power.** The upper tiers keep their frontside layout.
- Fixed silicon k only; no supply coupling.
