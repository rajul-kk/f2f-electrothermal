# M2k: which signoff checks the Pin-3D flow reports (dry audit, 30 Nov 2026)

What a proper flow must check before a layout counts, and what the TaiWei-Pin-3D flow already reports for G1b
(`gates/g1b/runs/g1-b-v1-r1`) and M2g (`gates/m2/m2g/runs/m2g-v1-r1`). Read from each run's
`record/flow_reports/asap7_3D/ibex/openroad/6_finish.rpt`, `openroad_eval.json`, `5_route_drc.rpt` and
`record/flow_logs/.../5_2_route.log`; no tool was run.

| Check | Reported by | G1b | M2g | Gap |
|---|---|---|---|---|
| Setup, flow corner (FF libraries, `asap7_3D_config.mk`) | `6_finish.rpt` | 44 violations, WNS -10.93 ps | 0, worst slack +0.94 ps | none at FF |
| Setup with the slow tier, TT | G4c's state runner (the M2 bar) | 1725.61 ps | 1574.53 ps | none at TT |
| Setup, slow corner (SS) | nothing | - | - | **no SS libraries in the flow or the runner** |
| Hold, flow corner | `6_finish.rpt` `hold_violation_count` | 0 | 0 | FF only; no other corner |
| Max slew / capacitance / fanout | `6_finish.rpt` `report_check_types` | 0 / 0 / 0 | 0 / 0 / 0 | none |
| Electrical rules (ERC) | `openroad_eval.json` `finish__erc__violations` | - | 0 | what ERC covers here not read |
| Routing DRC | `5_route_drc.rpt` | 99 (all `hb_layer` cut spacing) | 342 (333 `hb_layer` cut spacing) | **M2h (cause), M2j (real pitch)** |
| Antenna | `5_2_route.log` ANT-0001/0002 | - | 0 pin, 0 net | **vacuous: the platform's tech and cell LEFs carry no ANTENNA data (0 matches in `asap7_tech_1x_2A6M7M.lef` and both `asap7sc7p5t_28_R_1x_220121a` LEFs, G2's staged copy of the platform)** |
| Connectivity across the bond (LVS-like) | nothing per net; M2c counted vias as a floor | - | 410 bond vias, 630 cross-tier nets | **no per-net check that each cross-tier net is joined** |
| Electromigration | nothing | - | - | **not checked** |
| IR drop | G4c (`sta_ir.py`) on G1b | yes | not run | **M2i** |
| Temperature, timing at temperature | G5 chain on G1b | yes | not run | **M2i** |
| Clock skew between dies | `4_cts*.rpt` (not read here) | - | - | read in M2i or a follow-up |

Owner, 30 Nov: SS corner folded into M2i; per-net bond connectivity is M2l; antenna and electromigration are out of
scope and stated as limits.

Gaps found: the SS corner, antenna (ASAP7 as shipped has no antenna rules, so this needs rules from
a paper or is stated as out of scope), the per-net bond connectivity check and electromigration. The DRC, IR and temperature gaps already have goals (M2h, M2i, M2j).
