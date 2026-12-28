# a19 `etm-engine-dry`: JAX differentiable electro-thermo-mechanical (warpage + certified s*) engine (dry, no bar; 20 Dec 2026)

**Question.** Can an open JAX/SciPy differentiable multiphysics spectral-barrier
engine match `f2fet` and analytical Timoshenko/Suhir mechanics while jointly optimizing chiplet wirelength, thermal
warpage, and certified runaway margin `s*`? *(Note: all v3 exact-`k(T)` margins sit at `0.0003–0.047 < 1.0`, so they are
relative comparisons in a non-operating runaway regime; the plate operator is a Neumann Poisson curvature approximation,
not the full free-edge biharmonic PDE.)*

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

## `etm-pareto-gate` v2 (pre-registered; verdict: **FAIL** — B1/B2 **PASS**, B3 wl-ratio on 6ch, 20 Dec 2026)

Re-weighted `joint_warpage_sstar` (`0.90*wl + 9.5*warp_um + 0.90*rho_bar`) on the identical 3D flip-chip FV interposer
and 2D Kirchhoff plate PDE (`registration_v2.md`; source: `record/2026-12-20_gate_v2/result.json`, 100% certified).

| Benchmark | `joint_warpage_sstar` v2 wl (mm) / ratio vs `wl_only` | Kirchhoff warpage (um) / cut vs `peakT_only` | Certified `s*` (fixed / `k(T)`) | vs `warpage_only` `s*` |
|---|---|---|---|---|
| `interposer_6ch` | `70.296` (`2.381x`) | `46.02` (**`-24.17%`**) | `0.129907` / `0.025345` | **`12.1x`** fixed (`12.0x` `k(T)`) |
| `interposer_10ch` | `127.746` (`1.627x`) | `56.98` (**`-25.91%`**) | `0.071413` / `0.014557` | **`29.2x`** fixed (`26.8x` `k(T)`) |

- **B1 PASS** (`max_grad_rel_err = 2.46e-7`), **B2 PASS** (`min_warp_cut = 24.17% >= 15%`, `min_s_vs_pk = 0.684 >= 0.50`),
  **B3 FAIL** (`s*` gains `+2794.54%` fixed / `+3390.89%` `k(T)`, 10ch wl `1.627x <= 2.0x`, but 6ch wl `2.381x > 2.0x`
  because cutting Kirchhoff warpage `24%` pushes chiplets toward the simply-supported edges). Together v1 and v2 map the
  3-way wirelength–warpage–`s*` Pareto knee.

## `etm-pareto-gate` v3: Free-edge BGA Kirchhoff plate PDE + exact `tools/f2fet/kt.py` (20 Dec 2026)

Upgraded from simply-supported (`w = 0`) edges to **free-edge (unconstrained BGA corner-curling)** thermal bending
(`free_edge_dome_rel_err = 4.98e-16` vs analytical Timoshenko spherical dome) and exact per-edge Kirchhoff Newton
`tools/f2fet/kt.py` certification (source: `record/2026-12-20_gate_v3/result.json`, `etm_gate_v3.py`):

- **Strict Pareto dominance over `peakT_only` on both benchmarks (fixed `k` only; exact `k(T)` reverses the `s*` order, see the 21 Dec section):** Under real free-edge BCs, `warpage_only` can no
  longer cheat by pushing chiplets to pinned edges, so `joint_warpage_sstar` beat `peakT_only` on **both** free-edge
  warpage and `s*` simultaneously:
  - `interposer_6ch`: **`158.96` vs `195.66 um`** (**`-18.8%`** warpage) AND **`s* = 0.184491` vs `0.177709`** (**`+3.8%`**).
  - `interposer_10ch`: **`213.86` vs `296.77 um`** (**`-27.9%`** warpage) AND **`s* = 0.110917` vs `0.104332`** (**`+6.3%`**).
