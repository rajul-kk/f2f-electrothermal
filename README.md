# f2f-electrothermal

Work in progress toward an open electrothermal evaluation for face-to-face 3D ICs. The aim: given a two-tier design
placed and routed by an open 3D flow and a set of real programs, report per-tier power from simulated activity,
temperature from three cross-checked thermal solver paths, the leakage-temperature feedback loop with a certified runaway
margin, and timing slack and IR drop at each tier's own temperature, all on open tools in pinned containers. Each
part is gated on one design (Ibex, ASAP7 face to face) so far; the Status section lists what passed and its limits.

Separate from the FYP (OpenTSense), started 13 Nov 2026; it reuses OpenTSense as an installed package.

## Layout and command line

Each experiment is a gate folder (`gates/<id>/`: draft, registration, runner, evaluator, tests, `record/`), frozen
once it has run. Code that several gates need lives in the package `o3dt/`, with one command line, `o3dt`. How the
code is laid out and the rules for adding to it: [docs/architecture.md](docs/architecture.md). A closed gate's code
that nothing live reaches is kept in git history, not in `main`; its README, registration and record stay, and
[docs/frozen-code.md](docs/frozen-code.md) shows how to get the code back.

```bash
pip install -e <OpenTSense checkout>  # f2fet's solvers and stack format (any clone of github.com/rajul-kk/OpenTSense)
pip install -e .                       # the o3dt and f2fet commands (Python 3.10+; numpy, scipy, pyyaml)
o3dt kernel gates/m2/m2g/run_m2g.sh m2g-v1-r2 --parent runs/kernels   # build a Kaggle kernel for a flow runner
o3dt push runs/kernels/open3d-m2g-v1-r2                                 # start it (Kaggle CLI; through WSL on Windows)
o3dt watch rajulkabir/open3d-m2g-v1-r2                                  # poll until it ends
o3dt pull rajulkabir/open3d-m2g-v1-r2 runs/m2g-v1-r2 --kernel-dir runs/kernels/open3d-m2g-v1-r2
```

`o3dt kernel` ships each file the runner reads as `"$bundle/<name>"`, found in the repository by the sha256 the
runner pins, so a kernel never carries a stale copy. `o3dt pull` retries until every file the run's end marker
lists has arrived. Tests: `python -m pytest` runs every folder listed in `pyproject.toml` in one process; GitHub
Actions runs the same on Linux for each push (`.github/workflows/tests.yml`). f2fet finds OpenTSense's data files
(stacks, G92e's leakage curve) in the checkout it imports, or in `OPENTSENSE_ROOT` if set.

`o3dt smoke <scratch dir>` runs the thermal chain end to end: the f2fet n16 stack, its PACT operator in the pinned
container, one G3 power window and the certified runaway margin. It checks the result against G2's stack hash and
G4's dry v4 margins (input hashes exact, margins to 1e-9 relative, because a rebuilt operator differs from G4's in
its last bits). It takes about 70 s and 0.9 GB, and needs docker. The same check runs as a test with
`O3DT_SMOKE=1 python -m pytest o3dt/test_smoke.py`.

Downloads land in the folder given to `o3dt pull`, under a gate's `runs/` (ignored by git). The small `record/`
committed beside each gate holds the summaries, logs and sha256 lists its README cites. A gate's runner, inputs and
evaluator are pinned by sha256 in its `registration.md`, committed before the run.

## The 3D flow

The physical design comes from TaiWei-Pin-3D (github.com/CODA-Team/TaiWei-Pin-3D, BSD-3), the open Pin-3D-style
face-to-face flow of RosettaStone 2.0 (Jiang, Kahng et al., ISPD 2026, arXiv 2601.17520), on ORFS-Research and
OpenROAD-Research (BSD-3). Only its open `ord` flow is used. The first case is Ibex on ASAP7-ASAP7.

