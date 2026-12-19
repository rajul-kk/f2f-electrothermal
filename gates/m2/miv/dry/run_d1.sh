#!/bin/bash
set -uo pipefail

LEF_NAME=asap7_tech_1x_2A6M7M
DIRECT_SHA=d58079d007fbeb64199019f61d2ac093aac1307595230c8d578217fce3519b64
M3D_SHA=a951ab03b3924ff7c0e73b12f2ea87a6c3eb18a0034ac82ee200cbf7e01c29ce
S8_SHA=81f54ec5bcb06fa7dbb03d5036a65bac7f3231cb41485ce26e34ab242110bd1d
CASE=asap7_3D/ibex/openroad
ARM_MIN_S=7800
RAM_LIMIT_MIB=28672

check_sha() {
    printf '%s  %s\n' "$1" "$2" | sha256sum -c -
}

patch_platform() {
    local config=$1 arm=$2 old_rcx
    if [[ $arm == f2f* ]]; then
        old_rcx='override export RCX_RULES := $(PLATFORM_DIR)/asap7_tech_1x_2A6M7M.rcx_patterns.rules'
    else
        old_rcx='export RCX_RULES         ?= $(PLATFORM_DIR)/asap7_tech_1x_6M7M.rcx_patterns.rules'
        cp -- "$config" "$config.orig" || return 1
    fi
    local edit=$config.d1
    cp -- "$config" "$edit" || return 1
    if [[ $arm != f2f* ]]; then
        patch_once "$edit" 'export ASAP7_HBT_RDL ?= 1' 'override export ASAP7_HBT_RDL := 0' &&
        patch_once "$edit" '  export MAX_ROUTING_LAYER ?= M2_m' '  override export MAX_ROUTING_LAYER := M6_m' &&
        patch_once "$edit" 'export MAX_ROUTING_LAYER ?= M2_m' 'export MAX_ROUTING_LAYER ?= M6_m' || return 1
    fi
    patch_once "$edit" "$old_rcx" $'override RCX_RULES :=\nunexport RCX_RULES' && mv -- "$edit" "$config"
}

generate_m3d() {
    local lef=$1
    check_sha "$DIRECT_SHA" "$lef" &&
        python3 "$bundle/m3d_view.py" "$lef" "$lef.d1" &&
        check_sha "$M3D_SHA" "$lef.d1" && mv -- "$lef.d1" "$lef"
}

