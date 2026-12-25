# RQ1: stack types on a second design (rq1-second-design)

12 Dec 2026. Dry, no bar. tpu (8x8 int8 systolic tile, M2n's Pin-3D layout `gates/m2/m2n/dry/runs/tt-v2/stage_1p10`,
64.8 um die, 780 ps clock) with power from its own programs, on F2F and M3D stacks and on C7's frontside and backside
stacks, beside Ibex's numbers (`gates/m3d/README.md`, `gates/c7/record/2026-12-01_c7_v1`).

## Result

| Design | Power | Stack | Max peak rise, 300 K (K) | Min s*, 300 K | Min s*, 358 K | s* / F2F s* |
|---|---|---|---|---|---|---|
| Ibex | G3, 9 units | F2F | 44.7 | 244 | | 1 |
| Ibex | G3, 9 units | M3D (MIV fraction 0) | 77.6 (`default` unit; programs within 0.3 K of F2F) | 278 | | 1.08-1.14 |
| tpu | W1-W3 | F2F | 33.7 | 235.0 | 29.76 | 1 |
| tpu | W1-W3 | M3D (MIV fraction 0) | 29.4 | 277.4 | 34.74 | 1.15-1.18 (358 K: 1.13-1.17) |

| Design | C7 stack pair (k_beol, BSPDN k) | BS / FS s_crit, min-max |
|---|---|---|
| Ibex (G3 windows and `default`) | 0.6, 71 / 0.6, 10 | 0.072-0.632 / 0.012-0.630 |
| Ibex | 1.2, 71 / 1.2, 10 | 0.302-0.774 / 0.125-0.774 |
| Ibex | 3.0, 71 | 0.758-0.880 |
| tpu (W1-W3) | 0.6, 71 / 0.6, 10 | 0.588-0.634 / 0.586-0.634 |
| tpu | 1.2, 71 / 1.2, 10 | 0.746-0.775 / 0.746-0.775 |
| tpu | 3.0, 71 | 0.865-0.880 |

Sources: tpu `record/2026-12-12_tpu_v1/compare.json` (stack table), `per_window.json` (per window, tier peaks and
power), `c7_result.json` (backside, 180 of 180 cells valid, both solvers, 3 Vts, 2 ambients); Ibex as above. Every
certificate passed.

What it shows:

- **M3D keeps more margin than F2F on both designs**, more on tpu (1.15-1.18x) than on Ibex (1.08-1.14x). As on Ibex,
  the gain is the bottom tier's: tpu W1 bottom s* 377 on F2F, 540 on M3D, while the upper tier's moves 539 to 550.
- **tpu shows no M3D hotspot**: M3D's max peak is 4.2 K below F2F's (29.4 against 33.7 K on W1), the upper tier's peak
  within 0.42 K of F2F's on every window. Ibex's +33.6 K came only from the vectorless `default` unit; on programs neither design
  shows it. tpu's upper tier carries a third of the power (W1: 6.0 of 17.8 mW).
- **Backside loses margin on both designs, by the same worst case**: per-stack maxima 0.634 / 0.775 / 0.880 on tpu
  against 0.632 / 0.774 / 0.880 on Ibex. tpu's spread is narrow because its dense array is close to uniform; Ibex's
  low end comes from its hotspot windows.

Caveats:

