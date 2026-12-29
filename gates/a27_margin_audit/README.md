# `a27_margin_audit` — Exploratory Multi-Physics Audit Beyond Uniform Global `s*` (Dry, No Bar)

Evaluates five extensions beyond uniform global `s*` on real routed folded 2T–6T M3D stacks (`Ibex default`, `TPU W1`;
`frontside` and `backside_power`; `TT` and measured ASAP7 RVT `FF` ratios `2.367x` / `2.760x`). Exploratory dry audit
(no pre-registered pass/fail bars).

- **Library:** `tools/f2fet/margins_ext.py`
- **Runner:** `gates/a27_margin_audit/margin_audit_v2.py` (supersedes `audit_v1`)
- **Tests:** `gates/a27_margin_audit/test_margin_audit.py` (strict JSON `allow_nan=False`, record replay)
- **Record:** `gates/a27_margin_audit/record/2026-12-22_audit_v2/result.json` (`7,089 s`, `complete: true`, 100% certified)

## Summary of Findings (`audit_v2`)

### 1. Spec-Crossing (`105 C`, `125 C`) vs. Runaway (`s*_run`) across `25 C`, `45 C`, `85 C` Ambient (`120` rows)
| Ambient | Rows `< 105 C` at nominal | `s*_run / s*_105` range | Rows `< 125 C` at nominal |
|---|---:|---:|---:|
| `25 C` | `18 / 40` | `1.00x – 2.92x` | `24 / 40` |
| `45 C` | `10 / 40` | `1.00x – 61.5x` | `18 / 40` |
| `85 C` | `0 / 40` | `None` (all `> 105 C` on dynamic power alone) | `4 / 40` (TPU 2T, both coolings, TT/FF) |

At realistic `25–45 C` cooling where `T_nom` sits safely below `105 C` (e.g., `TPU 2T @ 25/45 C`, `TPU 3T @ 25 C`,
`Ibex 2T @ 25 C`), `s*_105` and `s*_run` are **`1.000x` to `1.051x`** apart — once leakage dominates past `~100 C`,
there is almost no margin between crossing `105 C` and hitting the runaway fold. At `85 C` ambient, `40/40` folded
stacks already violate `105 C` from dynamic power alone.

### 2. Local Patch Leakage Tolerance (`1x1`, `2x2`, `4x4`, `85 C` TT)
Patch leakage tolerance depends directly on tile size (`tile_side_um = 2.0–4.05 um` across 2T–5T). Scaling only the
hottest `k x k` patch while holding other tiles at `s = 1` yields `24–31x` (`1x1`) and `9.4–12.9x` (`4x4`) higher
leakage tolerance than global `s*` on Ibex, and `122–255x` (`1x1`) / `24–30x` (`4x4`) on TPU.

### 3. Coupled Supply Voltage Scaling (`v* = V / 0.70 V`) + ASAP7 `M8 || M9` PDN Reference
Sub-threshold `v*_rel` below ASAP7's `0.63 V` SS characterization floor is gated (`None`). On `5T TT @ 85 C`,
`v*_run` is driven primarily by dynamic power (`v^2`/`v^3`) and is insensitive to `kappa` across `0.0–0.8` dec/V:
- **Ibex 5T TT (`s*_run = 1.641`):** `v*_run = 1.0656 / 1.0602 / 1.0559` (`kappa = 0 / 0.4 / 0.8`, fixed-`f`; `1.0410` DVFS).
- **TPU 5T TT (`s*_run = 3.072`):** `v*_run = 1.2049 / 1.1849 / 1.1682` (`kappa = 0 / 0.4 / 0.8`, fixed-`f`; `1.1240` DVFS;
  note `> 0.77 V` exceeds the characterized FF library voltage).
- **Real ASAP7 `M8 || M9` (`0.0434 Ohm/sq`) PDN reference (`o3dt.pathfind`, TPU W1 2T):** enabling PDN reduces certified
  `s*` by **`-12.4%`** (`1.8798 -> 1.6467`).

### 4. Spatially Correlated Within-Die PVT Variance (`sigma_ln_L = 0.35`, `n_mc = 200` on 2T, 100% certified)
Closed-form Perron variance $\sigma_{\ln s^*} = \sqrt{w^\top \Sigma w}$ with deterministic $\eta_{\text{pred}} =
\sigma_{\text{pred}} / \sigma_{\ln L}$ across cross-tier correlation $\rho_{\text{tier}} \in \{0, 0.5, 1\}$:
- **`n_mc = 200` certified Tarski verification (`1,200` brackets total, unique seeds per design):**
  - `Ibex 2T`: **`1.5%`** error (`lc = 1.0L`), **`2.2%`** (`lc = 0.25L`), **`5.0%`** (uncorrelated).
  - `TPU 2T`: **`1.9%`** error (`lc = 1.0L`), **`2.5%`** (`lc = 0.25L`), **`11.2%`** (uncorrelated).
- **Cross-tier correlation sensitivity (`4T`, `lc = 1.0L`):** $\eta_{\text{pred}}$ doubles from **`0.409`** (independent
  bonded dies, $\rho_{\text{tier}} = 0$) to **`0.642`** ($\rho_{\text{tier}} = 0.5$) to **`0.811`** (fully correlated
  monolithic wafer, $\rho_{\text{tier}} = 1$). Uncorrelated tile-to-tile $V_t$ averages out by `14–27x` ($\eta_{\text{pred}}
  = 0.038–0.074$).

### 5. Full-Node 3D Transient RC Burst Integration (`45 C` Ambient, Converged Stacks `< 105 C`)
Includes full per-layer heat capacities (`stack.materials[*].cv`: Si, BEOL, bond, TIM, and 500 um Cu lid; `C_tot / C_si
= 6,610x–7,789x`), integrated via exact 4-sector quarter-symmetry Backward-Euler (`8.8e-10 K` steady-state parity vs `R`).
Ibex `2T–4T` at `45 C` already start above `105 C` (`106–163 C`) and are excluded. On converged TPU stacks:
- **`TPU 2T` (`T_init = 74.2 C`):** `1.5x` and `2.0x` overloads settle safely below `105 C`; `3.0x` crosses `105 C` in
  **`0.94–0.96 ms`** and `125 C` in **`2.76–3.11 ms`**.
- **`TPU 3T` (`T_init = 89.1 C`):** `1.5x` crosses `105 C` in **`1.56–1.73 ms`** (settles `< 125 C`); `2.0x` crosses
  `105 C` in **`0.48–0.51 ms`** (`125 C` in `2.17–2.43 ms`); `3.0x` crosses `105 C` in **`0.14–0.15 ms`** (`125 C` in
  `0.58–0.61 ms`).

### Caveats
- Fixed silicon thermal conductivity `k` (`rq9-wall-kt` measured `-2.1%` to `-3.3%` `k(T)` shift at 4T–5T near `s* ~ 1`).
- Exponential spatial correlation kernel `exp(-r / lc)` and `rho_tier` are swept parameters (no public ASAP7 wafer map).
- First transient step is `10 us`; burst times below `10 us` would be interpolated (all recorded crossings are `>= 140 us`).
