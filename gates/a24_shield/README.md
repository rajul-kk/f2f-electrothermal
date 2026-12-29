# #4 Certified Runtime Conformal Thermal-Safety Shield (`gates/a24_shield`)

## Scope
Evaluates runtime Tarski thermal-safety shields on sealed `opentsense` `F46` `g71_workload.npz` (100 windows across 5
unseen Embench programs: `cubic`, `minver`, `nbody`, `primecount`, `st`, 16 noisy surface sensors, and the exact
matched `g71` 2-tier thermal operator `R`, `1.32%` binned parity).

- **Dry run** (`shield_dry.py`, `record/2026-12-21_dry_v1/result.json`): confirmed `s*_TT = 1.9595` (operating regime),
  `s*_FF = 0.4354` (active throttling regime), `0.206 ms` decision latency, and `4.679 ms` FF escape time.
- **Full gated run** (`shield_gate.py`, pre-registered in `registration.md`, `record/2026-12-21_gate_v1/result.json`):
  strict 5-fold leave-one-program-out cross-validation comparing `uniform_q`, an offline **$G$-superharmonic LP
  heteroscedastic conformal shield** (`min sum(dp)` s.t. `dp >= 0`, `R @ dp >= q * s_tile`), and `oracle`.

## Gate Result (`record/2026-12-22_gate_v2/result.json`, fit-split `s_tile` fix `L110` + `.npz` hash `L85`)
- **Overall verdict: `FAIL`** (**B1 `PASS`**, **B2 `FAIL`**, **B3 `PASS`**; `ruff` clean).
- **L110 fix impact:** Moving per-tile residual scale `s_tile` strictly to the **fit split** (removing calibration-split
  leakage present in `gate_v1`, which reported `1.333x` FF speedup) lowers FF speedup from `1.333x` to **`1.169x`**
  (`0.0265` vs `0.0227`; `6.94x` on `primecount`, `0.0347` vs `0.0050`).
- **B1 Safety (`PASS`):** **`0.0%` false-safe violation rate** across all 5 held-out Embench programs (both TT and FF)
  and **`0` steps exceeding `T_cap`**.
- **B2 Utility (`FAIL`):** `g_superharmonic` improves mean FF frequency **`1.169x`** over `uniform_q` (bar `1.5x`).
  At TT, both shields retain `~50%` of `oracle` (`0.4954` / `0.5173` vs `1.0`, bar `90%`) — quantifying the conservatism
  cost of pointwise Tarski outflow checks under cross-program sensor error.
- **B3 Timing (`PASS`):** Median CPU decision latency **`0.1199 ms`** (`<= 1.0 ms`) and FF escape time **`4.679 ms`**
  (`39.0x` the decision interval, `>= 10x`).
