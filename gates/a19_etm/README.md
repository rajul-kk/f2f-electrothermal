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

Caveats: smooth thermal-gradient/bowing warpage proxy and distance-kernel interposer `R` in this dry engine (replaced
below by a 3D FV interposer and 2D Kirchhoff plate PDE in `etm-pareto-gate`).

## `etm-pareto-gate` (pre-registered; verdict: **FAIL**, 20 Dec 2026)

Upgraded to a 5-layer 3D flip-chip finite-volume interposer (`16x16` grid over `20x20 mm`, 1-D parity `4.29e-15`), a
2D Kirchhoff plate bending PDE solver returning physical warpage in `um` (Navier analytical parity `0.285%`, Timoshenko
curvature parity `1.14e-16`), normalized JAX `float64` Adam + cosine decay (`max_grad_rel_err = 2.46e-7`), and
nonlinear silicon `k(T)` (`a = 1.3`) certification on held-out `interposer_6ch` and `interposer_10ch`. Pre-registered in
`registration.md`; source: `record/2026-12-20_gate_v1/result.json` (`etm_gate.py`, 100% certified, `wall_s = 18.07 s`).

| Benchmark | Mode | Wirelength (mm) | Peak rise (K) | Kirchhoff warpage (um) | Certified `s*` (fixed-`k`) | Certified `s*` (`k(T)`) |
|---|---|---:|---:|---:|---:|---:|
| `interposer_6ch` | `wirelength_only` | `29.526` | `271.10` | `104.76` | `0.004488` | `0.000638` |
| `interposer_6ch` | `peakT_only` | `55.924` | `166.03` | `60.69` | `0.177709` | `0.037197` |
| `interposer_6ch` | `warpage_only` | `87.763` | `242.53` | `33.38` | `0.010759` | `0.002106` |
| `interposer_6ch` | `joint_warpage_sstar` | `60.358` | `168.23` | `58.63` | **`0.180821`** | `0.033427` |
| `interposer_10ch` | `wirelength_only` | `78.513` | `282.80` | `117.93` | `0.002456` | `0.000417` |
| `interposer_10ch` | `peakT_only` | `109.458` | `180.00` | `76.91` | `0.104332` | `0.025694` |
| `interposer_10ch` | `warpage_only` | `130.000` | `279.45` | `55.11` | `0.002443` | `0.000543` |
| `interposer_10ch` | `joint_warpage_sstar` | `117.416` | `179.46` | `71.32` | **`0.120531`** | **`0.026073`** |

| Bar | Result | Observed |
|---|---|---|
| **B1** (Parity + `max_grad_rel_err < 1e-5` + zero divergence) | **PASS** | `fv_1d = 4.29e-15`, `timoshenko = 1.14e-16`, `navier = 0.285%`, `max_grad = 2.46e-7` |
| **B2** (Warpage cut `>= 15%` vs `peakT_only`, `s* >= -2%` vs `peakT_only`) | **FAIL** | Beats `peakT_only` on both `s*` (`+1.75%` / `+15.53%`) and warpage (`-3.39%` / `-7.27%`), but warpage cut is below the `15%` bar |
| **B3** (`s* >= +5%` vs `wirelength_only` fixed & `k(T)`, `wl <= 2.0x`) | **FAIL** | Massive `s*` gains (`+3929%` fixed / `+5139%` `k(T)` min), but 6ch wirelength ratio is `2.044x` (just over `2.0x`) |
