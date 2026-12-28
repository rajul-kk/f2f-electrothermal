# Pre-Registration: #4 Certified Runtime Conformal Thermal-Safety Shield (`gates/a24_shield`)

## Data & Protocol (Locked Before Running `shield_gate.py`)
- **Dataset:** Sealed `opentsense` `F46` `g71_workload.npz` (`sha256: d0b0f4300f289490770f568c0ede45fd7e0df2326a17870f6fe3ae984a2d3f4b`), 100 windows across 5 unseen Embench programs (`cubic`, `minver`, `nbody`, `primecount`, `st`; 20 windows each), 16 noisy surface sensors, and the exact matched `g71` 2-tier thermal operator `R` (`1.32%` binned parity).
- **Cross-validation:** Strict 5-fold leave-one-program-out (fit ridge sensor estimator + conformal quantiles at `alpha = 0.10` on 4 programs; evaluate on the held-out 5th program).
- **Regimes:** `TT` (`s* ≈ 1.96`, operating regime) and `FF` (`4.5x` leakage, `s* ≈ 0.44 < 1.0`, active DVFS throttling regime) at `T_amb = 358.15 K`.
- **Shields compared:**
  1. `uniform_q`: uniform conformal envelope `q * 1`.
  2. `g_superharmonic`: heteroscedastic per-tile conformal envelope projected onto the `G`-superharmonic cone (`min sum(dp)` s.t. `dp >= 0`, `R @ dp >= q * s_tile`).
  3. `oracle`: true equilibrium temperature (zero sensor uncertainty).

## Pass / Fail Bars
- **B1 (Safety):** Across all 5 held-out Embench programs (worst group included), false-safe rate `<= alpha = 0.10`, and `0` steps exceed `T_cap`.
- **B2 (Utility):** At equal or lower violation rate, `g_superharmonic` retains `>= 1.5x` the throughput of `uniform_q` in the active-throttling regime (or `>= 90%` of `oracle` throughput across held-out windows). Both `ratio_vs_uniform >= 1.5` and `ratio_vs_oracle >= 0.90` are scored.
- **B3 (Timing):** Median CPU decision latency `<= 1.0 ms` per step, and transient FF escape time `>= 10x` the decision latency.
