#!/usr/bin/env bash
# RQ7 array gate (registration.md): array_map.py at 3.2 mm on held-out windows w001-w003, then evaluate.py.
# Usage, under a medium slot: with_slot.sh <repo> rq7-gate medium 1.5 <min> <wait> <log> bash gates/rq7/run_gate.sh [out_dir]
set -euo pipefail
cd "$(dirname "$0")/../.."
export PYTHONPATH="tools;D:/Work/FYP-search/fyp/opentsense"
OUT=${1:-gates/rq7/runs/gate}
mkdir -p "$OUT"
for w in w001 w002 w003; do
    [ -s "$OUT/array_$w.json" ] && continue  # a finished window is kept on resume
    python -B gates/rq7/array_map.py gates/a12/heat/runs/probe_v1 "$OUT/array_$w.json.part" 3200 6 120 gated "$w"
    mv "$OUT/array_$w.json.part" "$OUT/array_$w.json"
done
python -B gates/rq7/evaluate.py "$OUT/result.json" "$OUT"/array_w00{1,2,3}.json
echo RQ7_GATE_DONE
