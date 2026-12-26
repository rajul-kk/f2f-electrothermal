#!/usr/bin/env bash
# RQ7 generalisation gate (gen_registration.md): gen_dry.py's seven cells on held-out w001-w003, then gen_evaluate.py.
# Usage, under a medium slot: launch.py <repo> rq7-gen-gate medium 4 <min> <wait> <log> bash gates/rq7/run_gen_gate.sh [out]
set -euo pipefail
cd "$(dirname "$0")/../.."
export PYTHONPATH="tools;D:/Work/FYP-search/fyp/opentsense"
OUT=${1:-gates/rq7/runs/gen_gate}
PROBE=gates/a12/heat/runs/probe_v1
ADV=gates/rq7/runs/gen_dry/op_f2f_adverse
W=${WORKERS:-6}  # the result does not depend on it (seeded mappings, certified brackets)
CURVE=D:/Work/FYP-search/fyp/opentsense/gates/g92e/record/asap7/result.json  # pairing_sweep.G92E, outside this repo
echo "383d07de2689dbbaa07bfe167102f50204ce3570469be54ac9ffade6a6b15919 *$CURVE" | sha256sum -c --quiet
mkdir -p "$OUT"
run() {  # name, then gen_dry.py's arguments after <out.json>; a finished case is kept on resume
    [ -s "$OUT/$1.json" ] && return
    python -B gates/rq7/gen_dry.py "$PROBE" "$OUT/$1.json.part" "${@:2}"
    mv "$OUT/$1.json.part" "$OUT/$1.json"
}
for w in w001 w002 w003; do
    run "busy32_$w" 3200 busy32 300 "$W" 120 "$w"
    run "half16_$w" 3200 half16 300 "$W" 120 "$w"
    run "hot358_$w" 3200 base 358.15 "$W" 120 "$w"
    run "adverse_$w" 3200 base 300 "$W" 120 "$w" "f2f_adverse=$ADV"
done
python -B gates/rq7/gen_evaluate.py "$OUT/result.json" "$OUT"/*_w00?.json
echo RQ7_GEN_GATE_DONE