- **The program power needed a simulation-only fix.** 27 flops in this layout have no clock net (13 in
  `stage_1p00`, 25 in the gated `stage_1p10s`; 0 in Ibex's G3, M2g and M2j layouts), so the raw netlist simulates to X
  and fails G72's row check. `sim_netlist.py` ties their clock pins to `clk` (names in `tied_clock.json`); W1 and W2
  then give 616 of 616 correct rows (`sim.json`; W3 has no output rows, as in G72) and the VCDs annotate 100% of pins.
  Pin-3D's CTS step drops them; clocking them in STA leaves every recorded tpu period and WNS unchanged
  (`gates/m2/m2n/dry/README.md`, "Unclocked flops").
- **Densities differ from G72's.** The layout runs at 780 ps, so W1 draws 4.24 W/mm^2 here against G72's 8.87 at its
  own 2D clock; no scaling was applied.
- **C7 uses the map's pattern only**: one tier, normalised to C7's own density on a 1 mm die, as for Ibex. It compares
  the pattern's effect on backside stacks, not tpu's absolute margin.
- Not run: n32/n64 grids and the 3D-ICE solver for the F2F and M3D rows (rq1-hotspot-checks covers the grid and solver
  question for Ibex).

## Hotspot check: grid and solver (rq1-hotspot-checks; dry, no bar; 16 Dec 2026)

Is M3D's upper-tier hotspot on Ibex's `default` unit (+33.6 K over F2F at n16 on PACT, `gates/m3d/README.md`) an
artefact of the grid or the solver? One steady solve per stack, grid, solver and unit (`hotspot.py`), on a Kaggle
CPU session with PACT and 3D-ICE built from the pinned commits (`kaggle_rq1.py`).

| Grid | Solver | Unit | F2F upper peak rise (K) | M3D upper peak rise (K) | M3D - F2F (K) | Upper mean rise, F2F / M3D (K) |
|---|---|---|---|---|---|---|
| n16 | PACT | `default` | 43.90 | 77.52 | +33.62 | 40.78 / 40.27 |
| n32 | PACT | `default` | 43.82 | 78.81 | +34.99 | 40.78 / 40.27 |
| n16 | 3D-ICE | `default` | 45.05 | 86.74 | +41.69 | 41.07 / 40.60 |
| n32 | 3D-ICE | `default` | 44.88 | 87.57 | +42.69 | 41.07 / 40.59 |
| n16 | PACT | `crc32/w000` | 14.76 | 15.01 | +0.25 | 14.72 / 14.54 |
| n32 | PACT | `crc32/w000` | 14.76 | 15.04 | +0.28 | 14.71 / 14.53 |
| n16 | 3D-ICE | `crc32/w000` | 14.87 | 15.19 | +0.31 | 14.82 / 14.65 |
| n32 | 3D-ICE | `crc32/w000` | 14.87 | 15.23 | +0.36 | 14.82 / 14.65 |

Source: `record/2026-12-16_hotspot/hotspot.json` (bottom-tier rises are there too); `run.txt` holds the output
hashes, the session's environment and the notebook hash; `bundle.sha256` the inputs.

What it shows:

- **The hotspot is real, not a grid or solver artefact.** Doubling the grid moves the M3D excess by 1.4 K on PACT
  (+33.6 to +35.0 K) and 1.0 K on 3D-ICE (+41.7 to +42.7 K); the upper means differ by at most 0.51 K between the
  stacks at both grids.
- **3D-ICE puts the peak higher than PACT** (+41.7 against +33.6 K at n16): the solver gap is larger than the grid
  step, and both say M3D's upper peak is far above F2F's.
- **The program unit has no hotspot on either solver or grid** (excess at most 0.36 K).

Parity: the Kaggle n16 rows equal the local run in the pinned solver image (`runs/hotspot_n16/hotspot.json`) in every
field (relative difference 0); the solver build passed opentsense's `tests/test_solvers.py` (12 of 12).

Caveats: n64 was not run (n32 solves took 5-6 min each; n64 is a separate session). n16 loads G3's maps at 16 x 16 and n32 at
their native 32 x 32, so the n32 rows resolve both the power and the conduction more finely; n64 would split the
32 x 32 maps evenly and refine the conduction only.

## Memory-on-logic vs logic-on-logic (rq1-mem-on-logic; dry, no bar; 19 Dec 2026)

**Question.** How do certified runaway margin `s*`, logic peak temperature, and the left-Perron sensitivity `z` behave
when one logic tier is replaced by an SRAM tier (`sram_on_logic`, SRAM near sink; `logic_on_sram`, logic near sink),
compared against a symmetric `logic_on_logic` stack?

**Answer: replacing a logic tier with low- or medium-leakage SRAM raises `s*` by 1.21–4.07x at 358.15 K, and
`logic_on_sram` beats `sram_on_logic` on F2F; once SRAM leakage density reaches 2x logic (`sram_leaky`), the buried
SRAM tier dominates `z` (0.55 share on F2F), flips the preferred orientation to `sram_on_logic`, and drops `ibex_crc32`
below `logic_on_logic` (0.83–0.89x).** On M3D, `sram_on_logic` and `logic_on_sram` keep `s*` within 1–6% of each other
(`z_sram` 0.49 vs 0.51), but putting concentrated `ibex_default` logic on M3D's thin upper tier (`logic_on_sram`) raises
its logic peak by +15.3 K (26.2 to 41.5 K). Source: `record/2026-12-19_mem_on_logic/mem_on_logic.json` (108 certified
brackets across 3 designs, 2 stacks, 2 ambients; script `mem_on_logic.py`, tests `test_mem_on_logic.py`).

| Design (358.15 K) | Stack | `logic_on_logic` s* | `sram_low` (0.10 dyn, 0.5 leak) SRAM-on-L / L-on-SRAM | `sram_mid` (0.10 dyn, 1.0 leak) SRAM-on-L / L-on-SRAM | `sram_leaky` (0.10 dyn, 2.0 leak) SRAM-on-L / L-on-SRAM | `sram_active` (0.25 dyn, 1.0 leak) SRAM-on-L / L-on-SRAM |
|---|---|---|---|---|---|---|
| `ibex_default` | F2F | 31.25 | 72.16 (2.31x) / 91.24 (2.92x) | 58.90 (1.88x) / 65.50 (2.10x) | 42.50 (1.36x) / 41.36 (1.32x) | 53.00 (1.70x) / 57.98 (1.85x) |
| `ibex_default` | M3D | 36.93 | 91.30 (2.47x) / 94.83 (2.57x) | 69.96 (1.89x) / 70.85 (1.92x) | 47.48 (1.29x) / 46.82 (1.27x) | 63.03 (1.71x) / 63.59 (1.72x) |
| `ibex_crc32` | F2F | 64.76 | 101.79 (1.57x) / 117.43 (1.81x) | 81.42 (1.26x) / 84.52 (1.31x) | 57.32 (0.89x) / 53.47 (0.83x) | 78.39 (1.21x) / 80.86 (1.25x) |
| `ibex_crc32` | M3D | 71.80 | 118.70 (1.65x) / 121.89 (1.70x) | 90.44 (1.26x) / 90.84 (1.27x) | 61.06 (0.85x) / 59.92 (0.83x) | 87.12 (1.21x) / 87.35 (1.22x) |
| `tpu_w1` | F2F | 11.70 | 35.38 (3.02x) / 47.66 (4.07x) | 29.25 (2.50x) / 34.15 (2.92x) | 21.43 (1.83x) / 21.54 (1.84x) | 25.10 (2.15x) / 28.61 (2.45x) |
| `tpu_w1` | M3D | 14.67 | 47.39 (3.23x) / 50.38 (3.43x) | 36.40 (2.48x) / 37.48 (2.55x) | 24.78 (1.69x) / 24.67 (1.68x) | 31.29 (2.13x) / 32.06 (2.19x) |

Caveats: the SRAM tier is modelled as a uniform 16 x 16 power/leakage density over the existing F2F and M3D operators
rather than a placed macro floorplan; the logic tier uses the per-tier mean `(bottom + upper) / 2` so `logic_on_logic`
is symmetric; fixed silicon `k`; ASAP7 G92e leakage temperature curve for both tiers.

## Files

| File | Job |
|---|---|
| `tpu_program.sh` | stage netlist, G72's tpu testbench and row check for W1-W3 (Icarus, `opentsense:g71dev`), then G3's power flow per window (`gates/m3d_part/power.py`) |
| `sim_netlist.py`, `test_sim_netlist.py` | simulation copy of a Pin-3D netlist: tier suffixes dropped, unclocked flops tied to the clock |
| `run_tpu_margin.sh` | f2fet margins of each window on rq6's tpu F2F and M3D operators, then `gates/m3d/compare.py` |
| `c7_record.py` | G3-style record from those windows, so `gates/c7/run_c7.sh` runs on them unchanged |
| `hotspot.py`, `run_hotspot.sh` | rq1-hotspot-checks: grid and solver check of Ibex's `default` hotspot |
| `kaggle_rq1.py` | the same check on a Kaggle CPU session: `bundle` copies its inputs; `run` builds the solvers (opentsense `gates/g93/kaggle_build.py`), the stacks and the solves |
| `mem_on_logic.py`, `test_mem_on_logic.py` | rq1-mem-on-logic: SRAM-on-logic and logic-on-SRAM vs logic-on-logic across F2F/M3D stacks and SRAM regimes |

Run (about 15 min in all):

```
bash gates/rq6/run_tpu_inputs.sh gates/rq6/runs/tpu_v1
bash gates/rq1/tpu_program.sh gates/rq1/runs/tpu_prog_v2
bash gates/rq1/run_tpu_margin.sh gates/rq1/runs/tpu_prog_v2
PYTHONPATH="tools;D:/Work/FYP-search/fyp/opentsense" python -B gates/rq1/c7_record.py gates/rq1/runs/tpu_prog_v2/power gates/rq1/runs/tpu_prog_v2/run/sim/tpu gates/rq1/runs/tpu_prog_v2/c7_record W1 W2 W3
bash gates/c7/run_c7.sh rq1_tpu_v1 gates/rq1/runs/tpu_prog_v2/c7_record
```
