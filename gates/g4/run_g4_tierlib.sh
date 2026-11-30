#!/bin/bash
# Write-only G4 TT tier Liberty generator & A21 validator launch recipe; run from Git Bash under a slot:
#   C:/Users/rajul/.looptools/with_slot.sh D:/Work/open3d-thermal g4-tierlib light 2 15 0 \
#     gates/g4/tierlib-v1.log bash gates/g4/run_g4_tierlib.sh v1 \
#     D:/Work/open3d-thermal-ext/pin3d
# Arguments: version (vN), pinned Pin-3D repo.
# Never launch outside a slot. Uses G81b/G3's pinned ORFS image
# (openroad/orfs@sha256:55266bc72fd67238407fa0c60da5a7f83c25ea14123829df769437d0dd0649ed)
# with --network none --cgroupns private --memory 6g and read-only input mounts.
# A21:
#   1. Regenerates all 10 Pin-3D FF tier libs from Pin-3D's 5 base FF libs (10/10 byte-identical).
#   2. Byte-audits stock ORFS FF vs Pin-3D base FF (explicit allowlist for SEQ ASYNC_DFFHx1 and SIMPLE 250407).
#   3. Verifies 100% coverage of pinned r1 Ibex inventory.json masters, then writes 10 uniform TT (25 C / 0.7 V) libs.
# Lints: A2/A5/A9/A14/A17/A19/A21, L31/L42/L51/L62/L85/L86/L89. No live source mounted.
set -euo pipefail
[[ $# == 2 && $1 =~ ^v[1-9][0-9]*$ ]] || {
    echo 'usage: run_g4_tierlib.sh vN <pin3d-repo>'
    exit 2
}
VERSION=$1
PIN=$(cd "$2" && pwd)
cd "$(dirname "$0")/../.."
ROOT=$(pwd)
OUT="$ROOT/gates/g4/record/$(date +%F)_tierlib_$VERSION"
mkdir -p "$(dirname "$OUT")"
mkdir "$OUT" || { echo 'record exists: use a new version, never overwrite'; exit 2; }
S="$OUT/stage"
R="$OUT/results"
mkdir -p "$S/pin3d_base_ff" "$S/pin3d_ff" "$R"
ORFS_IMG='openroad/orfs@sha256:55266bc72fd67238407fa0c60da5a7f83c25ea14123829df769437d0dd0649ed'
PIN_COMMIT=51a19d6ffa8e4483a1a3357fb69c5038d720b0b8
STOCK_DIR='/OpenROAD-flow-scripts/flow/platforms/asap7/lib/NLDM'
INV_SRC='gates/g2/record/2026-11-22_dry_v4/bundle/inventory.json'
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

cp gates/g4/tierlib.py gates/g4/run_g4_tierlib.sh gates/g4/test_g4_tierlib.py "$S/"
cp "$INV_SRC" "$S/inventory.json"

# Export immutable Git objects with LF preserved (L51: never read CRLF working-tree copies).
PIN_BASE_FF_PATHS=(
    platforms/asap7/lib/NLDM/asap7sc7p5t_AO_RVT_FF_nldm_211120.lib
    platforms/asap7/lib/NLDM/asap7sc7p5t_INVBUF_RVT_FF_nldm_220122.lib
    platforms/asap7/lib/NLDM/asap7sc7p5t_OA_RVT_FF_nldm_211120.lib
    platforms/asap7/lib/NLDM/asap7sc7p5t_SIMPLE_RVT_FF_nldm_211120.lib
    platforms/asap7/lib/NLDM/asap7sc7p5t_SEQ_RVT_FF_nldm_220123.lib
)
for P in "${PIN_BASE_FF_PATHS[@]}"; do
    git -C "$PIN" -c core.autocrlf=false show "$PIN_COMMIT:$P" > "$S/pin3d_base_ff/$(basename "$P")"
done

PIN_FF_PATHS=(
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
for P in "${PIN_FF_PATHS[@]}"; do
    git -C "$PIN" -c core.autocrlf=false show "$PIN_COMMIT:$P" > "$S/pin3d_ff/$(basename "$P")"
done

printf 'orfs_image %s\npin3d_commit %s\nstock_dir %s\ninventory_src %s\n' \
    "$ORFS_IMG" "$PIN_COMMIT" "$STOCK_DIR" "$INV_SRC" > "$OUT/provenance.txt"
[[ -z $(find "$S" ! -type f ! -type d) ]] || { echo 'staged special file'; exit 2; }
manifest "$S" > "$OUT/stage.sha256"

docker image inspect "$ORFS_IMG" > /dev/null 2>&1 || { echo 'pinned ORFS image missing'; exit 2; }
host_path() { (cd "$1" && pwd -W); }
SHOST=$(host_path "$S")
RHOST=$(host_path "$R")

ACTIVE_CONTAINER="g4-tierlib-${VERSION}-$$"
MSYS_NO_PATHCONV=1 timeout -k 10 600 docker run --rm --init \
    --name "$ACTIVE_CONTAINER" --stop-timeout 5 --network none --cgroupns private \
    --memory 6g --memory-swap 6g --cpus 4 \
    -e PYTHONDONTWRITEBYTECODE=1 -e ORFS_IMAGE="$ORFS_IMG" \
    -v "$SHOST:/stage:ro" -v "$RHOST:/results" \
    "$ORFS_IMG" python3 -B /stage/tierlib.py build-record \
    "$STOCK_DIR" /stage/pin3d_base_ff /stage/pin3d_ff /stage/inventory.json /results --verify-image \
    >> "$OUT/run.log" 2>&1 && RC=0 || RC=$?
ACTIVE_CONTAINER=''
printf 'tierlib build-record rc=%s\n' "$RC" >> "$OUT/run.log"
(( RC == 0 )) || exit "$RC"

unchanged "$S" "$OUT/stage.sha256" || exit 3
STATUS=COMPLETE
