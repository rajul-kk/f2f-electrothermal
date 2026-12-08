# M2l: Per-net hybrid-bond via presence check

Checks `results/asap7_3D/ibex/openroad/6_final.def` and `6_final.v` directly inside a `flow_results.tgz` archive.
Components are tiered by master suffix (`_bottom` / `_upper`) and top-level `PINS` by port metal layer (`M1`-`M7` bottom; `M1_m`-`M6_m`, `M2_add`, `M3_add` upper). A net is cross-tier if it touches both tiers (cell pins or ports) and has a bond via if its `NETS` routing contains at least one `hb_layer` via (`hb_layer_0` in `asap7_tech_1x_2A6M7M_add.lef` or a DEF `VIAS` entry on `hb_layer`). Full section-count coverage and DEF/Verilog instance parity are verified before reporting.

Limit: this check verifies per-net `hb_layer` via presence only; route continuity from every bottom pin to every upper pin is not checked.

## Run

```text
python -B gates/m2/m2l/check_bonds.py <flow_results.tgz> <out_dir>
python -B -m pytest gates/m2/m2l -q
```

## Results

| Layout | Cross-tier nets | Has a bond via | No bond via | Bond vias total | On non-cross-tier nets | Output |
|---|---:|---:|---:|---:|---:|---|
| M2g (`gates/m2/m2g/runs/m2g-v1-r1/flow_results.tgz`) | 367 | 367 | 0 | 410 | 0 (0 nets) | [m2g/summary.json](out/m2g/summary.json), [m2g/nets.csv](out/m2g/nets.csv) |
| G1b (`gates/g1b/runs/g1-b-v1-r1/flow_results.tgz`) | 375 | 375 | 0 | 399 | 22 (11 nets) | [g1b/summary.json](out/g1b/summary.json), [g1b/nets.csv](out/g1b/nets.csv) |

In both layouts, 100% of true cross-tier nets have a bond via (matching `Upper_Bottom + Upper_Bottom_IO` in `final_summary.txt`; the flow's `Cross-Tier Nets (All)` of 630 on M2g and 638 on G1b includes 263 same-tier `Upper_IO`/`Bottom_IO` nets). On G1b, 11 bottom-tier nets detour onto upper metal using 2 `hb_layer_0` vias each.