prepare_arm() {
    local arm=$1 platform=$P/platforms/asap7_3D
    local lef=$platform/lef/$LEF_NAME.lef config=$platform/config.mk
    local report=$P/scripts_openroad/final_report.tcl views=$P/scripts_openroad/generate_3d_views.tcl
    local grt=$P/scripts_openroad/global_route.tcl
    local chooser='  set adjusted_part_map [::pin3d::choose_partition_orientation $part_map $cell_map $norm_to_base $top_pins]'
    local reroute='  log_cmd global_route -end_incremental -congestion_report_file [file join $::env(REPORTS_DIR) $report_name]'
    if [[ $arm == f2f* ]]; then
        lef=$platform/lef/${LEF_NAME}_add.lef
        step add_layers python3 "$bundle/add_layers.py" "$P" --view direct --config &&
            check_sha e331a03addecde361252cb46d6a0bc4333559a1416270062762eba79bb5f40c5 "$config" &&
            check_sha "$S8_SHA" "$lef" || return 1
    else
        # the M3D view has no M7 or V6, so their tracks and RC lines go too
        generate_m3d "$lef" > "$R/m3d_view.log" 2>&1 &&
            patch_once "$platform/openRoad/make_tracks.2A6M7M.tcl" \
                'make_tracks M7 -x_offset 0.016 -x_pitch 0.064 -y_offset 0.016 -y_pitch 0.064' '' &&
            patch_once "$platform/setRC_2A6M7M.tcl" \
                'set_layer_rc -layer M7 -resistance 1.25311E-02 -capacitance 1.47030E-01' '' &&
            patch_once "$platform/setRC_2A6M7M.tcl" 'set_layer_rc -via V6 -resistance 8.20E-03' '' || return 1
    fi
    patch_platform "$config" "$arm" && cp -- "$config" "$config.orig" "$lef" "$R/" &&
        (cd -- "$R" && sha256sum -- "${lef##*/}") > "$R/tech_lef.sha256" || return 1

    # Unlike DEF, the routed ODB retains the guides required for the ORFS final-report fallback.
    patch_once "$report" 'load_design $DEF_IN $SDC_IN "Starting final report"' \
        'load_design [file join $RESULTS_DIR 5_route.odb] $SDC_IN "Starting final report"' &&
    patch_once "$report" '  puts "OpenRCX is not enabled for this platform."' \
        $'  puts "OpenRCX is not enabled for this platform."\n  log_cmd estimate_parasitics -global_routing' || return 1
    # m3d only: post-repair overflow warns (GRT-0115) instead of stopping (GRT-0116), so the congested arm reaches
    # DRC. The flag also skips the router's overflow recovery, so f2f_slow runs without it, as r2's m3d_slow did.
    if [[ $arm == m3d ]]; then
        patch_once "$grt" "$reroute" "$reroute -allow_congestion" || return 1
    fi

    local -a libs
    mapfile -t libs < <(sed -n 's|^  $(PLATFORM_DIR)/\(lib_upper/NLDM/[^ ]*\.upper\.lib\).*|\1|p' "$config")
    [[ ${#libs[@]} == 5 ]] || return 1
    (cd -- "$platform" && sha256sum -- "${libs[@]}") > "$R/upper_libs_before.sha256" || return 1
    if [[ $arm == *_slow ]]; then
        [[ $(sed -n '897p' "$views") == "$chooser" ]] &&
        grep -Fq 'proc ::pin3d::swap_partition_labels {part_map} {' "$views" &&
        patch_once "$views" "$chooser" \
            '  set adjusted_part_map [::pin3d::swap_partition_labels [::pin3d::choose_partition_orientation $part_map $cell_map $norm_to_base $top_pins]]' &&
        step scale_libs python3 "$bundle/scale_lib.py" 1.10 "${libs[@]/#/$platform/}" || return 1
    fi
    (cd -- "$platform" && sha256sum -- "${libs[@]}") > "$R/upper_libs_after.sha256"
}

run_flow() {
    local rc=0 watch_rc watch_pid mem_pid counts
    local logs=$P/logs/$CASE res=$P/results/$CASE
    start_memory
    mem_pid=$MEMPID
    python3 "$bundle/dry_control.py" watch --drt-log-dir "$logs" \
        --stop-file "$R/stop_reason.txt" --t0 "$T0" --budget "$BUDGET_S" \
        --tar-reserve "$TAR_RESERVE_S" --ram-limit-mib "$RAM_LIMIT_MIB" \
        > "$R/watchdog.log" 2>&1 &
    watch_pid=$!
    pin3d ibex_asap7_3D --flow ord --tech asap7_3D --case ibex --run-only || rc=$?
    kill "$watch_pid" "$mem_pid" 2>/dev/null || true
    wait "$watch_pid"; watch_rc=$?
    wait "$mem_pid" 2>/dev/null || true
    if (( watch_rc )) && [[ $watch_rc != 143 ]]; then
        log "DRT watchdog exited with rc=$watch_rc"
        (( rc )) || rc=4
    fi
    (( rc == 0 )) || return "$rc"
    counts=$(grep -hE '^\[INFO ORD-0030\] Using [0-9]+ thread\(s\)\.' "$logs"/*.log | LC_ALL=C sort -u)
    if [[ "$counts" != '[INFO ORD-0030] Using 4 thread(s).' || -e $R/stop_reason.txt || -e $res/6_final.spef ]] ||
        ! grep -Fxq '[INFO DRT-0198] Complete detail routing.' "$logs/5_2_route.log" ||
        ! grep -Fxq 'OpenRCX is not enabled for this platform.' "$logs/6_report.log" ||
        ! grep -Fq 'estimate_parasitics -global_routing' "$logs/6_report.log" ||
        [[ ! -s $logs/final_summary.txt || ! -f $P/reports/$CASE/5_route_drc.rpt || ! -s $res/6_final.def ]]; then
        log 'Ibex completion evidence is missing or inconsistent'
        return 4
    fi
}

run_arm() (
    local arm=$1 R=$R/$1 P=$B/pin3d rc=0 remaining
    mkdir -- "$R" || return 1
    remaining=$(left)
    if (( remaining < ARM_MIN_S )); then
        printf '%s\n' skipped > "$R/exit_status.txt"
        printf 'budget: %s s remain before packaging, below %s s\n' "$remaining" "$ARM_MIN_S" > "$R/stop_reason.txt"
        return 0
    fi
    cp -a -- "$B/pin3d_seed" "$P" && prepare_arm "$arm" 2>&1 | tee "$R/prepare.log" || rc=2
    remaining=$(left)
    if (( rc == 0 && remaining < ARM_MIN_S )); then
        rc=skipped
        printf 'budget: %s s remain after preparation, below %s s\n' "$remaining" "$ARM_MIN_S" > "$R/stop_reason.txt"
    elif (( rc == 0 )); then
        run_flow || rc=$?
    fi
    if [[ -d $P ]]; then
        OUT=$R TAR_RESERVE_S=750 save_flow
        if [[ -e $R/record_copy_failed.txt ]] ||
            { [[ -d $P/results || -d $P/objects ]] && ! (cd -- "$R" && sha256sum -c flow_results.sha256); }; then
            log 'Arm archive or record copy failed'
            rc=5
        fi
        mv -- "$P" "$B/$arm" || rc=5
    fi
    printf '%s\n' "$rc" > "$R/exit_status.txt" || return 1
    [[ $rc == 0 || $rc == skipped ]]
)

finish_d1() {
    local rc=$1
    trap - EXIT
    finish_common "$rc"
    if ! (cd -- "$OUT" && { printf 'D1 artifacts: %s\n' "$G1_RUN_ID" &&
            find record -type f ! -path 'record/complete.txt*' -print0 | LC_ALL=C sort -z | xargs -0 sha256sum --; }) \
            > "$R/complete.txt.partial" || ! mv -- "$R/complete.txt.partial" "$R/complete.txt"; then
        rc=1
    fi
    exit "$rc"
}

main() {
    local manifest arm failed=0
    bundle=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd) || exit 2
    manifest=$(printf '%s\n' \
        '43bddc33bf472264c177e2295fd810deaa7f908d143f0afb08108cbcb3920522  rs_lib.sh' \
        'ee3ca9c1241ed36f9170bd3761009cb7712c344da79d7e5f21f42a4860a9a950  add_layers.py' \
        '796e31a15abf3707cca682102a45752b293eb2240f2d8fcc45333fe4e9b37564  scale_lib.py' \
        'ef2dacc2008776f80115addd4c1c3ccc26d85ff78ccf5ed0a8e1fc18cd3a8c59  m3d_view.py' \
        '9393143fa80e23f126159b7023831c987f941bfe4a22e34fec2ac89b794f49c1  probe_lib.sh' \
        '304320e86df93c5681ee3d102289e133f645cf74b062fc66604933a524b6b313  dry_control.py' \
        '2963d8fcca95823c297c7dcadd5d92a8cdf0ee42accf49257515a4a48c7afd30  drt_watchdog.py')
    PROBE_LABEL=D1
    source "$bundle/probe_lib.sh" || exit 2
    probe_preflight '^miv-d1-v1-r[0-9]+$' miv-d1-v1-r1 "$bundle/run_d1.sh" "$manifest" \
        "$bundle/rs_lib.sh" "$bundle/add_layers.py" "$bundle/scale_lib.py" "$bundle/m3d_view.py" \
        "$bundle/probe_lib.sh" "$bundle/dry_control.py" "$bundle/drt_watchdog.py"
    session_start
    trap 'finish_d1 $?' EXIT
    mv -- "$B/pin3d" "$B/pin3d_seed" || exit 2
    # r3: f2f_slow pairs with r2's m3d_slow (only the stack differs); m3d retries r2's congested arm
    for arm in f2f_slow m3d; do
        run_arm "$arm" || failed=1
        [[ ! -e $B/pin3d ]] || exit 1
        log "$arm: $(cat "$R/$arm/exit_status.txt")"
    done
    mv -- "$B/pin3d_seed" "$B/pin3d" || exit 2
    exit "$failed"
}

if [[ ${BASH_SOURCE[0]} == "$0" ]]; then main; fi
