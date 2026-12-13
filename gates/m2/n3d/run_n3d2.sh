#!/bin/bash
# n3d v2 probe (owner 5 Dec, "try the fully 3D exploiting run"; no bar): one Kaggle CPU session. Restores S1 as G1
# does, builds S2 (OpenROAD-Research c3dc7342, which adds src/3dcts) as run_n3d.sh does, then runs G1b's ibex
# placement (G1 r1's archive, attached) from clock-tree synthesis to final, all on S2:
#   e: Pin-3D's 3D clock tree at its defaults, then Pin-3D's post-CTS repair on each tier (ord-cts-post twice)
#   f: as e with every optional 3D knob on (FULL_3D below)
#   g: f's knobs, no post-CTS repair (the tool's documented ord-cts-3d -> ord-route)
#   b: default clock tree (reproduces n3d-v1-r2's b), run last and skipped if the session cannot fit it.
# Set G1_RUN_ID (n3d-v2-r<n>) in the notebook.
set -uo pipefail

script_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd) || exit 2
bundle=$script_dir
OUT=/kaggle/working
B=/tmp/rs
BUDGET_S=41400                 # 11.5 h of the 12 h session
TAR_RESERVE_S=2400
ARM_MIN_S=8400                 # n3d-v1-r2: 3D CTS 813 s + route/final 5,808 s, plus the two post-CTS repairs
# scripts_3dcts/cts_params.env knobs that ship off: timing-affinity clustering, directional branch skew, cross-tier
# shared taps, the post-CTS LP re-solve and the tool's own hold repair
FULL_3D="CTS_ENABLE_TARP=1 CTS_ENABLE_DIR_SKEW=1 CTS_SHARED_TAP_XTIER=1 ENABLE_POST_CTS_LP=1 ENABLE_HOLD_REPAIR=1"
S2_COMMIT=c3dc734201471defd1a4dffb3bf17ccc8754d5a2
G1B_TGZ_SHA=afa5157fb45e0c8038d9dcb4d0e5771ffc2264617829fea1f338df92bb0aee08   # gates/g1/runs/g1-v1-r1/record/flow_results.sha256
CASE=asap7_3D/ibex
R=$OUT/record

if [[ ! ${G1_RUN_ID:-} =~ ^n3d-v2-r[0-9]+$ ]]; then
    echo 'Set G1_RUN_ID to n3d-v2-r<n>.' >&2; exit 2
fi
if [[ -e "$OUT/flow_results.tgz" ]] || ! mkdir "$R"; then
    echo 'n3d requires a fresh Kaggle output directory.' >&2; exit 2
fi
echo "$G1_RUN_ID" > "$R/run_id.txt"
if [[ $(nproc) != 4 ]] || ! mkdir "$B"; then
    echo 'n3d requires four CPU threads and a fresh /tmp/rs.' | tee "$R/preflight_error.txt" >&2; exit 2
fi
if ! printf '%s\n' \
    '43bddc33bf472264c177e2295fd810deaa7f908d143f0afb08108cbcb3920522  rs_lib.sh' \
    'ee3ca9c1241ed36f9170bd3761009cb7712c344da79d7e5f21f42a4860a9a950  add_layers.py' \
    | (cd -- "$bundle" && sha256sum -c -) > "$R/sidecars_check.txt" 2>&1; then
    cat "$R/sidecars_check.txt" >&2; exit 2
fi
G1B_TGZ=$(find /kaggle/input -name flow_results.tgz -path '*g1-v1-r1*' 2>/dev/null | head -1)
if [[ -z "$G1B_TGZ" ]] || [[ $(sha256sum "$G1B_TGZ" | cut -d' ' -f1) != "$G1B_TGZ_SHA" ]]; then
    echo "G1b r1 archive missing or hash differs (${G1B_TGZ:-none})" | tee "$R/preflight_error.txt" >&2; exit 2
fi
sha256sum -- "$script_dir/run_n3d2.sh" "$bundle/rs_lib.sh" "$bundle/add_layers.py" > "$R/script.sha256" || exit 2
source "$bundle/rs_lib.sh" || exit 2

S1_OR=$B/orfs/tools/install/OpenROAD/bin/openroad
S2_OR=$B/s2/OpenROAD/bin/openroad

finish_n3d() {
    local rc=$1
    trap - EXIT
    finish_common "$rc"
    if [[ -s "$OUT/flow_results.tgz" && -s "$R/flow_results.sha256" ]] && grep -q 'results tar rc=0$' "$R/steps.log"; then
        { printf 'n3d artifacts: %s\n' "$G1_RUN_ID"
          (cd -- "$OUT" && sha256sum -- flow_results.tgz \
              && find record -type f ! -name 'complete.txt*' -print0 | LC_ALL=C sort -z | xargs -0 sha256sum --)
        } > "$R/complete.txt.partial" && mv -- "$R/complete.txt.partial" "$R/complete.txt" \
            || { log 'n3d completion marker could not be written'; rc=1; }
    else
        log 'n3d archive evidence is incomplete'; rc=1
    fi
    exit "$rc"
}

