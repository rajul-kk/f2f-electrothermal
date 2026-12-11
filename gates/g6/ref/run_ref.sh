#!/bin/bash
# G6 OpenFOAM die-temperature reference, one case in the pinned v2412 image: write (host), mesh + split + per-tile
# cellSets (container), solve (container), post (host: die peak, convergence, energy balance -> OUT/ref.json).
#   bash gates/g6/ref/run_ref.sh {parity|full} vN POWER UNIT [--refine 2] [--second-order]
#   bash gates/g6/ref/run_ref.sh window vN POWER UNIT BASE_CASE     (frozen-flow restart of a converged full case)
# `full` is a heavy job (coarse v3: 1,456 s, 344 MB): run it under C:/Users/rajul/.looptools/with_slot.sh.
set -euo pipefail
[[ $# -ge 4 && $1 =~ ^(parity|full|window)$ && $2 =~ ^v[1-9][0-9]*$ ]] || {
    echo 'usage: run_ref.sh {parity|full|window} vN POWER UNIT [--refine R] [--second-order | BASE_CASE]'; exit 2; }
cd "$(dirname "$0")/../../.."
kind=$1 ver=$2 power=$3 unit=$4
shift 4

IMG=opencfd/openfoam-default@sha256:adbf625ac47ed81b34018602a6caeb4076bfacc2046b2f8cd36f82adb376946b
PKG=gates/g4/record/2026-11-22_dry_v1/stage/pkg
OUT=gates/g6/runs/ref_${kind}_$ver
CASE="$OUT/case"
[[ ! -e $OUT ]] || { echo "$OUT exists: use a new version"; exit 1; }
mkdir -p "$OUT"
sha256sum gates/g6/ref/make_ref.py gates/g6/ref/run_ref.sh gates/g6/coarse/make_case.py gates/g6/coarse/post.py \
    gates/g6/dry/scale_screen.py > "$OUT/inputs.sha256"
echo "image $IMG" >> "$OUT/inputs.sha256"
echo "args $kind $ver $power $unit $*" >> "$OUT/inputs.sha256"

cname=""
cleanup() { [[ -z $cname ]] || docker rm -f "$cname" > /dev/null 2>&1 || true; }
trap cleanup EXIT INT TERM

sources='for r in upper bottom; do topoSet -region $r > topoSet_$r.log 2>&1 || exit 9; done'
if [[ $kind == window ]]; then
    PYTHONPATH="$PKG" python -B gates/g6/ref/make_ref.py window "$1" "$CASE" "$power" "$unit" > "$OUT/write.json"
    steps="$sources"
else
    PYTHONPATH="$PKG" python -B gates/g6/ref/make_ref.py write "$CASE" "$kind" "$power" "$unit" "$@" > "$OUT/write.json"
    steps='blockMesh > blockMesh.log 2>&1 \
        && topoSet > topoSet1.log 2>&1 \
        && subsetMesh keepCells -patch exposed -overwrite > subsetMesh.log 2>&1 \
        && foamDictionary constant/polyMesh/boundary -entry entry0/exposed/type -set wall > foamDictionary.log 2>&1 \
        && foamDictionary constant/polyMesh/boundary -entry entry0/exposed/inGroups -set "1(wall)" >> foamDictionary.log 2>&1 \
        && topoSet > topoSet2.log 2>&1 \
        && splitMeshRegions -cellZones -overwrite > splitMeshRegions.log 2>&1 \
        && checkMesh -allRegions > checkMesh.log 2>&1 \
        && for r in upper bottom lid; do postProcess -func writeCellCentres -region $r -time 0 > centres_$r.log 2>&1 \
            || exit 9; done \
        && for r in upper bottom; do postProcess -func writeCellVolumes -region $r -time 0 > volumes_$r.log 2>&1 \
            || exit 9; done \
        && '"$sources"
fi

# Container: (mesh, keep the region cells, split, check, die cell centres and volumes,) per-tile cellSets, solve.
cname="g6-ref-$kind-$ver"
t0=$(date +%s)
MSYS_NO_PATHCONV=1 timeout -k 10 28800 docker run --rm --init --name "$cname" --network none \
    --memory 6g --memory-swap 6g -v "$(pwd -W)/$CASE:/case" "$IMG" \
    bash -c "cd /case && $steps"' && chtMultiRegionSimpleFoam > solver.log 2>&1;
        rc=$?; echo "memory_peak_bytes $(cat /sys/fs/cgroup/memory.peak 2>/dev/null)"; exit $rc' \
    > "$OUT/run.log" 2>&1 && rc=0 || rc=$?
cname=""
echo "run rc=$rc wall_s=$(( $(date +%s) - t0 )) $(grep memory_peak_bytes "$OUT/run.log" || true)"
(( rc == 0 )) || exit "$rc"
if [[ $kind != window ]]; then
    # checkMesh must see 3 geometric directions in every region (catches an empty exposed patch).
    n_regions=$(grep -c '^Mesh stats' "$CASE/checkMesh.log")
    n_3d=$(grep -c 'Mesh has 3 geometric (non-empty/wedge) directions (1 1 1)' "$CASE/checkMesh.log")
    echo "cells_per_region=[$(awk '/^ *cells:/ {printf "%s ", $2}' "$CASE/checkMesh.log")]"
    (( n_regions == n_3d )) || { echo "ERROR: $n_3d of $n_regions regions are 3D in checkMesh.log" >&2; exit 1; }
fi

PYTHONPATH="$PKG" python -B gates/g6/ref/make_ref.py post "$CASE" "$OUT" && rc=0 || rc=$?
echo "post rc=$rc"
python -c "import json,sys; d=json.load(open(sys.argv[1])); d.pop('meta'); print(json.dumps(d, indent=1))" "$OUT/ref.json"
exit "$rc"
