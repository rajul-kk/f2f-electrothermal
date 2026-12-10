#!/bin/bash
# G6 coarse conjugate OpenFOAM dry run (decision 20): copper lid + 30x30 mm aluminium plate-fin sink + forced air
# at 2 m/s, ~203k cells, 1500 SIMPLE iterations (checkpoints at 1000 & 1500), in the pinned OpenFOAM v2412 image.
# Pass 1 meshes, rewrites subsetMesh's exposed patch from empty to wall, splits regions, checks 3 geometric
# directions per region, and writes lid face centres; host sets the 10 W G3 crc32/w000 flux; Pass 2 solves;
# host validates convergence & energy balance and writes post.json (plus h_eff_n16.npy only on pass). Heavy slot:
#   C:/Users/rajul/.looptools/with_slot.sh D:/Work/open3d-thermal g6-coarse heavy 3 90 240 gates/g6/coarse/coarse-vN.log \
#     bash gates/g6/coarse/run_coarse.sh vN
set -euo pipefail
[[ $# == 1 && $1 =~ ^v[1-9][0-9]*$ ]] || { echo 'usage: run_coarse.sh vN'; exit 2; }
cd "$(dirname "$0")/../../.."

IMG=opencfd/openfoam-default@sha256:adbf625ac47ed81b34018602a6caeb4076bfacc2046b2f8cd36f82adb376946b
PKG=gates/g4/record/2026-11-22_dry_v1/stage/pkg
OUT=gates/g6/runs/coarse_$1
CASE="$OUT/case"

[[ ! -e $OUT ]] || { echo "$OUT exists: use a new version"; exit 1; }
mkdir -p "$OUT"

sha256sum \
    gates/g6/coarse/make_case.py \
    gates/g6/coarse/post.py \
    gates/g6/coarse/run_coarse.sh \
    gates/g6/coarse/compare_screen.py \
    gates/g6/dry/scale_screen.py \
    gates/g6/dry/patch_check.py \
    gates/g6/v1_check.py \
    > "$OUT/inputs.sha256"
echo "image $IMG" >> "$OUT/inputs.sha256"

cname=""
cleanup() {
    if [[ -n "$cname" ]]; then
        docker rm -f "$cname" > /dev/null 2>&1 || true
    fi
}
trap cleanup EXIT INT TERM

# 1. Host: write case tree (placeholder q = 0 on lidBottom).
PYTHONPATH="$PKG" python -B gates/g6/coarse/make_case.py "$CASE" > "$OUT/make_case.log" 2>&1
cat "$OUT/make_case.log"

# 2. Container Pass 1: mesh, split regions, checkMesh, write lid face centres.
cname="g6-coarse-$1-mesh"
t0=$(date +%s)
MSYS_NO_PATHCONV=1 timeout -k 10 1800 docker run --rm --init --name "$cname" --network none \
    --memory 6g --memory-swap 6g \
    -v "$(pwd -W)/$CASE:/case" "$IMG" \
    bash -c 'cd /case \
        && blockMesh > blockMesh.log 2>&1 \
        && topoSet > topoSet1.log 2>&1 \
        && subsetMesh keepCells -patch exposed -overwrite > subsetMesh.log 2>&1 \
        && foamDictionary constant/polyMesh/boundary -entry entry0/exposed/type -set wall > foamDictionary.log 2>&1 \
        && foamDictionary constant/polyMesh/boundary -entry entry0/exposed/inGroups -set "1(wall)" >> foamDictionary.log 2>&1 \
        && topoSet > topoSet2.log 2>&1 \
        && splitMeshRegions -cellZones -overwrite > splitMeshRegions.log 2>&1 \
        && checkMesh -allRegions > checkMesh.log 2>&1 \
        && postProcess -func writeCellCentres -region lid -time 0 > writeCentres.log 2>&1; \
        rc=$?; echo "memory_peak_bytes $(cat /sys/fs/cgroup/memory.peak 2>/dev/null)"; exit $rc' \
    > "$OUT/mesh_run.log" 2>&1 && rc=0 || rc=$?
if (( rc == 124 || rc == 137 )); then cleanup; fi
cname=""

cells_total=$(awk '/^ *cells:/ {s+=$2} END {print s+0}' "$CASE/checkMesh.log" 2>/dev/null || echo 0)
cells_list=$(awk '/^ *cells:/ {printf "%s ", $2}' "$CASE/checkMesh.log" 2>/dev/null || true)
echo "mesh rc=$rc wall_s=$(( $(date +%s) - t0 )) cells_total=$cells_total cells_per_region=[${cells_list% }] $(grep memory_peak_bytes "$OUT/mesh_run.log" || true)"
(( rc == 0 )) || exit "$rc"

# Verify checkMesh reports 3 geometric directions for every region (catches empty-patch regressions).
for region in air lid sink; do
    if ! awk -v r="$region" '
        { sub(/\r$/, "") }
        /^Mesh stats / { in_r = ($3 == r) }
        in_r && /Mesh has 3 geometric \(non-empty\/wedge\) directions \(1 1 1\)/ { ok = 1 }
        END { exit(ok ? 0 : 1) }
    ' "$CASE/checkMesh.log"; then
        echo "ERROR: checkMesh did not report 3 geometric directions for region $region" >&2
        exit 1
    fi
done

# 3. Host: map G3 crc32/w000 TT 10 W die power onto lidBottom face centres.
PYTHONPATH="$PKG" python -B gates/g6/coarse/make_case.py --set-flux "$CASE" > "$OUT/set_flux.log" 2>&1
cat "$OUT/set_flux.log"

# 4. Container Pass 2: steady conjugate solve (1500 SIMPLE iterations with energyCoupling).
cname="g6-coarse-$1-solve"
t0=$(date +%s)
MSYS_NO_PATHCONV=1 timeout -k 10 14400 docker run --rm --init --name "$cname" --network none \
    --memory 6g --memory-swap 6g \
    -v "$(pwd -W)/$CASE:/case" "$IMG" \
    bash -c 'cd /case && chtMultiRegionSimpleFoam > solver.log 2>&1; rc=$?; \
        echo "memory_peak_bytes $(cat /sys/fs/cgroup/memory.peak 2>/dev/null)"; exit $rc' \
    > "$OUT/solve_run.log" 2>&1 && rc=0 || rc=$?
if (( rc == 124 || rc == 137 )); then cleanup; fi
cname=""

exec_s=$(grep -o 'ExecutionTime = [0-9.]*' "$CASE/solver.log" 2>/dev/null | tail -1 | awk '{print $3}' || true)
iters=$(awk '/^Time = / {t=$3} END {print t}' "$CASE/solver.log" 2>/dev/null || true)
echo "solve rc=$rc wall_s=$(( $(date +%s) - t0 )) solver_exec_s=${exec_s:-na} iters=${iters:-na} cells_total=$cells_total $(grep memory_peak_bytes "$OUT/solve_run.log" || true)"
(( rc == 0 )) || exit "$rc"

# 5. Host: post-process h_eff_n16.npy + energy-balance check + post.json.
PYTHONPATH="$PKG" python -B gates/g6/coarse/post.py "$CASE" --out "$OUT" > "$OUT/post.log" 2>&1 && rc=0 || rc=$?
echo "post rc=$rc"
cat "$OUT/post.log"
exit "$rc"
