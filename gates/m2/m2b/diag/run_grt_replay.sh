#!/bin/bash
# M2b route diagnosis (no verdict; the M2b v1 verdict stays INVALID). Why did m2b-v1-r1 stop at 5_1_grt with
# GRT-0116 after the upper tier's post-route repair_timing? Fresh Kaggle CPU session, S1 build, the S8 direct-view patch
# and the 1.10 upper-lib scaling exactly as run_m2b.sh, then M2b's own saved results (the attached m2b-v1-r1 output,
# flow_results.tgz, hash pinned) restored, and Pin-3D's launcher restarted at ord-route (START_FROM) twice:
#   A  unchanged: parity. Must stop at 5_1_grt with GRT-0116 after the same upper repair (67 resized, 42 inserted,
#      10 cloned, as m2b-v1-r1's 5_1_grt.log); if not, the replay is not the same run and B is not read.
#   B  -allow_congestion added to the incremental route only (global_route.tcl's -end_incremental line), so the
#      congestion report is written and the flow goes on: does detailed routing clear the overflow, and where is it.
# Fixed before the run (27 Nov 2026): what B is read for: the congestion report's gcells and layers, 5_2_route's DRC
# count, and the flow's own final timing. Nothing from B is a verdict or a recovery figure.
# Set G1_RUN_ID (m2b-grt-...) in the notebook.
set -uo pipefail

script_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd) || exit 2
bundle=$script_dir
if [[ ! ${G1_RUN_ID:-} =~ ^m2b-grt-[a-z0-9][a-z0-9-]*$ ]]; then
    printf '%s\n' 'Set a distinct G1_RUN_ID, for example m2b-grt-replay-r1.' >&2
    exit 2
fi
FACTOR=1.10
UPPER_LIBS=(asap7sc7p5t_{AO_RVT_FF_nldm_211120,INVBUF_RVT_FF_nldm_220122,OA_RVT_FF_nldm_211120,SIMPLE_RVT_FF_nldm_211120,SEQ_RVT_FF_nldm_220123}.upper.lib)
M2B_RESULTS_SHA=4479d110d26f537899279d634cf4d2c54e5ebfe71f72ba31906f5ca95eab92e7   # m2b-v1-r1 flow_results.tgz

OUT=/kaggle/working
B=/tmp/rs
BUDGET_S=39600
TAR_RESERVE_S=1800
R=$OUT/record
if ! mkdir "$R"; then
    printf '%s\n' 'The replay requires a fresh Kaggle output directory.' >&2
    exit 2
fi
printf '%s\n' "$G1_RUN_ID" > "$R/run_id.txt" || exit 2
if [[ $(nproc) != 4 ]] || ! mkdir "$B"; then
    printf '%s\n' 'The replay requires four CPU threads and a fresh /tmp/rs.' | tee "$R/preflight_error.txt" >&2
    exit 2
fi
SRC=$(find /kaggle/input -name flow_results.tgz -path '*m2b-v1-r1*' 2>/dev/null | head -1)
if [[ -z "$SRC" ]] || [[ $(sha256sum "$SRC" | cut -d' ' -f1) != "$M2B_RESULTS_SHA" ]]; then
    printf '%s\n' "m2b-v1-r1 flow_results.tgz missing or changed: '${SRC}'" | tee "$R/preflight_error.txt" >&2
    exit 2
fi

# Hashes from dry/rs/record/2026-11-20_s8_v1/script.sha256 (the same sidecars run_m2b.sh pins).
if ! printf '%s\n' \
    '43bddc33bf472264c177e2295fd810deaa7f908d143f0afb08108cbcb3920522  rs_lib.sh' \
    'ee3ca9c1241ed36f9170bd3761009cb7712c344da79d7e5f21f42a4860a9a950  add_layers.py' \
    '796e31a15abf3707cca682102a45752b293eb2240f2d8fcc45333fe4e9b37564  scale_lib.py' \
    | (cd -- "$bundle" && sha256sum -c -) > "$R/sidecars_check.txt" 2>&1; then
    cat "$R/sidecars_check.txt" >&2
    exit 2
fi
sha256sum -- "$script_dir/run_grt_replay.sh" "$bundle/rs_lib.sh" "$bundle/add_layers.py" "$bundle/scale_lib.py" \
    > "$R/script.sha256" || exit 2
source "$bundle/rs_lib.sh" || exit 2

session_start
step add_layers python3 "$bundle/add_layers.py" "$B/pin3d" --view direct --config || exit 1
cp -- "$B/pin3d/platforms/asap7_3D/config.mk" "$R/asap7_3D_config.mk" || exit 1
printf '%s\n' 'e331a03addecde361252cb46d6a0bc4333559a1416270062762eba79bb5f40c5  asap7_3D_config.mk' \
    | (cd -- "$R" && sha256sum -c -) > "$R/patched_config_check.txt" 2>&1 \
    || { log 'Patched platform config differs from S8'; exit 2; }
