# a18 `rack-model-dry`: certified runaway stability and z-guided scheduling for liquid-cooled AI racks (dry, no bar; 20 Dec 2026)

**Question** (`ambitions.md` 18). Does the certified runaway margin `s*` and its left-Perron sensitivity `z` scale to
16-GPU and 72-GPU (NVL72-class) direct-to-chip liquid-cooled manifolds, and how much margin does `z`-guided job
placement recover under CDU pump-flow degradation?

**Answer: yes — `z`-guided placement raises certified `s*` by `+11.3%` to `+35.3%` over downstream-heavy placement and
`+27.1%` to `+150.4%` over the random-30 median as CDU flow drops from 100% to 35%.** Analytical 1-D series coolant
and cold-plate junction rise matches `build_rack_R` to `< 1e-12` (`test_rack_model.py`). Source:
`record/2026-12-20_dry_v1/rack_dry.json` (script `rack_model.py`, all brackets certified).

| Rack (45 °C inlet, 1,200 W / 400 W mix) | CDU flow | `z`-guided `s*` | vs. downstream-heavy | vs. random-30 median |
|---|---:|---:|---:|---:|
| `rack_16gpu` (4×4, 12.8 kW) | 100% / 70% / 50% / 35% | `2.241` / `1.039` / `0.431` / `0.136` | `+11.88%` / `+16.65%` / `+23.82%` / `+35.32%` | `+27.09%` / `+39.09%` / `+56.22%` / `+85.90%` |
| `rack_72gpu_nvl72` (18×4, 57.6 kW) | 100% / 70% / 50% / 35% | `1.780` / `0.844` / `0.356` / `0.114` | `+11.33%` / `+16.46%` / `+23.54%` / `+35.24%` | `+40.15%` / `+60.80%` / `+91.96%` / `+150.36%` |

Caveats: steady-state 1-D advection-convection manifold network with `h ~ flow^0.8` scaling and G92e ASAP7 leakage
temperature curve; no transient pump-trip thermal capacitance or facility-level chiller loop yet.

## `rack-sched-gate` (pre-registered; verdict: **FAIL**, 20 Dec 2026)

Upgraded to Darcy–Weisbach parallel-branch hydraulic flow redistribution (`hydraulic_parity_err = 1.11e-16`) and a
3-node physical package per GPU (Logic Die + HBM Stack + Cold-Plate Base, exact `2N x 2N` Schur reduction matching the
full `3N x 3N` nodal matrix to `3.99e-16`), evaluated across 12 `(rack, fault, flow)` cells (`nominal_sym`,
`fouled_25pct`, `valve_fault_asymm` at 100% and 60% CDU flow) plus 3 leakage slopes (`gamma in {0.8, 1.0, 1.2}`).
Pre-registered in `registration.md`; source: `record/2026-12-20_gate_v1/result.json` (`rack_gate.py`, 100% brackets
certified, `wall_s = 264.58 s`).

| Bar | Result | Observed |
|---|---|---|
| **B1** (`z_guided >= +5%` vs `round_robin` and `random_30` median, all 12 cells) | **FAIL** | Min vs `random_30` median **`+30.61%`** (up to `+3334.14%`), but min vs `round_robin` **`0.00%`** on symmetric 4-tier/4-series cells (where round-robin aligns with upstream-heavy) |
| **B2** (`z_guided >= +3%` vs `upstream_heavy`, `>= 0%` vs `coolest_first` and `>= +1.5%` on >=4/8 asymmetric cells) | **FAIL** | Beats naive `upstream_heavy` by **`+314.18%` to `+1696.36%`** on all 8 asymmetric fault cells, **but** loses to static `coolest_first` at 100% flow (`-14.18%` / `-13.21%` on 16-GPU, `-4.77%` / `-4.61%` on NVL72; `0.00%` tie at 60% flow) |
| **B3** (100% certified, parity `< 1e-12`, `z_guided > upstream_heavy` across `gamma = 0.8, 1.0, 1.2`) | **PASS** | `gamma = 0.8 / 1.0 / 1.2`: `+1048.31%` / `+1691.32%` / `+2695.97%` over `upstream_heavy`, all certified |

**Why single-shot `z_guided` lost to `coolest_first` on asymmetric faults at 100% flow:** Under severe branch fouling,
the uniform-load left-Perron eigenvector `z_unif` concentrates nearly all weight on the worst fouled branch, correctly
evacuating it (crushing `upstream_heavy` by `314–1696%`) while collapsing to near-zero resolution across the remaining
healthy branches. Static `coolest_first` retains smooth temperature ranking across healthy branches. An iterative
`z`-guided swap search (as in RQ7) is needed to combine global runaway targeting with healthy-branch ranking.
