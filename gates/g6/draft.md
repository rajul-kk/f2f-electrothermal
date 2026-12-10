# G6 draft: package and forced-air cooling with OpenFOAM, coefficient map back into the solvers

Draft, 26 Nov 2026. No bars. Task `g6-openfoam` (`goals.md` "Later: OpenFOAM cooling").

## Question

G2's three solvers end the stack in a fixed heat-transfer coefficient at the package top (the boundary all of G2-G5
share). How far does a conjugate heat-transfer solution of package, heat sink and forced air move the Ibex stack's
peak and tier temperatures, and does a per-tile effective coefficient map, fed back into 3D-ICE, PACT and HotSpot,
recover the conjugate result?

## Tooling (checked 26 Nov)

| Item | State |
|---|---|
| OpenFOAM on this machine | none installed (no `simpleFoam`/`foamVersion` on PATH; WSL Ubuntu present, stopped) |
| Image | `opencfd/openfoam-default` v2412, pinned by digest `sha256:adbf625a…946b` (amd64; `docker manifest inspect`, 26 Nov); pull log `dry/pull.log` |
| Solver | `chtMultiRegionFoam` (solid and fluid regions coupled at their interfaces); steady runs through its SIMPLE mode |
| Kaggle CPU | possible later for long cases; A18: the same image digest is not available there, so parity on V0/V1 first |

## Validation before any chip case (the gate's first bars come from these)

- **V0, conduction with a convective boundary (exact).** A solid slab, thickness L, conductivity k, uniform heat
  flux q on one face, coefficient h to T_amb on the other: T(0) = T_amb + q (L/k + 1/h). Solid region only. Checks
  the units, the boundary conditions and the mesh convergence of the solid side.
- **V1, laminar forced convection over a heated flat plate.** Mean Nusselt number against the textbook correlation
  Nu_L = 0.664 Re_L^(1/2) Pr^(1/3) (laminar, isothermal plate, Pr >= 0.6; Incropera et al., *Fundamentals of Heat
  and Mass Transfer*, ch. 7). Fluid region with a heated wall; checks the fluid side and the wall heat flux.
- **V2, conjugate (optional).** A heated block on a plate in channel flow, published conjugate benchmark **to be
  sourced** (a case with tabulated wall temperatures, so the coupled interface is checked, not only each side).

Dry status (27 Nov): V0 agrees with the exact slab to 1e-8 K (`record/2026-11-27_v0_v3`); V1's mean Nu is
+0.94% / +1.09% against the correlation on 5k / 20k cells, 0.15% apart (`record/2026-11-27_v1_v3`). Cost: V1's fine
mesh, 20,000 cells and 2500 steady steps, ran in 84 s wall on one core. V2 not started (no source yet).

## Chip case (after V0/V1 hold)

- Geometry: G2's n16 stack footprint and layers (die stack, BEOL, bond, package from `gates/g2/dry_stack.py`)
  as solid regions; a plate-fin heat sink and a duct of air as the fluid region; three inlet speeds.
- Power: G3's TT maps for a few sealed-out windows (train programs only; the G3 test windows stay for gated use).
- Output: the conjugate tier temperatures, and the effective coefficient h_eff(x, y) = q''(x, y) / (T_s(x, y) - T_amb)
  at the package top.
- Feedback: the three solvers with h_eff instead of the uniform coefficient. A19: which of 3D-ICE, PACT and HotSpot
  accept a non-uniform top coefficient, and how, is read from their sources before any converter change.

### A19 read (27 Nov; sources from G2's pinned solver image `sha256:76e26852…`)

None of the three takes a per-cell top coefficient as built, and OpenTSense's converters pass one number
(`opentsense/stack/model.py` `htc`), so every route below is an adapter or a patched solver copy in this repository,
not an OpenTSense change.

