#!/usr/bin/env bash
# RQ1 hotspot check: F2F and M3D stacks at n16 and n32, PACT and 3D-ICE steady solves in the pinned solver image.
# Usage: with_slot.sh <repo> rq1-hotspot medium <GB> 60 <wait> <log> bash gates/rq1/run_hotspot.sh <out dir> [grids] [docker memory]
# grids default "16 32" with 5500m (PACT n32 F2F peaks at 4,623 MiB); "16" alone fits 2500m.
set -euo pipefail
cd "$(dirname "$0")/../.."
OUT=${1:?out dir}
NS=${2:-16 32}
MEM=${3:-5500m}
OTS=D:/Work/FYP-search/fyp/opentsense
export PYTHONPATH="tools;$OTS"
IMG=$(python -c "import f2fet; print(f2fet.IMAGE)")
mkdir -p "$OUT/stacks"
for n in $NS; do
    python -B -m f2fet stack --out "$OUT/stacks/stack_f2f_n$n" --n "$n" > /dev/null
    python -B -m f2fet stack --out "$OUT/stacks/stack_m3d_n$n" --n "$n" --variant m3d > /dev/null
done
sha256sum gates/rq1/hotspot.py gates/grid64/grid_check.py "$OUT"/stacks/*/stack.yaml > "$OUT/inputs.sha256"
echo "image $IMG" >> "$OUT/inputs.sha256"
trap 'docker rm -f "rq1-$$" > /dev/null 2>&1 || true' EXIT
HOST_PWD="$(pwd -W 2>/dev/null || pwd)"
MSYS_NO_PATHCONV=1 docker run --rm --init --name "rq1-$$" --network none --memory "$MEM" --memory-swap "$MEM" \
    -e PYTHONDONTWRITEBYTECODE=1 -e PYTHONPATH=/repo/tools:/ots:/repo/gates/grid64 \
    -v "$HOST_PWD:/repo:ro" -v "$OTS:/ots:ro" -v "$HOST_PWD/$OUT:/out" \
    "$IMG" python -B /repo/gates/rq1/hotspot.py /out/stacks /out/hotspot.json $NS
