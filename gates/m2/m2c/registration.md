# M2c pitch: does an MIV-scale cut pitch clear G1b's inter-tier DRC?

Protocol dated 28 November 2026. Design [draft.md](draft.md); sources and the A19 read of the flow in
[../draft.md](../draft.md) ("M2c sourcing", "A19 read"). **Bar set by delegated review, not by the owner** (below).

## Question

G1b's Ibex layout ends detailed routing with 99 DRC markers, all `hb_layer` "Cut Spacing", on 399 inter-tier vias
(`gates/g1b/record/v1/result.json`), in all three byte-identical replicates. Its gcd has 72, all the same kind. The
kit's inter-tier cut is a hybrid bond at 1.0 um pitch; a monolithic inter-tier via sits at tens of nm (25 nm diameter
at 7 nm, Chang et al., ISLPED 2015, Table IV). Given an MIV-scale cut pitch and nothing else, does the flow finish
with no DRC markers on Ibex, and what does the change do to timing and wiring?

## The change

`gates/m2/m2c/run_m2c.sh` is `gates/g1/run_g1.sh` (G1b's runner: gcd, then Ibex) with its run-id rule, its own name in
`script.sha256`, and one block after the S8 platform patch: the generated tech LEF the flow reads,
`platforms/asap7_3D/lef/asap7_tech_1x_2A6M7M_add.lef`, checked against S8's hash (`81f54ec5...`,
`dry/rs/record/2026-11-20_s8_v1/add_layers.txt`), then three lines changed and the result checked (`1c3f63be...`):

| Rule (generated LEF line) | G1b | M2c |
|---|---|---|
| `LAYER hb_layer` `SPACING` (476) | 0.968 | 0.032 |
| `VIARULE hb_layerArray-0` `SPACING x BY y` (1022) | 1.0 BY 1.0 | 0.064 BY 0.064 |
| `SAMENET hb_layer hb_layer` (1080) | 0.968 | 0.032 |

0.064 um is one M7 track (`make_tracks.2A6M7M.tcl`), the finest pitch the cut's landing metals give it; spacing =
width is the kit's rule for its 1-to-1 cuts V1 and V2. Unchanged: the cut's size (0.032 um) and resistance (63 ohm),
its unset capacitance, `HB_LAYER_SPACING_UM` (TritonPart's cut budget; not binding on G1b's Ibex: all 11 sweep
candidates feasible, cuts 329-574 against 2205; on gcd the budget is 41 and no candidate meets it, e.g.
cut 61 `feasible=0`, G1b r1 `gcd/2_tritonpart.log`; the budget is unchanged, so the partition check holds either
way), the mirrored layer order, the Liberty files, the power grid (it never uses the
cut). The same change was smoke-tested on a local copy of the generated LEF (patch applied, both hashes and the diff
as registered; a second application stops with exit 2).

## Fixed bar (delegated)

The owner delegated bar-setting for this stretch (LOCAL, 28 Nov 2026, about 18:00, owner away 3 h): "continue working
on the f2f project and ask for bars with [the two reviewers] to decide". Per `gate` step 4, the two reviewer agents each got
the draft, G1b's record and the noise floor in their own brief, without the other's answer or my prediction. Both
proposed the same bar, so that bar is used (rule: equal proposals):

    PASS if the run is valid and Ibex's final DRC marker count is 0 (every rule and layer); FAIL otherwise.

Their reason: the question is whether all 99 markers go; a partial drop would weaken it, and a zero total stops
cut-spacing markers being traded for metal ones. Timing, wiring, via count, power and gcd's markers are reported,
not barred. **Bar set by delegated review, not by the owner.**

## Seen before registering

G1b's record and downloads (all three replicates); the sweep candidates in G1b r1's `2_tritonpart.log`; the evaluator's
controls run on G1b r1's download (partition hashes equal, split-topology lines `violated=0`, patched-LEF load line
present in both cases' `6_report.log`; only the three M2c record files missing, as expected). No M2c flow output
exists: no run, local or remote, has used the patched LEF.

## Validity (INVALID, not FAIL)

The evaluator (`gates/m2/m2c/evaluate.py`) runs G1's replicate checks (`gates/g1/evaluate.py`, pinned `23aad95c...`,
with this gate's run id and scripts), then its own:

- any G1 check fails: seal and end marker, launch identity and fresh session, S8 build pins, environment, exit
  status, four threads, RCX "verified ... routing_layers=15", DRC count agreement between summary, route log and report;
