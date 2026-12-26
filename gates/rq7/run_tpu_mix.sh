#!/usr/bin/env bash
# rq7-tpu-mix: tpu_mix.py on training window w000 at 3.2 mm, F2F and M3D.
# Usage, under a medium slot: launch.py <repo> rq7-tpu-mix medium 2.5 <min> <wait> <log> bash gates/rq7/run_tpu_mix.sh [out]
set -euo pipefail
cd "$(dirname "$0")/../.."
export PYTHONPATH="tools;D:/Work/FYP-search/fyp/opentsense"
OUT=${1:-gates/rq7/runs/tpu_mix}
mkdir -p "$OUT"
python -B gates/rq7/tpu_mix.py gates/a12/heat/runs/probe_v1 gates/rq1/runs/tpu_prog_v2/power "$OUT/tpu6.json.part" 3200 \
    "${WORKERS:-6}" 120 w000
mv "$OUT/tpu6.json.part" "$OUT/tpu6.json"
echo RQ7_TPU_MIX_DONE
