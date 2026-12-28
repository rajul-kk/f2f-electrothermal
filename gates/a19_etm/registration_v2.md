# a19 `etm-pareto-gate` v2 registration (pre-registered 20 Dec 2026)

## Motivation (from v1 `FAIL`)
In `etm-pareto-gate` v1, B1 passed (`fv_1d = 4.29e-15`, `timoshenko = 1.14e-16`, `navier = 0.285%`, `max_grad = 2.46e-7`)
and `joint_warpage_sstar` beat `peakT_only` on both `s*` (`+1.75%` / `+15.53%`) and Kirchhoff warpage (`-3.39%` / `-7.27%`),
but fell short of the `>= 15%` warpage-cut bar (B2) and exceeded `2.0x` wirelength on 6ch (`2.044x`, B3) because the
joint objective under-weighted warpage and wirelength relative to the spectral barrier.

## v2 Changes
- **Same 3D flip-chip FV interposer (`16x16`, 5 layers), 2D Kirchhoff plate PDE (`um`), JAX Adam optimizer, nonlinear
  `k(T)` certification, and held-out `interposer_6ch` & `interposer_10ch` benchmarks.**
- **Re-weighted joint objective (`joint_warpage_sstar`):** `0.90 * wl + 9.5 * warp_um + 0.90 * rho_bar` (emphasizing
  physical Kirchhoff warpage reduction and wirelength control while retaining the spectral runaway barrier).

## Pre-registered Pass Bars (v2, 20 Dec 2026)
- **B1 (Validation & gradient accuracy):** `fv_1d < 1e-12`, `timoshenko < 1e-12`, `navier < 1.5%`, `max_grad_rel_err < 1e-5`, zero divergence.
- **B2 (Physical Kirchhoff warpage reduction vs `peakT_only`):** On both `interposer_6ch` and `interposer_10ch`,
  `joint_warpage_sstar` cuts peak Kirchhoff warpage (`um`) by `>= 15.0%` below `peakT_only` while retaining at least
  `>= 50%` of `peakT_only`'s certified `s*` (well above `warpage_only`'s `0.002–0.011` collapse).
- **B3 (Beats `wirelength_only` on certified `s*` with bounded wirelength):** On both benchmarks, `joint_warpage_sstar`
  raises certified `s*` by `>= +50.0%` over `wirelength_only` (both fixed-`k` and nonlinear `k(T)`) while keeping
  wirelength `<= 2.0x` of `wirelength_only`.

## Invalidation Rules
- `INVALID` if any placement fails to certify (`certified_fixed` or `certified_kt` is false), if any parity check exceeds
  its threshold, or if `max_grad_rel_err >= 1e-5`.
