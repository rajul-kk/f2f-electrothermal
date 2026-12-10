# G6 coarse conjugate OpenFOAM dry run (decision 20)

Coarse dry OpenFOAM conjugate heat-transfer case (`chtMultiRegionSimpleFoam`, pinned `opencfd/openfoam-default` v2412)
that computes the effective heat-transfer coefficient map `h_eff(x, y)` on the 15 mm copper lid top and screens it
against a uniform-`h` baseline in the v6 patched solvers (`3D-ICE`, `PACT`, `HotSpot`). Under decisions 9 and 20, the
coarse screen classifies the worst `|relative peak change|` on the die against the 5% VOID line:

- `<= 5%`: **`predicted VOID`** (cooling barely matters — report and stop; no gated run spent);
- `> 5%`: **`not VOID`** (register G6).

Results landing in `[4%, 6%]` are flagged with the annotation `near_threshold: true` without overriding the 5% verdict.

## Geometry and mesh

All coordinates are SI metres (`x` flow, `z` up; `dx = dy = 0.5 mm`):

- **Copper lid** (`lid`, `k = 400 W/(m K)`): `15 x 15 x 0.5 mm` at `x, y in [7.5, 22.5] mm`, `z in [0, 0.5] mm`
  (`30 x 30 x 2 = 1,800` cells).
- **Aluminium plate-fin sink** (`sink`, `k = 200 W/(m K)`): `30 x 30 x 3 mm` base at `x, y in [0, 30] mm`,
  `z in [0.5, 3.5] mm` (`60 x 60 x 6 = 21,600` cells) plus 12 fins `1.0 mm` thick, `1.5 mm` interior gaps, `15 mm` tall
  (`z in [3.5, 18.5] mm`, `20` z-cells; `28,800` fin cells; `50,400` sink cells in total). Starting fin 0 at
  `y = 0.5 mm` places all 24 fin edges on the `0.5 mm` grid with `0.5 mm` / `1.0 mm` side margins so every fin is
  wetted on both sides.
- **Air duct** (`air`, constant-property `heRhoThermo` with `kOmegaSST` RANS closure): `x in [-10, 50] mm`
  (`10 mm` upstream, `20 mm` downstream), `y in [0, 30] mm`, `z in [3.5, 23.5] mm` (`20` fin-band + `5` top-clearance
  z-cells; `151,200` air cells). Total mesh after `subsetMesh` and `splitMeshRegions`: **203,400 cells**. `kOmegaSST`
  with low-turbulence duct inflow (`I = 2%`, `k = 0.0024 m^2/s^2`, `omega = 53 s^-1`) and blended low/high-Re wall
  functions (`nutkWallFunction`, `omegaWallFunction`, `kqRWallFunction`, `compressible::alphatJayatillekeWallFunction`)
  keeps the narrow `Re_ch ~ 400` fin channels near-laminar while closing the separated trailing-edge wake
  (`Re_step ~ 4250`, where steady laminar SIMPLE locks onto vortex shedding).
- **Boundary conditions & numerics**: inlet `2 m/s` at `300 K`; outlet fixed `p_rgh = 101325 Pa` with `inletOutlet` on
  `U`, `T`, `k`, and `omega`; duct top and side walls `symmetry`; upstream/downstream duct floor `slip` and adiabatic;
  `air_to_sink` `noSlip` and coupled (`compressible::turbulentTemperatureCoupledBaffleMixed`); lid bottom outside the
  die and sink external walls adiabatic. Air uses `cellLimited Gauss linear 1` gradients, `bounded Gauss upwind` on
  `U`/`k`/`omega`, and `bounded Gauss linearUpwind grad(h)` on enthalpy (`p_rgh 0.3`, `U 0.7`, `h 0.9`, `k/omega 0.5`).
  Solids solve unrelaxed linear conduction (`h 1.0`, `GAMG` for the 50,400-cell `sink`, `PCG/DIC` for the 1,800-cell
  `lid`), initialised at `318 K`, with `SIMPLE.energyCoupling` (`iterations 3`) so the `lid <-> sink <-> air` Robin
  coupling converges at the same rate as the airflow.
- **Heat input**: `10 W` on `lidBottom` over the centred `5 x 5 mm` die (`x, y in [12.5, 17.5] mm`), from the sum of
  both dies' G3 `crc32/w000` TT maps (`scale_screen.power(st)`), conservatively area-mapped onto the `0.5 mm` faces
  (`externalWallHeatFluxTemperature`, `mode flux`).

## Files

- `make_case.py`: generates the OpenFOAM case tree (`endTime 1500`, `writeInterval 500`, `purgeWrite 2` so checkpoints
  `1000` and `1500` are retained) and (`--set-flux`) maps the 10 W G3 power onto `0/lid/C` face centres.
- `run_coarse.sh vN`: heavy-slot launcher (`gates/g6/runs/coarse_vN`); records input hashes, runs Pass 1 (`blockMesh`,
  `topoSet`, `subsetMesh`, `foamDictionary` rewriting `exposed` in `constant/polyMesh/boundary` from `empty` to `wall`,
  `splitMeshRegions`, `checkMesh -allRegions`, and `writeCellCentres`), fails unless `checkMesh` reports 3 geometric
  directions `(1 1 1)` for every region (`air`, `lid`, `sink`), sets `lidBottom` flux on the host, runs Pass 2
  (`chtMultiRegionSimpleFoam`, 1500 iterations), and invokes `post.py`.
