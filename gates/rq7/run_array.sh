#!/usr/bin/env bash
# RQ7 array sweep: array_map.py with clock-gated fillers at each given die side.
# Usage, under a medium slot: with_slot.sh <repo> rq7-array medium 1.5 <min> <wait> <log> bash gates/rq7/run_array.sh <side>...
set -euo pipefail
cd "$(dirname "$0")/../.."
export PYTHONPATH="tools;D:/Work/FYP-search/fyp/opentsense"
for side in "$@"; do
    python -B gates/rq7/array_map.py gates/a12/heat/runs/probe_v1 "gates/rq7/runs/array_gated_$side.json" "$side" 6 120 gated
done
