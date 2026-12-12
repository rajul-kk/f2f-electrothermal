#!/bin/bash
# Self-heating sensitivity of the F2F runaway margin (decision 29, no bar): device self-heating raises the channel
# temperature that leakage sees by dT_she on top of the tile temperature; with a linear heat path that equals raising
# the ambient by dT_she in the leakage loop. f2fet margin on the M3D dry run's F2F PACT operator and 9 v3-tt maps, at
# 300 and 358.15 K plus 5, 12, 18 K (Chhabria and Sapatnekar, ISQED 2019: bulk, SOI, GAAFET average gate heating).
#   bash gates/she/run_margin_sweep.sh <out dir>
set -euo pipefail
cd "$(dirname "$0")/../.."
OUT=${1:?out dir}
D=gates/m3d/runs/dry_v1
G92E=/d/Work/FYP-search/fyp/opentsense/gates/g92e/record/asap7/result.json
AMB=nominal=300,she5=305,she12=312,she18=318,hot=358.15,hot_she5=363.15,hot_she12=370.15,hot_she18=376.15
export PYTHONPATH="tools;D:/Work/FYP-search/fyp/opentsense"
mkdir -p "$OUT"
for pw in "$D"/power/*/; do
    u=$(basename "$pw")
    bash tools/f2fet/f2fet.sh --out "$OUT/margin_f2f__$u" --in "op=$D/op_f2f" --in "pw=$pw" --in "g92e=$G92E" \
        --memory 1g --cpus 2 --timeout 300 -- margin --operator /in/op --power /in/pw --leak-curve /in/g92e \
        --out /out --ambients "$AMB"
done
echo SHE_SWEEP_DONE
