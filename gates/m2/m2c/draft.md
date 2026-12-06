# M2c pitch: does an MIV-scale cut pitch clear G1b's inter-tier DRC?

Draft, 28 November 2026. Step M2c of `gates/m2/draft.md`, pitch-only variant (that draft's "M2c sourcing" and "A19
read" sections hold the sources and file:line evidence used here).

## Question

G1b's Ibex layout ends detailed routing with 99 DRC markers, every one `hb_layer` "Cut Spacing", on 399 inter-tier
vias (`gates/g1b/record/v1/result.json`, `drc_by_layer_and_rule`), the same in all three byte-identical replicates
(`gates/g1b/README.md` row "DRC markers": 99, spread 0). The kit's inter-tier cut is a hybrid bond: 0.032 um square at
1.0 um pitch. A monolithic inter-tier via sits at tens of nm pitch (25 nm diameter at 7 nm, ISLPED 2015 Table IV).
Does the flow, given an MIV-scale cut pitch and nothing else, finish with those markers gone, and what does it do
to timing and wiring?

## The change (one, in the LEF the flow reads)

G1b's run (`gates/g1/run_g1.sh`: gcd, then Ibex; runner `run_m2c.sh`) with the three spacing rules of the cut in the generated tech LEF
`platforms/asap7_3D/lef/asap7_tech_1x_2A6M7M_add.lef` (written by `add_layers.py --view direct`, from the kit's
`asap7_tech_1x_2A6M7M.lef`) set from 1.0 um pitch to 0.064 um:

| Rule (kit LEF line) | G1b | M2c |
|---|---|---|
| `LAYER hb_layer` `SPACING` (474-479) | 0.968 | 0.032 |
| `VIARULE hb_layerArray-0` `SPACING x BY y` (914-922) | 1.0 BY 1.0 | 0.064 BY 0.064 |
| `SPACING` `SAMENET hb_layer hb_layer` (979) | 0.968 | 0.032 |

Why 0.064: it is one M7 track (`make_tracks.2A6M7M.tcl`: M7 at 0.064 um both ways; M6_m 0.048 / 0.064), the finest
pitch the cut's landing metals give it, and spacing = width (0.032) is the kit's own rule for its 1-to-1 cuts V1 and
V2. The cut stays 0.032 um square and 63 ohm (`setRC_2A6M7M.tcl:20`), close to the cited MIV (25 nm, 64 ohm); its
capacitance stays unset, as in G1b.

Not changed, on purpose: `HB_LAYER_SPACING_UM` (config.mk:132), which sets TritonPart's cut budget. On G1b the budget
does not bind on Ibex (all 11 sweep candidates feasible, cuts 329-574 against 2205; selection: feasible, then lowest cut), so
leaving it keeps the partition byte-identical by construction, and the partition check becomes a strict control.
Not changed: layer order (still mirrored face to face), upper-tier Liberty (unscaled, as G1b), the power grid (it
stops at M6/M6_m on each tier and never uses the cut).

## Bar (set by delegated review, not by the owner)

Delegation (LOCAL, 28 Nov 2026, about 18:00, owner away 3 h): "continue working on the f2f project and ask for bars
with [the two reviewers] to decide". Each reviewer got this draft, G1b's record and the noise floor in its own brief, without
the other's answer or my prediction (`gate` step 4). Both proposed the same bar:

    PASS if the run is valid and Ibex's final DRC marker count is 0 (every rule and layer); FAIL otherwise.

Reason (both): the question is whether all 99 markers go; a partial drop would weaken it, and a zero total stops cut
markers being traded for metal ones. Timing and wiring are reported, not barred: the gate tests spacing clearance,
not timing closure. gcd (G1b: 72 markers, all `hb_layer` Cut Spacing) runs first, as in G1b, and is reported only.

## What it measures

From the run's own `final_summary.txt` and route log, as G1's evaluator reads them (`gates/g1/evaluate.py`): DRC
markers total and by layer and rule, routed wirelength, inter-tier via count, setup WNS/TNS and failing endpoints,
total power; plus the cross-tier net breakdown. Compared with G1b's (pinned record, three identical replicates).

## Validity (INVALID, not FAIL)

- The flow does not finish, or any G1 control fails (seals, script and sidecar hashes, thread count, RCX "verified
  ... routing_layers=15", archive marker).
- The LEF patch is not exactly the three lines above: the runner checks the generated LEF's hash before (S8's
  `81f54ec5...`) and after (`1c3f63be...`) and records the `diff`; the evaluator checks all three records. The LEF
  the flow loads is the one config.mk names (config hash pinned to S8's); each case's `5_1_grt.log` and `6_report.log` must show it
  loaded (`[INFO ODB-0227] LEF file: /tmp/rs/pin3d/platforms/asap7_3D/lef/asap7_tech_1x_2A6M7M_add.lef`).
- For gcd and Ibex: the pre-partition netlist, TritonPart's `partition.result.tcl` (which holds the cut budget) or
  the final `partition.txt` differs from G1b's (hashes from `flow_results.tgz`).
- Ibex has fewer inter-tier vias than its own final nets joining both tiers (Upper_Bottom + Upper_Bottom_IO; G1b's
  final netlist 374 + 1: a zero-DRC result with fewer vias than crossing nets is not a pass; this is an aggregate
  floor, not a per-net connectivity check, since one net could lose its via while another gains one), or any split-topology line in
  `5_2_route.log` / `6_report.log` is missing, checks no nets, has valid + equivalent != total, or reports a
  violation. The patched LEF's own bytes are sealed in the record and hashed by the evaluator.
- The summary, route log and DRC report disagree on the marker count (G1's checks): INVALID; counted markers: FAIL.
- One replacement run (`m2c-v1-r1-a2`) is allowed for an INVALID run only.

## Cost

One Kaggle CPU session: G1b's gcd took 360-571 s and Ibex 5,311-9,062 s, setup 715-883 s (G1b record
`step_wall_s`), so 2-3 h. No GPU.

## Dry data and noise floor

G1b r1-r3 (`gates/g1b/record/v1`): 99 / 99 / 99 Ibex DRC markers, byte-identical final ODB/DEF/V: zero observed
spread at the reported precision, not a proof of determinism. The bar can fail on this data: G1b's 99 fails it.
Before registering, the evaluator's controls ran on G1b r1's download (scratchpad check): partition hashes equal,
split-topology lines all `violated=0`, and only the three M2c record files missing, as expected for a G1b run.

## Interpretation limits

- Fewer markers under relaxed rules can come from the same geometry becoming legal, not from new routing; the
  report says whether the final ODB/DEF equal G1b's and gives the wirelength and via deltas.
- This tests a 64 nm cut pitch on the existing face-to-face stack; it does not validate an MIV process, its
  capacitance or a face-to-back layer order.

## Lints checked

| Lint | What the design does |
|---|---|
| A19 | Every reader of the cut rules and of the pitch read first (`gates/m2/draft.md` A19 table): DRT (LEF rules), TritonPart budget (config, left unchanged), PDN (does not use the cut), `final_util.tcl` (counts `hb_layer_<n>` vias by name, kept) |
| A29 | No flag; one input change |
| A30 | The LEF is read from floorplan on; the patch goes in after `add_layers.py` writes it and before any flow stage |
| A32 | The patched file is the generated `_add` LEF the run reads, not the kit's |
| A10 | Cost from G1b's measured `step_wall_s` (r1-r3) |
| A25 | Every G1b number above cites its record |
| A4 | Same design, same partition (checked), same tools; only the LEF differs |

## Open

- My prediction is written down (scratch note, 18:40) and goes into the registration.
