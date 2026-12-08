#!/bin/bash
# M2i G3 dry (Verilator) + power (OpenSTA TT) runner on M2g's flow_results.tgz.
#
# Launch detached under the owner's heavy slot (never outside the slot):
#   C:/Users/rajul/.looptools/with_slot.sh D:/Work/open3d-thermal m2i-g3 heavy 6 120 0 \
#     gates/m2/m2i/m2i-g3.log bash gates/m2/m2i/run_m2i_g3.sh
# Resume an interrupted output dir after verifying stage/plan/manifest hashes:
#   C:/Users/rajul/.looptools/with_slot.sh D:/Work/open3d-thermal m2i-g3 heavy 6 120 0 \
#     gates/m2/m2i/m2i-g3.log bash gates/m2/m2i/run_m2i_g3.sh --resume gates/m2/m2i/runs/g3_m2g_b
#
# Arguments: [--resume OUT_DIR | OUT_DIR (default: gates/m2/m2i/runs/g3_m2g)]
# Env overrides: M2G_TGZ, OTR (OpenTSense repo), PIN (Pin-3D repo), TIERLIB (G4 TT tierlib dir),
#   OVERALL_CAP_S (default 21600 = 6 h), BUILD_TIMEOUT_S (2400), SIM_UNIT_TIMEOUT_S (3600),
#   PWR_UNIT_TIMEOUT_S (600).
# Reuses gates/g3/{smoke.py,dry_adapter.py,power.py} and gates/g2/{inspect_tiers.py,dry_stack.py}
# without editing them. Refuses to overwrite an existing output directory unless --resume is given (A14).
set -euo pipefail

cd "$(dirname "$0")/../../.."
ROOT=$(pwd)