# S2: the ORFS checkout's OpenROAD submodule moved to S2_COMMIT and built with ORFS's own Build.sh call
# (build_openroad.sh __local_build at ORFS 568eb04), installed beside S1, never over it.
build_s2() {
    cd "$B/orfs" || return 1
    export PATH="$B/orfs/dependencies/bin:$PATH"   # setup.sh installs swig etc. here; Build.sh looks on PATH
    git -C tools/OpenROAD fetch -q origin "$S2_COMMIT" && git -C tools/OpenROAD checkout -q "$S2_COMMIT" \
        && git -C tools/OpenROAD submodule update -q --init --recursive || return 1
    ./tools/OpenROAD/etc/Build.sh -dir="$B/orfs/tools/OpenROAD/build_s2" -threads=4 \
        -cmake="-D CMAKE_INSTALL_PREFIX=$B/s2/OpenROAD" || return 1
    cmake --build tools/OpenROAD/build_s2 --target install -j 4
}

check_s2() {
    echo 'puts "DCTS_COMMANDS=[llength [info commands ::dcts::*]]"; exit' > "$B/dcts_check.tcl"
    "$S2_OR" -version || return 1
    "$S2_OR" -no_init -exit "$B/dcts_check.tcl" | tee "$R/s2_dcts.txt" || return 1
    grep -Eq '^DCTS_COMMANDS=[1-9][0-9]*$' "$R/s2_dcts.txt"
}

# G1b's placement: every ibex result and object up to legalisation; the clock tree and later stages are dropped.
seed_arm() {
    local variant=$1 d
    for d in results objects; do
        mkdir -p "$B/pin3d/$d/$CASE/$variant" || return 1
        cp -a "$B/seed/$d/$CASE/openroad/." "$B/pin3d/$d/$CASE/$variant/" || return 1
    done
    find "$B/pin3d/results/$CASE/$variant" -maxdepth 1 \
        \( -name '4_*' -o -name '5_*' -o -name '6_*' -o -name route.guide -o -name updated_clks.sdc \) -delete
    (cd -- "$B/pin3d" && find "results/$CASE/$variant" -maxdepth 1 -name '3_place.*' -type f -print0 \
        | LC_ALL=C sort -z | xargs -0 sha256sum) > "$R/seed_${variant}.sha256"
    [[ $(wc -l < "$R/seed_${variant}.sha256") == 3 ]]
}

launcher() {   # <variant> <start stage>: Pin-3D's own ORD launcher, resumed at a stage
    (cd "$B/pin3d" && export ORFS_DIR="$B/orfs" NUM_CORES=4 && source env.sh \
        && START_FROM="$2" bash test/openroad/ORD_3D_NEW_FLOW.sh asap7_3D "$1" openroad ibex)
}

make_ord() {   # <variant> <make args...>: a Pin-3D make target with the launcher's own exports (ORD_3D_NEW_FLOW.sh 69-83)
    local v=$1; shift
    (cd "$B/pin3d" && export ORFS_DIR="$B/orfs" NUM_CORES=4 && source env.sh \
        && export DESIGN_DIMENSION=3D DESIGN_NICKNAME=ibex FLOW_VARIANT="$v" USE_FLOW=openroad OUTER_ITERATIONS=1 \
        && export LOG_DIR="./logs/$CASE/$v" OBJECTS_DIR="./objects/$CASE/$v" REPORTS_DIR="./reports/$CASE/$v" \
           RESULTS_DIR="./results/$CASE/$v" \
        && make DESIGN_CONFIG=designs/asap7_3D/ibex/config.mk "$@")
}

cts3d() {   # <variant> [knobs]: ord-cts-3d; knobs are VAR=value words exported for cts_params.env's ${VAR:-default}
    ( if [[ -n ${2:-} ]]; then export $2; fi; make_ord "$1" ord-cts-3d )
}

