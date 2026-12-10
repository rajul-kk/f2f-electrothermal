# M2i runners: M2g vs G1b at temperature, IR drop, and SS corner

Thin runners reusing G3 (`gates/g3/{smoke.py,dry_adapter.py,power.py}`), G2 (`gates/g2/{inspect_tiers.py,dry_stack.py}`),
G4 (`gates/g4/{dry_loop.py,tierlib.py}`), G4c (`gates/g4c/{coupled.py,sta_ir.py,evaluate.py}`), and M2g's
`scale_lib.py` without modifying any file outside `gates/m2/m2i/`. Design: [draft.md](draft.md).

## Running each step (under the owner's heavy slot)

1. **Unit tests (host, no docker):**
   ```bash
   python -B -m pytest gates/m2/m2i -q
   ```

2. **Step 1 + 2: G3 Verilator simulation + OpenSTA TT power on M2g (16 sealed test windows + `default`):**
   ```bash
   C:/Users/rajul/.looptools/with_slot.sh D:/Work/open3d-thermal m2i-g3 heavy 6 120 0 \
     gates/m2/m2i/m2i-g3.log bash gates/m2/m2i/run_m2i_g3.sh
   ```
   Refuses to overwrite an existing output directory unless `--resume <OUT_DIR>` is passed (pass a new path as `$1` for a fresh rerun). To resume an interrupted run after re-verifying staged/plan/manifest hashes and skipping verified build, simulation, and power receipts:
   ```bash
   C:/Users/rajul/.looptools/with_slot.sh D:/Work/open3d-thermal m2i-g3 heavy 6 120 0 \
     gates/m2/m2i/m2i-g3.log bash gates/m2/m2i/run_m2i_g3.sh --resume gates/m2/m2i/runs/g3_m2g_b
   ```
   Deadlines are per unit (`BUILD_TIMEOUT_S=2400`, `SIM_UNIT_TIMEOUT_S=3600`, `PWR_UNIT_TIMEOUT_S=600`), bounded by an overall cap `OVERALL_CAP_S` (default `21600`, 6 h).

3. **Step 3: G4c coupled TT loop (300 K nominal ambient, 1x arm, 16 test windows, upper derate 1.10 composed multiplicatively):**
   Pre-check inputs without starting docker:
   ```bash
   PYTHONPATH=D:/Work/FYP-search/fyp/opentsense python -B gates/m2/m2i/run_m2i_g4c.py --layout g1b --out gates/m2/m2i/runs/g4c_g1b_tt --check-inputs
   PYTHONPATH=D:/Work/FYP-search/fyp/opentsense python -B gates/m2/m2i/run_m2i_g4c.py --layout m2g --out gates/m2/m2i/runs/g4c_m2g_tt --check-inputs
   ```
   Run both layouts under a heavy slot:
   ```bash
   C:/Users/rajul/.looptools/with_slot.sh D:/Work/open3d-thermal m2i-g4c-g1b heavy 4 90 0 \
     gates/m2/m2i/m2i-g4c-g1b.log env PYTHONPATH=D:/Work/FYP-search/fyp/opentsense \
     python -B gates/m2/m2i/run_m2i_g4c.py --layout g1b --out gates/m2/m2i/runs/g4c_g1b_tt

   C:/Users/rajul/.looptools/with_slot.sh D:/Work/open3d-thermal m2i-g4c-m2g heavy 4 90 0 \
     gates/m2/m2i/m2i-g4c-m2g.log env PYTHONPATH=D:/Work/FYP-search/fyp/opentsense \
     python -B gates/m2/m2i/run_m2i_g4c.py --layout m2g --out gates/m2/m2i/runs/g4c_m2g_tt
   ```

4. **Step 4: SS corner timing-only pass (SS tier libs, upper scaled 1.10 by `scale_lib.py`):**
   ```bash
   C:/Users/rajul/.looptools/with_slot.sh D:/Work/open3d-thermal m2i-ss-g1b heavy 4 30 0 \
     gates/m2/m2i/m2i-ss-g1b.log python -B gates/m2/m2i/run_m2i_g4c.py \
     --layout g1b --corner ss --temps-json gates/m2/m2i/runs/g4c_g1b_tt/summary.json \
     --out gates/m2/m2i/runs/g4c_g1b_ss

   C:/Users/rajul/.looptools/with_slot.sh D:/Work/open3d-thermal m2i-ss-m2g heavy 4 30 0 \
     gates/m2/m2i/m2i-ss-m2g.log python -B gates/m2/m2i/run_m2i_g4c.py \
     --layout m2g --corner ss --temps-json gates/m2/m2i/runs/g4c_m2g_tt/summary.json \
     --out gates/m2/m2i/runs/g4c_m2g_ss
   ```
   **SS PVT note:** Stock ORFS ASAP7 RVT SS libraries are characterized at `100.0 C / 0.63 V` (not `25 C / 0.70 V`).
   By default (`--ss-temp-mode rebased`), `run_m2i_g4c.py` rebases cell delay to `(100 C, 0.63 V)` via
   `df(T, 0.63) / df(100 C, 0.63)` (TT BSIM-CMG slope proxy) and also records the un-derated `ss_native` period.
   Pass `--ss-temp-mode g4c-25c` only if an un-rebased 25 C-referenced comparison is needed.

