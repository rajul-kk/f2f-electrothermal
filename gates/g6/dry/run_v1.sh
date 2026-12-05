#!/bin/bash
# G6 V1: 2D laminar flat plate (gates/g6/cases/v1_plate) on coarse (5k) and fine (20k) meshes in the pinned
# OpenFOAM image, then the Nusselt correlation check (gates/g6/v1_check.py). Heavy slot (Docker):
#   C:/Users/rajul/.looptools/with_slot.sh D:/Work/open3d-thermal g6-v1 heavy 2 20 240 gates/g6/dry/v1-vN.log \
#     bash gates/g6/dry/run_v1.sh vN
# A new version per run (A14): an existing run directory is refused.
# The image entrypoint (/openfoam/run) starts in /root and ignores docker -w, so the command cd-s into the case.
# chtMultiRegionSimpleFoam runs system/controlDict functions directly at writeTime (no bare postProcess call needed).
set -euo pipefail
[[ $# == 1 && $1 =~ ^v[1-9][0-9]*$ ]] || { echo 'usage: run_v1.sh vN'; exit 2; }
cd "$(dirname "$0")/../../.."
IMG=opencfd/openfoam-default@sha256:adbf625ac47ed81b34018602a6caeb4076bfacc2046b2f8cd36f82adb376946b
OUT=gates/g6/runs/v1_$1
[[ ! -e $OUT ]] || { echo "$OUT exists: use a new version"; exit 1; }
mkdir -p "$OUT"
cp -r gates/g6/cases/v1_plate "$OUT/coarse"
cp -r gates/g6/cases/v1_plate "$OUT/fine"
cp "$OUT/fine/system/air/blockMeshDict.fine" "$OUT/fine/system/air/blockMeshDict"
for c in coarse fine; do
    t0=$(date +%s)
    MSYS_NO_PATHCONV=1 timeout -k 10 900 docker run --rm --init --name "g6-v1-$1-$c" --network none -v "$(pwd -W)/$OUT/$c:/case" -w /case \
        "$IMG" bash -c 'cd /case && blockMesh -region air && chtMultiRegionSimpleFoam' \
        > "$OUT/$c.log" 2>&1 && rc=0 || rc=$?
    # timeout kills only the docker client; remove the container so it cannot outlive the slot
    if (( rc == 124 || rc == 137 )); then docker rm -f "g6-v1-$1-$c" > /dev/null 2>&1 || true; fi
    echo "$c rc=$rc wall_s=$(( $(date +%s) - t0 ))"
    (( rc == 0 )) || exit "$rc"
done
python -B gates/g6/v1_check.py "$OUT/coarse" --fine "$OUT/fine" --out "$OUT/v1.json"