- `post.py`: bins `q * A` and `(T - 300) * A` on `lid_to_sink` onto the `16 x 16` lid-top grid by face-bin overlap areas
  (reusing `make_case.face_grid_overlaps`) and checks:
  1. **Residuals**: last outer iteration's first initial residuals in `solver.log` (at the same time as the latest
     field, ignoring smaller `energyCoupling` sub-sweeps) are under thresholds (`air`: `p_rgh <= 1e-6`,
     `Ux/Uy/Uz <= 1e-6`, `k/omega <= 1e-6`, `h <= 1e-7`; `lid` and `sink`: `h <= 1e-8`).
  2. **Checkpoint map stability**: between the last two checkpoints (`1000` and `1500`), both the normalised `16 x 16`
     lid map shape (`h_eff / mean(h_eff)`, max abs diff) and the mean conductance (`mean(h_eff)`, relative diff) agree
     within **0.5%** (`0.005`).
  3. **Same-time energy balance**: `.dat` rows at the exact latest field time and `<= 1%` agreement across the
     prescribed `10 W`, measured `lidBottom` input, integrated `lid_to_sink` field heat flux, and `air_to_sink` uptake.
  Writes `h_eff_n16.npy` only after every check passes (`post.json` with `ok: true`); otherwise writes `post.json` with
  `ok: false` and `reasons`, and no map.
- `compare_screen.py`: refuses to run unless `post.json` is present and has `ok: true`. Imports
  `gates/g6/dry/scale_screen.py` to compare uniform `h` against `h_eff_n16.npy` (normalised to mean 1,
  `R_c = 1 / (mean(h) * 0.015^2)`, tiled `3x3` onto the `48 x 48` solver lid grid) in the v6 patched solvers and prints
  the decision-20 verdict (`predicted VOID` for `<= 5%`, `not VOID` for `> 5%`) along with the `near_threshold`
  annotation for `[4%, 6%]`.
- `test_coarse.py`: host unit tests (no Docker/OpenFOAM).

## How to run

1. Host tests:
   ```bash
   python -m pytest gates/g6/coarse
   ```
2. Coarse OpenFOAM run (heavy slot, detached):
   ```bash
   C:/Users/rajul/.looptools/with_slot.sh D:/Work/open3d-thermal g6-coarse heavy 3 90 240 \
     gates/g6/coarse/coarse-v1.log bash gates/g6/coarse/run_coarse.sh v1
   ```
   Outputs: `gates/g6/runs/coarse_v1/h_eff_n16.npy` and `gates/g6/runs/coarse_v1/post.json`.
3. Solver comparison screen in the v6 patched solver image (`sha256:a3df16665555139fa329b17bb733f800cf809f55d2f22619e165c84b6f1c39c3`), then host summary:
   ```bash
   IMG=sha256:a3df16665555139fa329b17bb733f800cf809f55d2f22619e165c84b6f1c39c3
   PKG=gates/g4/record/2026-11-22_dry_v1/stage/pkg
   OUT=gates/g6/runs/coarse_v1
   MSYS_NO_PATHCONV=1 docker run --rm --init --network none --memory 6g --memory-swap 6g --cpus 4 \
     -e OMP_NUM_THREADS=4 -e OPENBLAS_NUM_THREADS=4 -e PYTHONDONTWRITEBYTECODE=1 \
     -e PYTHONPATH="/repo/$PKG" -v "$(pwd -W):/repo:ro" -v "$(pwd -W)/$OUT:/out" \
     "$IMG" python -B /repo/gates/g6/coarse/compare_screen.py run /out /out/h_eff_n16.npy
   PYTHONPATH="$PKG" python -B gates/g6/coarse/compare_screen.py compare "$OUT"
   ```

## Coarse-ness caveats

- **Coarse fin/channel resolution**: only 2 cells across each `1.0 mm` fin and 3 cells across each `1.5 mm` air gap
  (`0.5 mm` in `x/y`, `0.75 mm` vertical along the fins, `1.0 mm` above fin tips), so boundary layers inside the fin
  channels are under-resolved; `h_eff(x, y)` is a dry screening estimate, not a mesh-converged CFD benchmark.
- **No die/TIM films in OpenFOAM**: the 10 W G3 flux is applied directly on the `lidBottom` boundary without the silicon
  dies, BEOL, hybrid bond, or TIM layers. Those stack layers are modeled by the patched solvers in `compare_screen.py`.
- **16x16 to 48x48 tiling**: `h_eff_n16.npy` is binned by face-bin overlap areas on the `16 x 16` lid grid (from the
  `30 x 30` OpenFOAM lid-top faces) and block-repeated `3 x 3` to match the solvers' `48 x 48` lid grid while keeping
  the exact mean conductance `1 / R_c`.
- **Near-threshold annotation (`4%` to `6%`)**: because the coarse fin-channel mesh under-resolves boundary layers, any
  coarse screen whose worst `|relative peak change|` lands in `[4%, 6%]` is annotated with `near_threshold: true` in
  `coarse_screen.json` while keeping decision 20's `<= 5%` / `> 5%` verdict.
- **Fin-array offset**: 12 fins plus 11 gaps span `28.5 mm` inside the `30.0 mm` sink width; snapping to the `0.5 mm`
  grid shifts the fin array by `0.25 mm` (`0.5 mm` vs `1.0 mm` outer margins).
