#!/bin/bash
# Write-only launch recipe; run from Git Bash under the owner's heavy slot:
# Mesh mode (v3):
#   C:/Users/rajul/.looptools/with_slot.sh D:/Work/open3d-thermal g2-dry heavy 6 60 0 \
#     gates/g2/dry-v3.log bash gates/g2/run_g2_dry.sh v3 \
#     D:/Work/FYP-search/fyp/opentsense D:/Work/open3d-thermal-ext/pin3d
# Sensitivity sweep mode (v4, 14 one-at-a-time cases on n16):
#   C:/Users/rajul/.looptools/with_slot.sh D:/Work/open3d-thermal g2-dry heavy 6 60 0 \
#     gates/g2/dry-v4.log bash gates/g2/run_g2_dry.sh v4 \
#     D:/Work/FYP-search/fyp/opentsense D:/Work/open3d-thermal-ext/pin3d sensitivity
# Vertical mode (v5, owner 22 Nov): n16, n16v2, n16v3, 3D-ICE and PACT only (HotSpot n16v2 peaked 4.54 GiB).
# Claim 5 GB: a power law through the measured n16/n16v2 PACT peaks extrapolates to about 4 GiB at n16v3.
#   C:/Users/rajul/.looptools/with_slot.sh D:/Work/open3d-thermal g2-dry heavy 5 60 180 \
#     gates/g2/dry-v5.log bash gates/g2/run_g2_dry.sh v5 \
#     D:/Work/FYP-search/fyp/opentsense D:/Work/open3d-thermal-ext/pin3d vertical
# Workload mode (gated G2, registration.md): 16 G3 TT test windows + 1.10x PACT control + placeholder nominal at n16v2.
# Claim 6 GB (HotSpot n16v2 measured 4.54 GiB in dry v3; container cap 6 GiB); 55 units ~86 min, book 150 min:
#   C:/Users/rajul/.looptools/with_slot.sh D:/Work/open3d-thermal g2-gated heavy 6 150 0 \
#     gates/g2/gated-v1.log bash gates/g2/run_g2_dry.sh v6 \
#     D:/Work/FYP-search/fyp/opentsense D:/Work/open3d-thermal-ext/pin3d workload \
#     gates/g3/record/2026-11-23_power_v4
# Arguments: version, OpenTSense repo, pinned Pin-3D repo, [mesh|sensitivity|vertical|workload <g3-power-record>].
# Never launch outside the slot. Each unit has a private cgroup (6 GiB cap, L88 1.5x).
# Lints: A3/A9/A10/A14/A15/A16/A17/A19/A22, L31/L42/L51/L67/L85/L86/L88/L89. No live source mounted.
set -euo pipefail
[[ ($# == 3 || $# == 4 || $# == 5) && $1 =~ ^v[1-9][0-9]*$ ]] || {
    echo 'usage: run_g2_dry.sh vN <opentsense-repo> <pin3d-repo> [mesh|sensitivity|vertical|workload <g3-power-record>]'
    exit 2
}
VERSION=$1
OTR=$(cd "$2" && pwd)
PIN=$(cd "$3" && pwd)
MODE=${4:-mesh}
[[ $MODE == mesh || $MODE == sensitivity || $MODE == vertical || $MODE == workload ]] || { echo "invalid mode: $MODE"; exit 2; }
G3_POWER=''
if [[ $MODE == workload ]]; then
    [[ $# == 5 ]] || { echo 'workload mode requires <g3-power-record-dir>'; exit 2; }
    G3_POWER=$(cd "$5" && pwd)
else
    [[ $# -le 4 ]] || { echo "unexpected 5th argument for mode $MODE"; exit 2; }
fi
cd "$(dirname "$0")/../.."
ROOT=$(pwd)
OUT="$ROOT/gates/g2/record/$(date +%F)_dry_$VERSION"
mkdir -p "$(dirname "$OUT")"
mkdir "$OUT" || { echo 'record exists: use a new version, never overwrite'; exit 2; }
S="$OUT/stage"
B="$OUT/bundle"
R="$OUT/results"
mkdir -p "$S/pkg" "$S/pin3d" "$R"
IMG=sha256:76e2685256694157a3b1937008377de4f8554be7b712776f88dbbde878716e98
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
    if [[ -f $OUT/bundle.sha256 ]] && ! unchanged "$B" "$OUT/bundle.sha256"; then
        echo 'generated inputs changed' >> "$OUT/run.log"; rc=3; STATUS=FAILED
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
cp gates/g2/dry_stack.py gates/g2/inspect_tiers.py gates/g2/run_g2_dry.sh gates/g2/test_g2_dry_stack.py "$S/"
cp dry/rs/add_layers.py "$S/"
cp gates/g2/draft.md "$S/"
cp gates/g1/runs/g1-v1-r1/flow_results.tgz "$S/"
cp gates/g1/runs/g1-v1-r1/record/{complete.txt,final_outputs.sha256} "$S/"
# c6's worktree snapshot mode: preserve exact dirty package bytes as well as HEAD
# and status. Helpers and priors are inside the SAME retained archive. Exclude
# interpreter caches, and refuse symlinks before tar follows any input.
PKG_PATHS=(opentsense gates/g93/stacks.py configs/stacks/g71_3d.yaml)
[[ -z $(cd "$OTR" && find "${PKG_PATHS[@]}" -type l) ]] || { echo 'package symlink'; exit 2; }
(cd "$OTR" && find "${PKG_PATHS[@]}" -type f ! -path '*/__pycache__/*' \
    | LC_ALL=C sort | tar -czf - -T -) > "$OUT/opentsense_pkg.tgz"
tar -xzf "$OUT/opentsense_pkg.tgz" -C "$S/pkg"
git -C "$OTR" status --porcelain -- "${PKG_PATHS[@]}" > "$OUT/opentsense_status.txt"
git -C "$OTR" rev-parse HEAD > "$OUT/opentsense_head.txt"
# Export immutable Git objects, never scratch LEFs or mutable checkout bytes.
KIT_PATHS=(platforms/asap7_3D/lef_bottom/asap7sc7p5t_28_R_1x_220121a.bottom.lef
    platforms/asap7_3D/lef_upper/asap7sc7p5t_28_R_1x_220121a.upper.lef
    platforms/asap7_3D/lef/asap7_tech_1x_2A6M7M.lef
    platforms/asap7_3D/openRoad/make_tracks.2A6M7M.tcl
    platforms/asap7_3D/setRC_2A6M7M.tcl platforms/asap7_3D/config.mk
    platforms/asap7_3D/asap7_tech_1x_2A6M7M.rcx_patterns.rules
    platforms/asap7_nangate45_3D/lef/asap7_nangate45_2A6M10M.lef
    platforms/asap7_nangate45_3D/openRoad/make_tracks.2A6M10M.tcl
    platforms/asap7_nangate45_3D/setRC_2A6M10M.tcl)
# core.autocrlf=true makes archive emit CRLF bytes (dry v1 failed on the cell-LEF digest).
git -C "$PIN" -c core.autocrlf=false archive "$PIN_COMMIT" "${KIT_PATHS[@]}" > "$OUT/pin3d_inputs.tar"
tar -xf "$OUT/pin3d_inputs.tar" -C "$S/pin3d"
printf 'image %s\npin3d %s\npackage worktree snapshot; see opentsense_pkg.tgz, opentsense_head.txt and opentsense_status.txt\n' \
    "$IMG" "$PIN_COMMIT" > "$OUT/provenance.txt"
if [[ $MODE == workload ]]; then
    cp gates/g2/evaluate.py gates/g2/registration.md "$S/"
    mkdir -p "$S/g3_power/results"
    cp "$G3_POWER/power_manifest.json" "$S/g3_power/power_manifest.json"
    while IFS= read -r UID_UNIT; do
        mkdir -p "$S/g3_power/results/$UID_UNIT"
        cp "$G3_POWER/results/$UID_UNIT/receipt.json" "$S/g3_power/results/$UID_UNIT/receipt.json"
        cp "$G3_POWER/results/$UID_UNIT/maps_32x32.npz" "$S/g3_power/results/$UID_UNIT/maps_32x32.npz"
    done < <(python -B - "$G3_POWER/power_manifest.json" <<'PY' | tr -d '\r'
import json, sys
m = json.load(open(sys.argv[1], encoding="utf-8"))
for k in m["vcd_units"]:
    print(k)
PY
    )
fi
[[ -z $(find "$S" ! -type f ! -type d) ]] || { echo 'staged special file'; exit 2; }
manifest "$S" > "$OUT/stage.sha256"
export PYTHONDONTWRITEBYTECODE=1
export PYTHONPATH="$(cd "$S/pkg" && pwd -W);$(cd "$S" && pwd -W)"
# Host Python on Windows accepts native paths. Git Bash's MSYS conversion is
# enabled for these host calls; it is disabled only for Docker below.
if [[ $MODE == sensitivity ]]; then
    python -B "$S/dry_stack.py" prepare-sensitivity "$S" "$B" >> "$OUT/run.log" 2>&1
    CASE_LIST=(nominal beol_t_0p5 beol_t_2p0 beol_k_1 beol_k_6 hybrid_R_2p5 si_t_0p5 si_t_2p0 tim_R_0p5 tim_R_2p0 lid_w_2 lid_w_4 cooler_R_0p25 cooler_R_1p0)
    SOLVER_LIST=(ice pact hotspot)
    SUM_ARGS=(summarize-sensitivity)
elif [[ $MODE == workload ]]; then
    python -B "$S/dry_stack.py" prepare-workload "$S" "$S/g3_power" "$B" >> "$OUT/run.log" 2>&1
    SUM_ARGS=(summarize-workload)
else
    python -B "$S/dry_stack.py" prepare "$S" "$B" >> "$OUT/run.log" 2>&1
    if [[ $MODE == vertical ]]; then
        CASE_LIST=(n16 n16v2 n16v3)
        SOLVER_LIST=(ice pact)
    else
        CASE_LIST=(n16 n16v2 n32)
        SOLVER_LIST=(ice pact hotspot)
    fi
    SUM_ARGS=(summarize --cases "${CASE_LIST[@]}" --solvers "${SOLVER_LIST[@]}")
fi
manifest "$B" > "$OUT/bundle.sha256"
[[ $(docker image inspect "$IMG" --format '{{.Id}}') == "$IMG" ]] || { echo 'image identity mismatch'; exit 2; }
host_path() { (cd "$1" && pwd -W); }
SHOST=$(host_path "$S")
BHOST=$(host_path "$B")
RHOST=$(host_path "$R")
run_unit() {
    local MESH_CASE=$1 CASE=$2 SOLVER=$3 UNIT_CAP=$4
    unchanged "$S" "$OUT/stage.sha256" && unchanged "$B" "$OUT/bundle.sha256" || exit 3
    python -B "$S/dry_stack.py" project "$B" "$MESH_CASE" "$SOLVER" >> "$OUT/run.log" 2>&1
    LEFT=$(( DEADLINE - $(date +%s) ))
    (( LEFT > 20 )) || { echo "slice budget exhausted before $MESH_CASE/$CASE/$SOLVER" >> "$OUT/run.log"; exit 124; }
    UNIT_TIMEOUT=$UNIT_CAP
    (( UNIT_TIMEOUT > LEFT - 15 )) && UNIT_TIMEOUT=$(( LEFT - 15 ))
    ACTIVE_CONTAINER="g2-dry-${VERSION}-${MESH_CASE}-${CASE}-${SOLVER}-$$"
    # --network none and the staged PYTHONPATH ensure the worker cannot read
    # the host checkout or acquire a different package/toolchain.
    MSYS_NO_PATHCONV=1 timeout -k 10 "$((UNIT_TIMEOUT + 15))" docker run --rm --init \
        --name "$ACTIVE_CONTAINER" --stop-timeout 5 --network none --cgroupns private \
        --memory 6g --memory-swap 6g --cpus 4 \
        -e PYTHONDONTWRITEBYTECODE=1 -e PYTHONPATH=/stage/pkg:/stage \
        -e OPENTSENSE_IMAGE="$IMG" -e OMP_NUM_THREADS=4 -e OPENBLAS_NUM_THREADS=4 \
        -v "$SHOST:/stage:ro" -v "$BHOST:/bundle:ro" -v "$RHOST:/results" \
        "$IMG" python -B /stage/dry_stack.py solve /bundle "$MESH_CASE" "$SOLVER" "$CASE" \
        "/results/$MESH_CASE/$CASE/$SOLVER" --timeout "$UNIT_TIMEOUT" \
        > "$OUT/${MESH_CASE}_${CASE}_${SOLVER}.log" 2>&1 && RC=0 || RC=$?
    if (( RC == 2 )); then
        printf '%s/%s/%s rc=2 (refused-by-budget)\n' "$MESH_CASE" "$CASE" "$SOLVER" >> "$OUT/run.log"
    elif (( RC != 0 )); then
        docker stop --time 5 "$ACTIVE_CONTAINER" >> "$OUT/run.log" 2>&1 || true
        FAILED=1
        printf '%s/%s/%s rc=%s\n' "$MESH_CASE" "$CASE" "$SOLVER" "$RC" >> "$OUT/run.log"
    else
        printf '%s/%s/%s rc=0\n' "$MESH_CASE" "$CASE" "$SOLVER" >> "$OUT/run.log"
    fi
    ACTIVE_CONTAINER=''
}
if [[ $MODE == workload ]]; then
    # shortcut: n16v3 ICE/PACT skipped in workload mode (~61 min extra over 1.5 h budget); add n16v3 loop if a 2.5 h slot is booked.
    DEADLINE=$(( $(date +%s) + 8400 ))
    FAILED=0
    for SOLVER in ice pact hotspot; do
        run_unit n16v2 control "$SOLVER" 600
    done
    (( FAILED == 0 )) || exit 1
    mapfile -t WORKLOAD_CASES < <(python -B - "$BHOST/model.json" <<'PY' | tr -d '\r'
import json, sys
m = json.load(open(sys.argv[1], encoding="utf-8"))
for entry in m["workload_cases"]:
    print(entry["case_id"])
PY
    )
    for WCASE in "${WORKLOAD_CASES[@]}"; do
        for SOLVER in ice pact hotspot; do
            run_unit n16v2 "$WCASE" "$SOLVER" 600
        done
    done
    run_unit n16v2 bar_control_1p10 pact 600
    for SOLVER in ice pact hotspot; do
        run_unit n16v2 nominal "$SOLVER" 600
    done
    (( FAILED == 0 )) || exit 1
else
    DEADLINE=$(( $(date +%s) + 3600 ))
    for MESH_CASE in "${CASE_LIST[@]}"; do
        UNIT_CAP=600
        [[ $MESH_CASE == n32 ]] && UNIT_CAP=900
        for CASE in control nominal; do
            FAILED=0
            for SOLVER in "${SOLVER_LIST[@]}"; do
                run_unit "$MESH_CASE" "$CASE" "$SOLVER" "$UNIT_CAP"
            done
            # No nominal comparisons until all budgeted controls for this case pass. Keep failed costs.
            (( FAILED == 0 )) || exit 1
        done
    done
fi
unchanged "$S" "$OUT/stage.sha256" && unchanged "$B" "$OUT/bundle.sha256" || exit 3
python -B "$S/dry_stack.py" "${SUM_ARGS[0]}" "$B" "$R" "${SUM_ARGS[@]:1}" >> "$OUT/run.log" 2>&1
STATUS=COMPLETE