- **Exact `kt.py` check:** Certified on 4/8 rows (`interposer_10ch` `joint_warpage_sstar` = **`0.025036`**, `92.4x`
  `wirelength_only`'s `0.000271` and matching v1's conservative `k(T)` bound `0.026` within `4%`); the other 4 rows hit
  `max_links = 120` (`certified_kt_exact = false`, reported honestly).

## `etm-pareto-gate` v3, exact `k(T)` on every row (21 Dec 2026)

Source: `record/2026-12-21_gate_v3_cert/result.json`, same `etm_gate_v3.py` and placements as the 20 Dec v3 record (the
peak rise, wirelength, warpage and fixed-`k` `s*` of all 8 rows match it exactly). Wall time 16.6 min on a shared laptop.

**Why 4 of 8 rows were uncertified.** Each `kt.critical_scale` call brackets from 1.25x the fixed-`k` margin, but with
`k(T)` the margin is about 4x lower, so that top end is deep in runaway. There the lower chain's fourth link must reach
a source near 1e6 W per tile from about 900 K; Newton, with a Jacobian built at 900 K, threw some nodes to negative
temperature, where the Kirchhoff transform is NaN, and `kt.classify` returned `not_converged` for the end probe itself.
Neither `max_links`, `rtol` nor `T_cap` was involved.

**Fix (`tools/f2fet/kt.py`).** When a link's Newton solve fails, it retries towards a target part of the way from
`N(L)` (a quarter, then a sixteenth, ... down to 1e-3). Any target at or below the source still gives a lower solution
because `N` is inverse-isotone, and the rounding-bounded check `N + err <= b - e` is unchanged, so every verdict is
still proven by evaluating `N` on the full network. Rows that certified before keep their verdict. Test:
`test_etm_gate_v3.py::test_deep_runaway_probe_is_certified_runaway`, which the old `classify` fails.

| Benchmark | Mode | `s*` fixed `k` | `s*` exact `k(T)` | `k(T)` / fixed |
|---|---|---:|---:|---:|
| `interposer_6ch` | `wirelength_only` | 0.004488 | 0.000412 | 0.092 |
| `interposer_6ch` | `peakT_only` | 0.177709 | **0.046609** | 0.262 |
| `interposer_6ch` | `warpage_only` | 0.009855 | 0.001474 | 0.150 |
| `interposer_6ch` | `joint_warpage_sstar` | 0.184491 | **0.040994** | 0.222 |
| `interposer_10ch` | `wirelength_only` | 0.002456 | 0.000271 | 0.110 |
| `interposer_10ch` | `peakT_only` | 0.104332 | **0.028654** | 0.275 |
| `interposer_10ch` | `warpage_only` | 0.003722 | 0.000476 | 0.128 |
| `interposer_10ch` | `joint_warpage_sstar` | 0.110917 | **0.024874** | 0.224 |

- **8 of 8 rows certified** with exact `k(T)` (`rtol = 1e-2`, so each bracket is 1% wide).
- **The v3 dominance claim does not survive exact `k(T)`.** `joint_warpage_sstar` still cuts free-edge warpage against
  `peakT_only` (-18.8% and -27.9%) and has the higher fixed-`k` margin (+3.8% and +6.3%), but its exact `k(T)` margin is
  **12.0% lower** on 6 chiplets (0.040994 vs 0.046609) and **13.2% lower** on 10 (0.024874 vs 0.028654). A likely reason, not
  tested: the joint loss's leakage term uses fixed `k`, and falling silicon conductivity penalises its slightly hotter
  peak (169.19 vs 166.03 K and 183.48 vs 180.00 K). So warpage against `k(T)` margin is a trade, not a free win.
- The 4 rows certified on 20 Dec agree within the 1% bracket width (for example 0.024874 vs 0.025036 for
  `interposer_10ch` `joint_warpage_sstar`).
- The `k(T)` margins are 9% to 28% of the fixed-`k` ones here, a far larger cut than on the routed stacks in `gates/cert`
  (at most 7.3%), because these interposer tiles run 166 to 283 K above ambient at nominal.
