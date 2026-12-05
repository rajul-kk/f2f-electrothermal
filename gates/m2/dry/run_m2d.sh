#!/bin/bash
# M2d dry: five stack variants -> PACT operators and a 3D-ICE check (G2's solver image, G4 dry v1's staged package,
# so the f2f control can reproduce G4's pinned operator), then fixed points and s* on the host. Heavy slot:
#   C:/Users/rajul/.looptools/with_slot.sh D:/Work/open3d-thermal m2d heavy 3 30 60 gates/m2/dry/m2d-vN.log \
#     bash gates/m2/dry/run_m2d.sh vN
set -euo pipefail
[[ $# == 1 && $1 =~ ^v[1-9][0-9]*$ ]] || { echo 'usage: run_m2d.sh vN'; exit 2; }
cd "$(dirname "$0")/../../.."
IMG=sha256:76e2685256694157a3b1937008377de4f8554be7b712776f88dbbde878716e98
PKG=gates/g4/record/2026-11-22_dry_v1/stage/pkg
OUT=gates/m2/runs/m2d_$1
[[ ! -e $OUT ]] || { echo "$OUT exists: use a new version"; exit 1; }
mkdir -p "$OUT"
sha256sum gates/m2/dry/m2d.py gates/m2/dry/run_m2d.sh gates/g4/dry_loop.py gates/g5/g5.py > "$OUT/inputs.sha256"
NAME="m2d-$1-$$"
for stage in operators ice; do
    MSYS_NO_PATHCONV=1 timeout -k 10 1800 docker run --rm --init --name "$NAME-$stage" --network none \
        --memory 6g --memory-swap 6g --cpus 4 -e OMP_NUM_THREADS=4 -e OPENBLAS_NUM_THREADS=4 \
        -e PYTHONDONTWRITEBYTECODE=1 -e PYTHONPATH="/repo/$PKG" \
        -v "$(pwd -W):/repo:ro" -v "$(pwd -W)/$OUT:/out" \
        "$IMG" python -B /repo/gates/m2/dry/m2d.py "$stage" /out > "$OUT/$stage.log" 2>&1 && rc=0 || rc=$?
    # timeout kills only the docker client; remove the container so it cannot outlive the slot
    if (( rc == 124 || rc == 137 )); then docker rm -f "$NAME-$stage" > /dev/null 2>&1 || true; fi
    echo "$stage rc=$rc"
    (( rc == 0 )) || exit "$rc"
done
PYTHONPATH=gates/g5/runs/otsnap python -B gates/m2/dry/m2d.py fields "$OUT" > "$OUT/fields.log" 2>&1 && rc=0 || rc=$?
echo "fields rc=$rc"
exit "$rc"
