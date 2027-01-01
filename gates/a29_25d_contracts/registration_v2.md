# Registration v2: `a29_25d_contracts` — External Validation (`CalculiX 2.21` 3D FEM + `ngspice`), 12 Routed `16x16` Packages, and Worst-Case-Neighbor Baselines

**Date:** 2026-12-23  
**Status:** Pre-registered before running `contracts_validate_v2.py`. (`gate_v1` remains unchanged on disk.)

## Objective
Close all three review gaps on `a29_25d_contracts` (`gate_v1`):
1. Expand the `16x16` routed-chiplet suite (true `1/16`th-resolution `4x4` zones: 16 numbers per 256-tile chiplet) from `4` to **`12` diverse 2.5D packages**.
2. Add **worst-case-neighbor baselines** (neighbors fixed at worst-case `125 C` power and at `T_cap` power) alongside `1x1` and isolated baselines.
3. Validate the `a29` package thermal model and certified `s_contract` upper bounds against **two independent external solvers**:
   - **`ngspice` (nonlinear SPICE `.op`)** on standalone `.cir` netlists of the full resistor + exponential leakage network, and
   - **`CalculiX 2.21` (`DC3D8` 3D FEM `*HEAT TRANSFER`)** on standalone 4-layer 3D hex meshes (`interposer + chiplets/mold + TIM + Cu lid + *FILM` convection BCs).

## Fixed Matrices (Locked Before Run)
- **B1 Matrix (12 Routed `16x16` 2.5D Packages, Fixed `4x4` Zones):**
  Real routed ASAP7 `TPU W1` (`18 W`) and `Ibex default` (`14 W`) chiplets (`16x16` tiles, `0.5 mm` pitch -> `8x8 mm` dies) across `{2x2 mixed, 2x2 all-TPU, 1x4 mixed}` × `{gap 1 mm, 2 mm}` × `{Cu lid 0.5 mm, 2.0 mm}` at `htc_top = 3500 W/(m^2 K)`, `htc_bot = 200 W/(m^2 K)`, `T_amb = 318.15 K`. Compare `4x4` contract against `1x1`, `worst_nb_125C`, `worst_nb_Tcap`, and `isolated`.
- **B2 Matrix (Independent External Nonlinear SPICE Validation — `ngspice`):**
  Export 4 routed `16x16` packages (`2x2` mixed, all 4 gap×lid combinations) as standalone SPICE `.cir` decks (conductance resistors + behavioral leakage current sources matching G92e) and solve `.op` in `ngspice -b` at `s = s_contract`. Verify:
  - `ngspice` converges on `4/4` packages,
  - `max |T_ngspice - T_py_eq| <= 0.05 K` (independent nonlinear solver parity), and
  - `T_ngspice <= U_contract` at **100% of tiles** (`0` unsafe violations).
- **B3 Matrix (Independent External 3D FEM Validation — `CalculiX 2.21` `DC3D8`):**
  Export 2 routed `16x16` packages (`g1_lid05` and `g2_lid20`) as 4-layer 3D `DC3D8` hex `.inp` decks with `*FILM` convection BCs (`htc_top = 3500`, `htc_bot = 200`, `T_amb = 318.15 K`) and converged `P_tot = P_dyn + s_contract * L(T_eq)` volumetric heat loads (`*DFLUX`), solved in `o3dt-ccx:24.04`. Verify:
  - CalculiX 3D FEM vs. FVM equilibrium peak-rise agreement `<= 5.0%` (two different discretizations: 3D `DC3D8` FEM vs. cell-centered FVM), and
  - `T_ccx_tile_mean <= U_contract` (or report exact worst-tile margin between CalculiX 3D FEM and `U_contract`).
- **B4 Matrix (Exact Nonlinear Silicon `k(T)` 2.5D Composable Contracts, $\alpha = 1.3$):**
  On 4 diverse 2.5D packages (`2x2` `8x8`-tile chiplets, gaps `1–2 mm`, Cu lids `0.5–2.0 mm`, `T_amb = 318.15 K`) with exact temperature-dependent silicon conductivity $k_{\text{Si}}(T) = 130 (T / 300)^{-1.3}$ on both interposer and chiplets:
  - Solve exact full-package nonlinear `s_kt` via sparse `kt.Conduction`.
  - Compute the `4x4` composable contract `s_contract_kt` using worst-case frozen silicon conductivity $k_{\min} = k_{\text{Si}}(T_{\text{hi}})$ (where $U^{\max} \le T_{\text{hi}}$) for the passive interposer/package coupling.
  - Independently certify **every** `s_contract_kt` on the **exact nonlinear `kt.Conduction` network** via `kt.classify` (outward-rounded Tarski upper solution).

## Pre-Registered Pass Bars
- **B1 (12 Routed `16x16` Packages):** `0/12` unsafe passes (`12/12` pass local + full-package outward-rounded audit), **median `s_contract / s_full_hi >= 85%`**, **min `>= 75%`**, and `4x4` beats `1x1`, `worst_nb_125C`, and `worst_nb_Tcap` on median kept margin.
- **B2 (`ngspice` Nonlinear Validation):** `4/4` `.op` converged, `max |T_ngspice - T_py_eq| <= 0.05 K`, and `0` tile violations of `T_ngspice <= U_contract`.
- **B3 (`CalculiX 2.21` 3D FEM Validation):** `2/2` solved cleanly, peak-rise discrepancy between 3D `DC3D8` FEM and FVM `<= 5.0%`.
- **B4 (Exact Nonlinear `k(T)` 2.5D Contracts):** `4/4` packages pass exact nonlinear `kt.classify == "converged"` at `s_contract_kt` (`0/4` unsafe passes), with **median `s_contract_kt / s_kt_hi >= 80%`** and **min `>= 70%`**.

Overall verdict is **PASS** iff `B1 and B2 and B3 and B4`.
*(Wording note: any disclosure metrics are reported strictly as "limited disclosure" against the stated NNLS attack, not "private".)*
