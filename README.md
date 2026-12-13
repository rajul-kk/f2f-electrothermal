# f2f-electrothermal

Work in progress toward an open electrothermal evaluation for face-to-face 3D ICs. The aim: given a two-tier design
placed and routed by an open 3D flow and a set of real programs, report per-tier power from simulated activity,
temperature from three cross-checked thermal solver paths, the leakage-temperature feedback loop with a certified runaway
margin, and timing slack and IR drop at each tier's own temperature, all on open tools in pinned containers. Each
part is gated on one design (Ibex, ASAP7 face to face) so far; the Status section lists what passed and its limits.

Separate from the FYP (OpenTSense), started 13 Nov 2026; it reuses OpenTSense as an installed package.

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

## Status (27 Nov 2026)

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
| M2n (`gates/m2/m2n/`) | Does swapping which partition sits on a 1.10x slower upper tier recover the timing loss on a second, larger design (tpu) | FAIL | recovery 0.094 (bar 0.50, set under decision 29's delegation); Ibex's swap (M2g) recovered 1.002; `gated/record/2026-12-04_gated-v1-r1` |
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
gives a mean Nusselt number 0.94% / 1.09% above the textbook correlation on two meshes, `record/2026-11-27_v1_v3`) and M2 (`gates/m2/`, a monolithic-3D variant; M2a,
`record/2026-11-27_derate_v1`: a 5 / 10 / 15% slower upper tier lengthens the minimum period by 4.8 / 9.6 / 14.4%,
while halving or doubling the inter-tier nets' delay moves it by at most 0.14%).
