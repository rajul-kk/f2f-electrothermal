#!/bin/bash
# Write-only G4 dry-slice launch recipe; run from Git Bash under the owner's heavy slot:
# C:/Users/rajul/.looptools/with_slot.sh D:/Work/open3d-thermal g4-dry heavy 6 60 0 \
#   gates/g4/dry-v1.log bash gates/g4/run_g4_dry.sh v1 \
#   D:/Work/FYP-search/fyp/opentsense
# Arguments: version (vN), OpenTSense repo (holding package + G92e ASAP7 RVT record).
# Never launch outside the slot. Runs:
#   1. control (analytic 1-tile and two-tier closed-form checks)
#   2. operator (PACT R on G2 dry v3 n16 and n16v2, one container per mesh, L88 1.5x RAM guard)
#   3. margin (PLACEHOLDER G2 power + G92e TT 0.7 V RVT leakage, whole-stack and per-tier s*)
# Lints: A10/A14/A16/A17/A21, L31/L42/L85/L86/L88. No live source tree is mounted.
set -euo pipefail
[[ $# == 2 && $1 =~ ^v[1-9][0-9]*$ ]] || { echo 'usage: run_g4_dry.sh vN <opentsense-repo>'; exit 2; }
VERSION=$1
OTR=$(cd "$2" && pwd)
cd "$(dirname "$0")/../.."
ROOT=$(pwd)
OUT="$ROOT/gates/g4/record/$(date +%F)_dry_$VERSION"
mkdir -p "$(dirname "$OUT")"
mkdir "$OUT" || { echo 'record exists: use a new version, never overwrite'; exit 2; }
S="$OUT/stage"
B="$OUT/bundle"
OP="$OUT/operators"
R="$OUT/results"
mkdir -p "$S/pkg" "$B/n16" "$B/n16v2" "$OP" "$R"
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
    if [[ -f $OUT/bundle.sha256 ]] && ! unchanged "$B" "$OUT/bundle.sha256"; then
        echo 'staged bundle changed' >> "$OUT/run.log"; rc=3; STATUS=FAILED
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

cp gates/g4/dry_loop.py gates/g4/run_g4_dry.sh gates/g4/test_g4_dry_loop.py gates/g4/draft.md "$S/"
cp "$OTR/gates/g92e/record/asap7/result.json" "$S/g92e_asap7_result.json"
for MESH in n16 n16v2; do
    cp "gates/g2/record/2026-11-22_dry_v3/bundle/$MESH/stack.yaml" "$B/$MESH/stack.yaml"
    cp "gates/g2/record/2026-11-22_dry_v3/bundle/$MESH/power.npz" "$B/$MESH/power.npz"
done
PKG_PATHS=(opentsense)
[[ -z $(cd "$OTR" && find "${PKG_PATHS[@]}" -type l) ]] || { echo 'package symlink'; exit 2; }
(cd "$OTR" && find "${PKG_PATHS[@]}" -type f ! -path '*/__pycache__/*' \
    | LC_ALL=C sort | tar -czf - -T -) > "$OUT/opentsense_pkg.tgz"
tar -xzf "$OUT/opentsense_pkg.tgz" -C "$S/pkg"
git -C "$OTR" rev-parse HEAD > "$OUT/opentsense_head.txt"
[[ -z $(find "$S" ! -type f ! -type d) ]] || { echo 'staged special file'; exit 2; }
manifest "$S" > "$OUT/stage.sha256"
manifest "$B" > "$OUT/bundle.sha256"

export PYTHONDONTWRITEBYTECODE=1
export PYTHONPATH="$(cd "$S/pkg" && pwd -W);$(cd "$S" && pwd -W)"

# Stage 1: analytic controls on host.
python -B "$S/dry_loop.py" control "$R" >> "$OUT/run.log" 2>&1

[[ $(docker image inspect "$IMG" --format '{{.Id}}') == "$IMG" ]] || { echo 'image identity mismatch'; exit 2; }
host_path() { (cd "$1" && pwd -W); }
SHOST=$(host_path "$S")
BHOST=$(host_path "$B")
OPHOST=$(host_path "$OP")

DEADLINE=$(( $(date +%s) + 3600 ))
FAILED=0
for MESH in n16 n16v2; do
    unchanged "$S" "$OUT/stage.sha256" && unchanged "$B" "$OUT/bundle.sha256" || exit 3
    python -B "$S/dry_loop.py" project "$B" "$MESH" >> "$OUT/run.log" 2>&1
    LEFT=$(( DEADLINE - $(date +%s) ))
    (( LEFT > 30 )) || { echo "budget exhausted before operator/$MESH" >> "$OUT/run.log"; exit 124; }
    UNIT_CAP=900
    (( UNIT_CAP > LEFT - 20 )) && UNIT_CAP=$(( LEFT - 20 ))
    ACTIVE_CONTAINER="g4-dry-${VERSION}-op-${MESH}-$$"
    MSYS_NO_PATHCONV=1 timeout -k 10 "$((UNIT_CAP + 15))" docker run --rm --init \
        --name "$ACTIVE_CONTAINER" --stop-timeout 5 --network none --cgroupns private \
        --memory 6g --memory-swap 6g --cpus 4 \
        -e PYTHONDONTWRITEBYTECODE=1 -e PYTHONPATH=/stage/pkg:/stage \
        -e OPENTSENSE_IMAGE="$IMG" -e OMP_NUM_THREADS=4 -e OPENBLAS_NUM_THREADS=4 \
        -v "$SHOST:/stage:ro" -v "$BHOST:/bundle:ro" -v "$OPHOST:/operators" \
        "$IMG" python -B /stage/dry_loop.py operator /bundle "$MESH" "/operators/$MESH" \
        --timeout "$UNIT_CAP" >> "$OUT/run.log" 2>&1 && RC=0 || RC=$?
    if (( RC != 0 )); then
        docker stop --time 5 "$ACTIVE_CONTAINER" >> "$OUT/run.log" 2>&1 || true
        FAILED=1
    fi
    ACTIVE_CONTAINER=''
    printf 'operator/%s rc=%s\n' "$MESH" "$RC" >> "$OUT/run.log"
done
(( FAILED == 0 )) || exit 1

unchanged "$S" "$OUT/stage.sha256" && unchanged "$B" "$OUT/bundle.sha256" || exit 3
python -B "$S/dry_loop.py" margin "$B" "$OP" "$S/g92e_asap7_result.json" "$R" >> "$OUT/run.log" 2>&1
STATUS=COMPLETE
