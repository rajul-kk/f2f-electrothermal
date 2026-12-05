#!/bin/bash
# Build the patched solver image if needed and run amp_probe.py in it. Heavy slot:
#   C:/Users/rajul/.looptools/with_slot.sh D:/Work/open3d-thermal g6-amp heavy 3 30 600 gates/g6/dry/amp-vN.log \
#     bash gates/g6/dry/run_amp_probe.sh vN
set -euo pipefail
[[ $# == 1 && $1 =~ ^v[1-9][0-9]*$ ]] || { echo 'usage: run_amp_probe.sh vN'; exit 2; }
cd "$(dirname "$0")/../../.."
PKG=gates/g4/record/2026-11-22_dry_v1/stage/pkg
OUT=gates/g6/runs/amp_$1
[[ ! -e $OUT ]] || { echo "$OUT exists: use a new version"; exit 1; }
mkdir -p "$OUT"
bash gates/g6/solvers/build.sh
NEW=$(cat gates/g6/solvers/image.id)
sha256sum gates/g6/dry/amp_probe.py gates/g6/dry/patch_check.py gates/g6/solvers/*.patch > "$OUT/inputs.sha256"
echo "patched $NEW" >> "$OUT/inputs.sha256"
MSYS_NO_PATHCONV=1 timeout -k 10 1800 docker run --rm --init --name "g6-amp-$$" --network none \
    --memory 6g --memory-swap 6g --cpus 4 -e OMP_NUM_THREADS=4 -e OPENBLAS_NUM_THREADS=4 \
    -e PYTHONDONTWRITEBYTECODE=1 -e PYTHONPATH="/repo/$PKG" \
    -v "$(pwd -W):/repo:ro" -v "$(pwd -W)/$OUT:/out" \
    "$NEW" python -B /repo/gates/g6/dry/amp_probe.py /out > "$OUT/amp.log" 2>&1 && rc=0 || rc=$?
if (( rc == 124 || rc == 137 )); then docker rm -f "g6-amp-$$" > /dev/null 2>&1 || true; fi
tail -2 "$OUT/amp.log"
exit "$rc"
