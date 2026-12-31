# Registration: `a29_25d_contracts` — Composable Runaway-Safe Thermal Contracts for 2.5D Multi-Vendor Chiplets

**Date:** 2026-12-23  
**Status:** Pre-registered before running `contracts_gate.py`.

## Objective
Certify thermal-runaway safety for multi-vendor 2.5D interposer + shared-lid chiplet packages **without vendors revealing private internal power or leakage maps**, using fixed `4x4` coarse-zone total-power contracts, **100% local vendor certificates**, and a **full-transcript power-map reconstruction privacy audit**.

## Protocol & Message Table
The package integrator owns the public passive package (100 um Si interposer, 100 um chiplet/mold layer, 50 um TIM, 0.5–2.0 mm Cu lid, top cold-plate HTC, bottom PCB HTC) and its linear tile-to-tile transfer matrix $R \ge 0$.

| Round / Step | Sender -> Receiver | Quantity Disclosed | Resolution | Rounds |
|---|---|---|---|---|
| Setup | Integrator -> Vendor $v$ | Own-die self-transfer matrix $R_{vv}$ (public package geometry) | $n_v \times n_v$ | 1 |
| Iteration $k$ | Integrator -> Vendor $v$ | Neighbor heating upper bound $\Delta T_{\text{nb}, v}^{(k)}$ | $n_v$ | $\le 20$ |
| Iteration $k$ | Vendor $v$ -> Integrator | Local certified flag + `4x4` coarse zone total-power upper bounds $P_{v, z}^{(k)}$ | **16 scalars (`4x4`)** | $\le 20$ |
| Integrator update | Integrator (local) | $\Delta T_{\text{nb}, v}^{(k+1)}[i] = \sum_{u \ne v} \sum_{z=1}^{16} \bigl(\max_{j \in z} R_{vu}[i, j]\bigr) P_{u, z}^{(k)}$ | — | $\le 20$ |

- **Local Certificate (Soundness):** At convergence ($\Delta T_{\text{nb}}^{(k+1)} \le \Delta T_{\text{nb}}^{(k)}$ with outward rounding slack), each vendor $v$ locally verifies an outward-rounded Tarski upper solution $U_v \le T_{\text{cap}}$ on its own die given $\Delta T_{\text{nb}, v}$, and emits $P_{v, z}$ with outward rounding margin. Because $R_{vu} \ge 0$ and $\max_{j \in z} R_{vu}[i, j] \ge R_{vu}[i, j]$, the pasted vector $U = (U_0, \dots, U_{V-1})$ is guaranteed to satisfy $U \ge T_{\text{amb}} + R (P_{\text{dyn}} + s L(U))$ componentwise. An independent full-package audit also checks this inequality on every certified point.
- **No runaway side:** Any scale not certified safe is reported as `"not_certified"` (never `"unsafe"`).
- **Scope:** Linear package conduction ($k = k_0$); extending the 2.5D contract to nonlinear $k(T)$ is left to future work.

## Unseen Benchmark Matrices (Fresh Seed `7777`, Fixed Before Run)
- **B1 Matrix (20 Unseen Synthetic 2.5D Packages, `seed = 7777`):**
  3–8 chiplets (`8x8` tiles each, `1 mm` pitch), gaps `1–3 mm`, Cu lid `0.5–2.0 mm`, top HTC `2500–5000 W/(m^2 K)`, PCB HTC `200 W/(m^2 K)`, `T_amb = 318.15 K`, `14–28 W` per chiplet with `{facing, corner, random}` hotspots. Fixed **`4x4` zones** per chiplet (compared against `1x1` baseline and `isolated` no-neighbor baseline).
- **B2 Matrix (4 Unseen Routed-Chiplet 2.5D Packages, `16x16` chiplets):**
  Real routed ASAP7 power maps (`TPU W1` and `Ibex default`, scaled to `12–20 W` per `8x8 mm` chiplet) arranged in 4 multi-vendor 2.5D packages (`2x2` mixed TPU+Ibex at `1 mm` and `2 mm` gaps, `0.5 mm` and `2.0 mm` Cu lids). Fixed **`4x4` zones** per `16x16` chiplet (`4x4`-tile zones, 16 numbers per vendor).
- **B3 Matrix (Full-Transcript Privacy Attack on Routed `16x16` Chiplets):**
  An adversary observes the **entire multi-round transcript** of `4x4` zone total powers $\{P_{v, z}^{(k)}\}_{k=1}^{K}$ across all contract iterations (at `s = 0.5 * s_contract` and `s = s_contract`) for both `TPU W1` and `Ibex default` (`256` private tiles each), plus knows the exact public package geometry $R$. Using optimal regularized NNLS on the full transcript, measure relative L2 reconstruction error, peak-tile magnitude error, and peak-tile distance, compared against the **public-info uniform baseline** (guessing uniform power from the known total chiplet power).

## Pre-Registered Pass Bars
- **B1 (20 Unseen 2.5D Packages, Fixed `4x4` Zones):**
  - Median `s_contract / s_full_hi >= 85%` and **min `>= 75%`** (any uncertified package counts as `0%`).
  - **Zero** unsafe passes (`0/20` with `s_contract > s_full_hi`, and `20/20` pass both local and independent full-package outward-rounded audit).
  - Ignoring neighbors overstates margin by `>= 20%` (`s_iso / s_full >= 1.20`) on `>= 16/20` (`80%`) of packages.
  - `4x4` beats `1x1` baseline on median kept margin (`median_4x4 > median_1x1 + 10 pp`).
- **B2 (4 Routed-Chiplet `16x16` 2.5D Packages, Fixed `4x4` Zones):**
  - `4/4` pass local + independent full-package audit (`0/4` unsafe), median `s_contract / s_full_hi >= 85%`, min `>= 75%`.
- **B3 (Full-Transcript Privacy Audit on Routed `16x16` Chiplets):**
  - Report full-transcript NNLS L2 error, peak error, and peak distance vs. public-info uniform baseline on both `TPU W1` and `Ibex default`; require `4x4` full-transcript L2 error **`>= 20%`** on both designs (`>= 50%` on Ibex).

Overall verdict is **PASS** iff `B1 and B2 and B3`.