# Pin-3D's default flow repairs timing after its clock tree on the owner tier (ord-cts, bottom) and then the receive
# tier (ord-cts-post, upper); ord-cts-post repairs COVER_LAYER, reading 4_0_cts.* and writing 4_cts.*.
post_repair() {   # <variant>
    local v=$1 res="$B/pin3d/results/$CASE/$1" logs="$B/pin3d/logs/$CASE/$1" cover x
    for cover in bottom upper; do
        for x in def v sdc odb; do
            [[ ! -f $res/4_cts.$x ]] || cp -f -- "$res/4_cts.$x" "$res/4_0_cts.$x" || return 1
        done
        [[ -s $res/4_0_cts.def && -s $res/4_0_cts.v && -s $res/4_0_cts.sdc ]] || return 1
        make_ord "$v" CTS_LAYER="$([[ $cover == bottom ]] && echo upper || echo bottom)" COVER_LAYER="$cover" \
            ord-cts-post || return 1
        mv -f -- "$logs/4_1_cts_post.log" "$logs/4_1_cts_post_$cover.log" || return 1
    done
}

run_arm() {   # <arm> <openroad binary> <std|3d|3d_post> [knobs]
    local arm=$1 or=$2 mode=$3 knobs=${4:-} variant="n3d_$1"
    if (( $(left) < ARM_MIN_S )); then log "arm $arm skipped: $(left)s left < $ARM_MIN_S"; echo "arm_$arm skipped" >> "$R/rc.txt"; return 98; fi
    seed_arm "$variant" || { log "arm $arm: seeding failed"; return 2; }
    "$or" -version > "$R/arm_${arm}_version.txt" 2>&1 && [[ -s "$R/arm_${arm}_version.txt" ]] \
        || { log "arm $arm: $or does not run"; return 2; }
    export OPENROAD_EXE="$or" STA_EXE="$(dirname "$or")/sta"
    local rc=0
    if [[ $mode == 3d* ]]; then
        printf '%s\n' "$knobs" > "$R/arm_${arm}_knobs.txt"
        step "arm_${arm}_cts3d" bash -c 'cts3d "$1" "$2"' _ "$variant" "$knobs" \
            && { [[ $mode == 3d ]] || step "arm_${arm}_post" bash -c 'post_repair "$1"' _ "$variant"; } \
            && step "arm_${arm}_route" bash -c 'launcher "$1" ord-route' _ "$variant" || rc=$?
    else
        step "arm_${arm}_flow" bash -c 'launcher "$1" ord-cts' _ "$variant" || rc=$?
    fi
    unset OPENROAD_EXE STA_EXE
    local logs="$B/pin3d/logs/$CASE/$variant"
    [[ -s "$logs/final_summary.txt" ]] || { (( rc )) || rc=1; }
    log "arm $arm ($mode, $(basename "$(dirname "$(dirname "$or")")")) rc=$rc"
    return "$rc"
}

lscpu > "$R/cpu.txt" || exit 2
session_start
trap 'finish_n3d $?' EXIT
# step runs its command under timeout, which cannot call shell functions: they run via bash -c
export -f build_s2 check_s2 launcher make_ord cts3d post_repair
export B R CASE S2_COMMIT S2_OR
mkdir -p "$B/seed" && tar -xzf "$G1B_TGZ" -C "$B/seed" "results/$CASE/openroad" "objects/$CASE/openroad" \
    || { log 'G1b r1 archive could not be unpacked'; exit 2; }
step add_layers python3 "$bundle/add_layers.py" "$B/pin3d" --view direct --config || exit 1
cp -- "$B/pin3d/platforms/asap7_3D/config.mk" "$R/asap7_3D_config.mk" || exit 1
printf '%s\n' 'e331a03addecde361252cb46d6a0bc4333559a1416270062762eba79bb5f40c5  asap7_3D_config.mk' \
    | (cd -- "$R" && sha256sum -c -) > "$R/patched_config_check.txt" 2>&1 \
    || { log 'Patched platform config differs from S8'; exit 2; }
# The build may use everything but one arm's share (kept from run_n3d.sh; every v2 arm needs S2).
s2_ok=1
BUDGET_S=$((BUDGET_S - ARM_MIN_S - 300)) step build_s2 bash -c build_s2 || { log 'S2 build failed'; s2_ok=0; }
(( s2_ok )) && { step check_s2 bash -c check_s2 || { log 'S2 has no dcts commands'; s2_ok=0; }; }
sha256sum "$S1_OR" "$S2_OR" > "$R/openroad_binaries.sha256" 2>&1
required_failed=0
if (( s2_ok )); then
    run_arm e "$S2_OR" 3d_post || required_failed=$((required_failed + 1))
    run_arm f "$S2_OR" 3d_post "$FULL_3D" || required_failed=$((required_failed + 1))
    run_arm g "$S2_OR" 3d "$FULL_3D" || log 'arm g failed or skipped'
    run_arm b "$S2_OR" std || log 'arm b (r2 reproduction) failed or skipped'
else
    required_failed=2
fi
log "n3d v2: $required_failed of the 2 required arms (e, f) failed or skipped"
(( required_failed == 0 ))
