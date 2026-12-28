# a18 `rack-sched-gate` v2 registration (pre-registered 20 Dec 2026)

## Motivation (from v1 `FAIL`)
In `rack-sched-gate` v1, single-shot uniform-load `z_unif` crushed naive `upstream_heavy` by `+314%–1696%` on asymmetric
branch faults, but collapsed its weight onto the worst fouled branch and lost ranking resolution across healthy branches
(`-4.6%` to `-14.2%` vs static `coolest_first` at 100% flow). Additionally, a 4-tier job mix on a 4-series manifold made
`round_robin` coincide with `upstream_heavy` on symmetric cells.

## v2 Changes
- **Iterative `z`-guided swap scheduler (`z_swap`):** Initializes from `coolest_first` and iteratively swaps the highest-`z`
  heavy slot with lower-`z` lighter slots whenever certified `s*` strictly improves (up to 10 improving swaps per cell,
  recomputing the exact left-Perron eigenvector `z` after each accepted swap).
- **Non-degenerate heterogeneous mix:** 37.5% heavy (`1200 W`), 37.5% medium (`600 W`), 25.0% light (`150 W`) split
  80% logic / 20% HBM across `rack_16gpu` (4x4, 32 silicon nodes) and `rack_72gpu_nvl72` (18x4, 144 silicon nodes).
- **Same `open3d-thermal` fidelity physics:** Coupled Darcy–Weisbach parallel-branch hydraulics (`< 1e-12` parity),
  3-node GPU+HBM+cold-plate package thermal network (`3N` Schur parity `< 1e-12`), 12 `(rack, fault, flow)` cells
  (`nominal_sym`, `fouled_25pct`, `valve_fault_asymm` at 100% and 60% flow), and `gamma in {0.8, 1.0, 1.2}` sensitivity.

## Pre-registered Pass Bars (v2, 20 Dec 2026)
- **B1 (Beats `round_robin` and `random_30` across all 12 cells):** `z_swap` beats `round_robin` by `>= +5.0%` and beats
  `random_30` median by `>= +10.0%` in certified `s*` in every cell.
- **B2 (Dominates `upstream_heavy` and never loses to `coolest_first`):** On all 8 asymmetric fault cells, `z_swap` beats
  naive `upstream_heavy` by `>= +100.0%`, beats or ties `coolest_first` (`>= 0.0%` in all 12 cells), and strictly improves
  over `coolest_first` (`> 0.0%`) on at least 1 cell.
- **B3 (Certification, parity & leakage-slope robustness):** 100% of scored brackets certified, hydraulic & 3N Schur
  parity `< 1e-12`, and `z_swap > upstream_heavy` across all 3 leakage slopes `gamma in {0.8, 1.0, 1.2}`.

## Invalidation Rules
- `INVALID` if any scored schedule fails to certify, if `< 25/30` random schedules certify, or if parity exceeds `1e-12`.
