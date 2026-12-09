# M2j arm A: M2g inverted-orientation Ibex flow at 0.200 um hybrid-bond pitch

Design: [draft.md](draft.md). Arm A repeats M2g (`gates/m2/m2g/run_m2g.sh`: G1b's Ibex flow, TritonPart's own
partition, upper-tier FF Liberty files scaled 1.10, incremental GRT `-allow_congestion`, `PIN3D_SPLIT_NET_FLOW=off`,
inverted tier orientation at `generate_3d_views.tcl:897`, placement seed 1) with one flow change: the inter-tier
`hb_layer` cut pitch in the generated tech LEF is set from 1.0 um to **0.200 um** using M2c's patch mechanism.

Per the updated arm A specification, `platforms/asap7_3D/config.mk` (including `HB_LAYER_SPACING_UM ?= 0.968` on line
132) is left unchanged at S8's pin (`e331a03addecde361252cb46d6a0bc4333559a1416270062762eba79bb5f40c5`), keeping
TritonPart's partition byte-identical to G1b/M2g.

## Tech LEF patch (`asap7_tech_1x_2A6M7M_add.lef`)

| Rule (line) | S8 / M2g (1.0 um) | M2j arm A (0.200 um) |
|---|---|---|
| `LAYER hb_layer` `SPACING` (476) | `0.968` | `0.168` |
| `VIARULE hb_layerArray-0` `SPACING` (1022) | `1.0 BY 1.0` | `0.2 BY 0.2` |
| `SAMENET hb_layer hb_layer` (1080) | `0.968` | `0.168` |

- Before SHA-256 (S8 pin): `81f54ec5bcb06fa7dbb03d5036a65bac7f3231cb41485ce26e34ab242110bd1d`
- After SHA-256 (computed by applying the exact `sed` patch to the local S8 LEF copy at
  `gates/g2/scratch/asap7_tech_1x_2A6M7M_add.lef`, verified to match the S8 before-hash and reproduce M2c's after-hash):
  `ad8c541d2549c36e5f85aaa4b1f9ae29c675b39ab1c9631a580f1f951693310e`
- `run_m2j.sh` SHA-256 (LF): `ebd9a6dc1023af24ac707088753bb928b8f1a4a2f75cc054e35118c598ea1ca6`

## Bar and evaluation

Per owner decision 18:

- **Active bar (`BAR_MODE = "hb_layer_markers_zero"`):** `PASS` iff the run is valid and final Ibex `hb_layer` DRC
  markers == 0; non-bond markers are reported, not barred.
- `evaluate.py` reports both `hb_layer` and `non_hb_layer` DRC counts (totals, by rule type, and by layer), computes
  both `hb_layer_markers_zero` and `all_markers_zero` verdicts side by side in `result.json`, and reports TT 25 C
  period (`df_up` 1.10 and 1.00) and recovery against M2a (re-measuring G1b anchors `1574.83` / `1725.61` ps, as M2g/M2h).
- Missing DRC report (`5_route_drc.rpt`), hash/diff/seal mismatches, partition or orientation drift, or G1b anchor
  mismatch yield `INVALID`.

## Files

- `run_m2j.sh`: Kaggle CPU runner (`G1_RUN_ID` matching `^m2j-a-v1-r[0-9]+(-a2)?$`).
- `make_notebook.py`: thin wrapper around `dry/rs/make_notebooks.py` (`g1_kernels`, `M2B_LIBS`) to build private
  Kaggle kernel folders with S1 attached (`rajulkabir/open3d-rs-s1-build`).
- `evaluate.py`: validity checks, DRC split/verdicts, and TT 25 C STA period/recovery reporter.
- `test_m2j.py`: unit tests (patch lines, rule values, S8 LEF hash reproduction, notebook packaging, DRC split and
  verdicts on synthetic DRC reports and the real M2g download).

## Launch, download, and evaluate

1. Build the Kaggle kernel folder (`run_m2j.ipynb`, `kernel-metadata.json`, `launch.json`):

```bash
python -B gates/m2/m2j/make_notebook.py gates/m2/m2j/runs/kernels m2j-a-v1-r1
```

2. Push to Kaggle CPU from Git Bash (reads token without printing it):

```bash
export KAGGLE_API_TOKEN="$(tr -d '\r\n' < ~/.kaggle/access_token)"
export WSLENV=KAGGLE_API_TOKEN
MSYS_NO_PATHCONV=1 wsl -e bash -lc '~/kgl/bin/kaggle kernels push -p /mnt/d/Work/open3d-thermal/gates/m2/m2j/runs/kernels/open3d-m2j-a-v1-r1'
```

3. Once `COMPLETE`, download outputs into `gates/m2/m2j/runs/m2j-a-v1-r1`, copy `launch.json` beside `record/`, and
   evaluate:

```bash
mkdir -p gates/m2/m2j/runs/m2j-a-v1-r1
MSYS_NO_PATHCONV=1 wsl -e bash -lc '~/kgl/bin/kaggle kernels output rajulkabir/open3d-m2j-a-v1-r1 -p /mnt/d/Work/open3d-thermal/gates/m2/m2j/runs/m2j-a-v1-r1'
cp gates/m2/m2j/runs/kernels/open3d-m2j-a-v1-r1/launch.json gates/m2/m2j/runs/m2j-a-v1-r1/launch.json
PYTHONPATH=gates/g5/runs/otsnap python -B gates/m2/m2j/evaluate.py gates/m2/m2j/runs/m2j-a-v1-r1 gates/m2/m2j/runs/eval-a-v1
```

4. Run the unit tests locally:

```bash
PYTHONPATH=gates/g5/runs/otsnap pytest -q gates/m2/m2j/test_m2j.py
```
