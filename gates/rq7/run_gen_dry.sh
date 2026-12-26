#!/usr/bin/env bash
# rq7-gen-dry: gen_dry.py on training window w000 at 3.2 mm: two job mixes, the hot ambient, the adverse F2F stack.
# Usage, under a medium slot: launch.py <repo> rq7-gen-dry medium 4 <min> <wait> <log> bash gates/rq7/run_gen_dry.sh [out]
set -euo pipefail
cd "$(dirname "$0")/../.."
export PYTHONPATH="tools;D:/Work/FYP-search/fyp/opentsense"
OUT=${1:-gates/rq7/runs/gen_dry}
W=${WORKERS:-6}
PROBE=gates/a12/heat/runs/probe_v1
mkdir -p "$OUT"
run() {  # name, then gen_dry.py's arguments after <out.json>; a finished case is kept on resume
    [ -s "$OUT/$1.json" ] && return
    python -B gates/rq7/gen_dry.py "$PROBE" "$OUT/$1.json.part" "${@:2}"
    mv "$OUT/$1.json.part" "$OUT/$1.json"
}
run busy32 3200 busy32 300 "$W" 120 w000
run half16 3200 half16 300 "$W" 120 w000
run hot358 3200 base 358.15 "$W" 120 w000
ADV="$OUT/stack_f2f_adverse"
if [ ! -s "$OUT/op_f2f_adverse/R.npz" ]; then
    python -B -m f2fet stack --out "$ADV" --n 16 --die-side-um 3200 --beol-k 1.0 --beol-thickness-scale 2.0 --hybrid-r 12 > /dev/null
    sha=$(python -B -c "import json,sys;print(json.load(open(sys.argv[1]))['stack_sha256'])" "$ADV/stack_meta.json")
    bash tools/f2fet/f2fet.sh --out "$OUT/op_f2f_adverse" --in "stack=$ADV" --memory 2g --cpus 2 --timeout 3600 \
        -- operator --stack /in/stack --solver pact --out /out --stack-sha "$sha"
fi
run adverse 3200 base 300 "$W" 120 w000 "f2f_adverse=$OUT/op_f2f_adverse"
echo RQ7_GEN_DRY_DONE