RESUME=0
if [[ $# -eq 2 && $1 == "--resume" && -n $2 ]]; then
    RESUME=1
    OUT=$2
elif [[ $# -le 1 && ${1:-} != --* ]]; then
    OUT=${1:-"$ROOT/gates/m2/m2i/runs/g3_m2g"}
else
    echo 'usage: run_m2i_g3.sh [--resume OUT_DIR | OUT_DIR]' >&2
    exit 2
fi
if [[ "$OUT" != /* && ! "$OUT" =~ ^[A-Za-z]: ]]; then
    OUT="$ROOT/$OUT"
fi

OVERALL_CAP_S=${OVERALL_CAP_S:-21600}
BUILD_TIMEOUT_S=${BUILD_TIMEOUT_S:-2400}
SIM_UNIT_TIMEOUT_S=${SIM_UNIT_TIMEOUT_S:-3600}
PWR_UNIT_TIMEOUT_S=${PWR_UNIT_TIMEOUT_S:-600}
for _v in "$OVERALL_CAP_S" "$BUILD_TIMEOUT_S" "$SIM_UNIT_TIMEOUT_S" "$PWR_UNIT_TIMEOUT_S"; do
    [[ $_v =~ ^[1-9][0-9]*$ ]] || { echo "invalid timeout value: $_v" >&2; exit 2; }
done

# Refuse to overwrite an existing output directory (or resume a missing one) before installing the EXIT trap.
if (( RESUME )); then
    [[ -d "$OUT" ]] || { echo "resume directory does not exist: $OUT" >&2; exit 2; }
else
    mkdir -p "$(dirname "$OUT")"
    mkdir "$OUT" || { echo "output exists: $OUT (refusing to overwrite; use a new directory or --resume)" >&2; exit 2; }
fi
OUT=$(cd "$OUT" && pwd)

M2G_TGZ=${M2G_TGZ:-"$ROOT/gates/m2/m2g/runs/m2g-v1-r1/flow_results.tgz"}
OTR=${OTR:-"D:/Work/FYP-search/fyp/opentsense"}
PIN=${PIN:-"D:/Work/open3d-thermal-ext/pin3d"}
TIERLIB=${TIERLIB:-"$ROOT/gates/g4/record/2026-11-23_tierlib_v1/results/tt"}
OTR=$(cd "$OTR" && pwd)
PIN=$(cd "$PIN" && pwd)
TIERLIB=$(cd "$TIERLIB" && pwd)

PROGS=(matmult-int md5sum nsichneu qrduino)
PKG_FILES=(opentsense/__init__.py opentsense/stack/__init__.py opentsense/stack/model.py)
M2G_ARCHIVE_SHA=787519d8741cac6cf75a9cbfaa8ea7aafedee30a6bdfeb410b40e5abc1ea9c4c
SIM_IMG=sha256:76e2685256694157a3b1937008377de4f8554be7b712776f88dbbde878716e98
ORFS_IMG='openroad/orfs@sha256:55266bc72fd67238407fa0c60da5a7f83c25ea14123829df769437d0dd0649ed'
PIN_COMMIT=51a19d6ffa8e4483a1a3357fb69c5038d720b0b8

DRY_OUT="$OUT/dry"
DRY_S="$DRY_OUT/stage"
DRY_G81B="$DRY_S/g81b"
DRY_SIM="$DRY_OUT/sim"
DRY_R="$DRY_OUT/results"

PWR_OUT="$OUT/power"
PWR_S="$PWR_OUT/stage"
PWR_LIBS="$PWR_S/libs"
PWR_R="$PWR_OUT/results"

ACTIVE_CONTAINER=''
VERIFY_TMP=''
SIM_IMG_CHECKED=0
STATUS=FAILED
export PYTHONDONTWRITEBYTECODE=1

manifest() { (cd "$1" && find . -type f -print0 | LC_ALL=C sort -z | xargs -0 sha256sum); }
unchanged() {
    [[ -z $(find "$1" ! -type f ! -type d) ]] && manifest "$1" | cmp -s - "$2"
}
host_path() { (cd "$1" && pwd -W); }
cleanup_verify() {
    [[ -n $VERIFY_TMP && -d $VERIFY_TMP ]] && rm -rf "$VERIFY_TMP" || true
    VERIFY_TMP=''
}

stage_dry_into() {
    local dst=$1 prog
    mkdir -p "$dst/g81b"
    cp gates/g3/dry_adapter.py gates/g3/inspect_netlist.py gates/g3/smoke.py "$dst/"
    cp "$M2G_TGZ" "$dst/flow_results.tgz"
    cp "$OTR/gates/g81b/tb/ibex_tb_g81b.v" "$dst/g81b/ibex_tb_g81b.v"
    cp "$OTR/gates/g81b/tb/main.cpp" "$dst/g81b/main.cpp"
    cp "$OTR/gates/g81b/runs/main/sim/models.v" "$dst/g81b/models.v"
    for prog in "${PROGS[@]}"; do
        cp "$OTR/gates/g81b/runs/main/sw/${prog}.hex" "$dst/g81b/${prog}.hex"
    done
    [[ -z $(find "$dst" ! -type f ! -type d) ]] || { echo 'dry staged special file' >&2; return 2; }
}

prepare_dry_into() {
    local stage_dir=$1 dry_dir=$2
    # smoke.py CLI pins G1 r1's ARCHIVE_SHA; call smoke.prepare with M2g's pinned archive SHA.
    python -B - "$(host_path "$stage_dir")" "$(host_path "$dry_dir")" "$M2G_ARCHIVE_SHA" "${PROGS[@]}" <<'PY'
import importlib.util, sys
from pathlib import Path

stage, dry_out, archive_sha = Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3]
progs = sys.argv[4:]
spec = importlib.util.spec_from_file_location("m2i_g3_smoke", stage / "smoke.py")
smoke = importlib.util.module_from_spec(spec)
spec.loader.exec_module(smoke)
smoke.prepare(stage / "flow_results.tgz", stage / "g81b", dry_out, programs=progs, archive_sha=archive_sha)
PY
}

stage_power_into() {
    local pwr_s=$1 pwr_out=$2 dry_out=$3 write_meta=${4:-1}
    local pwr_libs="$pwr_s/libs" f pkghost pwr_shost pwr_ohost dry_ohost
    mkdir -p "$pwr_s/g3" "$pwr_s/g2" "$pwr_s/pkg/opentsense/stack" "$pwr_libs" "$pwr_s/lefs" "$pwr_out"
    cp gates/g3/dry_adapter.py gates/g3/inspect_netlist.py gates/g3/power.py "$pwr_s/g3/"
    cp gates/g2/dry_stack.py gates/g2/inspect_tiers.py "$pwr_s/g2/"
    for f in "${PKG_FILES[@]}"; do
        cp "$OTR/$f" "$pwr_s/pkg/$f"
    done
    if (( write_meta )); then
        git -C "$OTR" status --porcelain -- "${PKG_FILES[@]}" > "$pwr_out/opentsense_status.txt"
        git -C "$OTR" rev-parse HEAD > "$pwr_out/opentsense_head.txt"
    fi
    cp "$M2G_TGZ" "$pwr_s/flow_results.tgz"
    cp "$TIERLIB"/*.lib "$pwr_libs/"
    tar --force-local -xzf "$pwr_s/flow_results.tgz" -C "$pwr_s" --strip-components=4 \
        results/asap7_3D/ibex/openroad/6_final.def \
        results/asap7_3D/ibex/openroad/6_final.odb \
        results/asap7_3D/ibex/openroad/6_final.sdc \
        results/asap7_3D/ibex/openroad/6_final.spef
    # Pin-3D cell LEFs at PIN_COMMIT (exact LF git blobs matching dry_stack.CELL_SHA).
    git -C "$PIN" show "$PIN_COMMIT:platforms/asap7_3D/lef_bottom/asap7sc7p5t_28_R_1x_220121a.bottom.lef" \
        > "$pwr_s/lefs/asap7sc7p5t_28_R_1x_220121a.bottom.lef"
    git -C "$PIN" show "$PIN_COMMIT:platforms/asap7_3D/lef_upper/asap7sc7p5t_28_R_1x_220121a.upper.lef" \
        > "$pwr_s/lefs/asap7sc7p5t_28_R_1x_220121a.upper.lef"
    pkghost=$(host_path "$pwr_s/pkg")
    pwr_shost=$(host_path "$pwr_s")
    pwr_ohost=$(host_path "$pwr_out")
    dry_ohost=$(host_path "$dry_out")
    # Build M2g's placed-rectangle inventory.json and verify inputs -> power_manifest.json.
    PYTHONPATH="$pkghost" python -B - "$pwr_shost" "$dry_ohost" "$pwr_ohost" "$M2G_ARCHIVE_SHA" <<'PY'
import importlib.util, sys
from pathlib import Path

pwr_s, dry_out, pwr_out, archive_sha = Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3]), sys.argv[4]
sys.path.insert(0, str(pwr_s / "g2"))

def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod

inspect_tiers = load("m2i_inspect_tiers", pwr_s / "g2/inspect_tiers.py")
dry_stack = load("m2i_dry_stack", pwr_s / "g2/dry_stack.py")
power = load("m2i_g3_power", pwr_s / "g3/power.py")

lefs = {}
for tier in inspect_tiers.TIERS:
    p = pwr_s / "lefs" / f"asap7sc7p5t_28_R_1x_220121a.{tier}.lef"
    dry_stack.verify_digest(p, dry_stack.CELL_SHA[tier])
    lefs[tier] = p.read_text(encoding="utf-8")
sizes = dry_stack.dimensions(lefs)
inv = inspect_tiers.inspect((pwr_s / "6_final.def").read_text(encoding="utf-8"), sizes)
if inv["design"] != "ibex_core" or inv["dbu_per_um"] != 1000 or inv["diearea_um"] != [0, 0, dry_stack.DIE_UM, dry_stack.DIE_UM]:
    raise ValueError(f"unexpected M2g design/units/diearea: {inv['design']}, {inv['dbu_per_um']}, {inv['diearea_um']}")
rows = dry_stack.rectangles(inv, sizes)
dry_stack.write_json(pwr_s / "inventory.json", {**inv, "rectangles": rows})

info = power.verify_inputs(
    dry_out,
    pwr_s / "flow_results.tgz",
    pwr_s / "libs",
    archive_sha=archive_sha,
    liberty_pins=power.TT_TIER_LIBERTY_PINS,
)
serializable = {
    "orfs_image": power.ORFS_IMAGE,
    "corner": "tt",
    "archive_sha256": info["archive_sha256"],
    "dry_plan_sha256": info["dry_plan_sha256"],
    "liberty_sha256": info["liberty_sha256"],
    "inventory_sha256": power.digest_file(pwr_s / "inventory.json"),
    "vcd_units": {
        k: {"program": v["program"], "window_index": v["window_index"], "vcd_sha256": v["vcd_sha256"]}
        for k, v in info["vcd_units"].items()
    },
}
power.adapter.write_json_atomic(serializable, pwr_out / "power_manifest.json")
PY
    [[ -z $(find "$pwr_s" ! -type f ! -type d) ]] || { echo 'power staged special file' >&2; return 2; }
}

build_receipt_ok() {
    python -B - "$DRY_OHOST" "$SIM_IMG" <<'PY'
import hashlib, json, sys
from pathlib import Path

dry_out, sim_img = Path(sys.argv[1]), sys.argv[2]
rec_p = dry_out / "sim/build_receipt.json"
simv_p = dry_out / "sim/obj/simv"
if not rec_p.is_file() or rec_p.is_symlink() or not simv_p.is_file() or simv_p.is_symlink():
    sys.exit(1)
try:
    man = json.loads((dry_out / "manifest.json").read_bytes())
    rec = json.loads(rec_p.read_bytes())
except (OSError, ValueError):
    sys.exit(1)
ok = (
    rec.get("stage") == "build"
    and rec.get("ok") is True
    and rec.get("image") == sim_img
    and rec.get("dry_plan_sha256") == man.get("dry_plan_sha256")
    and rec.get("plan_tree_sha256") == man.get("plan_tree_sha256")
    and isinstance(rec.get("simv_sha256"), str)
    and hashlib.sha256(simv_p.read_bytes()).hexdigest() == rec["simv_sha256"]
)
sys.exit(0 if ok else 1)
PY
}

prog_receipt_ok() {
    local prog=$1
    python -B - "$DRY_OHOST" "$prog" "$SIM_IMG" <<'PY'
import hashlib, json, sys
from pathlib import Path

dry_out, prog, sim_img = Path(sys.argv[1]), sys.argv[2], sys.argv[3]
prog_dir = dry_out / "results" / prog
rec_p = prog_dir / "receipt.json"
brec_p = dry_out / "sim/build_receipt.json"
if not rec_p.is_file() or rec_p.is_symlink() or not brec_p.is_file() or brec_p.is_symlink():
    sys.exit(1)
try:
    man = json.loads((dry_out / "manifest.json").read_bytes())
    plan = json.loads((dry_out / "plan/dry_plan.json").read_bytes())
    brec = json.loads(brec_p.read_bytes())
    rec = json.loads(rec_p.read_bytes())
except (OSError, ValueError):
    sys.exit(1)
if any(p.is_symlink() for p in prog_dir.rglob("*")):
    sys.exit(1)
n_win = len(plan["programs"][prog]["windows"])
expected_files = {"run.log", *(f"w{i:03d}.vcd" for i in range(n_win))}
art = rec.get("artifacts_sha256")
if (
    rec.get("stage") != "smoke"
    or rec.get("program") != prog
    or rec.get("ok") is not True
    or rec.get("image") != sim_img
    or rec.get("dry_plan_sha256") != man.get("dry_plan_sha256")
    or brec.get("ok") is not True
    or rec.get("simv_sha256") != brec.get("simv_sha256")
    or rec.get("expected_windows") != n_win
    or not isinstance(art, dict)
    or not expected_files.issubset(art)
):
    sys.exit(1)
actual = {
    p.relative_to(prog_dir).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
    for p in sorted(prog_dir.rglob("*"))
    if p.is_file() and p.name != "receipt.json"
}
sys.exit(0 if actual == art else 1)
PY
}

power_receipt_ok() {
    local unit_id=$1 out_sub=$2 vcd_sha=${3:-}
    python -B - "$PWR_OHOST" "$unit_id" "$out_sub" "$vcd_sha" "$ORFS_IMG" <<'PY'
import hashlib, json, sys
from pathlib import Path

pwr_out, unit_id, out_sub, vcd_sha, orfs_img = Path(sys.argv[1]), sys.argv[2], sys.argv[3], sys.argv[4], sys.argv[5]
u_dir = pwr_out / "results" / out_sub
rec_p = u_dir / "receipt.json"
maps_p = u_dir / "maps_32x32.npz"
if not rec_p.is_file() or rec_p.is_symlink() or not maps_p.is_file() or maps_p.is_symlink():
    sys.exit(1)
try:
    man = json.loads((pwr_out / "power_manifest.json").read_bytes())
    rec = json.loads(rec_p.read_bytes())
except (OSError, ValueError):
    sys.exit(1)
exp_vcd = None if vcd_sha == "" else vcd_sha
ok = (
    rec.get("stage") == "power"
    and rec.get("unit_id") == unit_id
    and rec.get("ok") is True
    and rec.get("status") == "ok"
    and rec.get("image") == orfs_img
    and rec.get("liberty_sha256") == man.get("liberty_sha256")
    and rec.get("vcd_sha256") == exp_vcd
    and isinstance(rec.get("maps_sha256"), str)
    and hashlib.sha256(maps_p.read_bytes()).hexdigest() == rec["maps_sha256"]
)
sys.exit(0 if ok else 1)
PY
}

check_overall_cap() {
    local label=$1 min_left=$2 left
    left=$(( OVERALL_DEADLINE - $(date +%s) ))
    if (( left <= min_left )); then
        echo "overall cap exhausted before $label" >> "$OUT/run.log"
        exit 124
    fi
}

ensure_sim_img() {
    if (( ! SIM_IMG_CHECKED )); then
        [[ $(docker image inspect "$SIM_IMG" --format '{{.Id}}') == "$SIM_IMG" ]] \
            || { echo 'sim image identity mismatch' >&2; exit 2; }
        SIM_IMG_CHECKED=1
    fi
}

finish() {
    local rc=$?
    trap - EXIT
    cleanup_verify
    if [[ -n $ACTIVE_CONTAINER ]]; then
        docker stop --time 5 "$ACTIVE_CONTAINER" >> "$OUT/run.log" 2>&1 || true
    fi
    if [[ -f $DRY_OUT/stage.sha256 ]] && ! unchanged "$DRY_S" "$DRY_OUT/stage.sha256"; then
        echo 'dry staged inputs changed' >> "$OUT/run.log"; rc=3; STATUS=FAILED
    fi
    if [[ -f $DRY_OUT/plan.sha256 ]] && ! unchanged "$DRY_OUT/plan" "$DRY_OUT/plan.sha256"; then
        echo 'dry prepared plan inputs changed' >> "$OUT/run.log"; rc=3; STATUS=FAILED
    fi
    if [[ -f $PWR_OUT/stage.sha256 ]] && ! unchanged "$PWR_S" "$PWR_OUT/stage.sha256"; then
        echo 'power staged inputs changed' >> "$OUT/run.log"; rc=3; STATUS=FAILED
    fi
    if [[ $STATUS == COMPLETE && $rc == 0 ]]; then
        if (cd "$OUT" && find . -type f ! -name 'complete.sha256*' ! -name 'run.log' ! -name 'status.txt*' -print0 \
                | LC_ALL=C sort -z | xargs -0 sha256sum > "$OUT/complete.sha256.partial") \
            && mv -T "$OUT/complete.sha256.partial" "$OUT/complete.sha256" 2>> "$OUT/run.log"; then
            :
        else
            rm -f "$OUT/complete.sha256.partial"
            echo 'failed to write complete.sha256' >> "$OUT/run.log"
            rc=1
            STATUS=FAILED
        fi
    fi
    printf 'status=%s rc=%s\n' "$STATUS" "$rc" > "$OUT/status.txt.partial"
    mv "$OUT/status.txt.partial" "$OUT/status.txt"
    echo "record $OUT; status=$STATUS rc=$rc"
    exit "$rc"
}

# ---------------------------------------------------------------------------
# Part 1: G3 dry (Verilator simulation of the 4 sealed test programs -> 16 windows)
# ---------------------------------------------------------------------------
if (( RESUME )); then
    # Verify existing dry/power pin files BEFORE mutating OUT or installing the EXIT status trap.
    if [[ -e $OUT/complete.sha256 || -L $OUT/complete.sha256 ]]; then
        [[ -f $OUT/complete.sha256 && ! -L $OUT/complete.sha256 ]] \
            && (cd "$OUT" && sha256sum -c --strict complete.sha256 >/dev/null 2>&1) \
            || { echo "resume refused: complete.sha256 does not verify" >&2; exit 3; }
    fi
    [[ -d $DRY_S && -d $DRY_OUT/plan && -f $DRY_OUT/stage.sha256 && -f $DRY_OUT/plan.sha256 && -f $DRY_OUT/manifest.json ]] \
        || { echo "resume refused: incomplete dry metadata in $DRY_OUT" >&2; exit 2; }
    unchanged "$DRY_S" "$DRY_OUT/stage.sha256" \
        || { echo "resume refused: $DRY_S does not match $DRY_OUT/stage.sha256" >&2; exit 3; }
    unchanged "$DRY_OUT/plan" "$DRY_OUT/plan.sha256" \
        || { echo "resume refused: $DRY_OUT/plan does not match $DRY_OUT/plan.sha256" >&2; exit 3; }
    if [[ -f $PWR_OUT/stage.sha256 ]]; then
        [[ -d $PWR_S && -f $PWR_OUT/power_manifest.json ]] \
            || { echo "resume refused: incomplete power metadata in $PWR_OUT" >&2; exit 3; }
        unchanged "$PWR_S" "$PWR_OUT/stage.sha256" \
            || { echo "resume refused: $PWR_S does not match $PWR_OUT/stage.sha256" >&2; exit 3; }
    elif [[ -f $PWR_OUT/power_manifest.json ]]; then
        echo "resume refused: $PWR_OUT/power_manifest.json exists without $PWR_OUT/stage.sha256" >&2
        exit 3
    fi

    trap cleanup_verify EXIT
    VERIFY_TMP=$(mktemp -d)
    stage_dry_into "$VERIFY_TMP/dry/stage"
    manifest "$VERIFY_TMP/dry/stage" | cmp -s - "$DRY_OUT/stage.sha256" \
        || { echo "resume refused: fresh dry inputs do not match $DRY_OUT/stage.sha256" >&2; exit 3; }
    prepare_dry_into "$VERIFY_TMP/dry/stage" "$VERIFY_TMP/dry" >/dev/null
    manifest "$VERIFY_TMP/dry/plan" | cmp -s - "$DRY_OUT/plan.sha256" \
        || { echo "resume refused: fresh dry plan does not match $DRY_OUT/plan.sha256" >&2; exit 3; }
    cmp -s "$VERIFY_TMP/dry/manifest.json" "$DRY_OUT/manifest.json" \
        || { echo "resume refused: fresh dry manifest.json does not match $DRY_OUT/manifest.json" >&2; exit 3; }
    cleanup_verify
    trap - EXIT

    mkdir -p "$DRY_SIM" "$DRY_R" "$PWR_R"
    trap finish EXIT
    printf 'resume out=%s ts=%s\n' "$OUT" "$(date -u +%Y-%m-%dT%H:%M:%SZ)" >> "$OUT/run.log"
else
    mkdir -p "$DRY_G81B" "$DRY_SIM" "$DRY_R" "$PWR_S/g3" "$PWR_S/g2" "$PWR_S/pkg/opentsense/stack" "$PWR_LIBS" "$PWR_R"
    trap finish EXIT
    stage_dry_into "$DRY_S"
    manifest "$DRY_S" > "$DRY_OUT/stage.sha256"
    prepare_dry_into "$DRY_S" "$DRY_OUT" >> "$OUT/run.log" 2>&1
    manifest "$DRY_OUT/plan" > "$DRY_OUT/plan.sha256"
fi

DRY_SHOST=$(host_path "$DRY_S")
DRY_OHOST=$(host_path "$DRY_OUT")
OVERALL_DEADLINE=$(( $(date +%s) + OVERALL_CAP_S ))

# Stage 1a: Verilator build once.
if (( RESUME )) && build_receipt_ok; then
    printf 'resume skip dry/build\n' >> "$OUT/run.log"
else
    if (( RESUME )); then
        rm -f "$DRY_SIM/build_receipt.json"
    fi
    ensure_sim_img
    check_overall_cap "dry/build" 60
    LEFT=$(( OVERALL_DEADLINE - $(date +%s) ))
    BUILD_CAP=$BUILD_TIMEOUT_S
    (( BUILD_CAP > LEFT - 30 )) && BUILD_CAP=$(( LEFT - 30 ))
    ACTIVE_CONTAINER="m2i-g3-build-$$"
    MSYS_NO_PATHCONV=1 timeout -k 10 "$((BUILD_CAP + 20))" docker run --rm --init \
        --name "$ACTIVE_CONTAINER" --stop-timeout 5 --network none --cgroupns private \
        --memory 6g --memory-swap 6g --cpus 4 \
        -e PYTHONDONTWRITEBYTECODE=1 -e OPENTSENSE_IMAGE="$SIM_IMG" \
        -v "$DRY_SHOST:/stage:ro" -v "$DRY_OHOST:/out" \
        "$SIM_IMG" python -B /stage/smoke.py build /out/manifest.json /out/plan /out/sim --timeout "$BUILD_CAP" \
        >> "$OUT/run.log" 2>&1 && RC=0 || RC=$?
    printf 'dry/build rc=%s\n' "$RC" >> "$OUT/run.log"
    (( RC == 0 )) || exit 1
    ACTIVE_CONTAINER=''
fi

# Stage 1b: per-program simulation units (one container per program, per-unit timeout).
FAILED=0
for PROG in "${PROGS[@]}"; do
    unchanged "$DRY_S" "$DRY_OUT/stage.sha256" && unchanged "$DRY_OUT/plan" "$DRY_OUT/plan.sha256" || exit 3
    if (( RESUME )) && prog_receipt_ok "$PROG"; then
        printf 'resume skip dry/%s\n' "$PROG" >> "$OUT/run.log"
        continue
    fi
    if (( RESUME )); then
        rm -f "$DRY_R/$PROG/receipt.json"
    fi
    ensure_sim_img
    check_overall_cap "dry/$PROG" 60
    LEFT=$(( OVERALL_DEADLINE - $(date +%s) ))
    UNIT_CAP=$SIM_UNIT_TIMEOUT_S
    (( UNIT_CAP > LEFT - 30 )) && UNIT_CAP=$(( LEFT - 30 ))
    ACTIVE_CONTAINER="m2i-g3-sim-${PROG}-$$"
    MSYS_NO_PATHCONV=1 timeout -k 10 "$((UNIT_CAP + 20))" docker run --rm --init \
        --name "$ACTIVE_CONTAINER" --stop-timeout 5 --network none --cgroupns private \
        --memory 6g --memory-swap 6g --cpus 4 \
        -e PYTHONDONTWRITEBYTECODE=1 -e OPENTSENSE_IMAGE="$SIM_IMG" \
        -v "$DRY_SHOST:/stage:ro" -v "$DRY_OHOST:/out" \
        "$SIM_IMG" python -B /stage/smoke.py run /out/manifest.json /out/plan /out/sim "$PROG" "/out/results/$PROG" \
        --timeout "$UNIT_CAP" >> "$OUT/run.log" 2>&1 && RC=0 || RC=$?
    if (( RC != 0 )); then
        docker stop --time 5 "$ACTIVE_CONTAINER" >> "$OUT/run.log" 2>&1 || true
        FAILED=1
    fi
    ACTIVE_CONTAINER=''
    printf 'dry/%s rc=%s\n' "$PROG" "$RC" >> "$OUT/run.log"
done
(( FAILED == 0 )) || exit 1

# Stage 1c: verify G81b results, markers, and exact VCD window timestamps.
unchanged "$DRY_S" "$DRY_OUT/stage.sha256" && unchanged "$DRY_OUT/plan" "$DRY_OUT/plan.sha256" || exit 3
python -B "$DRY_S/smoke.py" check "$DRY_OUT/manifest.json" "$DRY_OUT/plan" "$DRY_R" >> "$OUT/run.log" 2>&1

# ---------------------------------------------------------------------------
# Part 2: G3 power (TT, OpenSTA) on M2g's 6_final.{odb,sdc,spef} + M2g inventory.json
# ---------------------------------------------------------------------------
if (( RESUME )) && [[ -f $PWR_OUT/stage.sha256 ]]; then
    unchanged "$PWR_S" "$PWR_OUT/stage.sha256" \
        || { echo "resume refused: $PWR_S does not match $PWR_OUT/stage.sha256" | tee -a "$OUT/run.log" >&2; exit 3; }
    VERIFY_TMP=$(mktemp -d)
    stage_power_into "$VERIFY_TMP/power/stage" "$VERIFY_TMP/power" "$DRY_OUT" 0 >> "$OUT/run.log" 2>&1
    manifest "$VERIFY_TMP/power/stage" | cmp -s - "$PWR_OUT/stage.sha256" \
        || { echo "resume refused: fresh power inputs do not match $PWR_OUT/stage.sha256" | tee -a "$OUT/run.log" >&2; exit 3; }
    cmp -s "$VERIFY_TMP/power/power_manifest.json" "$PWR_OUT/power_manifest.json" \
        || { echo "resume refused: fresh power_manifest.json does not match $PWR_OUT/power_manifest.json" | tee -a "$OUT/run.log" >&2; exit 3; }
    cleanup_verify
else
    if (( RESUME )) && [[ -n $(find "$PWR_R" -type f 2>/dev/null) ]]; then
        echo "resume refused: $PWR_R has files without $PWR_OUT/stage.sha256" >&2
        exit 3
    fi
    stage_power_into "$PWR_S" "$PWR_OUT" "$DRY_OUT" 1 >> "$OUT/run.log" 2>&1
    manifest "$PWR_S" > "$PWR_OUT/stage.sha256"
fi

PKGHOST=$(host_path "$PWR_S/pkg")
PWR_SHOST=$(host_path "$PWR_S")
PWR_OHOST=$(host_path "$PWR_OUT")
FAILED=0

run_unit() {
    local UNIT_ID=$1
    local OUT_SUB=$2
    local VCD_SHA=$3
    local EXTRA_ARGS=("${@:4}")
    unchanged "$PWR_S" "$PWR_OUT/stage.sha256" || exit 3
    if (( RESUME )) && power_receipt_ok "$UNIT_ID" "$OUT_SUB" "$VCD_SHA"; then
        printf 'resume skip power/%s\n' "$UNIT_ID" >> "$OUT/run.log"
        return 0
    fi
    if (( RESUME )); then
        rm -f "$PWR_R/$OUT_SUB/receipt.json"
    fi
    PYTHONPATH="$PKGHOST" python -B "$PWR_S/g3/power.py" project "$UNIT_ID" >> "$OUT/run.log" 2>&1
    check_overall_cap "power/$UNIT_ID" 30
    LEFT=$(( OVERALL_DEADLINE - $(date +%s) ))
    UNIT_CAP=$PWR_UNIT_TIMEOUT_S
    (( UNIT_CAP > LEFT - 20 )) && UNIT_CAP=$(( LEFT - 20 ))
    ACTIVE_CONTAINER="m2i-g3-pwr-${UNIT_ID//\//-}-$$"
    MSYS_NO_PATHCONV=1 timeout -k 10 "$((UNIT_CAP + 15))" docker run --rm --init \
        --name "$ACTIVE_CONTAINER" --stop-timeout 5 --network none --cgroupns private \
        --memory 6g --memory-swap 6g --cpus 4 \
        -e PYTHONDONTWRITEBYTECODE=1 -e PYTHONPATH=/stage/pkg -e ORFS_IMAGE="$ORFS_IMG" \
        -v "$PWR_SHOST:/stage:ro" -v "$DRY_OHOST:/smoke:ro" -v "$PWR_OHOST:/out" \
        "$ORFS_IMG" python3 -B /stage/g3/power.py unit "$UNIT_ID" \
        /stage/6_final.odb /stage/6_final.sdc /stage/6_final.spef /stage/libs /stage/inventory.json \
        "/out/results/$OUT_SUB" --timeout "$UNIT_CAP" --corner tt "${EXTRA_ARGS[@]}" \
        >> "$OUT/run.log" 2>&1 && RC=0 || RC=$?
    if (( RC != 0 )); then
        docker stop --time 5 "$ACTIVE_CONTAINER" >> "$OUT/run.log" 2>&1 || true
        FAILED=1
    fi
    ACTIVE_CONTAINER=''
    printf 'power/%s rc=%s\n' "$UNIT_ID" "$RC" >> "$OUT/run.log"
}

run_unit default default ""
while IFS=$'\t' read -r UNIT_ID PROG IDX SHA; do
    run_unit "$UNIT_ID" "$UNIT_ID" "$SHA" --vcd "/smoke/results/$PROG/w$IDX.vcd" --vcd-sha256 "$SHA"
done < <(python -B - "$PWR_OHOST/power_manifest.json" <<'PY' | tr -d '\r'
import json, sys
m = json.load(open(sys.argv[1], encoding="utf-8"))
for k, v in m["vcd_units"].items():
    print(f"{k}\t{v['program']}\t{v['window_index']:03d}\t{v['vcd_sha256']}")
PY
)
(( FAILED == 0 )) || exit 1

# Stage 2c: verify all 17 units pass G3 validity (V1-V5: 16/16 windows, >=99% annotation, <=0.1% conservation)
# and recheck every expected dry/power artifact exists before finalization.
unchanged "$PWR_S" "$PWR_OUT/stage.sha256" || exit 3
python -B - "$PWR_OHOST" "$PWR_SHOST/inventory.json" "$DRY_OHOST" >> "$OUT/run.log" 2>&1 <<'PY'
import hashlib, json, os, sys
from pathlib import Path

pwr_out, inv_path, dry_out = Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3])
inv = json.loads(inv_path.read_bytes())
n_inst = len(inv["rectangles"])
man = json.loads((pwr_out / "power_manifest.json").read_bytes())
units = ["default", *man["vcd_units"].keys()]
if len(man["vcd_units"]) != 16:
    raise ValueError(f"expected 16 VCD windows, found {len(man['vcd_units'])}")

summary = {"units": len(units), "vcd_windows": len(man["vcd_units"]), "instance_count": n_inst, "per_unit": {}}
problems = []
simv_p = dry_out / "sim/obj/simv"
if not simv_p.is_file() or simv_p.is_symlink():
    problems.append("dry/build: missing sim/obj/simv")
dry_man = json.loads((dry_out / "manifest.json").read_bytes())
dry_plan = json.loads((dry_out / "plan/dry_plan.json").read_bytes())
for prog in dry_man["programs"]:
    for idx in range(len(dry_plan["programs"][prog]["windows"])):
        vcd_p = dry_out / "results" / prog / f"w{idx:03d}.vcd"
        if not vcd_p.is_file() or vcd_p.is_symlink():
            problems.append(f"dry/{prog}: missing {vcd_p.name}")
for u in units:
    u_dir = pwr_out / "results" / u
    rec_p = u_dir / "receipt.json"
    maps_p = u_dir / "maps_32x32.npz"
    if not rec_p.is_file() or rec_p.is_symlink():
        problems.append(f"{u}: missing receipt.json")
        continue
    if not maps_p.is_file() or maps_p.is_symlink():
        problems.append(f"{u}: missing maps_32x32.npz")
        continue
    try:
        rec = json.loads(rec_p.read_bytes())
    except (OSError, ValueError):
        problems.append(f"{u}: unreadable receipt.json")
        continue
    if rec.get("ok") is not True or rec.get("status") != "ok":
        problems.append(f"{u}: receipt failed")
        continue
    if not isinstance(rec.get("maps_sha256"), str) or hashlib.sha256(maps_p.read_bytes()).hexdigest() != rec["maps_sha256"]:
        problems.append(f"{u}: maps_32x32.npz hash mismatch")
        continue
    if rec["meta"]["instance_count"] != n_inst:
        problems.append(f"{u}: instance_count {rec['meta']['instance_count']} != {n_inst}")
    max_rel = max(
        rec["conservation"][t][c]["rel_err"]
        for t in ("bottom", "upper")
        for c in ("internal", "switching", "leakage", "total")
    )
    if max_rel > 0.001:
        problems.append(f"{u}: conservation rel_err {max_rel:.4e} > 1e-3")
    ann_frac = None
    if u != "default":
        ann = rec["meta"].get("annotation") or {}
        ann_frac = ann.get("coverage_fraction")
        if not ann.get("meets_99pct_proposal"):
            problems.append(f"{u}: annotation check failed ({ann})")
    summary["per_unit"][u] = {
        "tier_totals_W": rec["tier_totals_W"],
        "max_conservation_rel_err": max_rel,
        "annotation_coverage": ann_frac,
    }

summary["ok"] = not problems
summary["problems"] = problems
tmp = pwr_out / "check.json.partial"
tmp.write_text(json.dumps(summary, indent=2, allow_nan=False) + "\n", encoding="utf-8", newline="\n")
os.replace(tmp, pwr_out / "check.json")
if problems:
    raise RuntimeError(f"G3 M2g power validity failed: {problems}")
PY

STATUS=COMPLETE