## Power-density scaling (`--power-scale`)

`run_m2i_g4c.py` accepts `--power-scale S` in TT mode only (default `1.0`; finite and within `[0.1, 10]`, because very small `S` collapses the tier temperature separation below C5's `1e-4` threshold). At `S = 1.0`, dynamic and leakage maps, IR scaling, and C0/anchor checks match the unscaled TT flow. For `S != 1.0`, each unit's G3 dynamic map and 25 C leakage anchor are multiplied by `S` before thermal margin (`s_crit`) and `ThermalCase` solves, and the coupled loop scales PDNSim's linear 25 C IR drop by `arm = 1.0 * S` so current scales consistently with power.

Controls and runaway handling under `--power-scale`:
- `c_scale` runs at every `S` (including `1.0`): it freezes leakage at its 25 C anchor and checks tile by tile that the first-pass temperature rise equals `S * (R @ (dyn_raw + leak_raw))` within `1e-6 K`; any failure marks the run `INVALID`.
- C0 keeps the shipped 1x behavior at `S = 1.0` (`g4_dry_v4_ref` on G1b, `picard_self_check` on M2g) and runs `picard_self_check` against the scaled margin's nominal fixed point for both layouts at `S != 1.0`.
- The 25 C anchor and C5 still run. Before searching for `s_crit`, the runner classifies the nominal scaled point; if runaway makes the margin bracket unavailable, the unit is recorded with `status: "thermal_runaway"` instead of failing with an exception.
- `power_scale` and `code_sha256` are hashed into `manifest.json` (`settings_hash`), so resume never mixes scales or code revisions. By design (A14), running a fresh `1x` control with the updated runner requires a new `--out` directory rather than the shipped `runs/g4c_{g1b,m2g}_tt` directories.

To run G1b then M2g at `2.5x` power into `runs/g4c_{g1b,m2g}_tt_x2.5`, launch `gates/m2/m2i/runs/run_tt_density.sh` under a heavy slot.
Then `python -B gates/m2/m2i/compare_power.py gates/m2/m2i/runs tt tt_x2.5` gives the M2g - G1b gap per scale
(it refuses a pair whose verdicts, controls or power scales disagree). Result (2 Dec): the gap does not shrink,
[record](../record/2026-12-02_m2i_x2.5/README.md).

## Pinned inputs (SHA-256)

| Input | Path / identity | SHA-256 |
|---|---|---|
| Verilator image | `opentsense:g93a` | `76e2685256694157a3b1937008377de4f8554be7b712776f88dbbde878716e98` |
| ORFS image | `openroad/orfs` | `55266bc72fd67238407fa0c60da5a7f83c25ea14123829df769437d0dd0649ed` |
| G1b layout archive | `gates/g1/runs/g1-v1-r1/flow_results.tgz` | `afa5157fb45e0c8038d9dcb4d0e5771ffc2264617829fea1f338df92bb0aee08` |
| M2g layout archive | `gates/m2/m2g/runs/m2g-v1-r1/flow_results.tgz` | `787519d8741cac6cf75a9cbfaa8ea7aafedee30a6bdfeb410b40e5abc1ea9c4c` |
| M2g `6_final.odb` | inside M2g `flow_results.tgz` | `3334bf4311147fb7138f1794218f81fd9a41e32c89a7991400685acafdc00151` |
| M2g `6_final.sdc` | inside M2g `flow_results.tgz` | `6b042677843b93d18fb4d1894dd0703b651b31275b77b3a1ad6d7559d8a6d12b` |
| M2g `6_final.spef` | inside M2g `flow_results.tgz` | `d19fa5071943f4c629caa00dcc497b96e807137ced255103e9bcab511a9c8298` |
| M2g `6_final.def` | inside M2g `flow_results.tgz` | `d6a259b7ef4777e82c579807508b23bc21fcf39ae48811341f9c60ee0d2038bc` |
| M2g `6_final.v` | inside M2g `flow_results.tgz` | `96ad1f339d86d43cd5a1f72fb2dbd7b8029fcb00fca4b0b433b53844e633a553` |
| Pin-3D `lef_bottom` (git blob `51a19d6f`) | `platforms/asap7_3D/lef_bottom/asap7sc7p5t_28_R_1x_220121a.bottom.lef` | `1241b735f89e48b34896df7628fca5ab29f220c22de7503f0a2515d505a64945` |
| Pin-3D `lef_upper` (git blob `51a19d6f`) | `platforms/asap7_3D/lef_upper/asap7sc7p5t_28_R_1x_220121a.upper.lef` | `740ed2ea3f25ce49534ae5cc40c9c2ffa457e62ad1bdc787f77a15aa0835d7a9` |
| G3 G1b dry manifest | `gates/g3/record/2026-11-23_dry_v2/manifest.json` | `5363dd2338f13f30791d7b38793de2f39cc3d94bdef84aa40d4bfd1df3d99256` |
| G3 G1b power manifest | `gates/g3/record/2026-11-23_power_v4/power_manifest.json` | `bb25013aa2dee34294f772afbd39897d5d777a27f4d28df3823e24de19c32b9b` |
| G3 G1b TT stage list | `gates/g3/record/2026-11-23_power_v3/stage.sha256` | `2293648fc2b821060f0a55070604251846a63cc284a4fd9722f5c5edf0ad78a6` |
| G4 TT tierlib manifest | `gates/g4/record/2026-11-23_tierlib_v1/results/manifest.json` | `73faef45ad6e846983a40e8d0956ba4807d753cbcf2ff9f769aa95eaf5f16cb7` |
| G4 n16 thermal operator `R` | `gates/g4/record/2026-11-22_dry_v1/operators/n16/R.npz` | `e96fa5bc3c1e1e92f1966894ed6d3474c19a176fdba9d75b378608cd6886ab13` |
| G92e RVT TT leakage curve | `D:/Work/FYP-search/fyp/opentsense/gates/g92e/record/asap7/result.json` | `383d07de2689dbbaa07bfe167102f50204ce3570469be54ac9ffade6a6b15919` |
| G4c `(T, V)` derate table | `gates/g4c/record/2026-11-25_derate_tv150/derate_tv150.json` | `3d3ac25a4528d2c72b43fb977e95f04ce6b2ba80aba303f3a63d0ce728f9b4e0` |
| M2g Liberty scaler | `gates/m2/m2g/runs/m2g-v1-r1/scale_lib.py` | `796e31a15abf3707cca682102a45752b293eb2240f2d8fcc45333fe4e9b37564` |
| Stock ORFS SS AO RVT | `D:/Work/open3d-thermal-ext/orfs-asap7-nldm/NLDM/asap7sc7p5t_AO_RVT_SS_nldm_211120.lib.gz` | `9ac9c70139da3c4c72b2ed6113f011d8d96de2b30f9b261a237d2ed58ffa1ff5` |
| Stock ORFS SS INVBUF RVT | `D:/Work/open3d-thermal-ext/orfs-asap7-nldm/NLDM/asap7sc7p5t_INVBUF_RVT_SS_nldm_220122.lib.gz` | `339371d339fc0e3f4f50fa493ce82b984743af46d26823263dcca7a391e64408` |
| Stock ORFS SS OA RVT | `D:/Work/open3d-thermal-ext/orfs-asap7-nldm/NLDM/asap7sc7p5t_OA_RVT_SS_nldm_211120.lib.gz` | `6912520ffc1ae5bf69103d0286bcb7867fc90de80365dfc8ec0d6b55a9113f27` |
| Stock ORFS SS SIMPLE RVT | `D:/Work/open3d-thermal-ext/orfs-asap7-nldm/NLDM/asap7sc7p5t_SIMPLE_RVT_SS_nldm_211120.lib.gz` | `71e55ce94cde9d10ad726cf7131e7356501aa1c380ae4e138f47c2f8ca7ca7db` |
| Stock ORFS SS SEQ RVT | `D:/Work/open3d-thermal-ext/orfs-asap7-nldm/NLDM/asap7sc7p5t_SEQ_RVT_SS_nldm_220123.lib` | `c6a6d9ad22bfb1bc9cf1c4ac66d09ce575ca18648ce4e50597d92174bc290d78` |

## Expected outputs

- `gates/m2/m2i/runs/g3_m2g_b/` (completed by `--resume`; `runs/g3_m2g` is the failed first attempt): `status.txt` (`status=COMPLETE rc=0`), `complete.sha256`, `dry/results/result.json` (16 VCD windows verified against G81b checksums and timestamps), `power/power_manifest.json`, `power/stage/inventory.json` (21,885 instances: 9,712 bottom, 12,173 upper), `power/results/{default,<prog>/w000..w003}/{receipt.json,maps_32x32.npz}`, and `power/check.json` (`ok: true`, >= 99% annotation, <= 0.1% conservation).
- `gates/m2/m2i/runs/g4c_{g1b,m2g}_tt/`: `manifest.json`, `anchor.json` (`1725.61 ps` for G1b, `1574.53 ps` for M2g, within `0.01 ps`; failure halts immediately with `verdict: INVALID`), `controls.json` (C2, C3, linearity on `matmult-int/w000`), `results/<unit>/{base.json,nominal.json}` (coupled 1x loop, `s_crit`, C0, C5, B3 bounds, G3 tier power), and `summary.json` (`verdict: COMPLETE`, `worst_window`, `end_marker: M2I_TT_COMPLETE`).
- `gates/m2/m2i/runs/g4c_{g1b,m2g}_ss/`: `manifest.json`, `anchor.json` (TT 25 C anchor check), `stage_ss/` (10 SS tier libs with upper scaled 1.10 and `stage_ss.sha256`), `results_ss/{ss_native,at_25C,t_*}.json`, and `summary.json` (`verdict: COMPLETE`, `end_marker: M2I_SS_COMPLETE`).
