#!/bin/bash
# a9-m3d-stack dry (no bar): F2F n16 vs M3D n16 (MIV fraction 0, 6e-4, and 1.9e-3 from MIV D1's 2,077 cuts) on G3 v3-tt training maps; PACT operators
# and margins in f2fet's pinned container, one at a time.  bash gates/m3d/run_dry.sh <out dir>
set -euo pipefail
cd "$(dirname "$0")/../.."
OUT=${1:?out dir}
G92E=/d/Work/FYP-search/fyp/opentsense/gates/g92e/record/asap7/result.json
G3=gates/g3/record/2026-11-23_power_v3
export PYTHONPATH="tools;D:/Work/FYP-search/fyp/opentsense"
mkdir -p "$OUT"
python -B -m f2fet stack --out "$OUT/stack_f2f" > /dev/null
python -B -m f2fet stack --out "$OUT/stack_m3d_f0" --variant m3d > /dev/null
python -B -m f2fet stack --out "$OUT/stack_m3d_f6e-4" --variant m3d --miv-fraction 6e-4 > /dev/null
python -B -m f2fet stack --out "$OUT/stack_m3d_f1.9e-3" --variant m3d --miv-fraction 1.9e-3 > /dev/null
for u in default crc32/w000 crc32/w001 crc32/w002 crc32/w003 idle/w000 idle/w001 idle/w002 idle/w003; do
    python -B -m f2fet power --out "$OUT/power/${u//\//__}" --g3-dir "$G3" --unit "$u" --power-source v3-tt > /dev/null
done
for s in f2f m3d_f0 m3d_f6e-4 m3d_f1.9e-3; do
    sha=$(python -B -c "import json,sys;print(json.load(open(sys.argv[1]))['stack_sha256'])" "$OUT/stack_$s/stack_meta.json")
    bash tools/f2fet/f2fet.sh --out "$OUT/op_$s" --in "stack=$OUT/stack_$s" --memory 3g --cpus 2 --timeout 600 \
        -- operator --stack /in/stack --solver pact --out /out --stack-sha "$sha"
    for pw in "$OUT"/power/*/; do
        u=$(basename "$pw")
        bash tools/f2fet/f2fet.sh --out "$OUT/margin_${s}__$u" --in "op=$OUT/op_$s" --in "pw=$pw" --in "g92e=$G92E" \
            --memory 1g --cpus 2 --timeout 180 -- margin --operator /in/op --power /in/pw --leak-curve /in/g92e --out /out
    done
done
python -B gates/m3d/compare.py "$OUT" > "$OUT/compare.json"
echo M3D_DRY_DONE
