#!/bin/bash
# rq6-margin-assign steps 1-2: tpu F2F and M3D stacks and PACT operators at tpu's die, and tpu's per-tier power on
# M2n's 1.10x stage (G3's power flow, vectorless).  bash gates/rq6/run_tpu_inputs.sh <out dir>
set -euo pipefail
cd "$(dirname "$0")/../.."
OUT=${1:?out dir}
TPU_UM=64.8  # tpu layout 64.789 um; 3D-ICE needs an exact n16 pitch (4.05 um)
STAGE=gates/m2/m2n/dry/runs/tt-v2/stage_1p10
export PYTHONPATH="tools;D:/Work/FYP-search/fyp/opentsense"
mkdir -p "$OUT"
python -B gates/m3d_part/power.py "$STAGE" "$OUT/power" default - "$TPU_UM"
for v in f2f m3d; do
    python -B -m f2fet stack --out "$OUT/stack_$v" --variant "$v" --n 16 --die-side-um "$TPU_UM" > /dev/null
    sha=$(python -B -c "import json,sys;print(json.load(open(sys.argv[1]))['stack_sha256'])" "$OUT/stack_$v/stack_meta.json")
    bash tools/f2fet/f2fet.sh --out "$OUT/op_$v" --in "stack=$OUT/stack_$v" --memory 3g --cpus 2 --timeout 1800 \
        -- operator --stack /in/stack --solver pact --out /out --stack-sha "$sha"
done
echo RQ6_TPU_INPUTS_DONE