| Solver (commit in image) | What the sink is | Per-cell route |
|---|---|---|
| 3D-ICE (`4953952a`) | `top heat sink: heat transfer coefficient h` is one value (`stack_description_parser.y:364`). A `top pluggable heat sink` loads a plugin that returns per-cell heat flow from per-cell spreader temperatures (`heatsink_simulate_step`), but the steady solver refuses it (`thermal_data.c:1527`, "TODO: support steady state pluggable sink") | candidates, neither tried: (a) patch the conventional top sink to read a per-cell conductance, which means a rebuilt image, not the one G2 cross-checked; (b) the plugin with a transient run to steady state (slow; adds a spreader block) |
| HotSpot (`f18831e4`) | one `r_convec`, added to the sink layer's uniform `rz` by cell area (`temperature_grid.c:1054-1057`); a layer with a per-cell material map returns each cell's own `rz` instead (`temperature_grid.c:164-169`), so `r_convec` cannot ride on such a layer | candidate, not tried: a thin film layer above the package layers whose per-cell resistivity carries 1/h(x, y), with `r_convec` near zero; **unverified** that the film reaches ambient as assumed. OpenTSense writes `r_convec` with a 2/3 factor (`stack/to_hotspot.py:105`) whose reason is not documented there; it must be understood before any map is converted |
| PACT (`bb7f05a0`) | `r_amb = 1/(htc * cell area)` (+ the film's own `Rz` when it conducts vertically) filled into a (rows, cols) array (`GridManager.py:313-320`); the same `r_amb` sets the ambient source term `I` | candidate, not tried: a patch reading per-cell `r_amb` and recomputing `I` from it; `opentsense.thermal.run` takes `PACT_SRC` from the environment, so a patched copy runs without touching OpenTSense |

So the decided bar ("each solver within 5%") assumes routes that do not exist yet: two need patched solvers and one
an untested input trick, and each converter applies the coefficient with its own correction. Before registration,
for each solver: the route works, and a uniform map reproduces that solver's unpatched result exactly. The owner
decides what a solver without a working route does to the verdict (dropped from the gate, or the gate VOID).

## Feasibility probe (A10)

1. Pull the pinned image and record its size and digest.
2. Run a shipped `chtMultiRegionFoam` tutorial unchanged (`heatTransfer/chtMultiRegionFoam/multiRegionHeater` or the
   closest one in v2412) under a heavy slot: wall time and peak container memory per 100 iterations at its own mesh
   size, to scale to the chip case's cell count.
3. Build V0 (a few thousand cells) and check it against the exact value: that is the noise floor for the solid side.

### Screen before the mesh probe (29 Nov): the cooler barely moves the Ibex stack

Before sizing the chip-case mesh, the share of the peak rise that the cooler sets was read from G2's measured
sensitivity cases (`gates/g2/record/2026-11-22_dry_v4/README.md`, rows "Cooler 0.25 K/W" and "Cooler 1 K/W"):

| Case | Bottom-die peak rise, 3D-ICE / PACT / HotSpot (K) | Change from nominal (K) |
|---|---|---|
| Cooler 0.25 K/W | 59.184 / 58.850 / 59.184 | -0.005 |
| Cooler 1 K/W | 59.200 / 58.870 / 59.200 | +0.011 |

The rise is set by the TIM under the 52 um die (`record/2026-11-22_dry_v2/README.md`: 25 um at 4 W/(m K) gives
2,280 K/W, about 49 K at 0.0213 W). A hand bound for what the stack model leaves out (mine, not solver output):
spreading from the 157 um lid footprint into an aluminium sink base, as a disc of the same area on a half-space,
R = 1/(4 k a) with a = 88 um and k = 200 W/(m K), is about 14 K/W, or 0.3 K at 0.0213 W. Even a 100 K/W cooler
adds about 2 K.

Decision 9's VOID control fires when the uniform-h baseline misses OpenFOAM by 5% or less, about 3 K of a 59 K rise.
Every number above is well under that, so the registered chip case would be expected to end VOID: the bar would test
OpenFOAM's conduction through um-scale films against the three solvers (G2's question again), not the cooling.
Power does not change this: with fixed maps and forced air the problem is linear to first order, so the cooler's
share of the rise, and every relative bar of decision 9, is the same at any total power. G2 v4's "it would be at
higher power" holds for the rise in kelvin, not for these bars. The lever is the footprint: the TIM's resistance
falls as 1/area while the cooler's stays fixed. The owner chose to re-scope (30 Nov); next section.

### Re-scope screen (30 Nov): footprint, not power

Hand screen, mine (1D resistances under the die, not solver output): the G2 layers (25 um TIM at 4 W/(m K),
hybrid 1.2 mm2 K/W, 150 um silicon at 130 W/(m K), 500 um copper lid three die widths wide) and a cooler of
R_c K/W spread over the lid top as G2 does (h = 1/(R_c (3L)^2)). The lid spreading length is sqrt(k t / h) for
the copper lid (k t = 0.2 W/K).

| Die side L | R_c (K/W) | Stack R under the die (K/W) | Cooler share of the rise | Lid spreading length (mm) | Lid half-width (mm) |
|---|---|---|---|---|---|
| 52 um (G2) | 0.5 / 3 | 3139 | 0.000 / 0.001 | 0.05 / 0.12 | 0.08 |
| 1 mm | 0.5 / 3 | 8.6 | 0.06 / 0.26 | 0.9 / 2.3 | 1.5 |
| 2 mm | 0.5 / 3 | 2.2 | 0.19 / 0.58 | 1.9 / 4.6 | 3.0 |
| 5 mm | 0.5 / 3 | 0.34 | 0.59 / 0.90 | 4.7 / 11.6 | 7.5 |

What it shows: the cooler carries a real share of the rise only at a millimetre-scale die. That is necessary, not
sufficient, to escape VOID: the uniform-h baseline misses OpenFOAM only if the shape of h(x, y) still reaches the
die through the lid, and at 5 mm the lid's spreading length is about its half-width, so the lid flattens part of
any map (patch check v3 saw a 500 um lid flatten a map on the small stack). Which R_c a 30 x 30 mm plate-fin sink
has at 1 / 2 / 4 m/s is OpenFOAM's output, not known here.

