#!/bin/bash
# M2n dry run (owner decision 23 in goals.md; decision 19 session 3 of 3; no bar): one Kaggle CPU session runs
# Pin-3D's full OpenROAD 3D flow (unswapped, full detailed routing DETAILED_ROUTE_END_ITERATION=20, ord-final) on
# tpu at upper-tier derate 1.00x first, then 1.10x (same S8 direct view, PIN3D_SPLIT_NET_FLOW=off, incremental-GRT
# -allow_congestion, and 5-lib scale_lib.py scaling as M2g). Enforces decision 22's RAM cap and dry-specific
# 21-pass DRT projection via dry_control.py watch (importing frozen probe2/drt_watchdog.py), admits Arm 2 when
# remaining budget >= 1.0x Arm 1 wall time, verifies Arm 1's archive (with timing-only fallback) before clearing
# Arm 1's working tree and Pin-3D scheduler state, verifies fresh arm-local outputs before accepting rc=0, and
# seals the record via frozen probe2/probe_lib.sh. Set G1_RUN_ID (m2n-dry-v1-r<n>) in the notebook.
set -uo pipefail

script_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd) || exit 2
bundle=$script_dir
PROBE_LABEL='M2n Dry'
FACTOR=1.10
UPPER_LIBS=(asap7sc7p5t_{AO_RVT_FF_nldm_211120,INVBUF_RVT_FF_nldm_220122,OA_RVT_FF_nldm_211120,SIMPLE_RVT_FF_nldm_211120,SEQ_RVT_FF_nldm_220123}.upper.lib)

# Pinned LF SHA-256 hashes: S8 (rs_lib.sh, add_layers.py), M2b/M2g (scale_lib.py), frozen Probe 2 (probe_lib.sh,
# drt_watchdog.py), and M2n dry control/watchdog helper (dry_control.py).
SIDECARS=$(printf '%s\n' \
    '43bddc33bf472264c177e2295fd810deaa7f908d143f0afb08108cbcb3920522  rs_lib.sh' \
    'ee3ca9c1241ed36f9170bd3761009cb7712c344da79d7e5f21f42a4860a9a950  add_layers.py' \
    '796e31a15abf3707cca682102a45752b293eb2240f2d8fcc45333fe4e9b37564  scale_lib.py' \
    '9393143fa80e23f126159b7023831c987f941bfe4a22e34fec2ac89b794f49c1  probe_lib.sh' \
    '2963d8fcca95823c297c7dcadd5d92a8cdf0ee42accf49257515a4a48c7afd30  drt_watchdog.py' \
    '304320e86df93c5681ee3d102289e133f645cf74b062fc66604933a524b6b313  dry_control.py')

if [[ -e /kaggle/working/flow_results_1p00.tgz || -e /kaggle/working/flow_results_1p10.tgz ]]; then
    printf '%s requires a fresh Kaggle output directory.\n' "$PROBE_LABEL" >&2
    exit 2
fi

printf '%s\n' "$SIDECARS" | grep '  probe_lib\.sh$' | (cd -- "$bundle" && sha256sum -c - >/dev/null) \
    || { printf '%s: probe_lib.sh hash check failed\n' "$PROBE_LABEL" >&2; exit 2; }
source "$bundle/probe_lib.sh" || exit 2

probe_preflight '^m2n-dry-v1-r[0-9]+$' 'm2n-dry-v1-r1' \
    "$script_dir/run_dry.sh" "$SIDECARS" \
    "$bundle/rs_lib.sh" "$bundle/add_layers.py" "$bundle/scale_lib.py" \
    "$bundle/probe_lib.sh" "$bundle/drt_watchdog.py" "$bundle/dry_control.py"

CURRENT_ARM=""
ARM_SAVED_1p00=0
ARM_SAVED_1p10=0
ARM_ARCHIVE_OK_1p00=0
ARM_ARCHIVE_OK_1p10=0

