# M2a dry probe: a slower upper tier and inter-tier net RC on the F2F Ibex (no bars)

Run 27 Nov 2026, `gates/m2/dry/derate_probe.py` (heavy slot, 7 containers, 15.5-16.8 s and 0.56-0.63 GiB each),
on G4c's verified v3 stage with vectorless activity, through G4c's state runner unchanged (`gates/g4c/sta_ir.py`).
All numbers: [probe.json](probe.json). Control: the underated state reproduces G4c's TT reference exactly
(`period_min` 1574.83 ps, WNS -374.8321 ps, TNS -449279.9062 ps; `control_matches_g4c_ref: true`).

## Slower upper tier (cell delay and timing checks of upper-tier cells derated, both edges)

| Upper-cell derate | `period_min` (ps) | change | WNS change (ps) |
|---|---:|---:|---:|
| 1.00 | 1574.83 | 0 | 0 |
| 1.05 | 1650.22 | +4.79% | -75.39 |
| 1.10 | 1725.61 | +9.57% | -150.78 |
| 1.15 | 1801.00 | +14.36% | -226.17 |

The period grows by 0.957x the slowdown at every step: the critical path runs almost wholly through upper-tier cells
on this layout, so a slow top tier costs nearly its full factor. That is close to the 7 / 12 / 18% timing violation
Samal et al. (ISLPED 2016) report for 5 / 10 / 15% slower top-tier devices in timing-closed M3D designs (commercial
tools, 14 nm; literature, not rerun). G4c's pre-flight saw 1724.01 ps at 1.10 (`gates/g4c/record/2026-11-25_preflight/p10.log`);
it derated cell delays only (`p10.tcl`), and the 1.6 ps difference is the upper-tier flops' derated setup checks.

## Inter-tier nets (net-delay derate on cross-tier nets)

The same factor also scales `hb_layer` resistance, but only in the static IR step (`sta_ir.py` `IR_BODY`, after
the SPEF is read), which this probe does not report; the timing below is the net-delay derate alone.

| Factor | `period_min` (ps) | change | WNS change (ps) |
|---|---:|---:|---:|
| 0.5 | 1574.32 | -0.03% | +0.51 |
| 2 | 1577.03 | +0.14% | -2.20 |
| 10 | 1657.63 | +5.26% | -82.79 |

Halving or doubling the cross-tier nets' delay moves timing by at most 2.2 ps; at 10x it costs 5.3%. The factor
scales the whole delay of the 386 nets G4c's runner does not place wholly on one tier (`NETTIERS` in each state's
log: nets joining both tiers, plus any net with no tier cell), wire on both tiers plus the via, so it is an upper
bound on what via RC alone can do, not a model of a monolithic inter-tier via. Total power is unchanged in every
state (16.841 mW, vectorless), as expected for a timing derate.

## What this says for M2

- A slower top tier matters at once and almost linearly; M2b (does a re-partition with a derated upper Liberty
  recover slack) is the step that can change this.
- Inter-tier via RC is a second-order timing effect on this design unless it grows tenfold; M2c (MIV geometry) is
  a routing-pitch and thermal-stack question first.
- Not done here: IR drop under the same factors (the runner computes it, the probe does not report it), any re-route,
  any thermal change.