LIBDIR=$B/pin3d/platforms/asap7_3D/lib_upper/NLDM
step scale_libs python3 "$bundle/scale_lib.py" "$FACTOR" "${UPPER_LIBS[@]/#/$LIBDIR/}" || exit 1
(cd -- "$LIBDIR" && sha256sum -- "${UPPER_LIBS[@]}") > "$R/upper_libs_after.sha256" || exit 1
# run_m2b.sh's EXPECT_AFTER, line by line
printf '%s\n' \
    'da75506d50797a55f10525670e2467997ff269fdcc27129bb34f70c234023c7d  asap7sc7p5t_AO_RVT_FF_nldm_211120.upper.lib' \
    '6cc31387cfc691423f8bd16143b38dcc212784e3041e84c3212418cf3bbab17f  asap7sc7p5t_INVBUF_RVT_FF_nldm_220122.upper.lib' \
    'b1cb285a3af59b7af4e8d49338f1149d1f8e2e035f38afdfa6c114b7aeed71c4  asap7sc7p5t_OA_RVT_FF_nldm_211120.upper.lib' \
    '4df621992899082303dcb698a473d857333a1d53de4f7381c46a0148607e22ff  asap7sc7p5t_SIMPLE_RVT_FF_nldm_211120.upper.lib' \
    'bca50b8aae29c5accf9dfbed19aa841aa691e90b45def41f35577c9700b36d9b  asap7sc7p5t_SEQ_RVT_FF_nldm_220123.upper.lib' \
    | cmp -s - "$R/upper_libs_after.sha256" || { log 'replay: scaled libs differ from M2b'; exit 2; }

CASE=asap7_3D/ibex/openroad
restore_m2b() {   # M2b's saved results and objects, nothing from an earlier phase
    rm -rf -- "$B/pin3d/"{results,objects,logs,reports} || return 1
    tar -xzf "$SRC" -C "$B/pin3d" || return 1
    local f; for f in 4_cts.odb 4_cts.def 4_cts.sdc; do [[ -s "$B/pin3d/results/$CASE/$f" ]] || return 1; done
}
# Pin-3D's own launcher, resumed at the route stage (an argv for step, which runs it under timeout)
LAUNCH=(bash -c 'cd "$1" && export ORFS_DIR="$2" NUM_CORES=$(nproc) START_FROM=ord-route && source env.sh \
    && bash test/openroad/ORD_3D_NEW_FLOW.sh asap7_3D openroad openroad ibex' _ "$B/pin3d" "$B/orfs")
keep_phase() {    # the phase's logs and reports into the record before the next restore removes them
    mkdir -p "$R/phase_$1" && for d in logs reports; do
        [[ ! -d "$B/pin3d/$d/$CASE" ]] || cp -r "$B/pin3d/$d/$CASE" "$R/phase_$1/$d"
    done
}

restore_m2b || { log 'replay: could not restore M2b results'; exit 1; }
step phase_a "${LAUNCH[@]}"
keep_phase a
A=$R/phase_a/logs/5_1_grt.log
# The same stop as m2b-v1-r1: its upper tier's timing repair (1217 violating endpoints, those counts), then GRT-0116 on
# that tier's incremental route, the bottom tier never started.
if [[ -f "$A" ]] && grep -q 'GRT-0116' "$A" && grep -q 'Found 1217 endpoints with setup violations' "$A" \
    && grep -q 'Resized 67 instances' "$A" && grep -q 'Inserted 42 buffers' "$A" && grep -q 'Cloned 10 instances' "$A" \
    && grep -q 'congestion_post_repair_timing_upper.rpt' "$A" && ! grep -q 'active_tier=bottom' "$A"; then
    log 'replay A: parity (GRT-0116 after 67 resized / 42 inserted / 10 cloned)'
else
    log 'replay A: NO parity with m2b-v1-r1; phase B not run'
    exit 1
fi

restore_m2b || { log 'replay: could not restore M2b results for B'; exit 1; }
GRT=$B/pin3d/scripts_openroad/global_route.tcl
OLD='log_cmd global_route -end_incremental -congestion_report_file'
[[ $(grep -c -F -- "$OLD" "$GRT") == 1 ]] || { log 'replay B: incremental route line not found once'; exit 1; }
sed -i "s|$OLD|log_cmd global_route -end_incremental -allow_congestion -congestion_report_file|" "$GRT" || exit 1
grep -n -F -- '-allow_congestion' "$GRT" > "$R/phase_b_patch.txt"
# The pinned build's own global_route proc, to show -allow_congestion is read with -end_incremental (the one patched
# line serves all four incremental routes: design and timing, upper and bottom).
printf '%s\n' 'puts [info body global_route]' > "$R/grt_body.tcl"
"$B/orfs/tools/install/OpenROAD/bin/openroad" -no_init -exit "$R/grt_body.tcl" >> "$R/phase_b_patch.txt" 2>&1
step phase_b "${LAUNCH[@]}"
rc_b=$?
keep_phase b
log "replay B: launcher rc=$rc_b"
exit 0
