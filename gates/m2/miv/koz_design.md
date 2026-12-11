# MIV keep-out: what the literature reserves, what Pin-3D does, and a blockage design (decision 26; design only)

4 Dec 2026. Parameters and sources: `docs/m3d-params.md`.

## Summary

| Question | Answer | Source |
|---|---|---|
| Is the MIV keep-out a stress zone like a TSV's? | The source derives it from leakage only (stress is not studied): the MIV, its liner and the thin top substrate form a MOS capacitor ("MIS structure ... works like a MOS capacitor"), so a high MIV voltage can invert nearby silicon and raise transistor leakage | Vemuri & Tida, ISQED 2023, Sec. III |
| How big? | 50-500 nm over the simulated cases, defined where a nearby transistor's leakage stays under 10x its no-MIV value; 100 nm in one example (H_sub 100 nm, n_sub 1e17, n_src 1e19 cm^-3), used here as a design assumption | same, Sec. V and Table III, pp. 6-7 |
| Is one M1 pitch enough? | Not always: at d_sep = 50 nm leakage rises up to 68,668x in one doping case | same, Table II, p. 6 |
| How do physical-design flows reserve MIV area? | an obstruction (OBS) on the MIV layer over the whole boundary of every top-tier cell, so MIVs land only in white space | Ku, Chang & Lim, Compact-2D, TCAD 2020, Sec. on 3-D LEF, p. 6, and Fig. 13 caption |
| What does Pin-3D do? | nothing MIV-specific: its asap7_3D platform is face-to-face hybrid bonding. In the OpenROAD view the Ibex run used (`asap7_tech_1x_2A6M7M_add.lef`, made from the unsuffixed LEF), one 32 nm `hb_layer` cut (3 ohm, spacing 0.968 um) joins the bottom M7 to the upper M6_m, never in a device layer, so no keep-out exists. (The 1.0 um `HB_layer` pads and 1.5 ohm `VHB` cuts belong to the separate `OBS_TECH_LEF` view, `asap7_tech_1x_7MHBT7M.lef`.) | TaiWei-Pin-3D 51a19d6, `platforms/asap7_3D/lef/asap7_tech_1x_2A6M7M.lef` (`hb_layer`), `config.mk:17,37`; the run's `_add.lef`; run record `gates/m2/n3d/record/2026-12-03_n3d-v1-r1/asap7_3D_config.mk` |

## Area cost for Ibex (the number that decides whether it matters)

Each MIV with keep-out k reserves a square of side (d + 2k), d = 50 nm. G1b r1 Ibex, arm a: 375 nets with endpoints on both tiers (374 upper-bottom and 1 upper-bottom-I/O of the 638 cross-tier nets; the other 263 are single-tier I/O nets; `gates/m2/n3d/record/2026-12-03_n3d-v1-r1/cross_tier_nets.summary.rpt`);
die 52.323 x 52.323 um = 2,737.7 um^2 (`gates/m2/n3d/record/2026-12-03_n3d-v1-r1/6_final_diearea.txt`, from arm a's `6_final.def`). One MIV per both-tier net (a lower bound:
multi-fanout nets may need more):

| Keep-out k | Reserved per MIV (um^2) | Total (um^2) | Share of the top-tier die area |
|---|---|---|---|
| 50 nm | 0.0225 | 8.4 | 0.31% |
| 100 nm (assumed) | 0.0625 | 23.4 | 0.86% |
| 200 nm | 0.2025 | 75.9 | 2.77% |
| 500 nm (worst in Table III) | 1.1025 | 413.4 | 15.1% |

So at the assumed 100 nm the keep-out reserves about 0.9% of the top tier as a gross area estimate (square
footprints summed); at Table III's worst case it is 15% of the tier and would change placement. Area alone
does not show the MIVs fit: that needs enough reachable, mutually legal sites after placement (step 3).
(`HBT_MAX_CORE_UTILIZATION` 0.8 caps hybrid-bond demand against candidate bond sites; it says nothing about free
standard-cell area.)

## Blockage design for Pin-3D's asap7_3D platform (not implemented)

1. **An MIV cut layer.** In a copy of the OpenROAD tech LEF the run uses (an M3D view beside
   `asap7_tech_1x_2A6M7M_add.lef`, written the way `dry/rs/add_layers.py` writes its views), replace `hb_layer` between
   bottom M7 and upper M6_m with one cut layer `MIV` (WIDTH 0.050, SPACING 0.050 for the 100 nm pitch) between the
   bottom tier's top metal and the upper tier's M1. The upper tier then stacks face-up on the bottom tier (front-to-back), which also changes
   the upper tier's metal order; that is the larger change and is out of this design's scope.
2. **The keep-out as geometry, not a spacing rule.** A spacing rule does not work in the pinned OpenROAD: DRT
   applies the layer's ordinary cut `SPACING` to cuts and cut obstructions alike, so 100 nm there also forces a
   150 nm pitch on aligned 50 nm cuts; the LEF per-`OBS` spacing field is discarded by the importer; and a macro's
   cut OBS that touches exactly one pin on the layer above can be read as pin geometry (pinned source:
   `FlexGC_main.cpp:2583-2602`, `lefin.cpp:449-460`, `io.cpp:2740-2769` at 305d3ba2; not re-read here). Instead keep
   the 50 nm cut-to-cut rule and, after upper-tier placement, write block-level `MIV` obstructions: each placed
   upper-tier cell's footprint grown by the keep-out (Compact-2D's footprint blockage, Figs. 7 and 13).
3. **White space for the MIVs.** Placement must leave room: lower the upper tier's target density by about the
   table's area (whether Pin-3D's scripts expose a per-tier density is not checked), then check after placement
   that enough reachable, mutually legal MIV sites exist for every cross-tier net, not only that the free area
   sums to N_MIV x (d + 2k)^2.
4. **Stage.** The cut layer at platform setup (the `add_layers.py` step); density at global placement; the grown
   obstructions after detailed placement, before routing.

What a test would check: the `MIV` layer keeps its 50 nm cut spacing; every placed upper-tier cell has an `MIV`
obstruction equal to its footprint grown by k; and on a routed design, no MIV cut rectangle comes within k of an
upper-tier cell footprint, corners included (from `6_final.def`).

## Open

- Front-to-back stacking in Pin-3D (step 1) is the real work; the keep-out itself is grown obstructions on top of it.
- Thermal model: the MIVs are 3.4e-4 of the die area at 375 MIVs, which as parallel copper columns raises the
  ILD's vertical k by up to 10% (17% if all 638 cross-tier nets took one) (`docs/m3d-params.md`); the keep-out itself reserves silicon area, not ILD.
