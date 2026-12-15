#!/bin/bash
# a12-heat-tiled step 3: F2F and M3D stacks for 16 x 16 and 32 x 32 arrays of tpu's 3D die (64.789 um, M2n's
# 6_final.odb), one f2fet grid cell per tpu; one PACT operator each in f2fet's pinned container, one at a time.
#   bash gates/a12/heat/run_tiled.sh <out dir>
set -euo pipefail
cd "$(dirname "$0")/../../.."
OUT=${1:?out dir}
TPU_UM=64.789
export PYTHONPATH="tools;D:/Work/FYP-search/fyp/opentsense"
mkdir -p "$OUT"
for n in 16 32; do
    side=$(python -c "print(round($n * $TPU_UM, 3))")
    for v in f2f m3d; do
        s="${v}_n$n"
        python -B -m f2fet stack --out "$OUT/stack_$s" --variant "$v" --n "$n" --die-side-um "$side" > /dev/null
        sha=$(python -B -c "import json,sys;print(json.load(open(sys.argv[1]))['stack_sha256'])" "$OUT/stack_$s/stack_meta.json")
        bash tools/f2fet/f2fet.sh --out "$OUT/op_$s" --in "stack=$OUT/stack_$s" --memory 2g --cpus 2 --timeout 3600 \
            -- operator --stack /in/stack --solver pact --out /out --stack-sha "$sha"
    done
done
echo HEAT_TILED_OPS_DONE
