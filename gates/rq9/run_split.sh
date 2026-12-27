#!/usr/bin/env bash
# rq9-split-power: split.py on dry_v2 (default and crc32 w000 units), fixed k and silicon k(T).
# Usage, under a medium slot: launch.py <repo> rq9-split medium 6 <min> <wait> <log> bash gates/rq9/run_split.sh [out]
set -euo pipefail
cd "$(dirname "$0")/../.."
export PYTHONPATH="tools;D:/Work/FYP-search/fyp/opentsense"
OUT=${1:-gates/rq9/runs/split_v1}
mkdir -p "$OUT"
python -B gates/rq9/split.py gates/m3d/runs/dry_v2 "$OUT" "$OUT/split.json" --kt
echo RQ9_SPLIT_DONE
