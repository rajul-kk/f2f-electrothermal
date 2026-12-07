#!/bin/bash
# G6 re-scope screen (scale_screen.py) in the v6 patched solver image, then the summary on the host. Heavy slot:
#   C:/Users/rajul/.looptools/with_slot.sh D:/Work/open3d-thermal g6-scale heavy 3 30 600 gates/g6/dry/scale-vN.log \
#     bash gates/g6/dry/run_scale_screen.sh vN
set -euo pipefail
[[ $# == 1 && $1 =~ ^v[1-9][0-9]*$ ]] || { echo 'usage: run_scale_screen.sh vN'; exit 2; }
cd "$(dirname "$0")/../../.."
IMG=sha256:a3df16665555139fa329b17bb733f800cf809f55d2f22619e165c84b6f1c39c3   # v6 patched (record 2026-11-28_patch_check_v6)
PKG=gates/g4/record/2026-11-22_dry_v1/stage/pkg
OUT=gates/g6/runs/scale_$1
[[ ! -e $OUT ]] || { echo "$OUT exists: use a new version"; exit 1; }
grep -qxF "$(sha256sum gates/g6/dry/patch_check.py)" gates/g6/record/2026-11-28_patch_check_v6/inputs_v6.sha256 \
    || { echo "patch_check.py differs from the v6 record"; exit 1; }
mkdir -p "$OUT"
sha256sum gates/g6/dry/scale_screen.py gates/g6/dry/patch_check.py gates/g6/dry/run_scale_screen.sh > "$OUT/inputs.sha256"
echo "image $IMG" >> "$OUT/inputs.sha256"
MSYS_NO_PATHCONV=1 timeout -k 10 1800 docker run --rm --init --name "g6-scale-$$" --network none \
    --memory 6g --memory-swap 6g --cpus 4 -e OMP_NUM_THREADS=4 -e OPENBLAS_NUM_THREADS=4 \
    -e PYTHONDONTWRITEBYTECODE=1 -e PYTHONPATH="/repo/$PKG" \
    -v "$(pwd -W):/repo:ro" -v "$(pwd -W)/$OUT:/out" \
    "$IMG" python -B /repo/gates/g6/dry/scale_screen.py run /out > "$OUT/run.log" 2>&1 && rc=0 || rc=$?
# timeout kills only the docker client; remove the container so it cannot outlive the slot
if (( rc == 124 || rc == 137 )); then docker rm -f "g6-scale-$$" > /dev/null 2>&1 || true; fi
echo "run rc=$rc"
(( rc == 0 )) || exit "$rc"
PYTHONPATH="$PKG" python -B gates/g6/dry/scale_screen.py compare "$OUT" > "$OUT/compare.log" 2>&1 && rc=0 || rc=$?
echo "compare rc=$rc"
exit "$rc"
