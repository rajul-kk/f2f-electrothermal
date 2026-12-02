#!/usr/bin/env bash
# Run one exploration Tcl in the pinned ORFS image: G3 power v3 stage read-only at /stage, output at /out.
# usage: run.sh <tcl-name> [extra docker args...]
set -u
IMG='openroad/orfs@sha256:55266bc72fd67238407fa0c60da5a7f83c25ea14123829df769437d0dd0649ed'
D=/d/Work/open3d-thermal/gates/g4c/runs/explore
T=$1; shift
O="$D/out_${T%.tcl}"
mkdir -p "$O"
INNER='s=$(date +%s); /OpenROAD-flow-scripts/tools/install/OpenROAD/bin/openroad -no_init -exit /x/'"$T"' 2>&1; echo WALL_S=$(( $(date +%s) - s )); echo PEAK_BYTES=$(cat /sys/fs/cgroup/memory.peak 2>/dev/null)'
MSYS_NO_PATHCONV=1 timeout -k 10 900 docker run --rm --init -m 4g \
  -v "D:/Work/open3d-thermal/gates/g3/record/2026-11-23_power_v3/stage:/stage:ro" \
  -v "D:/Work/open3d-thermal/gates/g4c/runs/explore:/x:ro" \
  -v "D:/Work/open3d-thermal/gates/g4c/runs/explore/out_${T%.tcl}:/out" \
  "$@" "$IMG" bash -c "$INNER" > "$O/log.txt" 2>&1
echo "rc=$?" >> "$O/log.txt"
