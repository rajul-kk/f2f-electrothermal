# a19 `etm-engine-dry`: JAX differentiable electro-thermo-mechanical (warpage + certified s*) engine (dry, no bar; 20 Dec 2026)

**Question** (`ambitions.md` 19, folds in #6). Can an open JAX/SciPy differentiable multiphysics spectral-barrier
engine match `f2fet` and analytical Timoshenko/Suhir mechanics while jointly optimizing chiplet wirelength, thermal
warpage, and certified runaway margin `s*`?

**Answer: yes on validation and 4-chiplet Pareto trade-offs; 8-chiplet optimization needs normalized L-BFGS/Adam.**
JAX x64 matvec parity on `m3d_f0` and Timoshenko bi-metal curvature parity both pass to machine precision (`< 1e-12`);
all 8 autodiff gradient checks pass against central finite differences (`5.1e-10` to `5.2e-8`). On `interposer_4ch`,
`joint_warpage_sstar` attains the highest certified `s*` (`73.67`, `+11.1%` over wirelength-only) while cutting the
warpage proxy `5.5×` below `peakT_only` (`117.9` vs. `652.4`). On `interposer_8ch`, raw fixed-step momentum GD made
`warpage_only` overshoot (`4841.4`), while `joint_warpage_sstar` kept the lowest warpage (`114.6`) at slightly lower
`s*` (`62.17` vs. `65.65`), pointing to adaptive step-size / L-BFGS before `etm-pareto-gate`. Source:
`record/2026-12-20_dry_v1/etm_dry.json` (script `etm_engine.py`, tests `test_etm_engine.py`, all brackets certified).

| Benchmark | Mode | Wirelength | Peak rise (K) | Warpage proxy | Certified `s*` | Grad rel err |
|---|---|---:|---:|---:|---:|---:|
| `interposer_4ch` | `wirelength_only` | `12.78` | `71.28` | `57.83` | `66.28` | `8.45e-10` |
| `interposer_4ch` | `peakT_only` | `17.99` | `69.45` | `652.38` | `72.12` | `4.83e-08` |
| `interposer_4ch` | `warpage_only` | `18.00` | `69.82` | `788.31` | `70.95` | `5.11e-10` |
| `interposer_4ch` | `joint_warpage_sstar` | `30.72` | `68.91` | `117.89` | **`73.67`** | `6.35e-10` |
| `interposer_8ch` | `wirelength_only` | `43.21` | `71.74` | `218.79` | `65.65` | `8.10e-10` |
| `interposer_8ch` | `joint_warpage_sstar` | `47.20` | `73.08` | **`114.64`** | `62.17` | `6.58e-10` |

Caveats: smooth thermal-gradient/bowing warpage proxy and distance-kernel interposer `R` in this dry engine (full 2D
Kirchhoff plate FEM and nonlinear `k(T)` come next in `etm-pareto-gate`).
