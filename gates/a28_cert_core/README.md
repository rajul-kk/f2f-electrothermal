# `a28_cert_core` — Certified `k(T)` Core, Theorem 8 16-Stack Unseen Benchmark, and Solver-Failure Catch

**Record:** [record/2026-12-23_gate_v1/result.json](record/2026-12-23_gate_v1/result.json) (`complete: true`, `923` lines, strict JSON)  
**Registration:** [registration.md](registration.md) (queued before run)  
**Verdict:** **FAIL** (`B1: PASS`, `B2: FAIL`, `B3: FAIL` — see exact breakdown below)

## Summary of Bars

| Bar | Pre-registered Target | Observed (`gate_v1`) | Status |
|---|---|---|---|
| **B1** Exact certification | `16/16` stacks certified on both linear and exact nonlinear `kt.py` (`rtol <= 2e-3`) | **`16/16` certified**; `max_lin_parity_K = 2.50e-9 K` vs `ThermalOperator` | **PASS** |
| **B2** Theorem 8 accuracy & speedup | Median `<= 1.0%`, worst-case `<= 3.0%`, median speedup `>= 10x` | Median **`0.286%`**, median speedup **`37,548x`** (min `20,705x`), **worst-case `33.36%`** on `c15_ibex_2t_bs` (`-91.04%` collapse) and `3.84%` on `c06_4t_vcache_bs` (`-25.11%` shift) | **FAIL** (worst-case) |
| **B3** Solver-failure catch | Both false convergence (`tol = 1e-3/1e-4 K`) and false divergence (`max_it = 50` or undamped Newton) caught by Tarski | **False divergence: 3/3 caught** (both Picard `max_it=50` and hot-start Newton fail while Tarski proves safe). **False convergence: 0/4 caught at `rtol = 1e-3` bracket** (`min_step = 0.0168 K` at `s_hi * 1.0002`, above `1e-3 K`; see tight-fold follow-up below) | **FAIL** (false conv. probe width) |

## 1. Theorem 8 Across 16 Unseen Diverse 3D Stacks (`grid_n = 16`, $\alpha = 1.3$, $T_{\text{ref}} = 300\,\text{K}$)

| Case | $s_{\text{lin}}$ | Exact $s_{k(T)}$ | Exact Shift | Thm 8 Pred. Shift | Rel. Err on $s_{k(T)}$ | Speedup vs `kt.py` |
|---|---:|---:|---:|---:|---:|---:|
| `c01_3t_rect_fs` | 1.9707 | 1.8733 | -4.94% | -5.03% | 0.087% | 88,526x |
| `c02_3t_rect_bs` | 1.9198 | 1.8147 | -5.48% | -5.53% | 0.054% | 36,057x |
| `c03_3t_lshape_fs` | 1.3518 | 1.1706 | -13.41% | -15.50% | 2.413% | 27,162x |
| `c04_3t_lshape_bs` | 1.3059 | 1.1213 | -14.13% | -16.24% | 2.453% | 39,039x |
| `c05_4t_vcache_fs` | 0.7677 | 0.6228 | -18.87% | -20.58% | 2.109% | 21,937x |
| `c06_4t_vcache_bs` | 0.9870 | 0.7392 | -25.11% | -27.98% | 3.837% | 21,987x |
| `c07_4t_emib_fs` | 1.2733 | 1.1719 | -7.96% | -8.33% | 0.405% | 82,338x |
| `c08_4t_emib_bs` | 0.6753 | 0.5985 | -11.38% | -12.19% | 0.916% | 40,207x |
| `c09_2t_rect_fs` | 1.9394 | 1.8191 | -6.20% | -6.29% | 0.094% | 20,705x |
| `c10_2t_rect_bs` | 1.9118 | 1.7869 | -6.53% | -6.69% | 0.168% | 33,733x |
| `c11_5t_rect_fs` | 1.9924 | 1.9207 | -3.60% | -3.62% | 0.022% | 78,418x |
| `c12_5t_rect_bs` | 1.8941 | 1.8119 | -4.34% | -4.38% | 0.036% | 110,232x |
| `c13_4t_rect_bs_25C` | 15.3582 | 14.9616 | -2.58% | -2.63% | 0.050% | 51,946x |
| `c14_4t_rect_bs_45C` | 7.5955 | 7.3476 | -3.26% | -3.31% | 0.048% | 70,320x |
| `c15_ibex_2t_bs` | 0.1500 | 0.0134 | -91.04% | -88.05% | 33.357% | 29,281x |
| `c16_tpu_2t_bs` | 1.8624 | 1.7166 | -7.83% | -8.37% | 0.584% | 34,012x |

### Quantitative Domain of Validity of Theorem 8
- Across all **14 stacks with nonlinear shifts `< 20%`** (`-2.58%` to `-18.87%`), Theorem 8 achieves **`<= 2.45%` worst-case error** and **`0.09%` median error** on $s_{k(T)}$ at `20,705x–110,232x` speedup.
- On the two extreme nonlinear collapses, first-order perturbation still tracks the shift within **`~3 percentage points`**:
  - `c06_4t_vcache_bs`: `-25.11%` exact vs `-27.98%` predicted (`2.87 pp` shift error, `3.84%` relative error on $s_{k(T)}$).
  - `c15_ibex_2t_bs` (4 hotspot tiles carry 41% of 8 W): `-91.04%` exact collapse (`0.1500 -> 0.0134`) vs `-88.05%` predicted (`2.99 pp` shift error, `33.36%` relative error on the small residual `0.0134`).

## 2. Solver-Failure Demonstration (`B3` + Tight-Fold Follow-Up)
- **False divergence below $s^*$ (`gate_v1`, 3/3 caught):** On `c14_4t_rect_bs_45C` at `0.1%`, `0.2%`, and `0.5%` below `s_lo`, **both** fixed-budget Picard (`max_it = 50`, `tol = 1e-4 K`) **and** undamped Newton from a hot start ($T_{\text{amb}} + 150\,\text{K}$) fail to converge, while Tarski's upper-solution certificate proves `"converged"` (safe, peak `393.1–394.6 K`).
- **False convergence past $s^*$:**
  - In `gate_v1`, `s_hi` came from `bracket()` with `rtol = 1e-3`, placing `s_probe = s_hi * 1.0002` roughly `0.05%` past the true fold, where Picard's bottleneck minimum step is `0.0168 K` (triggering a `0.02 K` stop, but not `1e-3 K`), so `gate_v1`'s B3 honestly reports `FAIL`.
  - **Follow-up diagnostic (unscored, tight fold):** Probing `s_probe = 7.596161` (`~1e-5` past the fold `~7.596085`), Tarski's lower chain (`eta_rel = 1e-7`) certifies **`runaway`** in `1,339` links, while standard Picard (`max |T_i - T_{i-1}| < 1e-3 K`, the exact stopping rule of Chen et al., IEEE IRPS 2026 Eq. 2) falsely stops at iteration `265` reporting **`396.05 K`** (`step = 0.000994 K`; minimum bottleneck step `0.000348 K`) before blowing up past `1000 K` at iteration `1,325`. With standard under-relaxation (`omega = 0.2`), it falsely stops at iteration `572` (`395.71 K`, minimum step `0.000070 K`) before blowing up at iteration `6,620`.
