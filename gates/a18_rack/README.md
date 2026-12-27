# a18 `rack-model-dry`: certified runaway stability and z-guided scheduling for liquid-cooled AI racks (dry, no bar; 20 Dec 2026)

**Question** (`ambitions.md` 18). Does the certified runaway margin `s*` and its left-Perron sensitivity `z` scale to
16-GPU and 72-GPU (NVL72-class) direct-to-chip liquid-cooled manifolds, and how much margin does `z`-guided job
placement recover under CDU pump-flow degradation?

**Answer: yes — `z`-guided placement raises certified `s*` by `+11.3%` to `+35.3%` over downstream-heavy placement and
`+27.1%` to `+150.4%` over the random-30 median as CDU flow drops from 100% to 35%.** Analytical 1-D series coolant
and cold-plate junction rise matches `build_rack_R` to `< 1e-12` (`test_rack_model.py`). Source:
`record/2026-12-20_dry_v1/rack_dry.json` (script `rack_model.py`, all brackets certified).

| Rack (45 °C inlet, 1,200 W / 400 W mix) | CDU flow | `z`-guided `s*` | vs. downstream-heavy | vs. random-30 median |
|---|---:|---:|---:|---:|
| `rack_16gpu` (4×4, 12.8 kW) | 100% / 70% / 50% / 35% | `2.241` / `1.039` / `0.431` / `0.136` | `+11.88%` / `+16.65%` / `+23.82%` / `+35.32%` | `+27.09%` / `+39.09%` / `+56.22%` / `+85.90%` |
| `rack_72gpu_nvl72` (18×4, 57.6 kW) | 100% / 70% / 50% / 35% | `1.780` / `0.844` / `0.356` / `0.114` | `+11.33%` / `+16.46%` / `+23.54%` / `+35.24%` | `+40.15%` / `+60.80%` / `+91.96%` / `+150.36%` |

Caveats: steady-state 1-D advection-convection manifold network with `h ~ flow^0.8` scaling and G92e ASAP7 leakage
temperature curve; no transient pump-trip thermal capacitance or facility-level chiller loop yet. Next: `rack-sched-gate`.
