# n3d probe, Kaggle run n3d-v1-r2 (4 Dec 2026)

**Result: Pin-3D's 3D clock tree (`ord-cts-3d`, default `cts_params.env`) makes Ibex's final timing much worse
than the default clock tree from the same placement: WNS -155.72 ps against -21.47 ps on the same S2 build, with
450 clock-tree cells against 114.** The S2 build on its own costs 10.54 ps of WNS against S1. Arm a (S1, default)
reproduces G1b r1 exactly, so the comparison is anchored. No bar (probe).

## Arms (all from G1b r1's placement, one Kaggle CPU session; `steps.log`)

| Arm | Build | Clock tree | WNS ps | TNS ps | period_min ps | Power W | DRC markers | Bond vias | Cross-tier nets | Area um^2 | Clock-tree cells |
|---|---|---|---|---|---|---|---|---|---|---|---|
| a | S1 `305d3ba2` | default | -10.93 | -162.89 | 1210.93 | 0.0213 | 99 | 399 | 638 | 2,521.87 | 114 |
| b | S2 `c3dc7342` | default | -21.47 | -711.22 | 1221.47 | 0.0213 | 80 | 402 | 638 | 2,521.87 | 114 |
| c | S2 `c3dc7342` | 3D (`ord-cts-3d`) | -155.72 | -11,424.15 | 1355.72 | 0.0217 | 74 | 399 | 623 | 2,631.00 | 450 |

Source: `summary.json` (`gates/m2/n3d/summarize.py` on the download). G1b r1: WNS -10.93 ps, TNS -162.89 ps, 99
markers, 399 bond vias, 638 cross-tier nets, area 2,521.87344 um^2 (`gates/g1/README.md`, row ibex), equal to arm a.

| Comparison | Change |
|---|---|
| b vs a (the build) | WNS -10.54 ps, TNS -548 ps, DRC 99 -> 80, bond vias +3 |
| c vs b (the clock tree) | WNS -134.25 ps, period +11.0%, clock-tree cells 114 -> 450, area +4.3%, power +1.9%, DRC 80 -> 74, cross-tier nets -15 |

Wall times: S2 build plus check before the arms; arm b 5,874 s, arm c 813 s (3D CTS) + 5,808 s (route), arm a
6,563 s; peak machine memory 25,473 MiB (`steps.log`).

## Caveats

- One run, one design, the 3D clock tree at its shipped defaults; its optional buffer-insertion path stays off
  (`cts_3d.tcl:1052`, scripts missing from Pin-3D's repository). Tuned parameters might do better.
- Clock skew and clock power are not reported by the flow; the 3D tree's own reports are in the archive
  (`runs/n3d-v1-r2/flow_results.tgz`, `objects/.../3dcts`), not read here.
- Timing is the flow's FF signoff, not G4c's TT state runner.
