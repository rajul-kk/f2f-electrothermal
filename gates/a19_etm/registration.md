# a19 `etm-pareto-gate` registration (pre-registered 20 Dec 2026)

## Question
On a 3D finite-volume 2.5D silicon-interposer thermal network coupled to a 2D Kirchhoff plate bending PDE warpage solver and JAX autodiff spectral-barrier optimizer, does joint warpage + certified `s*` chiplet placement beat `peakT_only` on physical warpage (`um`) and beat `wirelength_only` on certified runaway margin `s*` (both fixed-`k` and nonlinear silicon `k(T)`) across held-out 6-chiplet and 10-chiplet interposer benchmarks?

## Model (open3d-thermal fidelity upgrade over `etm-engine-dry`)
- **3D FV interposer thermal network:** 5-layer finite-volume resistor network (`16x16` grid over `20 mm x 20 mm`, 1,280 FV nodes) matching `f2fet/network.py` topology: active Si chiplet tier (`100 um`, `k=130 W/m-K`), microbump/underfill (`25 um`, `k=3.5`), Si interposer (`100 um`, `k=130`), C4/organic substrate (`500 um`, `k=1.5`), TIM/spreader (`150 um`, `k=6.0`, convective sink `htc=12,000 W/m^2-K` to `318.15 K`). Validated against exact 1-D uniform-flux analytical stack resistance (`< 1e-12`).
- **2D Kirchhoff plate bending PDE:** Solves `D * nabla^4 w = -nabla^2 M_T` on the `16x16` grid (simply supported Navier boundaries, Si/substrate CTE mismatch `14.4 ppm/K`), yielding physical out-of-plane warpage `w(x, y)` in `um` (peak-to-peak `w_max_um`) and Suhir max interfacial shear stress in `MPa`. Validated against the exact analytical Navier sinusoidal plate solution (`< 1.5%` on `16x16`, `< 0.5%` on `32x32`) and Timoshenko bi-metal curvature (`< 1e-12`).
- **Differentiable JAX (`float64`) optimizer:** Smooth power-conserving chiplet-to-FV-grid projection, Adam with cosine LR decay and gradient clipping (replacing raw fixed-step momentum GD from `etm-engine-dry`). Autodiff gradients verified against central finite differences (`< 1e-5`).
- **Held-out benchmarks:** `interposer_6ch` (3 logic `50 W` + 3 HBM `15 W`) and `interposer_10ch` (4 logic `50 W` + 6 HBM `15 W`), G92e ASAP7 leakage curve `383d07de...`.
- **Nonlinear silicon `k(T)` verification:** Every final placement is certified at fixed-`k` (`s_star_fixed`) and verified with nonlinear silicon `k(T) = k0 * (T/300)^-1.3` on both Si layers (`s_star_kt`).

## Pre-registered Pass Bars (approved 20 Dec 2026)
- **B1 (Validation & optimizer stability):** 1-D FV thermal parity `< 1e-12`, Timoshenko curvature parity `< 1e-12`, Kirchhoff Navier plate parity `< 1.5%` on `16x16`, autodiff gradient rel err `< 1e-5` across all runs, and zero optimizer divergence (every mode finite and inside die bounds).
- **B2 (Joint dominates `peakT_only` on physical warpage):** On both `interposer_6ch` and `interposer_10ch`, `joint_warpage_sstar` reduces physical peak warpage (`um`) by `>= 15.0%` vs `peakT_only` while keeping fixed-`k` certified `s*` within `-2.0%` of (or better than) `peakT_only`.
- **B3 (Joint beats `wirelength_only` on certified `s*`):** On both benchmarks, `joint_warpage_sstar` raises certified `s*` by `>= +5.0%` over `wirelength_only` (both fixed-`k` and nonlinear `k(T)` certified) while keeping wirelength `<= 2.0x` of `wirelength_only`.

## Invalidation Rules
- `INVALID` if any scored placement fails to certify (`certified == false`), if any validation parity exceeds its threshold, or if any gradient check exceeds `1e-5`.
