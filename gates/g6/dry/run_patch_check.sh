#!/bin/bash
# G6 solver-patch check: build the patched image if needed, run patch_check.py in the base and the patched image,
# compare on the host. Heavy slot:
#   C:/Users/rajul/.looptools/with_slot.sh D:/Work/open3d-thermal g6-patch heavy 3 40 600 gates/g6/dry/patch-vN.log \
#     bash gates/g6/dry/run_patch_check.sh vN
set -euo pipefail
[[ $# == 1 && $1 =~ ^v[1-9][0-9]*$ ]] || { echo 'usage: run_patch_check.sh vN'; exit 2; }
cd "$(dirname "$0")/../../.."
BASE=sha256:76e2685256694157a3b1937008377de4f8554be7b712776f88dbbde878716e98
PKG=gates/g4/record/2026-11-22_dry_v1/stage/pkg
OUT=gates/g6/runs/patch_$1
[[ ! -e $OUT ]] || { echo "$OUT exists: use a new version"; exit 1; }
mkdir -p "$OUT"
bash gates/g6/solvers/build.sh
NEW=$(cat gates/g6/solvers/image.id)
sha256sum gates/g6/dry/patch_check.py gates/g6/dry/run_patch_check.sh gates/g6/solvers/Dockerfile \
    gates/g6/solvers/*.patch > "$OUT/inputs.sha256"
echo "base $BASE" >> "$OUT/inputs.sha256"; echo "patched $NEW" >> "$OUT/inputs.sha256"
for pair in "base $BASE" "patched $NEW"; do
    set -- $pair
    MSYS_NO_PATHCONV=1 timeout -k 10 1800 docker run --rm --init --name "g6-patch-$1-$$" --network none \
        --memory 6g --memory-swap 6g --cpus 4 -e OMP_NUM_THREADS=4 -e OPENBLAS_NUM_THREADS=4 \
        -e PYTHONDONTWRITEBYTECODE=1 -e PYTHONPATH="/repo/$PKG" \
        -v "$(pwd -W):/repo:ro" -v "$(pwd -W)/$OUT:/out" \
        "$2" python -B /repo/gates/g6/dry/patch_check.py run /out "$1" > "$OUT/$1.log" 2>&1 && rc=0 || rc=$?
    # timeout kills only the docker client; remove the container so it cannot outlive the slot
    if (( rc == 124 || rc == 137 )); then docker rm -f "g6-patch-$1-$$" > /dev/null 2>&1 || true; fi
    echo "$1 rc=$rc"
    (( rc == 0 )) || exit "$rc"
done
PYTHONPATH=gates/g5/runs/otsnap python -B gates/g6/dry/patch_check.py compare "$OUT" > "$OUT/compare.log" 2>&1 && rc=0 || rc=$?
echo "compare rc=$rc"
exit "$rc"
