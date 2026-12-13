#!/bin/bash
# Cone census on M2n's unswapped derated arm (dry 1p10) and swapped gated arm (1p10s), then the static what-if on
# the dry arm, all under OUT_ROOT (a new folder); run under with_slot.sh.
#   bash gates/m2/m2m/dry/run_census.sh OUT_ROOT
set -euo pipefail
cd /d/Work/open3d-thermal
O=${1:?usage: run_census.sh OUT_ROOT}
[ ! -e "$O" ] || { echo "$O exists; give a new folder" >&2; exit 2; }
DRY=gates/m2/m2n/dry/runs/tt-v2/stage_1p10
for pair in "dry_1p10 $DRY" "gated_1p10s gates/m2/m2n/gated/runs/eval-v1/stage_1p10s"; do
    set -- $pair
    python -B gates/m2/m2m/dry/cone_census.py "$2" "$O/census/$1"
done
python -B gates/m2/m2m/dry/cone_whatif.py "$DRY" "$O/census/dry_1p10/census.log" "$O/whatif"
