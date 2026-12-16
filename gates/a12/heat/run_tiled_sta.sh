#!/bin/bash
# a12-heat-tiled step 4 launcher: tiled.py on run_tiled.sh's operators and tier_shares.py's shares.
#   bash gates/a12/heat/run_tiled_sta.sh <ops dir> <shares.json> <out dir> [power scale] [upper K]
set -euo pipefail
cd "$(dirname "$0")/../../.."
export PYTHONPATH="tools;D:/Work/FYP-search/fyp/opentsense"
mkdir -p "$3"
python -B gates/a12/heat/tiled.py "$@"
echo HEAT_TILED_DONE
