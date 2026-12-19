# The results as one tensor (3 Dec 2026)

Every thermal gate and sweep in this repo fills a few cells of one array of results, indexed by the choices it held
fixed or varied. This note names the axes, shows which cells each record covers, and lists the cells nothing has
measured. Numbers are cited from the records; anything marked "not checked" is a guess about coverage, not a result.

## Axes

| Axis | Values seen so far | Note |
|---|---|---|
| design | Ibex; tpu (flow only, M2n probes) | every thermal result is Ibex |
| die / footprint | 52.352 um (G2-G5), 1 mm stretched (C7), 5 mm stretched (G6) | not one axis: each gate picked its own die |
| stack | folded F2F n16 (G2-G5); 5 backside stacks + frontside twins, k_BEOL 0.6 / 1.2 / 3.0 (C7) | |
| workload window | G3's 16 sealed test windows, 56 dry windows, 14 extra Embench programs (G5) | |
| power density | Ibex's own ~1.94-2.26 W/mm^2; 0.5 (C7); 0.5 / 1 / 2 / own (C7d); 0.5 / 2 / 5 (C7e) | |
| power pattern | stretched map, tiled map (C7d); uniform + hot cluster, contrast 2-20, area 5-50% (C7e) | |
| solver | 3D-ICE, PACT, HotSpot (G2, G6); PACT, 3D-ICE (C7) | |
| threshold voltage, ambient | 3 Vts x 2 ambients (C7, C7d/e); 2 ambients (G4c) | |
| cooling boundary | uniform h everywhere except G6; OpenFOAM's h_eff map (G6 coarse v3) | |
| corner, timing | TT; SS in M2i; upper-tier derate 1.00 / 1.10 (M2) | |

## Which slice each record covers

| Record | Varies | Holds fixed | Quantity |
|---|---|---|---|
| G2 `gates/g2/README.md` | window x solver | Ibex, 52 um, n16, uniform h | solver agreement |
| G4 / G4b / G4c `gates/g4*/README.md` | window (x ambient, x 10x arms in G4c) | Ibex, 52 um, n16, uniform h | fixed point, runaway margin, IR |
| G5 `gates/g5/README.md` | window x 10 chips x shift arms | Ibex, 52 um, n16, uniform h | sensor estimate error |
| C7 `gates/c7/record/2026-12-01_c7_v1` | stack x window x Vt x ambient x solver (1,020 cells) | 1 mm, 0.5 W/mm^2, stretched, uniform h | BS/FS margin ratio |
| C7d `dry/c7/record/2026-12-02_c7d_v1` | density x stretched/tiled x stack x window x Vt x ambient x solver | 1 mm, uniform h | BS/FS ratio |
| C7e `dry/c7/record/2026-12-03_c7e_v1` | density x cluster pattern x 2 stacks x Vt x ambient x solver | 1 mm, one window, uniform h | BS/FS ratio |
| G6 coarse `gates/g6/record/2026-12-03_coarse_v3` | solver x {uniform, OpenFOAM map} | Ibex crc32/w000 stretched, 5 mm, 10 W, one sink, 2 m/s | peak rise |

## Structure already found

| Finding | Tensor reading | Source |
|---|---|---|
| The solvers agree (0.03 K on G6; PACT vs 3D-ICE 0.05% on C7's program windows) | the solver axis carries almost no information on these slices | G6 coarse v3; C7 v1 |
| Pattern barely matters at 0.5 W/mm^2 but moves the ratio by more than 0.05 at about 2 W/mm^2 for strong small clusters | pattern and density interact: the slice is not separable | C7e v1 |
| Stretched vs tiled moved the worst ratio by at most 0.069 at Ibex's maps | at mild patterns, the pattern axis is nearly flat | C7d v1 |

## Cells nothing has measured

1. **Cooling x everything else.** Every gate from G2 to C7 uses a uniform h. G6 shows a real map moves the peak rise
   by 14.8% on one stack, one window, one density. C7's BS/FS ratio: the map moves it by +0.002 to +0.005 at 0.5 W/mm^2
   and at own density (C7f, `dry/c7/record/2026-12-03_c7f_v1`). G4's margin and G5's sensor error are unmeasured.
2. **Die size is not a shared axis.** The same quantity is never measured at two die sizes except C7d's stretched vs
   tiled. A result stated "for Ibex" means a different die in G2-G5 (52 um), C7 (1 mm) and G6 (5 mm).
3. **Design.** Every thermal and electrothermal cell is Ibex. tpu reaches only the physical flow (M2n Probe 2).
4. **Density for G2-G5.** G2-G5 run at Ibex's own maps on the 52 um die; whether their bars hold at other densities
   is not checked (C7d shows the backside ratio does depend on density).
5. **Corner.** Thermal results are TT; SS appears only in M2i's timing.

## Using it

- Before a new sweep, place it in the tables above: which axes it varies, which it fixes, and which empty cells it
  fills.
- When an axis is shown flat on a slice (the solver axis above), later sweeps on similar slices can run one solver
  and spot-check the others, saying so.
- A claim that crosses slices (e.g. "cooling barely matters") must name the axes it was measured on.
