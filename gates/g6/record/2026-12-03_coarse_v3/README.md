# G6 coarse v3: OpenFOAM's own top coefficient changes the 5 mm die's peak rise above ambient by 14.8% (dry, no bars)

3 Dec 2026. Solve `gates/g6/coarse/run_coarse.sh v3` (pinned OpenFOAM v2412 image), then
`gates/g6/coarse/run_screen.sh v3` (the v6 patched solver image); hashes of both, and of the coefficient map, in
[inputs.sha256](inputs.sha256). Outputs: [post.json](post.json) (the OpenFOAM checks and map) and
[screen.json](screen.json) (the three solvers); both launchers' logs in [run.log](run.log). Design and the meaning of
every column: `gates/g6/coarse/README.md`. This is the step decision 20 asked for before G6 is registered: does a
real conjugate-flow coefficient map, not a made-up one, move the peak past decision 9's 5% VOID line?

## What was run

A 30 x 30 mm aluminium plate-fin sink in 2 m/s air, on a 15 x 15 x 0.5 mm copper lid carrying 10 W over a centred
5 mm die footprint (`make_case.py` header) (chtMultiRegionSimpleFoam, 203,400 cells, kOmegaSST, 1500 iterations; `run.log`). post.py bins the lid-top
heat flux and temperature into a 16 x 16 map of h_eff (W/m^2K), and refuses it unless the run converged. The screen
then solves the 5 mm die stack (as in the 30 Nov scale screen) with a uniform coefficient (`plain`) and with
OpenFOAM's map (`openfoam`), both with the same total conductance (R_c).

## Checks (post.json)

| Check | Value | Limit |
|---|---:|---:|
| Heat to air, of 10 W in | 10.0 W (`Q_to_air_W`) | 1% (`balance_tol_rel`) |
| Largest initial residual in the final outer iteration, air (p_rgh) | 1.03e-7 | 1e-6 |
| Largest initial residual in the final outer iteration, solids (h) | 1.98e-12 | 1e-8 |
| Map change, iteration 1000 to 1500 | 2.9e-8 (`checkpoint_map_max_abs_diff`) | 0.005 |
| Mean h change, 1000 to 1500 | 2.8e-8 relative | 0.005 |

All pass (`ok` true). Map: mean 2,181 W/m^2K, R_c 2.038 K/W, from 342 to 16,009 W/m^2K (max/min 46.8).

## Result (screen.json)

Peak rise over ambient on the die (K):

| Solver | Plain | OpenFOAM map | Change |
|---|---:|---:|---:|
| 3D-ICE | 32.628 | 27.814 | -14.75% |
| PACT | 32.600 | 27.800 | -14.72% |
| HotSpot | 32.622 | 27.808 | -14.76% |

Largest change 14.76% (`max_abs_rel` 0.1476) against the 5% VOID line: verdict **not VOID**, outside the 4-6%
near-threshold band. The three solvers agree within 0.03 K on each map.

## What it shows, and what it does not

- The real map is far more uneven than the scale screen's made-up ones (46.8:1 against about 11:1 and 16:1,
  [scale screen record](../2026-11-30_scale_screen_v1/README.md)), and it lowers the die's peak rise above ambient by
  about 15% at the same total conductance (in absolute temperature, 332.6 K to 327.8 K for HotSpot). So under decision 20 G6 goes to registration on
  decision 9's bars; the screen does not set or test those bars.
- One flow model, one mesh. The coefficient comes from kOmegaSST with first-order upwind velocity on a coarse mesh,
  and no laminar or second-order run was converged to compare (the laminar v2 run did not converge in 4000
  iterations: its post.py refused the map, with only 4.45 of 10 W reaching the air; `gates/g6/runs/coarse_v2/post.json`,
  kept locally, not committed). A model change could move the map; moving the 14.8% under 5% would need it to remove about two
  thirds of the effect, which is a judgement, not a measurement.
- OpenFOAM puts the 10 W straight onto the lid's bottom face, without the dies, bond and interface layers
  (`gates/g6/coarse/README.md`, "No die/TIM films in OpenFOAM"); the screen then applies the fitted map to the full
  stack. If the stack spreads the heat so the lid's flux shifts away from the high-coefficient cells, the benefit
  shrinks; for HotSpot it would have to fall from 4.81 K to about 1.63 K to cross 5%. This run does not bound that,
  so the verdict holds for the fixed-map screen only.
- h_eff is fitted at this one load (10 W, ambient 300 K). The coefficient is treated as fixed when the stack solvers
  use it; how much it shifts with the die's power map was not checked.
