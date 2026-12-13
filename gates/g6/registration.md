# G6 registration (DRAFT, 4 Dec 2026): does OpenFOAM's per-tile cooling coefficient bring the three solvers to OpenFOAM's die temperature?

Status: **registered 4 Dec 2026; gated run v1 PASS** (`record/2026-12-04_gated_v1/README.md`, including why the
runner's own INVALID on a stale log line was set aside without re-running any window). Bars are
decision 9's (`goals.md` decision 9, 27 Nov; kept by decisions 13 and 20); nothing here changes them. The amendments
dated 4 Dec below were made under decision 29's delegation (owner, 4 Dec: "do your recommendations for all bars and other
choices though do record them"), not by the owner; each was made on dry training data, before the gated run.

## Question

G2-G5 end the stack in one uniform heat-transfer coefficient at the package top. With a real forced-air cooler,
the coefficient varies across the lid (coarse v3: max/min 46.8, `gates/g6/record/2026-12-03_coarse_v3/README.md`).
Does feeding OpenFOAM's per-tile coefficient map into 3D-ICE, PACT and HotSpot put their die peak temperature rise
within 5% of a conjugate OpenFOAM solution that includes the dies, and close most of the uniform-coefficient gap?

## The change

The solvers' top boundary: uniform h (same total conductance, `R_c = 1 / (mean(h_eff) * A_lid)`) versus OpenFOAM's
per-tile map `h_eff(x, y)`, fitted per window on the lid top and tiled onto the solvers' 48 x 48 lid grid
(`gates/g6/coarse/compare_screen.py`, as in coarse v3). Solvers: the v6 patched image
(`sha256:a3df16665555139fa329b17bb733f800cf809f55d2f22619e165c84b6f1c39c3`, `gates/g6/coarse/README.md`), G2's n16 stack
scaled laterally to a 5 mm die and 15 mm lid (`gates/g6/dry/scale_screen.py` `scaled()`), 10 W per window
(decision 13).

## The OpenFOAM die-temperature reference (new; `gates/g6/ref/make_ref.py`, `run_ref.sh`)

Coarse v3 puts the 10 W straight onto the lid's bottom face, so it has no die temperature to compare with
(`gates/g6/coarse/README.md`, "No die/TIM films in OpenFOAM"). The reference adds the dies:

| Part | Design | Why |
|---|---|---|
| Sink, air, flow | coarse v3 unchanged (`make_case.py`: 30 x 30 mm plate-fin sink, 2 m/s, kOmegaSST, 203,400 cells) | the case whose map was screened |
| Lateral grid | coarse v3's 0.5 mm everywhere except the 5 x 5 mm die window, where x carries the 16 tile edges (0.3125 mm; the fins run along x, so no fin edge crosses it) and y carries the tile edges plus the fin edges that cross the window (offsets 0.5, 1.5, 3.0, 4.0 mm): 16 x 20 cells, smallest 0.0625 mm, 126 x 70 columns, one blockMesh with multi-section grading (amended 4 Dec, as built: x needs no fin edges) | tile edges are cell edges in lid and dies (A22) while every fin edge stays on a grid line, so lid, sink and dies stay conformal (no AMI); tile values are area-weighted over their sub-cells |
| Dies | two solid regions under the lid footprint centre, 5 x 5 mm, on the shared 20 x 20 window grid (each of the 16 x 16 solver tiles is 1-4 of its cells); upper 50 um and bottom 100 um silicon, z-graded with a 2 um cell at each source face | G2's die layers and source depth (`gates/g2/dry_stack.py` `build_stack`: `source_um=2`) |
| Thin films | TIM (lid to upper die) and BEOL + hybrid bond + BEOL (upper to bottom die) as thin layers on the coupled interfaces (`thicknessLayers` / `kappaLayers` of `turbulentTemperatureRadCoupledMixed`, written on both sides of each interface; `turbulentTemperatureCoupledBaffleMixed` only reweights the face value and leaves the jump out. `gates/g6/ref/layer_check.py`: both sides 302.9615 K against exact 302.9615 K, one side 326.71 K; two columns heated 4:1 with two film entries in series: jump / (face flux x sum t/k) = 1.000 on each face, within 3e-6) | um films in a mm mesh; values read from the scaled stack itself, not copied (A9) |
| Power | each window's two 16 x 16 tier maps, scaled to 10 W, as a volumetric source in each die's 2 um source cells: one absolute `scalarSemiImplicitSource` on h per powered tile, on a cellSet built once per die region by `topoSet -region` (amended 4 Dec: no compiled code; a `geometric` fvOption selection re-ran every iteration, 860k selection log lines in 157 iterations) | same power placement as the solvers |
| Other faces | bottom die's bottom and die sides adiabatic; lid bottom outside the die adiabatic | G2 surrounds the dies with air of negligible k |
| Output | die peak rise: max over the 16 x 16 tile means of the source cells, both dies, minus 300 K; lid-top `h_eff` map binned 16 x 16 as `post.py` does | tile means match the solvers' resolution (A22) |

Per window, the flow restarts from one converged base case (the energy equation changes, the flow barely does);
`post.py`'s checks (residuals, checkpoint stability, energy balance) apply to every run.

## Fixed bar (decision 9, verbatim)

"G6 PASS when, with OpenFOAM's per-tile coefficient map, each solver's peak temperature rise is within 5% of
OpenFOAM's on every window and the map closes >= 80% of the uniform-h gap; VOID if the uniform-h baseline misses by
<= 5%."

As computed, per solver s and window w, with rises above 300 K:

    e_map(s, w) = |dT_s,map(w) - dT_OF(w)| / dT_OF(w)
    e_uni(s, w) = |dT_s,uniform(w) - dT_OF(w)| / dT_OF(w)
    closed(s, w) = (e_uni - e_map) / e_uni

- **VOID** if e_uni(s, w) <= 0.05 for every solver and window.
- **PASS** if e_map(s, w) <= 0.05 for every solver and window, and closed(s, w) >= 0.80 for every (s, w) with
  e_uni(s, w) > 0.05.
- **FAIL** otherwise.

Two readings above are not decision 9's words, and the owner confirmed both on 4 Dec (decision 27): VOID only when
the baseline is within 5% on *every* window (not on any one), and the 80% closure tested only where the baseline
misses by more than 5% (it is undefined at a zero gap).

## Validity (INVALID, not FAIL)

| Rule | Check | Limit |
|---|---|---|
| Conduction parity | the reference's solids alone with a uniform Robin h on the lid top (no air), against each solver with the same uniform h, on the base window | die peak rise within 1% for every solver; otherwise the difference is the stack model, not the cooling |
| Convergence | `post.py` checks on every run (residuals, checkpoint map 0.5%, energy balance 1%) | any failure |
| Flow model | base window re-solved with second-order velocity (amended 4 Dec, decision 29: TVD-limited `limitedLinearV 1` on U and `limitedLinear 1` on k, omega, run `ref_full_v4`; unlimited `linearUpwind`, run `ref_full_v2`, stalled with the p_rgh residual flat near 1.6e-2 from iteration 200 to 1500 and failed post's convergence checks. Second amendment, 4 Dec, decision 29, before the gated run started: `ref_full_v4` stalled the same way (p_rgh 3.5e-2 flat from iteration 150), while its checkpoint map moved 7.4e-5 (limit 5e-3) and its energy balance closed to 2.1e-5, as v2's did (2.6e-5, 1.9e-6); the second-order flow is unsteady, but what G6 compares (die temperature, h_eff) is steady. For this run only, `make_ref.py post` raises every residual limit to 1.0 (a diverging run still fails) and keeps the checkpoint-map and energy-balance checks; `ref.json` says `residual_check: waived`. First post output kept as `ref_full_v4/ref.first-post.json`) | dT_OF and every e_map within 1 percentage point of first-order; else INVALID (the laminar v2 run did not converge in 4000 iterations, `gates/g6/coarse/README.md`, so laminar is not the comparison) |
| Mesh | base window with every lateral column halved (`--refine 2`, run `ref_full_v3`) | as registered: dT_OF within 1%. **Amended 4 Dec under decision 29's delegation, after the dry mesh run missed that limit** (dT_OF 28.545 vs 28.036 K, +1.82%): every solver's e_map and e_uni within 1 percentage point of the base mesh; the dT_OF change is reported, not a rule. Reason: G6's verdict uses each mesh's own errors, and on the 2x mesh they moved at most 0.63 pp (e_map 0.07% -> 0.70%, e_uni 16.9% -> 17.3%; `runs/eval_validity_dry`), far from the 5% and 80% lines; the 1.82% is the reference's absolute uncertainty and is reported as such. Under the rule as first registered, the gate is INVALID. **Owner accepted this amendment 4 Dec (decision 30: "the amend is fine"), so the PASS stands.** The 2x run's flow residuals stall like the flow-model runs (p_rgh 5.5e-3) with its map steady (1.4e-5) and energy closed (4.6e-6), so its post uses the same residual waiver |
| Solver agreement | the three solvers on the same map, per window | spread within 0.5% of dT_OF (amended 4 Dec, decision 29: was 0.1 K, set from coarse v3's 0.028 K at a 28 K rise; the dry `default` window spreads 0.160 K at 60.8 K, 0.26%, so an absolute limit would void hot windows for a reason unrelated to the question; 0.5% is a tenth of the 5% line, so solver disagreement cannot decide a verdict) |

The base window for these checks is a training window fixed now: G3 `crc32/w000`, `gates/g3/record/2026-11-23_power_v3`
(the map coarse v3 and the scale screen used).

## Windows

Gated: the 16 sealed test windows plus `default` of `gates/g3/record/2026-11-23_power_v4` (manifest sha256
`bb25013aa2dee34294f772afbd39897d5d777a27f4d28df3823e24de19c32b9b`), the set C7 registered
(`gates/c7/registration.md`, "Fixed bar"). Dry: training windows only (`power_v3` `crc32/w000` and `default`).

## Seen before registering

| Run | Result | Source |
|---|---|---|
| Coarse v3 (map fitted with 10 W on the lid, no dies) | uniform vs OpenFOAM map at the same conductance: die peak rise -14.72% to -14.76% across the three solvers; solvers within 0.028 K | `gates/g6/record/2026-12-03_coarse_v3/screen.json` |
| Scale screen (made-up maps 11:1, 16:1) | 6.0-13.3% | `gates/g6/record/2026-11-30_scale_screen_v1` |
| V0 slab / V1 plate | 1e-8 K; mean Nu +0.94% / +1.09% vs correlation | `gates/g6/draft.md`, "Validation" |
| Reference conduction parity (dry, `crc32/w000`, solids + uniform h 2180.85 W/(m^2 K)) | OpenFOAM die peak rise 32.676 K vs 3D-ICE 32.628, PACT 32.600, HotSpot 32.622 K (coarse v3 `plain`): +0.15% to +0.23%, under the 1% rule | `gates/g6/runs/ref_parity_v1/ref.json`; solvers: `record/2026-12-03_coarse_v3/screen.json` |
| Reference base (full, first order, `crc32/w000`) | OpenFOAM die peak rise 28.036 K; uniform h: ice 32.773 / pact 32.750 / hotspot 32.767 K (e_uni 16.8-16.9%); map: 28.054 / 28.040 / 28.048 K (e_map 0.02-0.07%, closed 99.6-99.9%); spread 0.014 K | `gates/g6/runs/ref_full_v1/ref.json`, `runs/eval_dry/ref_full_v1.npz` |
| Reference window `default` (frozen-flow restart of the base) | OpenFOAM 60.818 K; uniform 67.283 / 67.110 / 67.276 K (e_uni 10.4-10.6%); map 60.930 / 60.770 / 60.924 K (e_map 0.08-0.18%, closed 98.3-99.2%); spread 0.160 K | `runs/ref_window_v1/ref.json`, `runs/eval_dry/ref_window_v1.npz` |
| Unlimited second-order re-solve (`ref_full_v2`, not converged) | die peak rise 28.135 K at iteration 1500 (+0.35% on the base), residuals not converged (air p_rgh 1.6e-2), so not a valid flow-model check | `runs/ref_full_v2/ref.json`, `runs/ref-dry.log` |
| Flow-model (`ref_full_v4`) and mesh (`ref_full_v3`) re-solves, scored (`runs/eval_validity_dry`) | base 28.036 K, e_map 0.02-0.07%, e_uni 16.8-16.9%; second order 28.097 K (+0.22%), e_map 0.01-0.06%, e_uni 16.8-16.9%; 2x mesh 28.545 K (+1.82%), e_map 0.65-0.70%, e_uni 17.2-17.3%; solver spread 0.014-0.015 K | `runs/ref_full_v1`, `v4`, `v3` `ref.json`; `runs/eval_validity_dry/*.npz` |
| (superseded) Flow-model and mesh checks | running when registered (amended 4 Dec, decision 29: they run alongside the gated windows to finish overnight; the rules are unchanged and a failure makes the run INVALID) | `runs/ref-dry.log` |

## Prediction

Not VOID: coarse v3 moves the peak about 15% at the same conductance, three times the 5% line. PASS is likely but
not sure: the map is fitted with the dies' own heat spreading in the reference (unlike coarse v3), so most of the
gap should close; the residual comes from binning to 16 x 16 tiles and from the solvers' films versus OpenFOAM's
thin-layer interfaces, which the conduction-parity rule bounds at 1%. A FAIL would most likely be e_map just over 5%
on windows whose hot spot sits between high- and low-coefficient tiles.

## Run plan and cost

Measured: coarse v3 solve 1,456 s wall, 1500 iterations, 344 MB peak (`record/2026-12-03_coarse_v3/run.log`). The
reference adds the die cells (2 x 400 x 6) and widens the lateral grid from 120 x 60 to 126 x 70 columns (the window bands run the whole domain): 254,940 cells after the split, +25% (checkMesh, `runs/ref_full_v1`), so cost per
run is about 1.3 x coarse v3's.

| Step | Runs | Estimate |
|---|---|---|
| Dry: base flow + base window, conduction parity, flow model, mesh 2x | 4 (mesh run about 4x cells) | about 2.5 h + about 5 h |
| Gated: 17 windows from the base flow | 17 | at most 17 x 25 min = 7 h, likely less from the restart |
| Solvers | 3 x 2 x 17 | minutes (coarse v3 screen) |

Local, a medium slot of 1 GB, no Kaggle (decision 20: Kaggle for G6 only with a new owner OK).

Amended 4 Dec (decision 29; decision 28 allows Kaggle, not needed): measured dry costs are 2,527 s / 421 MB for the
base and 1,037 s / 302 MB per window restart (`runs/ref-full-v1.log`, `runs/ref-dry.log`), and about 250 s per
window for the three solvers (`runs/eval_dry`). The gated run is `gates/g6/ref/run_gated.sh` under a medium 2 GB
slot: the 17 windows 3 at a time (`runs/ref_window_v101` to `v117`, in the order of the `units` list there), the
solvers on each (`run_eval.sh`), then, once the dry chain's flow-model and mesh runs end, their solves and the verdict
by `gates/g6/ref/evaluate.py verdict` -> `runs/eval_gated/result.json`. A window whose run fails is INVALID for the
whole gate (one replacement run allowed, same code).

## Not part of G6

V2 (a published conjugate benchmark) stays optional (decision 20); no source found yet (`draft.md`, "Open").

## Pins (sha256 of the committed LF bytes)

Images: OpenFOAM `opencfd/openfoam-default@sha256:adbf625ac47ed81b34018602a6caeb4076bfacc2046b2f8cd36f82adb376946b`;
solvers `sha256:a3df16665555139fa329b17bb733f800cf809f55d2f22619e165c84b6f1c39c3`. Files: `gates/g6/ref/PINS.sha256`
(sha256 of each pinned file's committed LF bytes, queued with this file).

## Lints checked

A9 (film values from the scaled stack), A10 (cost from coarse v3), A18 (local only, one image), A19 (solver routes
from the v6 patches), A21 (conduction parity says which side is right), A22 (one 16 x 16 tile grid), A25 (every
number cited).
