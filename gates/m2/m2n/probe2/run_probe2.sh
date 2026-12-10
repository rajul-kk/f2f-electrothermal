#!/bin/bash
# M2n Probe 2 (feasibility / routing lower bound, no bar; gates/m2/m2n/draft.md section 3 item 2; owner decisions 19
# and 22 in goals.md): one Kaggle CPU session runs Pin-3D's OpenROAD 3D flow on tpu only with S8's direct view,
# PIN3D_SPLIT_NET_FLOW=off and PAR_BAL_ITERATION=2, continuing past ord-3d-pdn-only through placement, CTS, global
# route (5_1_grt) and bounded detailed route (DETAILED_ROUTE_END_ITERATION=4, iterations 0..4), then stops before
# ord-final. Sources probe_lib.sh (Probe 1's shared preflight, sealing, patching and master-suffix-only PDN check)
# and enforces decision 22's DRT stop rule via drt_watchdog.py (RAM > 28 GiB or projected time to finish iter 4 >
# remaining session budget; never on DRC marker count). Set G1_RUN_ID (m2n-probe2-v1-r<n>) in the notebook.
set -uo pipefail

script_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd) || exit 2
bundle=$script_dir
PROBE_LABEL='Probe 2'

# Hashes: rs_lib.sh & add_layers.py from S8; probe_lib.sh & drt_watchdog.py from gates/m2/m2n/probe2/.
SIDECARS=$(printf '%s\n' \
    '43bddc33bf472264c177e2295fd810deaa7f908d143f0afb08108cbcb3920522  rs_lib.sh' \
    'ee3ca9c1241ed36f9170bd3761009cb7712c344da79d7e5f21f42a4860a9a950  add_layers.py' \
    '9393143fa80e23f126159b7023831c987f941bfe4a22e34fec2ac89b794f49c1  probe_lib.sh' \
    '2963d8fcca95823c297c7dcadd5d92a8cdf0ee42accf49257515a4a48c7afd30  drt_watchdog.py')

printf '%s\n' "$SIDECARS" | grep '  probe_lib\.sh$' | (cd -- "$bundle" && sha256sum -c - >/dev/null) \
    || { printf '%s\n' 'Probe 2: probe_lib.sh hash check failed' >&2; exit 2; }
source "$bundle/probe_lib.sh" || exit 2

probe_preflight '^m2n-probe2-v1-r[0-9]+$' 'm2n-probe2-v1-r1' \
    "$script_dir/run_probe2.sh" "$SIDECARS" \
    "$bundle/rs_lib.sh" "$bundle/add_layers.py" "$bundle/probe_lib.sh" "$bundle/drt_watchdog.py"
probe_setup_common

# Probe 2 Pin-3D patches (each must match once; recorded in record/probe_patches.txt):
#  1. Stop launcher after ord-route (ORD_3D_NEW_FLOW.sh:254), skipping ord-final.
#  2. Bound DRT iterations in designs/asap7_3D/tpu/config.mk:22 (uses '=', which would override env export) so
#     scripts_openroad/detail_route.tcl:68 passes -droute_end_iter 4 (iterations 0..4).
#  3. Allow congestion on incremental global route only (global_route.tcl:177, as M2g/M2j and draft.md:56,102);
#     initial global_route (global_route.tcl:215-218) keeps no -allow_congestion and any failure is recorded below.
patch_once "$P/test/openroad/ORD_3D_NEW_FLOW.sh" '  run_make ord-route' \
    '  run_make ord-route; echo "[run] Probe 2 stop after ord-route"; exit 0' || exit 2
patch_once "$P/designs/asap7_3D/tpu/config.mk" 'export DETAILED_ROUTE_END_ITERATION = 20' \
    'export DETAILED_ROUTE_END_ITERATION ?= 4' || exit 2
patch_once "$P/scripts_openroad/global_route.tcl" \
    '  log_cmd global_route -end_incremental -congestion_report_file [file join $::env(REPORTS_DIR) $report_name]' \
    '  log_cmd global_route -end_incremental -allow_congestion -congestion_report_file [file join $::env(REPORTS_DIR) $report_name]' \
    || exit 2

export PIN3D_SPLIT_NET_FLOW=off          # as Probe 1 / M2g
export PAR_BAL_ITERATION=2               # as Probe 1 (draft section 3)
export DETAILED_ROUTE_END_ITERATION=${DRT_END_ITER:-4}
RAM_LIMIT_MIB=${RAM_LIMIT_MIB:-28672}    # 28 GiB (owner decision 22)

log "Probe 2 ($G1_RUN_ID): S8 direct view; stop after ord-route; PIN3D_SPLIT_NET_FLOW=$PIN3D_SPLIT_NET_FLOW; PAR_BAL_ITERATION=$PAR_BAL_ITERATION; DETAILED_ROUTE_END_ITERATION=$DETAILED_ROUTE_END_ITERATION; RAM_LIMIT_MIB=$RAM_LIMIT_MIB; design tpu"

python3 "$bundle/drt_watchdog.py" \
    --drt-log-dir "$P/logs/asap7_3D/tpu/openroad" \
    --stop-file "$R/stop_reason.txt" \
    --ram-log "$R/watchdog_memory.log" \
    --t0 "$T0" \
    --budget "$BUDGET_S" \
    --tar-reserve "$TAR_RESERVE_S" \
    --ram-limit-mib "$RAM_LIMIT_MIB" \
    --drt-end-iter "$DETAILED_ROUTE_END_ITERATION" \
    --interval 15 > "$R/watchdog.log" 2>&1 &
WATCHPID=$!

CAP_END=0   # single design gets the full session budget (BUDGET_S - TAR_RESERVE_S = 37,800 s)
run_case tpu asap7_3D
case_rc=$?

watch_killed=0
if kill -0 "$WATCHPID" 2>/dev/null; then
    watch_killed=1
    kill "$WATCHPID" 2>/dev/null || true
fi
wait "$WATCHPID"
watch_rc=$?
WATCHPID=
if (( watch_rc != 0 && !(watch_killed == 1 && watch_rc == 143) )); then
    printf 'rc: %s\n' "$watch_rc" > "$R/watchdog_exit.txt"
    log "Probe 2: WARNING drt_watchdog.py exited unexpectedly with rc=$watch_rc (see watchdog.log)"
fi

if [[ ! -f "$R/stop_reason.txt" ]] && (( case_rc != 0 )); then
    python3 "$bundle/drt_watchdog.py" \
        --classify-stop \
        --drt-log-dir "$P/logs/asap7_3D/tpu/openroad" \
        --rc-file "$R/rc.txt" \
        --stop-file "$R/stop_reason.txt" \
        --t0 "$T0" \
        --budget "$BUDGET_S" \
        --tar-reserve "$TAR_RESERVE_S" >> "$R/watchdog.log" 2>&1
fi

if [[ -f "$R/stop_reason.txt" ]]; then
    log "Probe 2: stop recorded ($(head -1 "$R/stop_reason.txt"))"
fi

log "Probe 2: tpu finished with run_case rc=$case_rc"
exit 0   # an early stop or stage failure is a finding, not a session failure; summarize.py reports it
