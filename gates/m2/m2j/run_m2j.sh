#!/bin/bash
# M2j arm A: M2g (gates/m2/m2g/run_m2g.sh, sha 5e4f5430...: G1b's Ibex flow, TritonPart's own partition, the five FF
# upper-tier Liberty files scaled by 1.10, incremental global routes allowed to finish with congestion,
# PIN3D_SPLIT_NET_FLOW=off, Pin-3D tier orientation inverted at generate_3d_views.tcl:897, placement seed 1) with the
# bond pitch set to 0.200 um via M2c's tech-LEF patch mechanism (asap7_tech_1x_2A6M7M_add.lef: LAYER hb_layer SPACING
# 0.968 -> 0.168, via array SPACING 1.0 BY 1.0 -> 0.2 BY 0.2, SAMENET hb_layer hb_layer 0.968 -> 0.168).
# platforms/asap7_3D/config.mk (including HB_LAYER_SPACING_UM=0.968) is left unchanged, as in M2c.
# Design: gates/m2/m2j/draft.md. Set G1_RUN_ID (m2j-a-v1-r<n>) in the notebook. Do not reuse /tmp/rs or record/.
set -uo pipefail

script_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd) || exit 2
bundle=$script_dir
if [[ ! ${G1_RUN_ID:-} =~ ^m2j-a-v1-r[0-9]+(-a2)?$ ]]; then   # the ids evaluate.py scores; the kernel slug equals the id
    printf '%s\n' 'Set a distinct G1_RUN_ID, for example m2j-a-v1-r1.' >&2
    exit 2
fi
FACTOR=1.10
UPPER_LIBS=(asap7sc7p5t_{AO_RVT_FF_nldm_211120,INVBUF_RVT_FF_nldm_220122,OA_RVT_FF_nldm_211120,SIMPLE_RVT_FF_nldm_211120,SEQ_RVT_FF_nldm_220123}.upper.lib)

OUT=/kaggle/working
B=/tmp/rs
BUDGET_S=39600
TAR_RESERVE_S=1800
R=$OUT/record
if [[ -e "$OUT/flow_results.tgz" || -e "$OUT/flow_logs.tgz" ]] || ! mkdir "$R"; then
    printf '%s\n' 'G1 requires a fresh Kaggle output directory.' >&2
    exit 2
fi
printf '%s\n' "$G1_RUN_ID" > "$R/run_id.txt" || exit 2
if [[ $(nproc) != 4 ]] || ! mkdir "$B"; then
    printf '%s\n' 'G1 requires four available CPU threads and a fresh /tmp/rs.' | tee "$R/preflight_error.txt" >&2
    exit 2
fi

# Hashes from dry/rs/record/2026-11-20_s8_v1/script.sha256.
if ! printf '%s\n' \
    '43bddc33bf472264c177e2295fd810deaa7f908d143f0afb08108cbcb3920522  rs_lib.sh' \
    'ee3ca9c1241ed36f9170bd3761009cb7712c344da79d7e5f21f42a4860a9a950  add_layers.py' \
    '796e31a15abf3707cca682102a45752b293eb2240f2d8fcc45333fe4e9b37564  scale_lib.py' \
    | (cd -- "$bundle" && sha256sum -c -) > "$R/sidecars_check.txt" 2>&1; then
    cat "$R/sidecars_check.txt" >&2
    exit 2
fi
sha256sum -- "$script_dir/run_m2j.sh" "$bundle/rs_lib.sh" "$bundle/add_layers.py" "$bundle/scale_lib.py" \
    > "$R/script.sha256" || exit 2
source "$bundle/rs_lib.sh" || exit 2

record_packages() {
    dpkg-query -W -f='${binary:Package}\t${Version}\n' | LC_ALL=C sort > "$R/$1"
}

record_linked_libraries() {
    ldd "$B/orfs/tools/install/OpenROAD/bin/openroad" "$B/orfs/tools/install/yosys/bin/yosys" > "$R/ldd.txt" 2>&1 \
        || return 1
    if grep -q 'not found' "$R/ldd.txt"; then
        return 1
    fi
    # Ignore dynamic load addresses when comparing dependency identities.
    awk '$2 == "=>" && $3 ~ /^\// {print $3; next} $1 ~ /^\// && NF > 1 {print $1}' "$R/ldd.txt" \
        | LC_ALL=C sort -u \
        | while IFS= read -r library; do sha256sum -- "$library" || exit 1; done > "$R/linked_libraries.sha256" \
        || return 1
    [[ -s "$R/linked_libraries.sha256" ]]
}

