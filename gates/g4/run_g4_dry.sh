#!/bin/bash
# Write-only G4 launch recipe (G3 real tier power maps + G4 dry v1 operators);
# run from Git Bash under the owner's slot:
# Gated v4 (TT test windows + default, 17 units + control; dry v3 peak 0.10 GiB -> 1 GB claim, ~5 min -> 30 min):
#   C:/Users/rajul/.looptools/with_slot.sh D:/Work/open3d-thermal g4-gated heavy 1 30 0 \
#     gates/g4/gated-v1.log bash gates/g4/run_g4_dry.sh v4 \
#     D:/Work/FYP-search/fyp/opentsense \
#     gates/g3/record/2026-11-23_power_v4 gates/g4/record/2026-11-22_dry_v1 v4-tt-test
# Arguments: version (vN), OpenTSense repo, G3 power record dir, G4 v1 record dir (operators),
#   power source (dry_loop.G3_POWER_SOURCES: v2-ff, v3-tt, or v4-tt-test; pins manifest, corner note, label, units).
# Never launch outside the slot. Reuses G4 dry v1 verified operators (n16, n16v2) without
# rebuilding them. Runs the analytic control + one private-cgroup container per G3 unit on the same pinned
# image as v1 (sha256:76e26852...), with L88 1.5x expected-cost lines and failed-unit receipts.
# Lints: A3/A5/A7/A10/A14/A15/A16/A17/A21, L31/L42/L67/L85/L86/L88/L89/L90. No live source tree mounted.
set -euo pipefail
[[ $# == 5 && $1 =~ ^v[1-9][0-9]*$ && $5 =~ ^(v2-ff|v3-tt|v4-tt-test)$ ]] || {
    echo 'usage: run_g4_dry.sh vN <opentsense-repo> <g3-power-record> <g4-v1-record> v2-ff|v3-tt|v4-tt-test'
    exit 2
}
PSRC=$5
VERSION=$1
OTR=$(cd "$2" && pwd)
G3REC=$(cd "$3" && pwd)
G4V1=$(cd "$4" && pwd)
cd "$(dirname "$0")/../.."
ROOT=$(pwd)
OUT="$ROOT/gates/g4/record/$(date +%F)_dry_$VERSION"
mkdir -p "$(dirname "$OUT")"
mkdir "$OUT" || { echo 'record exists: use a new version, never overwrite'; exit 2; }
S="$OUT/stage"
OP="$S/operators"
G3S="$S/g3_power"
R="$OUT/results"
mkdir -p "$S/pkg" "$OP/n16" "$OP/n16v2" "$G3S/results" "$R"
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

cp gates/g4/dry_loop.py gates/g4/run_g4_dry.sh gates/g4/test_g4_dry_loop.py gates/g4/draft.md gates/g4/registration.md gates/g4/evaluate.py "$S/"
cp "$OTR/gates/g92e/record/asap7/result.json" "$S/g92e_asap7_result.json"
for MESH in n16 n16v2; do
    cp "$G4V1/operators/$MESH/R.npz" "$OP/$MESH/R.npz"
    cp "$G4V1/operators/$MESH/receipt.json" "$OP/$MESH/receipt.json"
done
PKG_PATHS=(opentsense)
[[ -z $(cd "$OTR" && find "${PKG_PATHS[@]}" -type l) ]] || { echo 'package symlink'; exit 2; }
(cd "$OTR" && find "${PKG_PATHS[@]}" -type f ! -path '*/__pycache__/*' \
    | LC_ALL=C sort | tar -czf - -T -) > "$OUT/opentsense_pkg.tgz"
tar -xzf "$OUT/opentsense_pkg.tgz" -C "$S/pkg"
git -C "$OTR" rev-parse HEAD > "$OUT/opentsense_head.txt"

export PYTHONDONTWRITEBYTECODE=1
export PYTHONPATH="$(cd "$S/pkg" && pwd -W);$(cd "$S" && pwd -W)"

# L90: read unit list from the single G3_POWER_SOURCES row in dry_loop.py (no second hard-coded list).
mapfile -t UNITS < <(python -B "$S/dry_loop.py" list-units --power-source "$PSRC" | tr -d '\r')
(( ${#UNITS[@]} > 0 )) || { echo "empty unit list for power source $PSRC"; exit 2; }

cp "$G3REC/power_manifest.json" "$G3S/power_manifest.json"
for U in "${UNITS[@]}"; do
    mkdir -p "$G3S/results/$U"
    cp "$G3REC/results/$U/receipt.json" "$G3S/results/$U/receipt.json"
    cp "$G3REC/results/$U/maps_32x32.npz" "$G3S/results/$U/maps_32x32.npz"
done
[[ -z $(find "$S" ! -type f ! -type d) ]] || { echo 'staged special file'; exit 2; }
manifest "$S" > "$OUT/stage.sha256"

[[ $(docker image inspect "$IMG" --format '{{.Id}}') == "$IMG" ]] || { echo 'image identity mismatch'; exit 2; }
host_path() { (cd "$1" && pwd -W); }
SHOST=$(host_path "$S")
RHOST=$(host_path "$R")

DEADLINE=$(( $(date +%s) + 1800 ))
# B1: run synthetic analytic controls inside the pinned container before unit margins.
unchanged "$S" "$OUT/stage.sha256" || exit 3
ACTIVE_CONTAINER="g4-dry-${VERSION}-control-$$"
MSYS_NO_PATHCONV=1 timeout -k 10 120 docker run --rm --init \
    --name "$ACTIVE_CONTAINER" --stop-timeout 5 --network none --cgroupns private \
    --memory 6g --memory-swap 6g --cpus 4 \
    -e PYTHONDONTWRITEBYTECODE=1 -e PYTHONPATH=/stage/pkg:/stage \
    -e OPENTSENSE_IMAGE="$IMG" -e OMP_NUM_THREADS=4 -e OPENBLAS_NUM_THREADS=4 \
    -v "$SHOST:/stage:ro" -v "$RHOST:/results" \
    "$IMG" python -B /stage/dry_loop.py control /results \
    >> "$OUT/run.log" 2>&1
ACTIVE_CONTAINER=''
printf 'control rc=0\n' >> "$OUT/run.log"

FAILED=0
for U in "${UNITS[@]}"; do
    unchanged "$S" "$OUT/stage.sha256" || exit 3
    python -B "$S/dry_loop.py" project-g3 "$U" >> "$OUT/run.log" 2>&1
    LEFT=$(( DEADLINE - $(date +%s) ))
    (( LEFT > 30 )) || { echo "budget exhausted before margin_g3/$U" >> "$OUT/run.log"; exit 124; }
    UNIT_CAP=300
    (( UNIT_CAP > LEFT - 20 )) && UNIT_CAP=$(( LEFT - 20 ))
    ACTIVE_CONTAINER="g4-dry-${VERSION}-${U//\//-}-$$"
    MSYS_NO_PATHCONV=1 timeout -k 10 "$((UNIT_CAP + 15))" docker run --rm --init \
        --name "$ACTIVE_CONTAINER" --stop-timeout 5 --network none --cgroupns private \
        --memory 6g --memory-swap 6g --cpus 4 \
        -e PYTHONDONTWRITEBYTECODE=1 -e PYTHONPATH=/stage/pkg:/stage \
        -e OPENTSENSE_IMAGE="$IMG" -e OMP_NUM_THREADS=4 -e OPENBLAS_NUM_THREADS=4 \
        -v "$SHOST:/stage:ro" -v "$RHOST:/results" \
        "$IMG" python -B /stage/dry_loop.py margin-g3-unit \
        /stage/g3_power /stage/operators /stage/g92e_asap7_result.json "$U" "/results/$U" \
        --power-source "$PSRC" \
        >> "$OUT/run.log" 2>&1 && RC=0 || RC=$?
    if (( RC != 0 )); then
        docker stop --time 5 "$ACTIVE_CONTAINER" >> "$OUT/run.log" 2>&1 || true
        FAILED=1
    fi
    ACTIVE_CONTAINER=''
    printf 'margin_g3/%s rc=%s\n' "$U" "$RC" >> "$OUT/run.log"
done
(( FAILED == 0 )) || exit 1

unchanged "$S" "$OUT/stage.sha256" || exit 3
python -B "$S/dry_loop.py" summarize-g3 "$R" --power-source "$PSRC" >> "$OUT/run.log" 2>&1
STATUS=COMPLETE
