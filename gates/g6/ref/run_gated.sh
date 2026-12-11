#!/bin/bash
# G6 gated run: the 17 registered windows (power_v4: 16 sealed test windows + default) as frozen-flow restarts of the
# base flow, 3 at a time; the three solvers on each; then, once the dry chain's flow-model and mesh runs have ended,
# their solves and the pinned verdict -> gates/g6/runs/eval_gated/result.json. Any failed stage writes INVALID there.
#   C:/Users/rajul/.looptools/with_slot.sh D:/Work/open3d-thermal g6-gated medium 2 240 600 gates/g6/runs/gated.log \
#     bash gates/g6/ref/run_gated.sh
set -uo pipefail
main() {   # one function, so an edit mid-run cannot shift what bash reads next (L20)
cd "$(dirname "$0")/../../.."
R=gates/g6/runs
E=$R/eval_gated
BASE=$R/ref_full_v1/case
invalid() { mkdir -p "$E"; printf '{"verdict": "INVALID", "invalid_reasons": ["%s"]}\n' "$1" > "$E/result.json"
            echo "INVALID: $1"; exit 1; }
sha256sum -c --quiet gates/g6/ref/PINS.sha256 || invalid "pinned inputs changed"
[[ ! -e $E ]] || { echo "$E exists: the gated run is once only"; exit 1; }
units=(matmult-int/w000 matmult-int/w001 matmult-int/w002 matmult-int/w003 md5sum/w000 md5sum/w001 md5sum/w002
       md5sum/w003 nsichneu/w000 nsichneu/w001 nsichneu/w002 nsichneu/w003 qrduino/w000 qrduino/w001 qrduino/w002
       qrduino/w003 default)
jobs=() refs=()
for i in "${!units[@]}"; do jobs+=("v$((101 + i)) ${units[$i]}"); refs+=("$R/ref_window_v$((101 + i))"); done
printf '%s\n' "${jobs[@]}" | xargs -P 3 -L 1 sh -c \
    'bash gates/g6/ref/run_ref.sh window "$0" v4-tt-test "$1" '"$BASE"' > '"$R"'/gated-"$0".log 2>&1; rc=$?
     echo "window $0 $1 rc=$rc"; exit $rc' || invalid "a window run failed (gated-v1NN.log)"
bash gates/g6/ref/run_eval.sh "$E" "${refs[@]}" || invalid "solvers on the windows failed"
for _ in $(seq 360); do   # at most 12 h for the mesh (ref-dry.log) and flow-model (ref-flow-v4.log) runs
    grep -q '^full_v3 rc=' "$R/ref-dry.log" && grep -q '^rc=' "$R/ref-flow-v4.log" 2>/dev/null && break; sleep 120
done
grep -q '^full_v3 rc=0$' "$R/ref-dry.log" && grep -q '^rc=0$' "$R/ref-flow-v4.log" \
    || invalid "flow-model or mesh run failed or did not end within 12 h (ref-flow-v4.log, ref-dry.log)"
bash gates/g6/ref/run_eval.sh "$E" "$R/ref_full_v1" "$R/ref_full_v4" "$R/ref_full_v3" \
    || invalid "solvers on the validity runs failed"
PYTHONPATH=gates/g4/record/2026-11-22_dry_v1/stage/pkg python -B gates/g6/ref/evaluate.py verdict "$E" \
    "$R/ref_full_v1" "$R/ref_full_v4" "$R/ref_full_v3" "$R/ref_parity_v1" "${refs[@]}" \
    || invalid "verdict step failed"
echo "verdict rc=0"
}
main "$@"
