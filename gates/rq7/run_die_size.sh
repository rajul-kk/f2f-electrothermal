#!/usr/bin/env bash
# RQ7 die-size sweep: the 400-pair sweep on the a12 probe operators at each given die side.
# Usage, under a medium slot: with_slot.sh <repo> rq7-die medium 1.5 90 <wait> <log> bash gates/rq7/run_die_size.sh <side>...
set -euo pipefail
cd "$(dirname "$0")/../.."
export PYTHONPATH="tools;D:/Work/FYP-search/fyp/opentsense"
for side in "$@"; do
    python -B gates/rq7/pairing_sweep.py gates/a12/heat/runs/probe_v1 "gates/rq7/runs/die_$side.json" 6 "$side" > /dev/null
    echo "side $side done"
done
