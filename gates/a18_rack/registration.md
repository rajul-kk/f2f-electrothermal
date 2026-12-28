# a18 `rack-sched-gate` registration (pre-registered 20 Dec 2026)

## Question
On a multi-node GPU+HBM+TIM+cold-plate thermal network coupled to a Darcy–Weisbach parallel-branch liquid manifold under asymmetric branch faults (cold-plate fouling and branch-valve restriction) and CDU pump-flow degradation, does `z`-guided GPU job scheduling beat `round_robin`, `random` median, naive `upstream_heavy`, and static `coolest_first` on certified runaway margin `s*`?

## Model (open3d-thermal fidelity upgrade over `rack-model-dry`)
- **Hydraulics:** Darcy–Weisbach parallel-branch manifold solver (`Delta_P_b = K_b * Q_b^2`, `sum(Q_b) = Q_tot`) so branch fouling or valve restriction physically redistributes mass flow across all parallel branches (`test_rack_gate.py` parity `< 1e-12`).
- **Package thermal network:** 3-node physical package per GPU (Logic Die + HBM Stack + shared Copper Cold-Plate Base) with `R_jc_logic = 0.018 K/W`, `R_jc_hbm = 0.035 K/W`, lateral interposer coupling `R_lat = 0.25 K/W`, turbulent cold-plate convection `R_conv = R_cp_scale * 0.028 * (Q_nom_b / Q_b)^0.8`, series advection `1 / (rho * c_p * Q_b)`, and weak chassis conduction `g_chassis = 1e-4 K/W`. Exact `2N x 2N` active-silicon Schur reduction validated against the full `3N x 3N` nodal matrix (`< 1e-12`).
- **Racks & held-out workload mix:** `rack_16gpu` (4x4, 32 active silicon nodes) and `rack_72gpu_nvl72` (18x4, 144 active silicon nodes) at `45 C` (`318.15 K`) facility inlet; 4-tier heterogeneous job mix (`1200 / 800 / 400 / 150 W`, 25% each, split 80% logic / 20% HBM, G92e ASAP7 leakage curve `383d07de...`).
- **Fault scenarios & CDU flows:** `nominal_sym`, `fouled_25pct` (25% branches at `1.8x R_cp`, `2.2x K_b`), and `valve_fault_asymm` (25% branches at `4.0x K_b`, `1.2x R_cp`) at `100%` and `60%` CDU flow (12 scored cells).
- **Leakage-slope sensitivity check:** `rack_16gpu`, `fouled_25pct`, `60%` flow evaluated at `gamma in {0.8, 1.0, 1.2}` (`curve ** gamma`).
- **Baselines:** `z_guided`, `round_robin`, `upstream_heavy`, `coolest_first` (static nominal peak `T` ranking), and `random_30` (30 random permutations, fixed seed `20261220`).

## Pre-registered Pass Bars (approved 20 Dec 2026)
- **B1 (Beats naive & random across all cells):** In all 12 `(rack, fault, flow)` cells, `z_guided` beats `round_robin` by `>= +5.0%` and beats `random_30` median by `>= +5.0%` in certified `s*`.
- **B2 (Separates from geometric upstream heuristic on asymmetric faults):** In all 8 asymmetric fault cells (`fouled_25pct`, `valve_fault_asymm`), `z_guided` beats naive `upstream_heavy` by `>= +3.0%` and beats or ties `coolest_first` (`>= 0.0%`, with `>= +1.5%` on at least half of asymmetric cells).
- **B3 (Certification, physics parity & leakage-slope robustness):** 100% of scored brackets certified (`certified == true`), hydraulic and multi-node Schur parity `< 1e-12`, and `z_guided > upstream_heavy` across all 3 leakage slopes `gamma in {0.8, 1.0, 1.2}`.

## Invalidation Rules
- `INVALID` if any scored schedule fails to certify (`certified == false`), if `< 25/30` random schedules certify in any cell, or if hydraulic/thermal parity exceeds `1e-12`.
