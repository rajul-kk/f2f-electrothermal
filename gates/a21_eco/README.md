# Routed-Slack Thermal-Runaway ECO (`o3dt eco`)

## Scope
Evaluates a post-route thermal-runaway ECO engine (`o3dt/eco.py`) using **real routed cells and OpenSTA slacks from `hvt-gate`** (`100 ps` guard; `10,745` eligible cells on Ibex, `10,724` on TPU) across:
- **18 scenarios:** Ibex and TPU at `300`, `358.15`, and `398.15 K` across workloads, capped at `10%` of eligible cells
- **Standard EDA I/O:** Liberty `.lib` per-state `leakage_power` parser verified against real ASAP7 `_SRAM` high-Vt Liberty files + OpenROAD `replace_cell` TCL ECO emitter (`;#` valid TCL comments).

## Registered Pass / Fail Bars
- **B1 (Zero-WNS Guard & Certified Signoff):** All 18 scenarios have `100%` Tarski certification and respect the `100 ps` slack guard (zero WNS regression is inferred from the `100 ps` guard and `hvt-gate` re-timing, not from re-timing the emitted ECO directly).
- **B2 (`z * dL` vs baselines):** Improves certified `s*` over `base` and `slack_only` on all scenarios, and achieves `>= +2.0%` median `s*` advantage over `T_nom * dL`.
- **B3 (Standard EDA I/O):** Liberty `.lib` per-state `leakage_power` parser exactness and emitted OpenROAD TCL ECO matches exact swap count.

## Result (`record/2026-12-21_gate_v2/result.json`)
- **Overall verdict: `FAIL`** (`B1 PASS`, `B2 FAIL`, `B3 PASS`).
- **Clean negative / regime finding on real routed cells:** Capped at `10%` of eligible cells, `z * dL` improves certified `s*` by **`+4.4% to +10.8%`** over baseline and **`+3.6% to +8.3%`** over `slack_only`, but adds **`0.00%` median (`+0.07%` max)** over `T_nom * dL`. On nearly isothermal dies, temperature-weighted leakage ranking is already near-optimal.
