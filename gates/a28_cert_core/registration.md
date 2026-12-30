# Registration: `a28_cert_core` — Certified `k(T)` Core, Theorem 8 16-Stack Benchmark, and Solver-Failure Catch

**Date:** 2026-12-23  
**Status:** Pre-registered before running `cert_core_gate.py`.

## Objective
1. Bound the median and **worst-case** accuracy and speedup of **Theorem 8 (Tellegen–Kirchhoff one-solve $k(T)$ perturbation)** across **16 unseen, diverse 3D stacks** against exact certified nonlinear `tools/f2fet/kt.py` ground truth.
2. Demonstrate and quantify **two standard iterative solver failure modes** near the saddle-node fold (**false convergence / missed runaway** and **false divergence / premature rejection**) caught by our two-sided Tarski certificate.

## Unseen 16-Stack Matrix (Fixed Before Run)
All 16 stacks use `grid_n = 16`, silicon $k(T) = k_0 (T / 300)^{-1.3}$ ($\alpha = 1.3$), and G92e ASAP7 leakage curve (`G92E_ASAP7_RESULT_SHA`):
- **Cases 1–8 (Geometry × Cooling, `3T` & `4T`, `T_amb = 358.15 K`):**
  `{rect, l_shaped, stepped_vcache, emib_bridge}` × `{frontside (htc_top=12000), backside (htc_bot=12000)}` (with `spacer_k = 130` for `3T` frontside/backside and `spacer_k = 1.4` for `4T` non-rect to span small `-2%` and large `-20%+` nonlinear shifts).
- **Cases 9–12 (Tier scaling, `rect`, `2T, 3T, 4T, 5T`):**
  `2T` & `5T` frontside (`htc_top = 12000`) and `2T` & `5T` backside (`htc_bot = 12000`) at `T_amb = 358.15 K`.
- **Cases 13–14 (Ambient sweep, `4T rect backside`):**
  `T_amb = 298.15 K` (`25 C`) and `T_amb = 318.15 K` (`45 C`).
- **Cases 15–16 (Real routed maps on 2T stack):**
  `Ibex default` (`htc_bot = 12000`, `358.15 K`) and `TPU W1` (`htc_bot = 12000`, `358.15 K`).

## Pre-Registered Pass Bars
- **B1 (100% Exact Certification):** All `16/16` unseen stacks certified on both linear (`s_lin`) and exact nonlinear `k(T)` (`s_kt`) via two-sided Tarski brackets (`rtol <= 2e-3`).
- **B2 (Theorem 8 Worst-Case Accuracy & Speedup):**
  - Median relative error on `s_kt` (`|pred_s_kt / exact_s_kt - 1|`) `<= 1.0%`.
  - **Worst-case** relative error on `s_kt` across all `16` unseen stacks `<= 3.0%` (worst relative shift error also reported).
  - Median wall-time speedup of Theorem 8 (1 extra linear solve) vs. exact nonlinear `kt.py` bracket `>= 10x`.
- **B3 (Killer Solver-Failure Catch):**
  - **False convergence:** At least one probe strictly past $s^*$ where standard Picard stopping (`tol = 1e-3 K` or `1e-4 K`) reports `"converged"` while Tarski lower-chain certifies `"runaway"`.
  - **False divergence:** At least one probe strictly below $s^*$ where standard undamped Newton (or `max_it = 30` fixed-point) diverges/fails while Tarski upper-solution certifies `"safe"`.

Overall verdict is **PASS** iff `B1 and B2 and B3`.
