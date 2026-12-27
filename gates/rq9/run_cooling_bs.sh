#!/usr/bin/env bash
# rq9-cooling-bs: cooling_bs.py on dry_v2 (default and crc32 w000 units), fixed k.
# Usage, under a medium slot: launch.py <repo> rq9-cbs medium 6 <min> <wait> <log> bash gates/rq9/run_cooling_bs.sh [out]
set -euo pipefail
cd "$(dirname "$0")/../.."
export PYTHONPATH="tools;D:/Work/FYP-search/fyp/opentsense;gates/rq9;dry/c7"
OUT=${1:-gates/rq9/runs/cooling_bs_v1}
mkdir -p "$OUT"
python -B gates/rq9/cooling_bs.py gates/m3d/runs/dry_v2 "$OUT" "$OUT/cooling_bs.json"
echo RQ9_COOLING_BS_DONE