verify_archive() {
    local tgz=$1 sha_file=$2
    [[ -s "$tgz" && -s "$sha_file" ]] || return 1
    (cd -- "$OUT" && sha256sum -c "$sha_file" >/dev/null 2>&1) || return 1
    tar -tzf "$tgz" >/dev/null 2>&1 || return 1
    return 0
}

collect_arm_evidence() {
    local arm=$1
    local arm_dir=$R/arm_${arm}
    local case_path="asap7_3D/tpu/openroad"
    local logs="$B/pin3d/logs/$case_path"
    local summary="$logs/final_summary.txt"
    local route="$logs/5_2_route.log"
    local report_log="$logs/6_report.log"
    local lg_upper="$logs/3_5_lg_upper.log"
    local drc_rpt="$B/pin3d/reports/$case_path/5_route_drc.rpt"
    local chk="$arm_dir/evidence_check.txt"
    : > "$chk"

    if [[ -d "$logs" ]]; then
        local counts
        counts=$(grep -hE '^\[INFO ORD-0030\] Using [0-9]+ thread\(s\)\.' "$logs"/*.log 2>/dev/null | LC_ALL=C sort -u)
        if [[ "$counts" == '[INFO ORD-0030] Using 4 thread(s).' ]]; then
            echo 'threads_4: PASS' >> "$chk"
        else
            echo "threads_4: FAIL (${counts:-none})" >> "$chk"
        fi
    else
        echo 'threads_4: MISSING_LOGS' >> "$chk"
    fi

    if [[ -f "$report_log" ]] && grep -Fxq "INFO(RC): verified RCX rules=$B/pin3d/platforms/asap7_3D/asap7_tech_1x_2A6M7M.rcx_patterns.rules routing_layers=15" "$report_log"; then
        echo 'rcx_rules: PASS' >> "$chk"
    else
        echo 'rcx_rules: FAIL_OR_MISSING' >> "$chk"
    fi

    local lf name
    for lf in "$lg_upper" "$report_log"; do
        name=$(basename -- "$lf")
        if [[ -f "$lf" ]] && grep -q '/platforms/asap7_3D/lib_upper/NLDM/' "$lf"; then
            echo "lib_upper_${name}: PASS" >> "$chk"
        else
            echo "lib_upper_${name}: FAIL_OR_MISSING" >> "$chk"
        fi
    done

    if [[ -f "$summary" && -f "$route" ]]; then
        local drc route_drc
        drc=$(awk '/^DRC Violations[[:space:]]+[0-9]+[[:space:]]*$/ {print $NF}' "$summary")
        route_drc=$(awk '/^\[INFO DRT-0199\][[:space:]]+Number of violations = [0-9]+\.$/ {n=$NF; sub(/\.$/, "", n)} END {print n}' "$route")
        if [[ "$drc" =~ ^[0-9]+$ && "$drc" == "$route_drc" ]]; then
            echo "drc_match: PASS ($drc)" >> "$chk"
            printf 'tpu\t%s\n' "$drc" > "$arm_dir/final_route_drc.tsv"
            if [[ "$drc" != 0 && ! -s "$drc_rpt" ]]; then
                echo "drc_report_nonempty: FAIL ($drc markers, missing/empty 5_route_drc.rpt)" >> "$chk"
            else
                echo 'drc_report_nonempty: PASS' >> "$chk"
            fi
        else
            echo "drc_match: FAIL (summary=${drc:-none} route=${route_drc:-none})" >> "$chk"
        fi
    else
        echo 'drc_match: MISSING_SUMMARY_OR_ROUTE' >> "$chk"
    fi

    local part_files=() f
    for f in "results/$case_path/2_2_floorplan_io.v" "results/$case_path/partition.txt"; do
        [[ -f "$B/pin3d/$f" ]] && part_files+=("$f")
    done
    if (( ${#part_files[@]} > 0 )); then
        (cd -- "$B/pin3d" && sha256sum -- "${part_files[@]}") > "$arm_dir/partition_inputs.sha256"
    fi

    local final_files=()
    for f in "results/$case_path/6_final."{odb,def,v,sdc,spef}; do
        [[ -f "$B/pin3d/$f" ]] && final_files+=("$f")
    done
    if (( ${#final_files[@]} > 0 )); then
        (cd -- "$B/pin3d" && sha256sum -- "${final_files[@]}") > "$arm_dir/final_outputs.sha256"
    fi
}

_write_and_verify_arm_tar() {   # <arm> <hold_s> paths...: tar gets half of (deadline - now - hold), verify the rest
    local arm=$1 hold=$2; shift 2
    local tgz="$OUT/flow_results_${arm}.tgz"
    local partial="${tgz}.partial"
    local sha_file="$R/flow_results_${arm}.sha256"
    local trc budget=$(( (PACK_DEADLINE - $(date +%s) - hold) / 2 ))
    rm -f -- "$partial" "$tgz" "$sha_file"
    (( budget >= 30 )) || return 124
    timeout -k 10 "$budget" tar -czf "$partial" -C "$B/pin3d" "$@"
    trc=$?
    if (( trc == 0 )) \
        && mv -- "$partial" "$tgz" \
        && (cd -- "$OUT" && sha256sum -- "flow_results_${arm}.tgz") > "$sha_file" \
        && verify_archive "$tgz" "$sha_file"; then
        return 0
    fi
    local vrc=1
    if (( trc != 0 )); then
        vrc=$trc
    fi
    rm -f -- "$partial" "$tgz" "$sha_file"
    return "$vrc"
}

save_arm() {
    local arm=$1
    local arm_dir=$R/arm_${arm}
    local case_path="asap7_3D/tpu/openroad"
    local d parts=() timing_parts=() trc archive_ok=0 f
    mkdir -p "$arm_dir"
    PACK_DEADLINE=$(( $(date +%s) + TAR_RESERVE_S - 300 ))   # one deadline for both archive attempts; 300 s left to seal
    for d in logs reports run_logs; do
        [[ -d "$B/pin3d/$d" ]] || continue
        cp -r "$B/pin3d/$d" "$arm_dir/flow_$d" || echo "arm_${arm}/flow_$d copy failed" >> "$R/record_copy_failed.txt"
    done
    collect_arm_evidence "$arm"
    du -sh "$B/pin3d"/* > "$arm_dir/flow_sizes.txt" 2>&1 || true

    for d in results objects; do [[ -d "$B/pin3d/$d" ]] && parts+=("$d"); done
    if (( ${#parts[@]} > 0 )); then
        _write_and_verify_arm_tar "$arm" 300 "${parts[@]}"   # 300 s kept for the timing-only fallback
        trc=$?
        log "arm $arm results tar rc=$trc"
        if (( trc == 0 )); then
            archive_ok=1
        else
            printf 'full results+objects tar failed (rc=%s); attempting timing-only fallback\n' "$trc" \
                >> "$R/archive_failure_${arm}.txt"
            log "arm $arm: full results tar failed (rc=$trc); trying timing-only fallback archive"
            for f in "results/$case_path/6_final."{odb,sdc,spef}; do
                [[ -f "$B/pin3d/$f" ]] && timing_parts+=("$f")
            done
            for f in "$B/pin3d/platforms/asap7_3D/lib_upper/NLDM/"*.upper.lib \
                     "$B/pin3d/platforms/asap7_3D/lib_bottom/NLDM/"*.bottom.lib; do
                [[ -f "$f" ]] && timing_parts+=("${f#"$B/pin3d/"}")
            done
            if (( ${#timing_parts[@]} > 0 )); then
                _write_and_verify_arm_tar "$arm" 0 "${timing_parts[@]}"
                trc=$?
                log "arm $arm timing-only fallback tar rc=$trc"
                if (( trc == 0 )); then
                    echo 'timing-only fallback archive verified (6_final.{odb,sdc,spef} + tier libs)' \
                        >> "$R/archive_failure_${arm}.txt"
                    archive_ok=1
                else
                    printf 'timing-only fallback tar failed (rc=%s)\n' "$trc" >> "$R/archive_failure_${arm}.txt"
                    echo "arm_${arm} flow_results archive failed (full and timing-only fallback)" \
                        >> "$R/record_copy_failed.txt"
                fi
            else
                echo 'timing-only fallback skipped: no 6_final timing inputs present' >> "$R/archive_failure_${arm}.txt"
                echo "arm_${arm} flow_results archive failed (no timing inputs for fallback)" \
                    >> "$R/record_copy_failed.txt"
            fi
        fi
    fi

    # Mark arm saved/verified ONLY when the archive passed verification (or when no results/objects existed at all).
    if [[ "$arm" == "1p00" ]]; then
        ARM_ARCHIVE_OK_1p00=$archive_ok
        if (( archive_ok == 1 || ${#parts[@]} == 0 )); then ARM_SAVED_1p00=1; fi
    elif [[ "$arm" == "1p10" ]]; then
        ARM_ARCHIVE_OK_1p10=$archive_ok
        if (( archive_ok == 1 || ${#parts[@]} == 0 )); then ARM_SAVED_1p10=1; fi
    fi
}

clear_arm_workspace() {
    local paths=(
        "$P/logs/asap7_3D/tpu/openroad"
        "$P/reports/asap7_3D/tpu/openroad"
        "$P/results/asap7_3D/tpu/openroad"
        "$P/objects/asap7_3D/tpu/openroad"
        "$P/run_logs/asap7_3D/ord/run/tpu_run.log"
        "$P/run_logs/status/ord__asap7_3D__tpu.json"
        "$P/run_logs/dispatch/ord/asap7_3D/tpu"
    )
    local p
    rm -rf -- "${paths[@]}" || return 1
    for p in "${paths[@]}"; do
        if [[ -e "$p" ]]; then
            log "M2n dry: cleanup left stale path: $p"
            return 1
        fi
    done
    return 0
}

# Override probe_lib.sh's save_flow() so finish_probe -> finish_common saves an interrupted active arm without
# duplicating already-archived per-arm outputs.
save_flow() {
    if [[ "$CURRENT_ARM" == "1p00" && $ARM_SAVED_1p00 -eq 0 ]]; then
        save_arm 1p00
    elif [[ "$CURRENT_ARM" == "1p10" && $ARM_SAVED_1p10 -eq 0 ]]; then
        save_arm 1p10
    fi
}

probe_setup_common

# Verify full-route and unswapped invariants in pinned Pin-3D before applying the single M2g GRT patch:
#  1. tpu/config.mk keeps DETAILED_ROUTE_END_ITERATION = 20 (full routing, 21 passes 0..20); not patched.
#  2. generate_3d_views.tcl keeps the unswapped choose_partition_orientation line; not patched.
#  3. global_route.tcl:177 adds -allow_congestion on incremental global route only (matching M2g/M2j/Probe 2);
#     initial global_route (global_route.tcl:215-218) stays without -allow_congestion.
[[ $(grep -c -x -F -- 'export DETAILED_ROUTE_END_ITERATION = 20' "$P/designs/asap7_3D/tpu/config.mk") == 1 ]] \
    || { log 'M2n dry: tpu/config.mk does not set DETAILED_ROUTE_END_ITERATION = 20'; exit 2; }
[[ $(grep -c -x -F -- '  set adjusted_part_map [::pin3d::choose_partition_orientation $part_map $cell_map $norm_to_base $top_pins]' "$P/scripts_openroad/generate_3d_views.tcl") == 1 ]] \
    || { log 'M2n dry: generate_3d_views.tcl orientation line differs from unswapped pin'; exit 2; }
patch_once "$P/scripts_openroad/global_route.tcl" \
    '  log_cmd global_route -end_incremental -congestion_report_file [file join $::env(REPORTS_DIR) $report_name]' \
    '  log_cmd global_route -end_incremental -allow_congestion -congestion_report_file [file join $::env(REPORTS_DIR) $report_name]' \
    || exit 2
grep -n -F -- '-allow_congestion' "$P/scripts_openroad/global_route.tcl" > "$R/global_route_patch.txt" || exit 1

# Verify the five FF upper-tier Liberty files match the pinned clone before arm 1p00 (exact M2b/M2g pins).
LIBDIR=$P/platforms/asap7_3D/lib_upper/NLDM
for lib in "${UPPER_LIBS[@]}"; do
    grep -q "lib_upper/NLDM/$lib" "$R/asap7_3D_config.mk" || { log "M2n dry: $lib is not in SC_LIB_UPPER"; exit 2; }
done
[[ $(grep -c 'lib_upper/NLDM/.*\.upper\.lib' "$R/asap7_3D_config.mk") == "${#UPPER_LIBS[@]}" ]] \
    || { log 'M2n dry: SC_LIB_UPPER lists other upper libs'; exit 2; }
EXPECT_BEFORE='869908629332611f99f38548ae931f9ebc774a3557c56260031e39202cdb746d  asap7sc7p5t_AO_RVT_FF_nldm_211120.upper.lib
2176b1233cab3547e56a5e2d55237a01fe6fa065fab40542729470c77c2c0afe  asap7sc7p5t_INVBUF_RVT_FF_nldm_220122.upper.lib
99cb20b0e6fd9e45a7e4a424e0c6077e48872db29e077d2a8bea5b85d63a5cd2  asap7sc7p5t_OA_RVT_FF_nldm_211120.upper.lib
303c4d3c114989b2d7414d7e90c0f8df6379087ca2eae7d603f1ed709d945d64  asap7sc7p5t_SIMPLE_RVT_FF_nldm_211120.upper.lib
a44833d5b839c0b455f43bb42b0a41f80610bb9106e944e94f176c4d20dfab14  asap7sc7p5t_SEQ_RVT_FF_nldm_220123.upper.lib'
EXPECT_AFTER='da75506d50797a55f10525670e2467997ff269fdcc27129bb34f70c234023c7d  asap7sc7p5t_AO_RVT_FF_nldm_211120.upper.lib
6cc31387cfc691423f8bd16143b38dcc212784e3041e84c3212418cf3bbab17f  asap7sc7p5t_INVBUF_RVT_FF_nldm_220122.upper.lib
b1cb285a3af59b7af4e8d49338f1149d1f8e2e035f38afdfa6c114b7aeed71c4  asap7sc7p5t_OA_RVT_FF_nldm_211120.upper.lib
4df621992899082303dcb698a473d857333a1d53de4f7381c46a0148607e22ff  asap7sc7p5t_SIMPLE_RVT_FF_nldm_211120.upper.lib
bca50b8aae29c5accf9dfbed19aa841aa691e90b45def41f35577c9700b36d9b  asap7sc7p5t_SEQ_RVT_FF_nldm_220123.upper.lib'
(cd -- "$LIBDIR" && sha256sum -- "${UPPER_LIBS[@]}") > "$R/upper_libs_before.sha256" || exit 1
[[ $(< "$R/upper_libs_before.sha256") == "$EXPECT_BEFORE" ]] || { log 'M2n dry: upper libs differ from the pin'; exit 2; }

export PIN3D_SPLIT_NET_FLOW=off          # matched to M2g / Probe 2
# Leave PAR_BAL_ITERATION unset by default (Pin-3D's default 11, matched to M2g/G1b/M2f/M2h/M2j).
DRT_END_ITER=20                          # tpu/config.mk:22 (21 passes 0..20)
RAM_LIMIT_MIB=${RAM_LIMIT_MIB:-28672}    # 28 GiB (owner decision 22)
ARM2_BUDGET_FACTOR=${ARM2_BUDGET_FACTOR:-1.0}

log "M2n dry ($G1_RUN_ID): S8 direct view; tpu unswapped full flow (DRT 0..$DRT_END_ITER + ord-final); PIN3D_SPLIT_NET_FLOW=$PIN3D_SPLIT_NET_FLOW; PAR_BAL_ITERATION=${PAR_BAL_ITERATION:-11(default)}; RAM_LIMIT_MIB=$RAM_LIMIT_MIB; ARM2_BUDGET_FACTOR=$ARM2_BUDGET_FACTOR; arms 1p00 then 1p10"

LAST_ARM_WALL_S=0

run_arm() {
    local arm=$1
    local case_key="tpu_asap7_3D_${arm}"
    local stop_file="$R/stop_reason_${arm}.txt"
    local arm_t0 arm_start_epoch arm_rc watch_killed watch_rc

    CURRENT_ARM=$arm
    python3 "$bundle/dry_control.py" watch \
        --drt-log-dir "$P/logs/asap7_3D/tpu/openroad" \
        --stop-file "$stop_file" \
        --ram-log "$R/watchdog_memory_${arm}.log" \
        --t0 "$T0" \
        --budget "$BUDGET_S" \
        --tar-reserve "$TAR_RESERVE_S" \
        --ram-limit-mib "$RAM_LIMIT_MIB" \
        --drt-end-iter "$DRT_END_ITER" \
        --interval 15 > "$R/watchdog_${arm}.log" 2>&1 &
    WATCHPID=$!

    CAP_END=0
    arm_t0=$(date +%s)
    arm_start_epoch=$(python3 -c 'import time; print(f"{time.time():.6f}")')
    pin3d "$case_key" --flow ord --tech asap7_3D --case tpu --run-only
    arm_rc=$?
    LAST_ARM_WALL_S=$(( $(date +%s) - arm_t0 ))

    watch_killed=0
    if kill -0 "$WATCHPID" 2>/dev/null; then
        watch_killed=1
        kill "$WATCHPID" 2>/dev/null || true
    fi
    wait "$WATCHPID"
    watch_rc=$?
    WATCHPID=
    if (( watch_rc != 0 && !(watch_killed == 1 && watch_rc == 143) )); then
        printf 'rc: %s\n' "$watch_rc" > "$R/watchdog_exit_${arm}.txt"
        log "M2n dry ($arm): WARNING dry_control.py watch exited unexpectedly with rc=$watch_rc (see watchdog_${arm}.log)"
    fi

    # Accept rc=0 only with fresh arm-local completion evidence (5_2_route.log DRT-0198 + final outputs >= arm_start).
    if (( arm_rc == 0 )) && [[ ! -f "$stop_file" ]]; then
        if ! python3 "$bundle/dry_control.py" verify-arm-fresh \
                --pin3d "$P" \
                --arm-start-epoch "$arm_start_epoch" \
                --stop-file "$stop_file" \
                --t0 "$T0" \
                --budget "$BUDGET_S" \
                --tar-reserve "$TAR_RESERVE_S" >> "$R/watchdog_${arm}.log" 2>&1; then
            arm_rc=4
            echo "$case_key 4" >> "$R/rc.txt"
            log "M2n dry ($arm): fresh arm completion check FAILED; overriding rc=4"
        fi
    fi

    if [[ ! -f "$stop_file" ]] && (( arm_rc != 0 )); then
        python3 "$bundle/dry_control.py" classify-stop \
            --drt-log-dir "$P/logs/asap7_3D/tpu/openroad" \
            --rc-file "$R/rc.txt" \
            --stop-file "$stop_file" \
            --case-key "$case_key" \
            --t0 "$T0" \
            --budget "$BUDGET_S" \
            --tar-reserve "$TAR_RESERVE_S" >> "$R/watchdog_${arm}.log" 2>&1
    fi

    if [[ -f "$stop_file" ]]; then
        log "M2n dry ($arm): stop recorded ($(head -1 "$stop_file"))"
    fi

    save_arm "$arm"
    CURRENT_ARM=""
    log "M2n dry ($arm): tpu finished with rc=$arm_rc after ${LAST_ARM_WALL_S}s"
    return "$arm_rc"
}

check_arm2_or_skip() {
    local phase=$1
    local log_file="$R/arm2_budget_${phase}.log"
    local bud_rc
    python3 "$bundle/dry_control.py" check-arm2-budget \
        --arm1-rc "$arm1_rc" \
        --arm1-stop-file "$R/stop_reason_1p00.txt" \
        --arm1-wall-s "$arm1_wall_s" \
        --stop-file "$R/stop_reason_1p10.txt" \
        --t0 "$T0" \
        --budget "$BUDGET_S" \
        --tar-reserve "$TAR_RESERVE_S" \
        --factor "$ARM2_BUDGET_FACTOR" > "$log_file" 2>&1
    bud_rc=$?
    log "M2n dry ($phase): $(cat "$log_file")"
    if (( bud_rc == 10 )); then
        echo "tpu_asap7_3D_1p10 skipped" >> "$R/rc.txt"
        log "M2n dry ($phase): skipping 1p10 arm cleanly ($(head -1 "$R/stop_reason_1p10.txt"))"
        exit 0
    elif (( bud_rc != 0 )); then
        log "M2n dry ($phase): budget check helper exited unexpectedly with rc=$bud_rc"
        exit 1
    fi
}

run_arm 1p00
arm1_rc=$?
arm1_wall_s=$LAST_ARM_WALL_S

# Budget Arm 2 (1.10x) from remaining time and Arm 1 wall time (1.0x threshold); skip cleanly if it cannot fit.
check_arm2_or_skip post_arm1

# Never erase Arm 1's working outputs without a verified, hash-checked Arm 1 archive on disk.
if (( ARM_ARCHIVE_OK_1p00 != 1 )) || ! verify_archive "$OUT/flow_results_1p00.tgz" "$R/flow_results_1p00.sha256"; then
    printf 'reason: skipped_arm1_archive_failed\ndetail: refusing to clear Arm 1 working tree without verified flow_results_1p00.tgz\n' \
        > "$R/stop_reason_1p10.txt"
    echo "tpu_asap7_3D_1p10 skipped" >> "$R/rc.txt"
    log "M2n dry: Arm 1 archive unverified; keeping Arm 1 working tree intact and skipping 1p10"
    exit 0
fi

# Clear Arm 1's working outputs AND Pin-3D scheduler status/dispatch state before scaling libs or starting Arm 2's watchdog.
if ! clear_arm_workspace; then
    printf 'reason: cleanup_failed\ndetail: failed to clear Arm 1 working tree or Pin-3D scheduler state before Arm 2\n' \
        > "$R/stop_reason_1p10.txt"
    echo "tpu_asap7_3D_1p10 skipped" >> "$R/rc.txt"
    log "M2n dry: cleanup before Arm 2 failed; aborting Arm 2 cleanly"
    exit 0
fi

# Scale the five upper-tier Liberty files by 1.10 and verify against the pinned M2b/M2g hashes.
step scale_libs python3 "$bundle/scale_lib.py" "$FACTOR" "${UPPER_LIBS[@]/#/$LIBDIR/}" || exit 1
(cd -- "$LIBDIR" && sha256sum -- "${UPPER_LIBS[@]}") > "$R/upper_libs_after.sha256" || exit 1
[[ $(< "$R/upper_libs_after.sha256") == "$EXPECT_AFTER" ]] || { log 'M2n dry: scaled libs differ from the pin'; exit 2; }

# Recheck Arm 2 budget immediately before launch (after archive verification, cleanup, and library scaling).
check_arm2_or_skip pre_launch

run_arm 1p10
arm2_rc=$?
log "M2n dry: both arms finished (1p00 rc=$arm1_rc, 1p10 rc=$arm2_rc)"
exit 0   # an early stop or stage failure is a finding, not a session failure; summarize.py reports it
