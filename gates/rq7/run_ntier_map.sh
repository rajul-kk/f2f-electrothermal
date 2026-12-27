#!/usr/bin/env bash
# rq7-ntier-map dry (no bar): array_map's search on the M3D stack folded into 2, 3, 4 tiers.
# Usage, under a medium slot: launch.py <repo> rq7-ntier-map medium <GB> <min> <wait> <log> bash gates/rq7/run_ntier_map.sh [out] [workers] [n random] [tiers ...]
set -euo pipefail
cd "$(dirname "$0")/../.."
export PYTHONPATH="tools;D:/Work/FYP-search/fyp/opentsense"
OUT=${1:-gates/rq7/runs/ntier_map}
CURVE=D:/Work/FYP-search/fyp/opentsense/gates/g92e/record/asap7/result.json  # pairing_sweep.G92E, outside this repo
echo "383d07de2689dbbaa07bfe167102f50204ce3570469be54ac9ffade6a6b15919 *$CURVE" | sha256sum -c --quiet
python -B gates/rq7/ntier_map.py gates/a12/heat/runs/probe_v1 "$OUT" "${2:-6}" "${3:-120}" "${@:4}"
echo RQ7_NTIER_MAP_DONE
