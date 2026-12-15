#!/bin/bash
# a12-heat-tiled step 1: per-cell vectorless power of tpu's partition netlist in the pinned ORFS image.
# Usage: bash gates/a12/heat/run_tier_power.sh <out dir>   (from the repository root)
set -euo pipefail
ORFS_IMAGE=openroad/orfs@sha256:55266bc72fd67238407fa0c60da5a7f83c25ea14123829df769437d0dd0649ed   # OpenTSense G72's
NETLIST=gates/a12/diffpart/runs/part_in/results/asap7_3D/tpu/openroad/2_2_floorplan_io.v
TAIWEI=${TAIWEI:?set TAIWEI to a TaiWei-Pin-3D clone that has commit 51a19d6}
out=$1
mkdir "$out"
git -C "$TAIWEI" show 51a19d6ffa8e4483a1a3357fb69c5038d720b0b8:designs/asap7_3D/tpu/constraint.sdc > "$out/constraint.sdc"
sha256sum "$NETLIST" "$out/constraint.sdc" gates/a12/heat/tier_power.tcl > "$out/inputs.sha256"
MSYS_NO_PATHCONV=1 docker run --rm -v "$(pwd -W 2>/dev/null || pwd):/work" -w /work \
    -e NETLIST="/work/$NETLIST" -e SDC="/work/$out/constraint.sdc" "$ORFS_IMAGE" \
    /OpenROAD-flow-scripts/tools/install/OpenROAD/bin/openroad -no_init -exit /work/gates/a12/heat/tier_power.tcl \
    > "$out/power.txt" 2>&1
