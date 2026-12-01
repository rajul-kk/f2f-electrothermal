#!/bin/bash
# Write-only G3 stage 2 (OpenSTA power per window) launch recipe; run under the heavy slot:
# C:/Users/rajul/.looptools/with_slot.sh D:/Work/open3d-thermal g3-power heavy 6 60 0 \
#   gates/g3/power-v1.log bash gates/g3/run_g3_power.sh v1 \
#   gates/g3/record/2026-11-22_dry_v1 D:/Work/open3d-thermal-ext/pin3d D:/Work/FYP-search/fyp/opentsense ff
# Arguments: version (vN), G3 dry smoke record dir, pinned Pin-3D repo, OpenTSense repo, corner:
#   ff                Pin-3D's FF tier libs (git objects at PIN_COMMIT), as power v1/v2;
#   tt:<tierlib rec>  the TT tier set from a G4 tierlib record (results/tt); power.py checks the pinned sha256s.
# Never launch outside the slot. Uses G81b's pinned ORFS image
# (openroad/orfs@sha256:55266bc72fd67238407fa0c60da5a7f83c25ea14123829df769437d0dd0649ed).
# Runs default vectorless activity + every VCD window listed in the smoke record's manifest
# one unit per container (A16/A17), keeping failed-unit cost receipts (L86).
# Lints: A10/A14/A16/A17, L31/L42/L67/L72/L85/L86/L88. No live source tree is mounted.
set -euo pipefail
[[ $# == 5 && $1 =~ ^v[1-9][0-9]*$ && $5 =~ ^(ff|tt:.+)$ ]] || {
    echo 'usage: run_g3_power.sh vN <smoke-record-dir> <pin3d-repo> <opentsense-repo> ff|tt:<tierlib-record>'; exit 2; }
VERSION=$1
SMOKE=$(cd "$2" && pwd)
PIN=$(cd "$3" && pwd)
OTR=$(cd "$4" && pwd)
CORNER=${5%%:*}
[[ $CORNER == tt ]] && TIERLIB=$(cd "${5#tt:}/results/tt" && pwd)
cd "$(dirname "$0")/../.."
ROOT=$(pwd)
OUT="$ROOT/gates/g3/record/$(date +%F)_power_$VERSION"
mkdir -p "$(dirname "$OUT")"
mkdir "$OUT" || { echo 'record exists: use a new version, never overwrite'; exit 2; }
S="$OUT/stage"
LIBS="$S/libs"
R="$OUT/results"
mkdir -p "$LIBS" "$R"
ORFS_IMG='openroad/orfs@sha256:55266bc72fd67238407fa0c60da5a7f83c25ea14123829df769437d0dd0649ed'
PIN_COMMIT=51a19d6ffa8e4483a1a3357fb69c5038d720b0b8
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

# Mirror the repo layout: power.py loads ../g2/dry_stack.py, which imports opentsense.stack.model.
mkdir -p "$S/g3" "$S/g2" "$S/pkg/opentsense/stack"
cp gates/g3/dry_adapter.py gates/g3/inspect_netlist.py gates/g3/power.py gates/g3/run_g3_power.sh gates/g3/test_g3_power.py "$S/g3/"
cp gates/g2/dry_stack.py gates/g2/inspect_tiers.py "$S/g2/"
PKG_FILES=(opentsense/__init__.py opentsense/stack/__init__.py opentsense/stack/model.py)
for F in "${PKG_FILES[@]}"; do cp "$OTR/$F" "$S/pkg/$F"; done
git -C "$OTR" status --porcelain -- "${PKG_FILES[@]}" > "$OUT/opentsense_status.txt"
git -C "$OTR" rev-parse HEAD > "$OUT/opentsense_head.txt"
PKGHOST=$(cd "$S/pkg" && pwd -W)
cp gates/g1/runs/g1-v1-r1/flow_results.tgz "$S/"
cp gates/g2/record/2026-11-22_dry_v3/bundle/inventory.json "$S/inventory.json"
LIB_PATHS=(
    platforms/asap7_3D/lib_bottom/NLDM/asap7sc7p5t_AO_RVT_FF_nldm_211120.bottom.lib
    platforms/asap7_3D/lib_bottom/NLDM/asap7sc7p5t_INVBUF_RVT_FF_nldm_220122.bottom.lib
    platforms/asap7_3D/lib_bottom/NLDM/asap7sc7p5t_OA_RVT_FF_nldm_211120.bottom.lib
    platforms/asap7_3D/lib_bottom/NLDM/asap7sc7p5t_SIMPLE_RVT_FF_nldm_211120.bottom.lib
    platforms/asap7_3D/lib_bottom/NLDM/asap7sc7p5t_SEQ_RVT_FF_nldm_220123.bottom.lib
    platforms/asap7_3D/lib_upper/NLDM/asap7sc7p5t_AO_RVT_FF_nldm_211120.upper.lib
    platforms/asap7_3D/lib_upper/NLDM/asap7sc7p5t_INVBUF_RVT_FF_nldm_220122.upper.lib
    platforms/asap7_3D/lib_upper/NLDM/asap7sc7p5t_OA_RVT_FF_nldm_211120.upper.lib
    platforms/asap7_3D/lib_upper/NLDM/asap7sc7p5t_SIMPLE_RVT_FF_nldm_211120.upper.lib
    platforms/asap7_3D/lib_upper/NLDM/asap7sc7p5t_SEQ_RVT_FF_nldm_220123.upper.lib
)
if [[ $CORNER == ff ]]; then
    for P in "${LIB_PATHS[@]}"; do
        git -C "$PIN" show "$PIN_COMMIT:$P" > "$LIBS/$(basename "$P")"
    done
else
    cp "$TIERLIB"/*.lib "$LIBS/"
fi
tar -xzf "$S/flow_results.tgz" -C "$S" --strip-components=4 \
    results/asap7_3D/ibex/openroad/6_final.odb \
    results/asap7_3D/ibex/openroad/6_final.sdc \
    results/asap7_3D/ibex/openroad/6_final.spef

export PYTHONDONTWRITEBYTECODE=1
PYTHONPATH="$PKGHOST" python -B "$S/g3/power.py" verify "$SMOKE" "$S/flow_results.tgz" "$LIBS" "$OUT/power_manifest.json" --corner "$CORNER" >> "$OUT/run.log" 2>&1
[[ -z $(find "$S" ! -type f ! -type d) ]] || { echo 'staged special file'; exit 2; }
manifest "$S" > "$OUT/stage.sha256"

host_path() { (cd "$1" && pwd -W); }
SHOST=$(host_path "$S")
OHOST=$(host_path "$OUT")
SMOKEHOST=$(host_path "$SMOKE")

DEADLINE=$(( $(date +%s) + 3600 ))
FAILED=0

run_unit() {
    local UNIT_ID=$1
    local OUT_SUB=$2
    local EXTRA_ARGS=("${@:3}")
    unchanged "$S" "$OUT/stage.sha256" || exit 3
    PYTHONPATH="$PKGHOST" python -B "$S/g3/power.py" project "$UNIT_ID" >> "$OUT/run.log" 2>&1
    LEFT=$(( DEADLINE - $(date +%s) ))
    (( LEFT > 30 )) || { echo "budget exhausted before $UNIT_ID" >> "$OUT/run.log"; exit 124; }
    UNIT_CAP=600
    (( UNIT_CAP > LEFT - 20 )) && UNIT_CAP=$(( LEFT - 20 ))
    ACTIVE_CONTAINER="g3-pwr-${VERSION}-${UNIT_ID//\//-}-$$"
    MSYS_NO_PATHCONV=1 timeout -k 10 "$((UNIT_CAP + 15))" docker run --rm --init \
        --name "$ACTIVE_CONTAINER" --stop-timeout 5 --network none --cgroupns private \
        --memory 6g --memory-swap 6g --cpus 4 \
        -e PYTHONDONTWRITEBYTECODE=1 -e PYTHONPATH=/stage/pkg -e ORFS_IMAGE="$ORFS_IMG" \
        -v "$SHOST:/stage:ro" -v "$SMOKEHOST:/smoke:ro" -v "$OHOST:/out" \
        "$ORFS_IMG" python3 -B /stage/g3/power.py unit "$UNIT_ID" \
        /stage/6_final.odb /stage/6_final.sdc /stage/6_final.spef /stage/libs /stage/inventory.json \
        "/out/results/$OUT_SUB" --timeout "$UNIT_CAP" --corner "$CORNER" "${EXTRA_ARGS[@]}" \
        >> "$OUT/run.log" 2>&1 && RC=0 || RC=$?
    if (( RC != 0 )); then
        docker stop --time 5 "$ACTIVE_CONTAINER" >> "$OUT/run.log" 2>&1 || true
        FAILED=1
    fi
    ACTIVE_CONTAINER=''
    printf 'power/%s rc=%s\n' "$UNIT_ID" "$RC" >> "$OUT/run.log"
}

run_unit default default
while IFS=$'\t' read -r UNIT_ID PROG IDX SHA; do
    run_unit "$UNIT_ID" "$UNIT_ID" --vcd "/smoke/results/$PROG/w$IDX.vcd" --vcd-sha256 "$SHA"
done < <(python -B - "$OHOST/power_manifest.json" <<'PY' | tr -d '\r'
import json, sys
m = json.load(open(sys.argv[1], encoding="utf-8"))
for k, v in m["vcd_units"].items():
    print(f"{k}\t{v['program']}\t{v['window_index']:03d}\t{v['vcd_sha256']}")
PY
)
(( FAILED == 0 )) || exit 1
STATUS=COMPLETE
