#!/bin/bash
# rq1-second-design step 2: certified margin and peaks of tpu's program windows on rq6's F2F and M3D operators, then
# gates/m3d/compare.py's table.  bash gates/rq1/run_tpu_margin.sh <tpu_program.sh out dir>
set -euo pipefail
cd "$(dirname "$0")/../.."
OUT=${1:?tpu_program.sh out dir}
OPS=gates/rq6/runs/tpu_v1
G92E=/d/Work/FYP-search/fyp/opentsense/gates/g92e/record/asap7/result.json
export PYTHONPATH="tools;D:/Work/FYP-search/fyp/opentsense"
for s in f2f m3d; do
  for pw in "$OUT"/power/W*/; do
    w=$(basename "$pw")
    bash tools/f2fet/f2fet.sh --out "$OUT/margin_${s}__$w" --in "op=$OPS/op_$s" --in "pw=$pw" --in "g92e=$G92E" \
      --memory 1g --cpus 2 --timeout 600 -- margin --operator /in/op --power /in/pw --leak-curve /in/g92e --out /out
  done
done
python -B gates/m3d/compare.py "$OUT" > "$OUT/compare.json"
echo RQ1_TPU_MARGIN_DONE
