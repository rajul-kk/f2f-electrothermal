#!/bin/bash
# a12-diffpart-flow cut-capped runs (dry, no bar): path cells free at 2x and 5x TritonPart's cut, then their net
# neighbours free too at 5x.   bash gates/a12/diffpart/run_cut.sh <out dir> [more lp_cut.py options]
set -euo pipefail
cd "$(dirname "$0")/../../.."
OUT=${1:?out dir}; shift
P=gates/a12/diffpart/runs/part_in/results/asap7_3D/tpu/openroad
LEF=gates/g2/record/2026-11-22_dry_v3/stage/pin3d/platforms/asap7_3D/lef_bottom
python -B gates/a12/diffpart/lp_cut.py "$OUT/paths" "$P/partition.txt" "$P/2_2_floorplan_io.v" "$LEF" \
    --caps 846 2115 --rounds 4 --time-limit 900 "$@"
python -B gates/a12/diffpart/lp_cut.py "$OUT/neighbours" "$P/partition.txt" "$P/2_2_floorplan_io.v" "$LEF" \
    --caps 2115 --rounds 3 --time-limit 1800 --neighbours "$@"
echo CUT_RUNS_DONE
