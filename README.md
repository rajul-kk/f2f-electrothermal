# f2f-electrothermal

Work in progress toward an open electrothermal evaluation for face-to-face 3D ICs. The aim: given a two-tier design
placed and routed by an open 3D flow and a set of real programs, report per-tier power from simulated activity,
temperature from three cross-checked thermal solver paths, the leakage-temperature feedback loop with a certified runaway
margin, and timing slack and IR drop at each tier's own temperature, all on open tools in pinned containers. Most of
this is not built here yet: the Status section says what exists.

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

## Status (20 Nov 2026)

- Gate C2 (CFET leakage, SPICE against Liberty) passed on its fifth run (14 libraries EXACT, svt SSG -40 C untested);
  see `gates/c2/`.
- Dry study c6 (backside vs frontside heat path and runaway margin with the CFET library's leakage; PACT only, no
  bars) is recorded in `dry/c6/record/2026-11-20_c6_v3/`.
- TaiWei-Pin-3D's `ord` flow runs every stage for Ibex on ASAP7 3D on a Kaggle CPU session (dry run S8,
  `dry/rs/record/2026-11-20_s8_v1/`), but the result does not close: 99 hb_layer cut-spacing DRC markers remain and
  setup WNS is -10.93 ps. Gate G1 (repeatability of that flow) is drafted in `gates/g1/`; gates G2 to G5 (solvers,
  workload power, the loop with timing and IR, sensors) and G6 (package cooling) have not started.
