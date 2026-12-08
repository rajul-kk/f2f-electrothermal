# M2i v1: M2g's timing gain survives program power, temperature, IR drop and the SS corner (measurement, no bar)

Runs 1 Dec 2026, local, under heavy slots: `gates/m2/m2i/runs/run_tt_both.sh` (TT, log `gates/m2/m2i/m2i-g4c-tt.log`)
and `run_ss_both.sh` (SS, log `m2i-g4c-ss.log`), both rc 0. Design [draft.md](../../m2i/draft.md); code and how to
rerun in the [M2i README](../../m2i/README.md). Every number below is from [result.json](result.json), built from the
four run summaries (`gates/m2/m2i/runs/g4c_{g1b,m2g}_{tt,ss}/summary.json`, sha256 in result.json; runs stay local).

## Verdict

M2g stays about 152 ps faster than G1b at its own temperature, does not run hotter, and keeps a larger gain at
the SS corner. No bar was set (measurement, draft "Status"); M2m's trigger (M2g slower than G1b at temperature) did
not fire.

| Measure | G1b | M2g | M2g - G1b |
|---|---|---|---|
| TT period at 25 C, upper derate 1.10 (anchor; must equal M2a / M2g records) | 1725.61 ps | 1574.53 ps | -151.08 ps |
| TT period at the fixed point, worst window (md5sum/w000) | 1760.73 ps | 1608.08 ps | -152.65 ps |
| TT period at the fixed point, all 16 windows | | | -151.71 to -152.65 ps |
| SS period, stock libraries (100 C, 0.63 V) | 2605.09 ps | 2363.55 ps | -241.54 ps |
| SS period, rebased to 25 C | 2474.00 ps | 2246.19 ps | -227.81 ps |
| SS period at the TT fixed point's temperatures, worst window (md5sum/w000) | 2511.92 ps | 2282.84 ps | -229.08 ps |

## Fixed point (TT, worst window md5sum/w000, 300 K ambient)

| Measure | G1b | M2g |
|---|---|---|
| Bottom-tier peak temperature | 317.65 K | 317.69 K |
| Upper-tier peak temperature | 315.04 K | 314.93 K |
| Bottom-tier worst IR drop (VDD + VSS) | 6.64 mV | 5.64 mV |
| Upper-tier worst IR drop | 1.51 mV | 1.39 mV |
| Tier power, bottom / upper (G3) | 3.83 / 2.37 mW | 4.02 / 2.14 mW |
| Runaway margin s_crit (stack / bottom / upper) | 558 / 902 / 1265 | 583 / 1032 / 1174 |

Across the 16 windows, M2g's bottom-tier peak differs from G1b's by -0.06 to +0.08 K. All windows converged in 3
iterations, inside the derate grid; controls C0, C1, C5 passed on every window.

## What it means

Moving the busy partition to the bottom tier (far from the heat sink) costs nothing thermally at these powers: the
whole die draws about 6 mW, so both tiers sit 15-18 K above ambient and heat adds 29-35 ps to both layouts' periods.
The gain grows at SS (229-242 ps vs 151-153 ps; about 9% of the period at both corners), so the M2 story holds at
the signoff corner too.

## What it does not show

- **Low power only.** The G3 programs draw about 6 mW; at the tens of watts a real 3D processor dissipates, the
  bottom tier's distance from the sink could matter. Not tested here (M2m's question).
- **SS temperature scaling is a proxy.** The stock ASAP7 SS libraries exist only at 100 C / 0.63 V; the "rebased"
  rows scale them by G4c's TT temperature slope, df(T)/df(100 C). The 100 C row uses the libraries as shipped.
- One placement per layout (M2h showed a second seed moves M2g by 2 ps); one ambient (300 K); the derate model is
  G4c's.

## Validity (all pass)

- G3 on M2g's netlist (`runs/g3_m2g_b`, completed with `--resume`): 16/16 windows, program results equal G81b's,
  annotation and map conservation within G3's limits (`power/check.json` ok).
- Both 25 C anchors reproduced to 0.00 ps (tolerance 0.01 ps), at TT and again in the SS runs.
- G4c controls C0, C1, C5 on every unit; all fixed points converged, none out of grid.

## Run notes

The first G3 attempt (`runs/g3_m2g`) stopped at its wall-clock limit twice (rc 124; the laptop likely slept); the
`--resume` mode checks every finished unit's hashes and redoes only the missing ones. Total wall time: G3 resume
about 20 min, TT about 115 min for both layouts, SS about 25 min.
