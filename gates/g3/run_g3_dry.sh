#!/bin/bash
# Write-only G3 Verilator simulation launch recipe; run from Git Bash under the owner's heavy slot:
# Dry (default crc32 idle):
#   C:/Users/rajul/.looptools/with_slot.sh D:/Work/open3d-thermal g3-dry heavy 6 90 0 \
#     gates/g3/dry-v1.log bash gates/g3/run_g3_dry.sh v1 \
#     D:/Work/FYP-search/fyp/opentsense
# Gated test set:
#   C:/Users/rajul/.looptools/with_slot.sh D:/Work/open3d-thermal g3-sim heavy 6 90 0 \
#     gates/g3/dry-v2.log bash gates/g3/run_g3_dry.sh v2 \
#     D:/Work/FYP-search/fyp/opentsense matmult-int md5sum nsichneu qrduino
# Arguments: version (vN), OpenTSense repo (holding pinned gates/g81b inputs), [programs... (default: crc32 idle)].
# Never launch outside the slot. Builds Verilator simv once in opentsense:g93a
# (sha256:76e26852...), then runs each program one unit at a time (A16/A17),
# retaining failed-unit cost receipts (L86).
# Prior cost (G81b): build 1,129 s, crc32 670 s, idle 348 s, test programs 668-969 s;
# dry v1 measured build 561 s, crc32 122 s, idle 44 s (0.03 GiB peak per run).
# Lints: A10/A14/A16/A17, L31/L42/L67/L72/L85/L86. No live source tree is mounted.
set -euo pipefail
[[ $# -ge 2 && $1 =~ ^v[1-9][0-9]*$ ]] || { echo 'usage: run_g3_dry.sh vN <opentsense-repo> [prog1 prog2 ...]'; exit 2; }
VERSION=$1
OTR=$(cd "$2" && pwd)
if [[ $# -ge 3 ]]; then
    PROGS=("${@:3}")
else
    PROGS=(crc32 idle)
fi
cd "$(dirname "$0")/../.."
ROOT=$(pwd)
OUT="$ROOT/gates/g3/record/$(date +%F)_dry_$VERSION"
mkdir -p "$(dirname "$OUT")"
mkdir "$OUT" || { echo 'record exists: use a new version, never overwrite'; exit 2; }
S="$OUT/stage"
G81B="$S/g81b"
SIM="$OUT/sim"
R="$OUT/results"
mkdir -p "$G81B" "$SIM" "$R"
IMG=sha256:76e2685256694157a3b1937008377de4f8554be7b712776f88dbbde878716e98
ACTIVE_CONTAINER=''
STATUS=FAILED
manifest() { (cd "$1" && find . -type f -print0 | LC_ALL=C sort -z | xargs -0 sha256sum); }
unchanged() {
    [[ -z $(find "$1" ! -type f ! -type d) ]] && manifest "$1" | cmp -s - "$2"
}
finish() {
    local rc=$?
    trap - EXIT
    if [[ -n $ACTIVE_CONTAINER ]]; then docker stop --time 5 "$ACTIVE_CONTAINER" >> "$OUT/run.log" 2>&1 || true; fi
    if [[ -f $OUT/stage.sha256 ]] && ! unchanged "$S" "$OUT/stage.sha256"; then
        echo 'staged inputs changed' >> "$OUT/run.log"; rc=3; STATUS=FAILED
    fi
    if [[ -f $OUT/plan.sha256 ]] && ! unchanged "$OUT/plan" "$OUT/plan.sha256"; then
        echo 'prepared plan inputs changed' >> "$OUT/run.log"; rc=3; STATUS=FAILED
    fi
    printf 'status=%s rc=%s\n' "$STATUS" "$rc" > "$OUT/status.txt.partial"
    mv "$OUT/status.txt.partial" "$OUT/status.txt"
    if [[ $STATUS == COMPLETE && $rc == 0 ]]; then
        (cd "$OUT" && find . -type f ! -name 'complete.sha256*' ! -name 'run.log' -print0 \
            | LC_ALL=C sort -z | xargs -0 sha256sum) > "$OUT/complete.sha256.partial"
        mv "$OUT/complete.sha256.partial" "$OUT/complete.sha256"
    fi
    echo "record $OUT; status=$STATUS rc=$rc"
    exit "$rc"
}
trap finish EXIT

cp gates/g3/dry_adapter.py gates/g3/inspect_netlist.py gates/g3/smoke.py gates/g3/run_g3_dry.sh gates/g3/test_g3_smoke.py gates/g3/draft.md "$S/"
cp gates/g1/runs/g1-v1-r1/flow_results.tgz "$S/"
cp "$OTR/gates/g81b/tb/ibex_tb_g81b.v" "$G81B/ibex_tb_g81b.v"
cp "$OTR/gates/g81b/tb/main.cpp" "$G81B/main.cpp"
cp "$OTR/gates/g81b/runs/main/sim/models.v" "$G81B/models.v"
for PROG in "${PROGS[@]}"; do
    cp "$OTR/gates/g81b/runs/main/sw/${PROG}.hex" "$G81B/${PROG}.hex"
done
[[ -z $(find "$S" ! -type f ! -type d) ]] || { echo 'staged special file'; exit 2; }
manifest "$S" > "$OUT/stage.sha256"

export PYTHONDONTWRITEBYTECODE=1
python -B "$S/smoke.py" prepare "$S/flow_results.tgz" "$G81B" "$OUT" --programs "${PROGS[@]}" >> "$OUT/run.log" 2>&1
manifest "$OUT/plan" > "$OUT/plan.sha256"

[[ $(docker image inspect "$IMG" --format '{{.Id}}') == "$IMG" ]] || { echo 'image identity mismatch'; exit 2; }
host_path() { (cd "$1" && pwd -W); }
SHOST=$(host_path "$S")
OHOST=$(host_path "$OUT")

DEADLINE=$(( $(date +%s) + 5400 ))

# Stage 2a: Verilator build once.
LEFT=$(( DEADLINE - $(date +%s) ))
(( LEFT > 60 )) || { echo 'budget exhausted before build' >> "$OUT/run.log"; exit 124; }
BUILD_CAP=2400
(( BUILD_CAP > LEFT - 30 )) && BUILD_CAP=$(( LEFT - 30 ))
ACTIVE_CONTAINER="g3-dry-${VERSION}-build-$$"
MSYS_NO_PATHCONV=1 timeout -k 10 "$((BUILD_CAP + 20))" docker run --rm --init \
    --name "$ACTIVE_CONTAINER" --stop-timeout 5 --network none --cgroupns private \
    --memory 6g --memory-swap 6g --cpus 4 \
    -e PYTHONDONTWRITEBYTECODE=1 -e OPENTSENSE_IMAGE="$IMG" \
    -v "$SHOST:/stage:ro" -v "$OHOST:/out" \
    "$IMG" python -B /stage/smoke.py build /out/manifest.json /out/plan /out/sim --timeout "$BUILD_CAP" \
    >> "$OUT/run.log" 2>&1 && RC=0 || RC=$?
ACTIVE_CONTAINER=''
printf 'build rc=%s\n' "$RC" >> "$OUT/run.log"
(( RC == 0 )) || exit 1

# Stage 2b: per-program simulation units (A16: one unit per container; A17: resume).
FAILED=0
for PROG in "${PROGS[@]}"; do
    unchanged "$S" "$OUT/stage.sha256" && unchanged "$OUT/plan" "$OUT/plan.sha256" || exit 3
    LEFT=$(( DEADLINE - $(date +%s) ))
    (( LEFT > 60 )) || { echo "budget exhausted before $PROG" >> "$OUT/run.log"; exit 124; }
    UNIT_CAP=2400
    (( UNIT_CAP > LEFT - 30 )) && UNIT_CAP=$(( LEFT - 30 ))
    ACTIVE_CONTAINER="g3-dry-${VERSION}-${PROG}-$$"
    MSYS_NO_PATHCONV=1 timeout -k 10 "$((UNIT_CAP + 20))" docker run --rm --init \
        --name "$ACTIVE_CONTAINER" --stop-timeout 5 --network none --cgroupns private \
        --memory 6g --memory-swap 6g --cpus 4 \
        -e PYTHONDONTWRITEBYTECODE=1 -e OPENTSENSE_IMAGE="$IMG" \
        -v "$SHOST:/stage:ro" -v "$OHOST:/out" \
        "$IMG" python -B /stage/smoke.py run /out/manifest.json /out/plan /out/sim "$PROG" "/out/results/$PROG" \
        --timeout "$UNIT_CAP" >> "$OUT/run.log" 2>&1 && RC=0 || RC=$?
    if (( RC != 0 )); then
        docker stop --time 5 "$ACTIVE_CONTAINER" >> "$OUT/run.log" 2>&1 || true
        FAILED=1
    fi
    ACTIVE_CONTAINER=''
    printf '%s rc=%s\n' "$PROG" "$RC" >> "$OUT/run.log"
done
(( FAILED == 0 )) || exit 1

# Stage 3: verify positive completion markers and VCD timestamps against pinned dry_plan.json.
unchanged "$S" "$OUT/stage.sha256" && unchanged "$OUT/plan" "$OUT/plan.sha256" || exit 3
python -B "$S/smoke.py" check "$OUT/manifest.json" "$OUT/plan" "$R" >> "$OUT/run.log" 2>&1
STATUS=COMPLETE