- the LEF records (`tech_lef_before_check.txt`, `tech_lef_after_check.txt`, `hb_spacing_patch.diff`, and the
  patched LEF itself, `tech_lef_after.lef`, hashed by the evaluator against `1c3f63be...`) are unsealed or differ
  from the registered text, or a case's `6_report.log` does not show the patched LEF loaded;
- G1's download checker (`gates/g1/check_download.py`) differs from G1b's pin (`d1712009...`);
- for gcd or Ibex, `partition.txt`, `partition.result.tcl` (TritonPart's pick and budget) or `2_2_floorplan_io.v`
  in `flow_results.tgz` differs from G1b's;
- Ibex has fewer inter-tier vias than final nets joining both tiers (its own `final_summary.txt` Upper_Bottom +
  Upper_Bottom_IO; G1b's final netlist: 374 + 1, its partition cut 329), or none; or any split-topology line in
  `5_2_route.log` or `6_report.log` of either case is missing, checks no nets, has valid + equivalent != total, or
  reports a violation (G1b r1: Ibex 178 = 104 + 74, gcd 26 = 11 + 15, violated 0).

One replacement run, `m2c-v1-r1-a2`, is allowed for an INVALID run only; a valid FAIL is not re-run.

## Prediction (mine, written 18:40, before either bar)

The 99 Ibex `hb_layer` markers go to 0; a few markers of other kinds may appear where cuts pack closer (M7 / M6_m
spacing); total DRC <= 10; WNS within 2 ps of G1b's -10.93 ps; inter-tier vias about 386-399. Confidence: medium on
the cut markers, low on no new markers.

## Interpretation limits

- Fewer markers under relaxed rules can come from the same geometry becoming legal; the report says whether the
  final ODB/DEF equal G1b's and gives the wirelength and via deltas.
- A 64 nm cut pitch on the existing face-to-face stack; not an MIV process, its capacitance or a face-to-back order.
- G1b's zero spread is observed at the reported precision, not proven determinism.
- The via count is a floor, not a per-net connectivity check: a net could lose its via while another gains one. The
  split-topology counts and the via floor are the registered guards; a per-net check of the final DEF is not run.

## Run plan

One Kaggle CPU session: private notebook `open3d-m2c-v1-r1` from
[make_notebooks.py](../../../dry/rs/make_notebooks.py) `--m2c m2c-v1-r1`, S1 build attached. Cost from G1b's
`step_wall_s`: setup 715-883 s, gcd 360-571 s, Ibex 5,311-9,062 s, so 2-3 h. Download with launch.json and
session.json beside the record, as G1b, then:

    python -B gates/m2/m2c/evaluate.py gates/m2/m2c/runs/m2c-v1-r1 gates/m2/m2c/runs/eval-v1

## Pins (SHA-256 of the committed LF bytes)

| File | SHA-256 |
|---|---|
| `run_m2c.sh` | a0121525847cf2a59336d87929b84a0423fc3ea9c5b9d0a7e3c7fc9eb8d5ed9a |
| `evaluate.py` | ea3440799cfe31c69f0282c517a66855a351343f3f5089ba5f67d15dc2a02565 |
| `test_m2c.py` | abf9c2990113b6ff09dccdaecdba69f6c8fe6d6d2120606145fbe433be45bd10 |
| `dry/rs/make_notebooks.py` (the `--m2c` path) | 87d6d30deab73edfc1ca4d5922797e3f1fb14cd9311606ad4d48125030e456ba |
| `rs_lib.sh`, `add_layers.py` | as G1 (`43bddc33...`, `ee3ca9c1...`) |
| G1 `evaluate.py` (loaded by path) | 23aad95cf885454b1e0a20b71a10d4265243b4750f5928fd1be80e0418ac1d56 |
| G1 `check_download.py` (imported by it) | d1712009bd70254f3f6d45891fddaf578cf57298ca6a9cf70bb2d9c11f4a8c1d |
| G1b `record/v1/result.json` | 1f3d1731c8a1bb6e3b7bf65c3787b03722576389d66885de653ae4087b94f700 |
| notebook `open3d-m2c-v1-r1/run_m2c.ipynb` (generated, not committed; bytes as pushed) | 0608ea03339355940de03cf194a4f3560b45a635210238d8a562120d6852b989 |
