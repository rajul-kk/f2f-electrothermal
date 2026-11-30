# G2 dry v4: one-at-a-time material and boundary sensitivity (n16)

Status: `COMPLETE rc=0` ([status.txt](status.txt)). This is a report only (`"bars": null`). Draft: [../../draft.md](../../draft.md), lines 30–32 and 45.

v4 ran 14 cases on the n16 mesh with sublayer factor 1, each with all three solvers. That is 84 units (control and nominal source maps per case and solver), all `rc=0` ([run.log](run.log)). Every peak rise and difference below comes from [results/sensitivity.json](results/sensitivity.json) (`peak_rise_K`, `pairwise`, `sensitivity_vs_nominal`). This is material and boundary sensitivity; the mesh error is in dry v3's README.

## Peak rise (K above 300 K ambient)

| Case | Bottom: 3D-ICE / PACT / HotSpot | Upper: 3D-ICE / PACT / HotSpot | Δ from nominal, 3D-ICE (bottom / upper) | Largest pairwise peak gap (K) |
|---|---|---|---|---:|
| nominal | 59.189 / 58.860 / 59.189 | 52.065 / 51.670 / 52.065 | — | 0.395 |
| BEOL thickness ×0.5 | 57.957 / 57.620 / 57.957 | 52.071 / 51.680 / 52.071 | −1.232 / +0.006 | 0.391 |
| BEOL thickness ×2 | 61.648 / 61.320 / 61.648 | 52.052 / 51.660 / 52.052 | +2.459 / −0.013 | 0.392 |
| BEOL k = 1 W/(m·K) | 61.644 / 61.320 / 61.644 | 52.052 / 51.660 / 52.052 | +2.455 / −0.013 | 0.392 |
| BEOL k = 6 W/(m·K) | 57.546 / 57.210 / 57.546 | 52.073 / 51.680 / 52.073 | −1.643 / +0.008 | 0.393 |
| Interface R'' = 2.5 mm²·K/W | 64.085 / 63.760 / 64.085 | 52.038 / 51.650 / 52.038 | +4.896 / −0.027 | 0.388 |
| Silicon thickness ×0.5 | 57.681 / 57.310 / 57.681 | 50.604 / 50.210 / 50.604 | −1.508 / −1.461 | 0.394 |
| Silicon thickness ×2 | 62.259 / 61.970 / 62.259 | 55.079 / 54.670 / 55.079 | +3.070 / +3.014 | 0.409 |
| TIM R'' ×0.5 | 35.791 / 35.460 / 35.791 | 28.632 / 28.240 / 28.632 | −23.398 / −23.433 | 0.392 |
| TIM R'' ×2 | 104.483 / 104.120 / 104.483 | 97.427 / 97.000 / 97.427 | +45.294 / +45.362 | 0.427 |
| Lid 2 die widths | 61.046 / 60.770 / 61.046 | 53.844 / 53.510 / 53.844 | +1.857 / +1.779 | 0.334 |
| Lid 4 die widths | 58.251 / 57.910 / 58.251 | 51.213 / 50.800 / 51.213 | −0.938 / −0.852 | 0.413 |
| Cooler 0.25 K/W | 59.184 / 58.850 / 59.184 | 52.060 / 51.670 / 52.060 | −0.005 / −0.005 | 0.390 |
| Cooler 1 K/W | 59.200 / 58.870 / 59.200 | 52.075 / 51.680 / 52.075 | +0.011 / +0.010 | 0.395 |

The largest pairwise gap is always 3D-ICE–PACT or HotSpot–PACT on the upper die. 3D-ICE–HotSpot stays at or below 0.0005 K in every case (`pairwise`).

## Reading it

- **The nominal case reproduces dry v3's n16.** 3D-ICE peaks at 52.065 / 59.189 K and the 3D-ICE–PACT gap is 0.395 / 0.329 K (v3 `results/comparison.json` `mesh`, and the v3 README). The parameterised stack builder changed nothing at nominal (the A15 byte-identity test in `test_g2_dry_stack.py`).
- **TIM resistance dominates.** Halving or doubling it moves both dies by −23.4 and +45.3 K, roughly in proportion to the TIM share of the rise. That share was estimated by hand at 48.6 K in the dry v2 README (an estimate, not a solver output).
- **The films below the upper die move only the bottom die.** The bottom die changes by −1.6 to +4.9 K under BEOL thickness, BEOL k and interface R''; the upper die changes by at most 0.03 K. Heat from the upper die reaches the sink without crossing those films; heat from the bottom die must cross them. BEOL thickness ×2 and k = 1 act almost identically (+2.459 against +2.455 K), as two ways of doubling the same film resistance would.
- **The cooler barely matters at this power.** Halving or doubling the 0.5 K/W cooler moves peaks by −0.005 to +0.011 K. At 0.0213 W total, 0.5 K/W adds about 0.011 K (hand arithmetic). The boundary is not a lever here; it would be at higher power.
- **Silicon thickness and lid width are second-order** (−1.5 to +3.1 K, and −0.9 to +1.9 K).
- **The solver gap is insensitive to material and boundary choices.** It stays at 0.33–0.43 K in every case, against v3's mesh finding that it is mostly vertical discretization (it falls to 0.14–0.16 K at n16v2). This sweep therefore doesn't change the floor discussion for the bars.

## Cost

| Item | Value | Source |
|---|---|---|
| Units | 84, all rc=0 | [run.log](run.log) |
| Summed unit wall | 1,947 s | `results/*/*/*/receipt.json` `wall_s` |
| Largest unit | HotSpot at lid 4 widths: 115 s, 4.14 GiB | `results/lid_w_4/{control,nominal}/hotspot/receipt.json` |
| Its projection (L88, 1.5× node-linear) | 4.44 GiB | run.log `EXPECTED_COST lid_w_4/hotspot` |
| Slot | 4.8 GB claim; waited for RAM from 09:28, acquired at 09:52 | `slots.py`; context.md |

The 1.5× projection covered the largest unit: the measured 4.14 GiB is 1.40× the node-linear estimate.

## Open for the owner

- The material and package priors. TIM R'' is the parameter that matters: +45.3 K at ×2, about 9× the next largest effect (interface R'', +4.9 K).
- The G2 bars. The sweep shows the solver-agreement gap doesn't depend on these priors.