Open3DBench (Shi et al., arXiv 2503.12946; `lamda-bbo/Open3DBench`) was the original target. Its repository states
no licence, so it is cited and compared by its published numbers only, not run or modified (decided 17 Nov 2026).

## Related work

Coupled power-thermal-IR analysis of 3D ICs is established in commercial sign-off tools (Cadence Voltus with
Celsius; Ansys/Synopsys RedHawk-SC Electrothermal) and in research built on them (Naeim et al., imec, IEEE JETCAS
2025). Open-source tools cover parts of it: CoMeT (MIT; an architecture-level leakage-temperature loop for 2D,
2.5D and 3D processor-memory systems) and OpenROAD's power-grid analysis, which handles face-to-face bonded dies
(IR drop, no thermal coupling). ATSim3D (temperature-dependent leakage and conductivity, steady state) has released
binaries and test cases, not source code. EMSpice 3 (IR drop and electromigration under a supplied thermal map,
without leakage feedback) does not state its release status. Closest on the open-flow side, Elahi et al. (arXiv
2605.00399) derive transient interconnect thermal properties from the layout of a LibreLane-built Sky130 die, under
an imposed heat-flux map without workload power, leakage or a die stack. The aim here is the combination on an
open flow: gate-level activity, leakage characterised in SPICE per temperature, three cross-checked solver paths, IR
drop and a certified runaway margin.

## What this project plans to add to an open 3D flow

| Usual open-flow practice | What this project adds | Reused from OpenTSense |
|---|---|---|
| Vectorless (default) activity | Gate-level simulation of real programs, VCD into OpenSTA, per window and tier | the G72/G81/G100 simulation flow; `opentsense.power` |
| Leakage at one temperature (shipped Liberty) | Per-temperature leakage from SPICE (ASAP7 BSIM-CMG) | `opentsense.power.leaklib` (G92e) |
| No leakage-temperature feedback | The electrothermal loop and a certified runaway margin per tier | `opentsense.thermal.electrothermal`, `runaway` (G95, G101) |
| One thermal solver, die-sized stack | 3D-ICE, PACT (our integrator on its network) and HotSpot (patched) on one stack description with BEOL, bond and package layers | `opentsense.stack`, `opentsense.thermal.run` (G93a, G94) |
| Sign-off at 25 C | Timing derated and IR drop with metal resistance at each tier's temperature | goal 14's derating and PDNSim scripts (G97) |
| No sensing | Sensor placement and per-tier temperature recovery, including failed sensors | `opentsense.bench`, `opentsense.estimate` (G86) |

## How OpenTSense is reused

As an installed package, never copied: `pip install -e ../FYP-search/fyp/opentsense`. Each record names the package
version it used (a commit, or for c6 v3 an archive of the working tree with its hashes). Changes OpenTSense needs go
into OpenTSense through its own review and commit process, not into a fork here. Gated results are registered with
their bars fixed before the run; dry runs (`dry/`) set no bars and claim no verdict.

## Status (5 Dec 2026)

Every gate below was registered before its run; the verdict and numbers come from the gate's `README.md` and record.

