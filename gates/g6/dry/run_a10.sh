#!/bin/bash
# G6 A10 cost probe: V1's laminar plate case (gates/g6/cases/v1_plate) extruded to 3D, at 100k and 400k cells, 200
# steps each, serial, in the pinned OpenFOAM image: wall time per cell-step and peak container memory, to size the
# 5 mm chip case's mesh. Not a physics check (the span is symmetry, so the answer is still V1's 2D plate). Heavy slot:
#   C:/Users/rajul/.looptools/with_slot.sh D:/Work/open3d-thermal g6-a10 heavy 2 30 240 gates/g6/dry/a10-vN.log \
#     bash gates/g6/dry/run_a10.sh vN
set -euo pipefail
[[ $# == 1 && $1 =~ ^v[1-9][0-9]*$ ]] || { echo 'usage: run_a10.sh vN'; exit 2; }
cd "$(dirname "$0")/../../.."
IMG=opencfd/openfoam-default@sha256:adbf625ac47ed81b34018602a6caeb4076bfacc2046b2f8cd36f82adb376946b
OUT=gates/g6/runs/a10_$1
STEPS=200
[[ ! -e $OUT ]] || { echo "$OUT exists: use a new version"; exit 1; }
mkdir -p "$OUT"
sha256sum gates/g6/dry/run_a10.sh > "$OUT/inputs.sha256"
(cd gates/g6/cases/v1_plate && find . -type f ! -name README.md -print0 | LC_ALL=C sort -z | xargs -0 sha256sum) >> "$OUT/inputs.sha256"
for nz in 20 80; do
    c=$OUT/nz$nz
    cp -r gates/g6/cases/v1_plate "$c"
    # one span cell -> nz cells; the empty front/back become one symmetry patch (front and back face opposite ways, so not symmetryPlane) in the mesh and every field
    sed -i "s/(20 50 1)/(20 50 $nz)/; s/(80 50 1)/(80 50 $nz)/; s/type empty;/type symmetry;/" "$c/system/air/blockMeshDict"
    sed -i 's/type            empty;/type            symmetry;/' "$c"/0/air/*
    sed -i "s/^endTime .*/endTime         $STEPS;/; s/^writeInterval .*/writeInterval   $STEPS;/" "$c/system/controlDict"
    grep -q "(80 50 $nz)" "$c/system/air/blockMeshDict" && ! grep -rqE 'type +empty' "$c/0/air" "$c/system/air/blockMeshDict" \
        && grep -q "^endTime         $STEPS;" "$c/system/controlDict" || { echo "nz$nz: case edit did not apply"; exit 2; }
    name="g6-a10-$1-nz$nz"
    trap 'docker rm -f "$name" > /dev/null 2>&1 || true' EXIT INT TERM
    t0=$(date +%s)
    MSYS_NO_PATHCONV=1 timeout -k 10 1800 docker run --rm --init --name "$name" --network none --memory 6g \
        -v "$(pwd -W)/$c:/case" "$IMG" \
        bash -c 'cd /case && blockMesh -region air > blockMesh.log 2>&1 && checkMesh -region air > checkMesh.log 2>&1 \
                 && chtMultiRegionSimpleFoam > solver.log 2>&1; rc=$?; echo "memory_peak_bytes $(cat /sys/fs/cgroup/memory.peak 2>/dev/null)"; exit $rc' \
        > "$c/run.log" 2>&1 && rc=0 || rc=$?
    cells=$(awk '/^ *cells:/ {print $2; exit}' "$c/checkMesh.log" 2>/dev/null || true)
    exec_s=$(grep -o 'ExecutionTime = [0-9.]*' "$c/solver.log" 2>/dev/null | tail -1 | awk '{print $3}' || true)
    echo "nz$nz rc=$rc wall_s=$(( $(date +%s) - t0 )) solver_exec_s=$exec_s cells=$cells $(grep memory_peak_bytes "$c/run.log" || true)"
    (( rc == 0 )) || exit "$rc"
done