Decisive check before any OpenFOAM mesh: the v6 patched solvers on the scaled stack, a uniform map against a
centre-peaked map with the same total conductance; if the die peaks differ by 5% of the rise or less, the re-scoped
case is still predicted VOID. **Result, 30 Nov** (`record/2026-11-30_scale_screen_v1`): the maps move the die peak
by 6.0 to 13.3% (all three solvers within 0.03 K of each other), so not predicted VOID. The maps are made up
(11:1, 16:1); a milder OpenFOAM map could still fall under 5%. Next: the A10 mesh probe for the 5 mm case.

**A10 cost probe, 30 Nov** (`record/2026-11-30_a10_v2/README.md`): V1's plate in 3D, serial: 3.7 us per cell-step at 100k cells, 16.0 at 400k (pressure GAMG iterations 10.6 to 105.6 per step); about 1.4 kB per cell. A 1-3 M cell chip case is 1-33 h serial, so cell shape and the pressure solve set the plan. Next: the 5 mm case's geometry and mesh (lid, sink, duct), sized from this.

Constraints: the solver grid stays n16 (HotSpot n32 was refused at the 6 GiB container cap, G2 dry v3); total power
is set for realism only (it moves kelvin, not the bars; Ibex's own density, 7.8 W/mm2, on a 5 mm die would be about
195 W).

Owner decisions needed: die side; total power; framing, either one Ibex map stretched to the die (one core, coarse
tiles) or an array of Ibex cores whose maps are averaged into the n16 tiles.

### Coarse dry run (3 Dec): OpenFOAM's map changes the 5 mm die's peak rise by 14.8%

Decision 20's coarse case (`gates/g6/coarse/`, v3: kOmegaSST, 203,400 cells, converged) gives a lid-top coefficient
map with max/min 46.8, and with it the three patched solvers put the die's peak temperature rise above ambient
14.7-14.8% below the uniform-h rise at the same total conductance: not VOID (`gates/g6/record/2026-12-03_coarse_v3`).
Under decision 20, G6 goes to registration on decision 9's bars. Not yet measured: the map's sensitivity to the flow
model (no converged laminar or second-order run), to the load it was fitted at, and to the stack layers OpenFOAM
leaves out (it heats the lid directly), which the registration's OpenFOAM reference must include.

## Lints checked

| Lint | What this design does |
|---|---|
| A10 | Tutorial cost per cell and per iteration before sizing the chip mesh |
| A18 | Kaggle only after parity on V0/V1 with the pinned image |
| A19 | The coefficient feedback reads each solver's own boundary model first |
| A21 | V0 (exact) and V1 (correlation) say which side is right before any chip comparison |
| A22 | One grid for the chip case: the n16 tiles, so h_eff maps back onto G2's tiles without resampling |
| A25 | Every material value, correlation and benchmark cited; V2's source to be found first |

## Open

- V2's published conjugate case.
- Inlet speeds and heat-sink geometry for a laptop-class or desktop-class cooler (owner context; the Ibex die is tiny,
  so the sink, not the die, sets the mesh size).

## Solver patches: changes held for v6 (review, 28 Nov)

**Applied in v6 (decision 12, 28 Nov)**: all four below, plus the review's fixes (HotSpot's map loads at the top of
`direct_SLU` and the perimeter scaling is re-applied after each `populate_package_R`; transient solves refuse the
variable; trailing tokens refused). Result: `record/2026-11-28_patch_check_v6` (HotSpot kept under decision 11 (a)).

The v5 patch check (`record/2026-11-27_patch_check`) pins the patch bytes, and the stop rule allows no further patch
iteration before the owner's decision 11. These changes go into one v6 patch set, rebuilt and re-checked
(rebuild, unit, double and tilt cases), only if decision 11 keeps the patches:

| Change | Why |
|---|---|
| PACT: raise when `PACT_TOP_HTC_FACTOR` is set outside `NoPackage` or with a SPICE solver | only SuperLU indexes the per-cell `r_amb`; the SPICE netlists would format the array (`SPICESolver_steady.py:227`), and Package mode ignores the file silently |
| 3D-ICE, HotSpot: require finite factors (`isfinite`), and treat an empty variable the same in the guard and the reader | `!(x > 0)` passes `inf` (3D-ICE gives `inf/inf` = NaN); the guards fire on `""` while the readers skip it |
| HotSpot: scale the package-perimeter convection too, or restrict the patch to sinks without a perimeter and say so | native `r_convec` scales the perimeter (`temperature.c` f18831e4:494); a possible part of the 8-9 uK uniform-control gap |
| Docker: name the base by digest in the Dockerfile, hash `build.sh` with the inputs | a direct `docker build` bypasses `build.sh`'s base-ID check |