| Gate | Question | Verdict | Key numbers |
|---|---|---|---|
| C2 (`gates/c2/`) | CFET (MATRIX-A5) cell leakage, SPICE against the kit's Liberty | PASS (run 5) | 14 libraries EXACT; svt SSG -40 C listed only |
| G1 (`gates/g1/`) | Repeatability of the open flow (Ibex, ASAP7 3D) across fresh Kaggle CPU sessions | INCONCLUSIVE | the CPU model differed between sessions (registered as a validity failure); metrics identical |
| G1b (`gates/g1b/`) | Same, CPU model reported instead of matched | PASS | every Ibex metric identical in three sessions: WNS -10.93 ps, TNS -162.89 ps, 99 DRC markers, 399 bond vias, 638 cross-tier nets |
| G2 (`gates/g2/`) | 3D-ICE, PACT and HotSpot agree on the folded stack under workload maps | PASS | 16 unseen windows: worst peak gap 0.049 K (0.35%), worst field RMS 0.29%; a 1.10x power control fails as required |
| G3 (`gates/g3/`) | Per-tier power from simulated programs (Verilator, VCD into OpenSTA) | PASS | 16 test windows, 73,145 of 73,145 pins annotated; workload puts 0.14-0.20x the vectorless default's power on the upper tier |
| G4 (`gates/g4/`) | Electrothermal fixed point and certified runaway margin | PASS | leakage-scale margin s* 557.5-598.7 at 300 K and 64.5-67.8 at 358.15 K; mesh change 0.21% |
| G4b (`gates/g4b/`) | Does the left-Perron ranking beat the leakage ranking on two tiers | PASS | 16/16 windows; the z set lowers s* more than the leakage set by 9.9-27.6 ties, most likely a tier effect |
| G4c (`gates/g4c/`) | Timing and static IR at each tier's temperature, coupled to the loop | PASS | 64/64 loops converge in 3-5 iterations; per-tier vs uniform-temperature timing gap 3.40-4.67 ps |
| M2b, M2e, M2f (`gates/m2/`) | Does moving critical cells onto the fast tier recover a 1.10x slower upper tier's timing loss (Ibex) | FAIL (all three) | recovery 0.038, -0.48, 0.075 (bar 0.50): the moved cells add tier crossings and split buffers (`record/2026-11-29_diag` under `m2e/`) |
| M2c (`gates/m2/m2c/`) | Does a finer bond-cut spacing clear the 99 hb_layer DRC markers | PASS | 0 markers; spacing relaxed to 0.064 um (`gates/m2/record/2026-11-29_m2c_v1`) |
| M2g, M2h (`gates/m2/`) | Does putting the less critical partition on the slow tier (the swap) recover it; under a new placement seed | PASS, PASS | recovery 1.002; holds under another seed (`gates/m2/record/2026-11-30_m2g_v1`, `..._m2h_v1`) |
| M2j arm A (`gates/m2/m2j/`) | Is M2g's bond layer DRC-clean at a realistic 0.200 um hybrid-bond pitch | PASS | `gates/m2/record/2026-12-01_m2j_a_v1` |
| M2n (`gates/m2/m2n/`) | Does swapping which partition sits on a 1.10x slower upper tier recover the timing loss on a second, larger design (tpu) | FAIL | recovery 0.094 (bar 0.50, delegated under decision 29); Ibex's swap (M2g) recovered 1.002; `gated/record/2026-12-04_gated-v1-r1` |
| RQ7 array (`gates/rq7/`) | Does a margin-guided core-to-tier mapping beat the best of 120 random mappings by 1% and the checkerboard by 5% on held-out program windows (3.2 mm, F2F and M3D) | PASS | 6/6 cells; smallest gains +2.8% (vs random) and +6.4% (vs checkerboard), both M3D; `record/2026-12-10_gate` |
| cert network (`gates/cert/`) | Does the own sparse thermal network reproduce PACT's tile operator R within a relative 1e-6 on every stack | PASS | max relative difference 7.0e-8 over 3 stacks; `record/2026-12-10_parity_v1` (record run before the bar; owner accepted it as the gated run) |
| cert PDN (`gates/cert/`) | Does coupling G4c's as-built supply grids into the certified margin move s* by less than 0.5% on held-out crc32 and idle windows | PASS | 12/12 cases; worst change 0.164%; the default (vectorless) unit, not gated, loses 5.6-6.1%; `record/2026-12-10_pdn_gate` |
| cert k(T) (`gates/cert/`) | Does silicon k(T) (a = 1.3) lower F2F s* by at least 1% on held-out crc32 and idle windows at 300 K and 358.15 K | FAIL | 10/12 cases; idle w001 and w003 at 300 K lose 0.70% (the coolest windows); every case lowers s*, by 2.5-3.7% at 358.15 K; `record/2026-12-10_kt_gate` |
| G5 (`gates/g5/`) | Sensors on the folded stack; the right-Perron peak as a runaway early warning; off-manifold shifts | PASS (a, b1, c, d); FAIL (b2, predicted) | 8 calibrated ring-oscillator sensors recover each tier to 0.054 / 0.058 K on 16 unseen windows (train mean 0.69 / 0.67 K); the Perron peak alarms first, but only 0.14-0.25% earlier, below one sensor's gain error; every regime shift is flagged (OOD 0.31-4.20 vs 0.025-0.029 nominal) with error <= 0.55 K |

