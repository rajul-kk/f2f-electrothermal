# M2e diagnosis: the slowdown sits in split buffers on inter-tier crossings

Dry study, 29 Nov 2026, no bars. Question: why is the M2e layout 151.04 ps slower than G1b with every cell at
nominal speed (`../../../record/2026-11-29_m2e_v1/README.md`)? Script [diag.py](../../diag.py) (test
[test_diag.py](../../test_diag.py)); output [diag.json](diag.json.gz).

## Method

Three finished Ibex layouts at derate 1.00, G4c's pinned OpenSTA runner and TT libs, vectorless: G1b (G4c's v3
stage), M2b v2 (same flow, G1b's partition) and M2e (the evaluators' own stages, re-hashed against their `.sha256`
listings). For every reg-to-reg endpoint's worst path within 20 ps of the layout's worst, each step of the data path
is split into cell arcs (by tier and by the flow step that made the cell, read from the instance name) and wire arcs
(crossing: driver and load cells on different tiers). Each state took about 20 s.

## Result (mean over the window's paths, ps)

| | G1b | M2b v2 | M2e |
|---|---:|---:|---:|
| `period_min` at derate 1.00 | 1574.83 | 1604.07 | 1725.87 |
| Paths in the window | 124 | 107 | 61 |
| Data path (launch flop output to capture pin) | 1450.21 | 1520.54 | 1641.64 |
| Cell delay, upper tier / bottom tier | 1385.21 / 0 | 638.16 / 840.87 | 506.60 / 1070.32 |
| Tier crossings per path | 0 | 4 | 10 |
| **Split-buffer cells per path, their delay** | 0, 0 | 6, 146.40 | **10, 214.31** |
| Wire delay on crossing nets | 0 | 6.01 | 12.74 |
| Wire delay, same-tier nets | 65.00 | 35.50 | 51.98 |
| Logic (not a buffer the flow added) | 1197.43 | 830.80 | 1190.43 |
| Placement / rebuffer / local-tree buffers | 149.45 / 7.65 / 21.48 | 57.78 / 442.41 / 0 | 72.38 / 46.27 / 34.14 |

`Split-buffer` cells are Pin-3D's `__SPLITBUF__SRC` / `__SPLITBUF__DST` pairs. Its `split_net` stage
(`scripts_openroad/split_net.tcl`, `split_net_stage.tcl`) puts one buffer pair on every crossing net whose sinks sit
on both tiers. Its `split_net.summary.rpt` shows every crossing net was split: 289 of 289 in M2e, 178 of 178 in G1b.
The final netlists hold the same numbers of SRC and DST cells.

## Reading

- **The move worked for the slow tier.** M2e's critical paths have about a third of their cell delay on the upper
  tier (506.60 ps against G1b's 1385.21), and the 1.10 derate costs M2e 71.52 ps (1725.87 to 1797.39 ps) against
  G1b's 150.78 ps.
- **The crossings cost more than that.** Each M2e critical path crosses tiers about 10 times. About half of
  these crossings go through a split-buffer pair (10 split cells per path, so 5 SRC-DST pairs, about 43 ps per
  pair, 214.31 ps per path). The rest are direct: in the worst path, for example, `_34871_` (upper) drives
  `_37275_` (bottom) with no split buffer. G1b's critical paths cross no tier at all. The crossing wires themselves
  add 12.74 ps, so the cut's RC (the via) is not the cost; the buffer stages are. Logic delay is the same as
  G1b's within 7 ps. Why some crossings carry no split pair (nets made or re-tiered after `split_net`) was not
  traced.
- The window is reg-to-reg worst paths per endpoint, 20 ps deep. Clock latency differences (launch arrival 251.61 /
  224.08 / 227.29 ps) and the capture side are not split here. A crossing's load on its driver shows in the driving
  cell's arc, not in the wire arc.

## What it implies for M2

| Next step | Effect on the measured cost | Verdict |
|---|---|---|
| M2c's 0.064 um cut pitch with M2e's partition | removes `hb_layer` spacing markers; leaves every split buffer | does not address the timing cost |
| Pin-3D's own `PIN3D_SPLIT_NET_FLOW=off` (pass-through `split_net` stage) with M2e's partition | removes the split buffers; the driver then sees both tiers' load directly | tests the mechanism directly; one flag |
| TritonPart with the critical cells fixed (`-fixed_file`, present in the pinned OpenROAD 305d3ba) | fewer crossings on critical paths, if TritonPart pulls their neighbours along | indirect; tier orientation and rebalancing risks |
