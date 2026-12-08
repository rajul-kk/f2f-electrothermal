# C7b v2: c5's backside grids in PDNSim (dry, no bars)

C7b asks whether OpenROAD's own IR-drop solver (PDNSim) reproduces c5's backside power-grid drops when given c5's
exact shapes, so the backside IR numbers do not rest on one home-made solver. All 10 c5 v3 cases
(`dry/c5/record/2026-11-18_c5_v3.json`) were written as LEF/DEF (`c7b_def.py`), solved by PDNSim in G97's ORFS image
(`c7b.tcl`, `run_c7b.sh v2`), and compared per instance (`compare.json`).

**Result:** PDNSim does not reproduce c5 as run. The gap has two causes, one found and one partly found:

| Feed | PDNSim against c5, worst drop | Cause | After the cause is removed |
|---|---|---|---|
| Area (4 cases, bumps over the die) | +70% to +260% | PDNSim writes a pin node (BPinNode) for each of the 25 bumps but voltage sources at only 10 grid nodes, in 2 of the 5 bump columns (area_L100_p20; 3 sources at the p40/p20 pitches) | -33% to +1% with every pin node and original source clamped (35 nodes; `sources.jsonl`) |
| Ring (6 cases, ring at the die edge) | -22% to +0.1% | PDNSim's grid lumps each TSV onto the nearest BSM1 node, up to half a BSM2 pitch away | -16% to +15% (`unlump.txt`); a VDD gap of about 15% remains at 25 and 50 um |

## Numbers (worst instance drop, mV; VDD / VSS)

| Case | PDNSim | Every bump a source | TSVs unlumped | c5 |
|---|---|---|---|---|
| area_L50_p10 | 0.250 / 0.250 | 0.147 / 0.098 | - | 0.146 / 0.147 |
| area_L50_p20 | 1.299 / 1.524 | 0.277 / 0.321 | - | 0.358 / 0.426 |
| area_L100_p20 | 1.199 / 1.151 | 0.538 / 0.428 | 1.232 / 1.315 | 0.536 / 0.539 |
| area_L100_p40 | 6.266 / 6.597 | 1.560 / 1.484 | - | 1.811 / 1.832 |
| ring_L25 | 0.094 / 0.154 | same (sources unchanged) | 0.104 / 0.176 | 0.121 / 0.154 |
| ring_L50 | 0.322 / 0.445 | same | 0.335 / 0.462 | 0.399 / 0.459 |
| ring_L50_bpr_itf | 0.318 / 0.441 | same | 0.333 / 0.458 | 0.397 / 0.457 |
| ring_L50_hotspot | 1.011 / 1.196 | same | 1.115 / 1.382 | 1.200 / 1.295 |
| ring_L50_tsv1 | 0.330 / 0.455 | same | 0.343 / 0.470 | 0.405 / 0.465 |
| ring_L100 | 1.397 / 1.380 | same | 1.426 / 1.412 | 1.475 / 1.597 |

PDNSim and c5 columns: `compare.json` (`pdnsim_worst_mv`, `c5_worst_mv`); every bump a source: `sources.jsonl`
(`every_bump_mv`, `c7b_sources.py`); unlumped: `unlump.txt` (`c7b_unlump.py`, BSM1 0.5 ohm/sq, 0.2 um stripes). The
two checks each re-solve PDNSim's own exported network (`write_pg_spice`) with c4's solver; c4's d1 showed that
solver agrees with PDNSim on the same network to 0.5 uV. The worst instance differs between PDNSim and c5 in every
case (`compare.json`).

## What it means

- **c5's numbers are not contradicted.** With every bump's pin node clamped, PDNSim's own network lands within 1% of
  c5 on 2 of 8 area rows (both VDD at the denser bumps) and 14-33% below on the rest. This is not an exact source
  match: PDNSim's pin nodes keep its snapped 1 mOhm links to grid nodes up to 2 um away (`pg_VDD.sp` of
  area_L100_p20, `BPinNode_BSM2_60200_18100` to `Node_BSM2_56200_18100`), where c5 sources at the bump crossing.
  Ring cases sit 22% below to 0.1% above c5 (`compare.json`),
  and the lumping check raises them by 2-16%, toward or past it.
- **PDNSim's source choice is the larger issue for backside area feeds.** Its 10 sources in area_L100_p20 sit in 2 of
  the 5 bump columns. Why was not found: `analyze_power_grid`'s source options were not tried.
- **Not explained:** the remaining VDD gap of about 15% on ring_L25 and ring_L50, and the VSS overshoot after
  unlumping (ring_L25 +15%, hotspot +7%). The two checks change one thing each and were not combined.

## Run facts

| Item | Value |
|---|---|
| Image | `openroad/orfs@sha256:55266bc7...` (G97's), `inputs.sha256` |
| Wall time per case | 3-55 s (v1's log; v2's summary log was overwritten by a refused relaunch, per-case `run.log` kept in `runs/c7b_v2`) |
| v1 against v2 | `compare.json` identical on all 10 cases: the review fixes (resistance check, record check, net list) changed no number |
| Input check | each case's cell count and total current equal the c5 v3 record (`c7b_def.py write`); every `dry/c5/gen` file hashed in `inputs.sha256` |