Dry studies (no bars): S8 (`dry/rs/record/2026-11-20_s8_v1/`) runs every stage of TaiWei-Pin-3D's `ord` flow on
Ibex but does not close (99 hb_layer cut-spacing DRC markers, setup WNS -10.93 ps), so every gate above inherits
that layout. c6 (`dry/c6/`, record v3) compares backside and frontside heat paths with the CFET library's leakage:
backside stacks run hotter (peak rise per W 1.085-1.366x uniform, 1.504-2.895x hotspot) and lose runaway margin
(0.497-0.881x), PACT only. c3-c5 (`dry/c3`-`dry/c5`) cover CFET leakage tables and backside IR.

G6 **PASS** (4 Dec, `gates/g6/record/2026-12-04_gated_v1`): fed OpenFOAM's per-tile cooling coefficient map, 3D-ICE,
PACT and HotSpot match a conjugate OpenFOAM die temperature within 0.18% on 17 program windows, where one uniform
coefficient of the same total conductance misses by 10.4-17.5%; OpenFOAM's own die rise moves 1.8% on a 2x mesh.

Earlier dry work: G6 (`gates/g6/`, OpenFOAM package and forced-air cooling; V0, solid conduction against an
exact slab solution, agrees to 1e-8 K, `record/2026-11-27_v0_v3`; V1, laminar air over a heated flat plate,
gives a mean Nusselt number 0.94% / 1.09% above the textbook correlation on two meshes, `record/2026-11-27_v1_v3`) and M2 (`gates/m2/`, a slower upper tier and tier assignment; M2a,
`record/2026-11-27_derate_v1`: a 5 / 10 / 15% slower upper tier lengthens the minimum period by 4.8 / 9.6 / 14.4%,
while halving or doubling the inter-tier nets' delay moves it by at most 0.14%).

Later dry studies (no bars): M2m (`gates/m2/m2m/dry/record/2026-12-04_dry_v1`) finds no equal-area tier split of
tpu's processing elements that recovers much of the slow tier's loss statically (best 0.164 with 37% of cell area
slow); MIV D1 (`gates/m2/miv/dry/record/2026-12-05_d1_v1`) runs Pin-3D's flow on a monolithic 3D view with MIVs as
a cut layer (1 DRC marker on the arm with the slow, swapped upper tier; the plain arm stopped in global routing);
n3d (`gates/m2/n3d/record/2026-12-04_n3d-v1-r2`) finds Pin-3D's 3D clock tree at its defaults much worse than the
default tree on Ibex (WNS -155.72 against -21.47 ps).

Ambition a12 (5 Dec, dry, no bars). Heat does not change tier assignment: at 5.5 W/mm², on dies from 52 µm to
3.2 mm, the two tiers' delay factors differ by at most 0.93%, below M2n's 1.7% noise floor (uniform power;
`gates/a12/heat/README.md`). A cut-capped tier assignment
recovers 0.646 of the slow tier's loss statically on tpu at a balanced split, against 0.094 for M2n's swap; its
flow run is in progress (`gates/a12/diffpart/README.md`). ReSynP3D reproduces its published `dynamic_node` numbers
exactly on our toolchain (`gates/a12/resyn/README.md`). With all its 3D knobs on, Pin-3D's 3D clock tree stops in
its own finalize script (`gates/m2/n3d/record/2026-12-05_n3d-v2-r1/README.md`).
