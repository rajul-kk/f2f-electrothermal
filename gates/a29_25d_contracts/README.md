# `a29_25d_contracts` — Composable Runaway-Safe Thermal Contracts for 2.5D Multi-Vendor Chiplets

**Record:** [record/2026-12-23_gate_v1/result.json](record/2026-12-23_gate_v1/result.json) (`complete: true`, strict JSON)  
**Registration:** [registration.md](registration.md) (queued before run as `#782`)  
**Verdict:** **PASS** (`B1: PASS`, `B2: PASS`, `B3: PASS`, `57 s`)

## Summary of Pre-Registered Bars

| Bar | Pre-Registered Target | Observed (`gate_v1`) | Status |
|---|---|---|---|
| **B1** 20 unseen 2.5D packages (`seed=7777`, 3–8 chiplets, fixed `4x4` zones) | Median `>= 85%`, min `>= 75%`, `0/20` unsafe, `>= 16/20` neighbors matter, beats `1x1` by `> 10 pp` | Median **`90.3%`** (`1x1`: `59.6%`), min **`81.9%`**, **`0/20`** unsafe, **`20/20`** neighbors matter (`1.43x–9.86x`) | **PASS** |
| **B2** 4 routed `16x16` TPU+Ibex 2.5D packages (fixed `4x4` zones) | `0/4` unsafe, median `>= 85%`, min `>= 75%` | **`0/4`** unsafe, median **`85.8%`**, min **`82.3%`** (`1x1`: `40.8%–69.2%`) | **PASS** |
| **B3** Full-transcript NNLS privacy audit (28 rounds of `4x4` zone powers) | L2 err `>= 20%` on both (`>= 50%` on Ibex) | **`36.6%`** on TPU W1 (`43.2%` uniform baseline), **`86.0%`** on Ibex (`96.8%` uniform baseline) | **PASS** |

## Protocol Summary
- The integrator owns the public passive package (interposer + chiplet/mold layer + TIM + Cu lid + heatsink) and sends each vendor $v$ only its neighbor-heating upper bound $\Delta T_{\text{nb}, v}$.
- Each vendor $v$ privately certifies a local outward-rounded Tarski upper solution $U_v \le T_{\text{cap}}$ on its own die and returns **only 16 numbers (`4x4` coarse zone total powers $P_{v, z}$, including leakage)**.
- The integrator maps neighbor zone totals via $\max_{j \in z} R_{vu}[i, j] \cdot P_{u, z}$, guaranteeing **zero false-safe passes** (`0/24` across B1 + B2, confirmed by both local contract checks and an independent full-package outward-rounded audit).

## Routed `16x16` Packages & Full-Transcript Privacy (B2 + B3)

| Package (`16x16` TPU + Ibex) | Exact $s^*$ | `4x4` Contract Kept | `1x1` Baseline Kept | Unsafe |
|---|---:|---:|---:|---:|
| `routed_g1_lid05` (`1 mm` gap, `0.5 mm` lid) | 3.416 | **82.3%** | 40.8% | 0 |
| `routed_g1_lid20` (`1 mm` gap, `2.0 mm` lid) | 3.742 | **86.4%** | 63.7% | 0 |
| `routed_g2_lid05` (`2 mm` gap, `0.5 mm` lid) | 4.225 | **85.3%** | 49.3% | 0 |
| `routed_g2_lid20` (`2 mm` gap, `2.0 mm` lid) | 4.597 | **87.1%** | 69.2% | 0 |

| Private Vendor (`256` tiles, `28`-round transcript) | Null Space | NNLS L2 Err (vs Uniform) | Peak Mag Err (vs Uniform) | Peak Dist |
|---|---:|---:|---:|---:|
| `tpu_w1` | `240 / 256` | **36.6%** (43.2%) | **41.8%** (61.2%) | 1.00 tile |
| `ibex_default` | `240 / 256` | **86.0%** (96.8%) | **87.8%** (98.0%) | 3.61 tiles |

*(Scope note: linear package conduction; resistance is measured against this NNLS attack and not against arbitrary domain-specific priors.)*
