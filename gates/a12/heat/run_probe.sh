#!/bin/bash
# a12-heat-scale-probe (dry, no bar): F2F and M3D n16 stacks at several die sides; one PACT operator each in f2fet's
# pinned container, one at a time; then probe.py turns them into tier temperatures and delay factors.
#   bash gates/a12/heat/run_probe.sh <out dir>
set -euo pipefail
cd "$(dirname "$0")/../../.."
OUT=${1:?out dir}
export PYTHONPATH="tools;D:/Work/FYP-search/fyp/opentsense"
mkdir -p "$OUT"
for side in 52.352 200 800 3200; do
    for v in f2f m3d; do
        s="${v}_${side}"
        python -B -m f2fet stack --out "$OUT/stack_$s" --variant "$v" --die-side-um "$side" > /dev/null
        sha=$(python -B -c "import json,sys;print(json.load(open(sys.argv[1]))['stack_sha256'])" "$OUT/stack_$s/stack_meta.json")
        bash tools/f2fet/f2fet.sh --out "$OUT/op_$s" --in "stack=$OUT/stack_$s" --memory 2g --cpus 2 --timeout 900 \
            -- operator --stack /in/stack --solver pact --out /out --stack-sha "$sha"
    done
done
python -B gates/a12/heat/probe.py "$OUT" > "$OUT/probe.json"
echo HEAT_PROBE_DONE