collect_case() {
    local case_name=$1
    local case_path="asap7_3D/$case_name/openroad"
    local logs="$B/pin3d/logs/$case_path" summary route counts drc route_drc
    summary=$logs/final_summary.txt
    route=$logs/5_2_route.log
    counts=$(grep -hE '^\[INFO ORD-0030\] Using [0-9]+ thread\(s\)\.' "$logs"/*.log | LC_ALL=C sort -u) || return 1
    [[ "$counts" == '[INFO ORD-0030] Using 4 thread(s).' ]] || return 1
    grep -Fxq 'INFO(RC): verified RCX rules='"$B"'/pin3d/platforms/asap7_3D/asap7_tech_1x_2A6M7M.rcx_patterns.rules routing_layers=15' \
        "$logs/6_report.log" || return 1
    drc=$(awk '/^DRC Violations[[:space:]]+[0-9]+[[:space:]]*$/ {print $NF}' "$summary") || return 1
    route_drc=$(awk '/^\[INFO DRT-0199\][[:space:]]+Number of violations = [0-9]+\.$/ {n=$NF; sub(/\.$/, "", n)} END {print n}' "$route") \
        || return 1
    [[ "$drc" =~ ^[0-9]+$ && "$drc" == "$route_drc" ]] || return 1
    # S8's 5_2_route.log line 59 writes -output_drc ./reports/<case path>/5_route_drc.rpt (0 bytes when 0 markers).
    local report="reports/$case_path/5_route_drc.rpt"
    if [[ ! -f "$B/pin3d/$report" ]] || [[ "$drc" != 0 && ! -s "$B/pin3d/$report" ]]; then
        log "M2j missing DRC report: $B/pin3d/$report ($drc markers)"
        return 1
    fi
    printf '%s\t%s\n' "$case_name" "$drc" >> "$R/final_route_drc.tsv" || return 1
    local final=("results/$case_path/6_final."{odb,def,v,sdc})
    (cd -- "$B/pin3d" && sha256sum -- "${final[@]}") >> "$R/final_outputs.sha256"
}

finish_g1() {
    local rc=$1 tree case_name case_path report relative
    local log_dirs=() required=()
    trap - EXIT
    finish_common "$rc"
    # finish_common copies the scoring evidence into record/. Check those copies before archiving and sealing.
    if (( rc == 0 )); then
        for case_name in ibex; do
            case_path="asap7_3D/$case_name/openroad"
            report="reports/$case_path/5_route_drc.rpt"
            required=("logs/$case_path/"{final_summary.txt,5_1_grt.log,5_2_route.log,6_report.log,2_3d_views.log,2_4_floorplan_io.log,2_4_floorplan_split.log,split_net.summary.rpt} "$report")
            for relative in "${required[@]}"; do
                if ! cmp -s -- "$B/pin3d/$relative" "$R/flow_$relative"; then
                    log "G1 evidence copy missing or changed: $R/flow_$relative"
                    rc=1
                fi
            done
        done
    fi
    for tree in flow_logs flow_reports flow_run_logs; do
        [[ ! -d "$R/$tree" ]] || log_dirs+=("$tree")
    done
    if (( ${#log_dirs[@]} > 0 )); then
        if ! timeout -k 10 240 tar -czf "$OUT/flow_logs.tgz.partial" -C "$R" "${log_dirs[@]}" \
            || ! mv -- "$OUT/flow_logs.tgz.partial" "$OUT/flow_logs.tgz" \
            || ! (cd -- "$OUT" && sha256sum -- flow_logs.tgz) > "$R/flow_logs.sha256"; then
            log 'G1 log archive failed'
            rc=1
        fi
    fi
    if (( rc == 0 )); then
        if [[ ! -s "$OUT/flow_results.tgz" || ! -s "$OUT/flow_logs.tgz" || ! -s "$R/flow_results.sha256" \
            || ! -s "$R/final_outputs.sha256" ]] || ! grep -q 'results tar rc=0$' "$R/steps.log"; then
            log 'G1 archive evidence is incomplete'
            rc=1
        # The marker binds this run id to both archives and every record file, so no file from another replicate
        # (or edited after the run) passes the download check.
        elif ! { printf 'G1 artifacts complete: %s\n' "$G1_RUN_ID" \
                && (cd -- "$OUT" && sha256sum -- flow_results.tgz flow_logs.tgz \
                    && find record -type f ! -name 'complete.txt*' -print0 | LC_ALL=C sort -z \
                    | xargs -0 sha256sum --); } > "$R/complete.txt.partial" \
            || ! mv -- "$R/complete.txt.partial" "$R/complete.txt"; then
            rc=1
        fi
    fi
    exit "$rc"
}

lscpu > "$R/cpu.txt" || exit 2
record_packages packages_before_setup.tsv || exit 2
session_start
trap 'finish_g1 $?' EXIT
record_packages packages_after_setup.tsv || exit 2
record_linked_libraries || { log 'G1 could not fingerprint linked runtime libraries'; exit 2; }
step add_layers python3 "$bundle/add_layers.py" "$B/pin3d" --view direct --config || exit 1
cp -- "$B/pin3d/platforms/asap7_3D/config.mk" "$R/asap7_3D_config.mk" || exit 1
printf '%s\n' 'e331a03addecde361252cb46d6a0bc4333559a1416270062762eba79bb5f40c5  asap7_3D_config.mk' \
    | (cd -- "$R" && sha256sum -c -) > "$R/patched_config_check.txt" 2>&1 \
    || { log 'Patched platform config differs from S8'; exit 2; }
# M2j arm A: M2c's LEF patch mechanism at 0.200 um pitch (gates/m2/m2j/draft.md). The three hb_layer spacing rules in
# the tech LEF add_layers.py just wrote go from 1.0 um to 0.200 um pitch; config.mk (HB_LAYER_SPACING_UM) is unchanged.
LEF=$B/pin3d/platforms/asap7_3D/lef/asap7_tech_1x_2A6M7M_add.lef
printf '%s\n' '81f54ec5bcb06fa7dbb03d5036a65bac7f3231cb41485ce26e34ab242110bd1d  asap7_tech_1x_2A6M7M_add.lef' \
    | (cd -- "${LEF%/*}" && sha256sum -c -) > "$R/tech_lef_before_check.txt" 2>&1 \
    || { log 'M2j: generated tech LEF differs from S8 (dry/rs/record/2026-11-20_s8_v1/add_layers.txt)'; exit 2; }
cp -- "$LEF" "$B/tech_lef_before.lef" || exit 1
sed -i -e 's|^  SPACING 0\.968 ;$|  SPACING 0.168 ;|' \
    -e 's|^    SPACING 1\.0 BY 1\.0 ;$|    SPACING 0.2 BY 0.2 ;|' \
    -e 's|^  SAMENET hb_layer hb_layer 0\.968 ;$|  SAMENET hb_layer hb_layer 0.168 ;|' "$LEF" || exit 1
diff -- "$B/tech_lef_before.lef" "$LEF" > "$R/hb_spacing_patch.diff"
(( $? == 1 )) && [[ -s $R/hb_spacing_patch.diff ]] || { log 'M2j: the LEF patch changed nothing or diff failed'; exit 2; }
printf '%s\n' 'ad8c541d2549c36e5f85aaa4b1f9ae29c675b39ab1c9631a580f1f951693310e  asap7_tech_1x_2A6M7M_add.lef' \
    | (cd -- "${LEF%/*}" && sha256sum -c -) > "$R/tech_lef_after_check.txt" 2>&1 \
    || { log 'M2j: patched tech LEF differs from the registered one'; exit 2; }
cp -- "$LEF" "$R/tech_lef_after.lef" || exit 1   # sealed, so the evaluator hashes the bytes itself
LIBDIR=$B/pin3d/platforms/asap7_3D/lib_upper/NLDM
for lib in "${UPPER_LIBS[@]}"; do   # exactly the config's SC_LIB_UPPER list (lines 62-67 of the pinned config.mk)
    grep -q "lib_upper/NLDM/$lib" "$R/asap7_3D_config.mk" || { log "M2j: $lib is not in SC_LIB_UPPER"; exit 2; }
done
[[ $(grep -c 'lib_upper/NLDM/.*\.upper\.lib' "$R/asap7_3D_config.mk") == "${#UPPER_LIBS[@]}" ]] \
    || { log 'M2j: SC_LIB_UPPER lists other upper libs'; exit 2; }
# Expected digests (the evaluator's expected_libs(): the pinned clone's files, and scale_lib.py's output at 1.10),
# checked here so a drifted clone or scaler stops before the flow spends the attempt.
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
[[ $(< "$R/upper_libs_before.sha256") == "$EXPECT_BEFORE" ]] || { log 'M2j: upper libs differ from the pin'; exit 2; }
step scale_libs python3 "$bundle/scale_lib.py" "$FACTOR" "${UPPER_LIBS[@]/#/$LIBDIR/}" || exit 1
(cd -- "$LIBDIR" && sha256sum -- "${UPPER_LIBS[@]}") > "$R/upper_libs_after.sha256" || exit 1
[[ $(< "$R/upper_libs_after.sha256") == "$EXPECT_AFTER" ]] || { log 'M2j: scaled libs differ from the pin'; exit 2; }
# v2 (registration_v2.md): the incremental global routes warn on congestion instead of stopping, as the replay's
# phase B (gates/m2/record/2026-11-27_m2b_grt_replay); one line of global_route.tcl serves all four.
GRT=$B/pin3d/scripts_openroad/global_route.tcl
OLD='log_cmd global_route -end_incremental -congestion_report_file'
[[ $(grep -c -F -- "$OLD" "$GRT") == 1 ]] || { log 'M2j: incremental route line not found once'; exit 2; }
sed -i "s|$OLD|log_cmd global_route -end_incremental -allow_congestion -congestion_report_file|" "$GRT" || exit 1
grep -n -F -- '-allow_congestion' "$GRT" > "$R/global_route_patch.txt" || exit 1
# M2g: invert the orientation Pin-3D chooses (pinned clone 51a19d6: line 897 calls the chooser, line 347 defines
# swap_partition_labels). A relabelled partition.txt would not do it: the pin rule would move the pin-heavy cluster back.
V3D=$B/pin3d/scripts_openroad/generate_3d_views.tcl
V3D_OLD='  set adjusted_part_map [::pin3d::choose_partition_orientation $part_map $cell_map $norm_to_base $top_pins]'
[[ $(grep -c -x -F -- "$V3D_OLD" "$V3D") == 1 ]] || { log 'M2j: orientation line not found once'; exit 2; }
grep -q -F -- 'proc ::pin3d::swap_partition_labels {part_map} {' "$V3D" || { log 'M2j: swap_partition_labels missing'; exit 2; }
sed -i 's|^  set adjusted_part_map \[::pin3d::choose_partition_orientation \$part_map \$cell_map \$norm_to_base \$top_pins\]$|  set adjusted_part_map [::pin3d::swap_partition_labels [::pin3d::choose_partition_orientation $part_map $cell_map $norm_to_base $top_pins]]|' \
    "$V3D" || exit 1
grep -n -F -- 'swap_partition_labels [::pin3d::choose_partition_orientation' "$V3D" > "$R/orientation_patch.txt" || exit 1
# As M2f: split_net passes crossing nets through (placement_utils.tcl:513 reads it; run_experiments.py passes the
# environment to OpenROAD).
export PIN3D_SPLIT_NET_FLOW=off
log "M2j ($G1_RUN_ID): S8 direct view patched and verified; hb_layer spacing rules at 0.200 um pitch (config.mk unchanged); upper libs scaled by $FACTOR; incremental routes allow congestion; tier orientation inverted; PIN3D_SPLIT_NET_FLOW=$PIN3D_SPLIT_NET_FLOW"
run_case ibex asap7_3D || exit 1
collect_case ibex || { log 'M2j final evidence check failed for ibex'; exit 1; }
# The evaluator (gates/m2/m2j/evaluate.py) checks the LEF hashes/diff, S8 config.mk, M2g's partition and inverted
# orientation, DRC marker agreement and split (hb_layer vs non-hb_layer), and reports TT 25 C period and recovery.
