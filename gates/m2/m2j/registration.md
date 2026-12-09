# M2j arm A: is M2g's layout's bond layer DRC-clean at a 0.200 um hybrid-bond pitch?

Protocol dated 1 December 2026. Design [draft.md](draft.md) (the pitch search, how the flow models pitch, the 1.0 um
diagnosis, arm B). The pitches and the bar are the owner's: decisions 17 and 18 in `goals.md` (1 Dec: "Both: 0.2 um
and 1.0 um"; "Bond layer only (Recommended)"). This registration covers arm A only; arm B (1.0 um, a layout fix) is
registered separately after its trials on M2g.

## Question

M2g's layout ends with 342 DRC markers, 333 of them `hb_layer` Cut Spacing at the flow's default 1.0 um bond pitch
([M2g record](../../record/2026-11-30_m2g_v1/README.md); route log's final table). M2c cleared G1b's 99 bond markers
only at 0.064 um, finer than any fabricated bond. At 0.200 um, the finest W2W pitch with measured daisy chains (Van
Huylenbroeck et al., ECTC 2026, DOI 10.1109/ECTC51846.2026.00185), is M2g's bond layer clean?

## The change

`run_m2j.sh` is M2g's flow (`run_m2g.sh`: TritonPart's own partition, upper FF libraries scaled 1.10, inverted tier
orientation, seed 1) with one flow change: M2c's tech-LEF patch mechanism sets the three `hb_layer` spacing rules:

| Rule (line) | M2g (1.0 um) | Arm A (0.200 um) |
|---|---|---|
| `LAYER hb_layer` `SPACING` (476) | 0.968 | 0.168 |
| `VIARULE hb_layerArray-0` `SPACING` (1022) | 1.0 BY 1.0 | 0.2 BY 0.2 |
| `SAMENET hb_layer hb_layer` (1080) | 0.968 | 0.168 |

LEF sha256 before `81f54ec5...` (S8's pin), after `ad8c541d2549c36e5f85aaa4b1f9ae29c675b39ab1c9631a580f1f951693310e`
(reproduced locally from `gates/g2/scratch/asap7_tech_1x_2A6M7M_add.lef`, `test_m2j.py`). `HB_LAYER_SPACING_UM` stays
0.968 in `config.mk`, so TritonPart's partition is byte-identical to M2g's; only routing sees the new pitch.

## Fixed bar

    PASS iff the run is valid and the final Ibex layout has 0 hb_layer DRC markers; else FAIL

Counted from `5_route_drc.rpt` (marker's last-line layer). Reported, not barred: markers on other layers by rule
(`all_markers_zero` is computed side by side), TT 25 C period at df_up 1.10 and 1.00 with recovery against M2a and
the difference from M2g, bond via count.

## Seen before registration

M2g: 342 markers, 333 `hb_layer` (290 in one 10 x 10 um patch), 9 others, 410 bond vias; period 1574.53 ps, recovery
1.002. M2c (G1b's layout, 0.064 um): 99 -> 0 markers of any kind. A nearest-free-site assignment of M2g's 410 vias at
0.200 um finds no 5 x 5 um bin over capacity and moves no via more than 0.20 um (draft.md, "Arm B feasibility"). Not
seen: any run at 0.200 um.

## Validity (INVALID, not FAIL)

As `evaluate.py`'s docstring: every M2g control (sealed download, S8 config, scaled upper libraries, split
pass-through, partition equal to M2g's, orientation patch, inverted tier counts); the LEF before/after hashes, diff and
patched bytes; `5_1_grt.log` and `6_report.log` showing the patched LEF loaded; S8 RCX rules verified; bond vias >=
cross-tier nets > 0; the G1b anchors re-measured equal to 1574.83 and 1725.61 ps; and the DRC evidence agreeing:
`5_route_drc.rpt` present (empty when 0), made only of complete markers, its count equal to `final_route_drc.tsv`'s
(exactly `ibex<TAB>n`), `final_summary.txt`'s and the route log's last count, its rule histogram equal to the route
log's final `Viol/Layer` table, and its `hb_layer` count equal to that table's bond-layer column. All failures are
reported together once the download controls pass (L127).

## Prediction (mine, before the run)

PASS, 0 `hb_layer` markers, and few or no others. At 0.200 um each 5 x 5 um bin has 625 sites against at most 36
vias, and M2c's 0.064 um run left no marker of any kind. Period within tens of ps of M2g's 1574.53 ps (the partition
and placement are M2g's; routing changes only near the bond vias).

## Run plan

One Kaggle CPU session, private notebook `open3d-m2j-a-v1-r1`:

    python -B gates/m2/m2j/make_notebook.py gates/m2/m2j/runs/kernels m2j-a-v1-r1
    (kaggle kernels push -p gates/m2/m2j/runs/kernels/open3d-m2j-a-v1-r1, WSL CLI as M2h)
    PYTHONPATH=gates/g5/runs/otsnap python -B gates/m2/m2j/evaluate.py gates/m2/m2j/runs/m2j-a-v1-r1 gates/m2/m2j/runs/eval-v1

Cost: about 7,400-8,800 s of flow (M2g 7,442 s) plus setup; no GPU. One attempt; an INVALID download may be replaced
once (`-a2`). A valid FAIL is not re-run.

## Pins (SHA-256 of the committed LF bytes)

| File | SHA-256 |
|---|---|
| `run_m2j.sh` | ebd9a6dc1023af24ac707088753bb928b8f1a4a2f75cc054e35118c598ea1ca6 |
| `evaluate.py` | 97ead98db624af15999a457ea617ec86f6873e2bf96200131b62c890844d8a7a |
| `test_m2j.py` | 7dc9104f1a17658c34a173a18e4f438ffb18f028614b196952d98fbe2c5ae9a8 |
| `make_notebook.py` | 17337625bdb2be864f75a68177b4502c0efc8db55018a968bee8c7b1082ac7bc |
| M2g `evaluate.py` (imported, and its chain as M2g's registration) | d831fc33e94db48a4cd055c7f6e625d55ac440569c2fd9e2467b715cc1f22aaa |
| M2c `evaluate.py` (LEF check constants) | ea3440799cfe31c69f0282c517a66855a351343f3f5089ba5f67d15dc2a02565 |
