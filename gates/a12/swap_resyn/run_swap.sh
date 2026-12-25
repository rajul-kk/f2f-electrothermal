#!/bin/bash
# a12-swap-resyn dry run (no bar): one Kaggle CPU session of tpu arms in ReSynP3D's flow, as run_tpu.sh r2 ran them,
# from r2's seed (attached output resyn-tpu-v1-r2) and resyn-ibex-v1-r1's cached build. G1_RUN_ID picks the arms:
#   swres-tpu-v1-s1-r<n>: A pin3d swap 1.10, B resynp3d swap 1.10, C resynp3d swap 1.10 with fast-tier pinning
#   swres-tpu-v1-s2-r<n>: r2's pin3d 1.10 and resynp3d 1.10 again (noise floor), then resynp3d at 1.00
#   swres-tpu-v1-s3-r<n>: K resynp3d 1.10 with fast-tier pinning on r2's partition, then C again (s1's C ran out of time)
#   swres-tpu-v1-s4-r<n>: K's rule at criticality 0.99 (near-null nudge), 0.95 and 0.8: how far small changes move the result
# The last field of an arm is its ITL_FAST_CRIT (0: no pinning).
# Swap: M2n's orientation patch (swap_partition_labels after choose_partition_orientation). Fast-tier pinning:
# fast_tier_pin.patch with ITL_FAST_CRIT.
set -uo pipefail

script_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd) || exit 2
bundle=$script_dir
OUT=/kaggle/working
B=/tmp/rs
BUDGET_S=41400                 # 11.5 h of the 12 h session
TAR_RESERVE_S=1200
RESYN_URL=https://github.com/shuoren-mike/ReSynP3D.git
RESYN_COMMIT=9abf369592038a9eb5301a0d990f214f5f594ae4
CACHE_SHA=116b5b55b119b4a8d3788ba1490b499b761ea23cc1b12d686af0953e1b15f3a6   # record/2026-12-05_resyn-ibex-v1-r1
FACTOR=1.10
CLOCK_PS=780
ARM_S=9000                     # an arm starts only with this much budget left (r2's longest: 10,583 s)
R=$OUT/record

case ${G1_RUN_ID:-} in
    swres-tpu-v1-s1-r[0-9]*) ARMS=(A:pin3d:swap:1.10:0 B:resynp3d:swap:1.10:0 C:resynp3d:swap:1.10:0.9) ;;
    swres-tpu-v1-s2-r[0-9]*) ARMS=(N1:pin3d:keep:1.10:0 N2:resynp3d:keep:1.10:0 R0:resynp3d:keep:1.00:0) ;;
    swres-tpu-v1-s3-r[0-9]*) ARMS=(K:resynp3d:keep:1.10:0.9 C:resynp3d:swap:1.10:0.9) ;;
    swres-tpu-v1-s4-r[0-9]*) ARMS=(P99:resynp3d:keep:1.10:0.99 K95:resynp3d:keep:1.10:0.95 K80:resynp3d:keep:1.10:0.8) ;;
    *) echo 'Set G1_RUN_ID to swres-tpu-v1-s<1-4>-r<n>.' >&2; exit 2 ;;
esac
if ! mkdir "$R"; then
    echo 'the run requires a fresh Kaggle output directory.' >&2; exit 2
fi
echo "$G1_RUN_ID" > "$R/run_id.txt"
if [[ $(nproc) != 4 ]] || ! mkdir "$B"; then
    echo 'the run requires four CPU threads and a fresh /tmp/rs.' | tee "$R/preflight_error.txt" >&2; exit 2
fi
if ! printf '%s\n' \
    '43bddc33bf472264c177e2295fd810deaa7f908d143f0afb08108cbcb3920522  rs_lib.sh' \
    '796e31a15abf3707cca682102a45752b293eb2240f2d8fcc45333fe4e9b37564  scale_lib.py' \
    'c5785bb6f07e8cc146e79a6a99e940b4f3255bc850ab4dc3da314b96368ac1eb  fast_tier_pin.patch' \
    | (cd -- "$bundle" && sha256sum -c -) > "$R/sidecars_check.txt" 2>&1; then
    cat "$R/sidecars_check.txt" >&2; exit 2
fi
sha256sum -- "$script_dir/run_swap.sh" "$bundle/rs_lib.sh" "$bundle/scale_lib.py" "$bundle/fast_tier_pin.patch" \
    > "$R/script.sha256" || exit 2
source "$bundle/rs_lib.sh" || exit 2

export RESYNP3D_ROOT=$B/resyn ORFS_DIR=$B/orfs TAIWEI_ROOT=$B/taiwei SRC_DIR=$B/src WORK_HOME=$B/work BUILD_JOBS=4
export PATH=$ORFS_DIR/tools/install/OpenROAD/bin:$ORFS_DIR/tools/install/yosys/bin:/opt/abc-phys:/opt/mtkahypar:$PATH
LIBDIR=$TAIWEI_ROOT/platforms/asap7_3D/lib_upper/NLDM
V3D=$TAIWEI_ROOT/scripts_openroad/generate_3d_views.tcl
V3D_OLD='  set adjusted_part_map [::pin3d::choose_partition_orientation $part_map $cell_map $norm_to_base $top_pins]'
V3D_NEW='  set adjusted_part_map [::pin3d::swap_partition_labels [::pin3d::choose_partition_orientation $part_map $cell_map $norm_to_base $top_pins]]'
UPPER_LIBS=(asap7sc7p5t_AO_RVT_FF_nldm_211120.upper.lib asap7sc7p5t_INVBUF_RVT_FF_nldm_220122.upper.lib
    asap7sc7p5t_OA_RVT_FF_nldm_211120.upper.lib asap7sc7p5t_SIMPLE_RVT_FF_nldm_211120.upper.lib
    asap7sc7p5t_SEQ_RVT_FF_nldm_220123.upper.lib)
LIBS_100='869908629332611f99f38548ae931f9ebc774a3557c56260031e39202cdb746d  asap7sc7p5t_AO_RVT_FF_nldm_211120.upper.lib
2176b1233cab3547e56a5e2d55237a01fe6fa065fab40542729470c77c2c0afe  asap7sc7p5t_INVBUF_RVT_FF_nldm_220122.upper.lib
99cb20b0e6fd9e45a7e4a424e0c6077e48872db29e077d2a8bea5b85d63a5cd2  asap7sc7p5t_OA_RVT_FF_nldm_211120.upper.lib
303c4d3c114989b2d7414d7e90c0f8df6379087ca2eae7d603f1ed709d945d64  asap7sc7p5t_SIMPLE_RVT_FF_nldm_211120.upper.lib
a44833d5b839c0b455f43bb42b0a41f80610bb9106e944e94f176c4d20dfab14  asap7sc7p5t_SEQ_RVT_FF_nldm_220123.upper.lib'
LIBS_110='da75506d50797a55f10525670e2467997ff269fdcc27129bb34f70c234023c7d  asap7sc7p5t_AO_RVT_FF_nldm_211120.upper.lib
6cc31387cfc691423f8bd16143b38dcc212784e3041e84c3212418cf3bbab17f  asap7sc7p5t_INVBUF_RVT_FF_nldm_220122.upper.lib
b1cb285a3af59b7af4e8d49338f1149d1f8e2e035f38afdfa6c114b7aeed71c4  asap7sc7p5t_OA_RVT_FF_nldm_211120.upper.lib
4df621992899082303dcb698a473d857333a1d53de4f7381c46a0148607e22ff  asap7sc7p5t_SIMPLE_RVT_FF_nldm_211120.upper.lib
bca50b8aae29c5accf9dfbed19aa841aa691e90b45def41f35577c9700b36d9b  asap7sc7p5t_SEQ_RVT_FF_nldm_220123.upper.lib'
EXPECT_BINARIES='ecc658c16e8d59141ca1ef5541c2a361333c444b08aae8577ab8d5672da6d934  /tmp/rs/orfs/tools/install/OpenROAD/bin/openroad
b7165e92ef0bbe61b773c2b0df3b250f7c8b3c7e568748a41d1aa5b077c51205  /opt/abc-phys/abc
4d6850973b464acfc8ed84965d857573ed6f4284e96f6e553a1842e616e0f7c1  /opt/mtkahypar/MtKaHyPar'
TPU_FILES='c5adf8f75859c3ee7491d84731ac841f23610378257b29c639e2029d5964ad90  designs/asap7_3D/tpu/config.mk
7e3db01e9890ff0084970c849ef06c717176f11685e3269bdc3801b5c2013175  designs/asap7_3D/tpu/config2d.mk
1c72070c755c1b0ac15e545af63adb5ae934a155a53b106c02aed275608e04a0  designs/asap7_3D/tpu/constraint.sdc
4fcef865f6422839fee9a015227998cdd223543c13b4a21a82c5f986e029b8c5  designs/src/tpu/asap7/rtl_files.f
d1a0cf6c3fb8c6a64502fbd2a159bb85464a9b5d45a31fb4fdefd2a65d4871ae  designs/src/tpu/asap7/rtl/tpu.sv
c5ce1eb5ce04a8fb8cbf6270053ce73571b1001d05a98d5fbd5f86f730d9892a  designs/src/tpu/asap7/rtl/tpu_array.sv
04214693f98a27b2a7196dd34be5be192389c5531e4db8ec1f5bf0ce7b197765  designs/src/tpu/asap7/rtl/tpu_pe.sv'
# r2's seed_inputs, as its complete.txt lists them
SEED_FILES='5c23af735b3009f9fc65d7730aa4716bbbbfec70546538205d5d4c1f0944f454  1_synth.sdc.gz
198e6567d3c2679e237dade43eb46400297f5360e9e1e356f0d0f3ca57280db4  1_synth.v.gz
e36a1a1f614e09c6360be8d0d29c752bd2dc449a78317563362b2d97930ea043  2_2_floorplan_io.def.gz
f44ae0c2c7f62b64a5c6604221dcc1827178dfe0fab6e6f8100d4ea2c78ab2f8  2_2_floorplan_io.v.gz
151a4abca6ae7320b65d28d2a99add7d3542f70c6bbe25321cb7ca109e450af0  2_floorplan.sdc.gz
a826e9455d9a87f416dffef47a9c053d2eb48567478572950ae7b981d6df5186  mem.json.gz
59f30c9d2416e157e88ad25f8abf69062e8e1669a18ff81944035028e799f3cb  partition.txt.gz'

finish_swap() {
    local rc=$1 a
    trap - EXIT
    finish_common "$rc"
    for a in "${ARMS[@]}"; do
        a=${a%%:*}
        [[ -d $B/w_$a/exp/asap7_3D/arms/tpu ]] && cp -r -- "$B/w_$a/exp/asap7_3D/arms/tpu" "$R/arms_$a"
        [[ -d $B/w_$a/logs ]] && tar -czf "$R/flow_logs_$a.tgz" -C "$B/w_$a" logs
    done
    { printf 'swap-resyn tpu artifacts: %s\n' "$G1_RUN_ID"
      (cd -- "$OUT" && find record -type f ! -name 'complete.txt*' -print0 | LC_ALL=C sort -z | xargs -0 sha256sum --)
    } > "$R/complete.txt.partial" && mv -- "$R/complete.txt.partial" "$R/complete.txt" \
        || { log 'completion marker could not be written'; rc=1; }
    exit "$rc"
}

restore_cache() {
    local tgz; tgz=$(find /kaggle/input -name resyn_openroad.tgz 2>/dev/null | head -1)
    [[ -n $tgz ]] || { echo 'resyn_openroad.tgz not attached'; return 2; }
    echo "$CACHE_SHA  $tgz" | sha256sum -c - || return 2
    tar -xzf "$tgz" -C / || return 2
    sha256sum /tmp/rs/orfs/tools/install/OpenROAD/bin/openroad /opt/abc-phys/abc /opt/mtkahypar/MtKaHyPar \
        > "$R/binaries.sha256" && [[ $(< "$R/binaries.sha256") == "$EXPECT_BINARIES" ]]
}

# swap_line FILE OLD NEW: replace the one line exactly OLD with NEW, or fail
swap_line() {
    [[ $(grep -cxF -- "$2" "$1") == 1 ]] || return 1
    awk -v o="$2" -v n="$3" '$0 == o { $0 = n } 1' "$1" > "$1.tmp" && mv -- "$1.tmp" "$1" && grep -qxF -- "$3" "$1"
}

# tpu's design files from Pin-3D 51a19d6 with r2's two config changes, and r2's seed as a ReSynP3D case
port_tpu() {
    git -C "$TAIWEI_ROOT" checkout -q "$PIN3D_COMMIT" -- designs/asap7_3D/tpu designs/src/tpu/asap7 || return 1
    (cd -- "$TAIWEI_ROOT" && sha256sum -c -) <<< "$TPU_FILES" || return 1
    local cfg=$TAIWEI_ROOT/designs/asap7_3D/tpu/config.mk
    swap_line "$cfg" 'export DETAILED_ROUTE_END_ITERATION = 20' 'export DETAILED_ROUTE_END_ITERATION ?= $(PIN3D_DR_END_ITER)' &&
        swap_line "$cfg" 'export SKIP_INCREMENTAL_REPAIR = 0' 'export SKIP_INCREMENTAL_REPAIR = 1' &&
        cp -- "$cfg" "$R/tpu_config.mk" || return 1
    local seed; seed=$(dirname "$(find /kaggle/input -path '*record/seed_inputs/partition.txt.gz' | head -1)")
    [[ -d $seed ]] || { echo 'resyn-tpu-v1-r2 output not attached'; return 2; }
    (cd -- "$seed" && sha256sum -c -) <<< "$SEED_FILES" || return 2
    mkdir -p "$RESYNP3D_ROOT/inputs/asap7_3D/tpu" && cp -- "$seed"/*.gz "$RESYNP3D_ROOT/inputs/asap7_3D/tpu/" || return 1
    printf 'tpu\tasap7_3D\t%s\t-\n' "$CLOCK_PS" >> "$RESYNP3D_ROOT/configs/cells.tsv"
}

libs_are() {   # $1: label, $2: expected hashes
    (cd -- "$LIBDIR" && sha256sum -- "${UPPER_LIBS[@]}") > "$R/upper_libs_$1.sha256" && [[ $(< "$R/upper_libs_$1.sha256") == "$2" ]]
}

# set_arm NAME FACTOR SWAP: the upper libraries at FACTOR and the orientation patch on (swap) or off (keep)
set_arm() {
    git -C "$TAIWEI_ROOT" checkout -q -- platforms/asap7_3D/lib_upper/NLDM scripts_openroad/generate_3d_views.tcl || return 1
    libs_are "$1_base" "$LIBS_100" || return 1
    if [[ $2 == 1.10 ]]; then
        python3 "$bundle/scale_lib.py" "$FACTOR" "${UPPER_LIBS[@]/#/$LIBDIR/}" > "$R/scale_libs_$1.log" 2>&1 \
            && libs_are "$1_scaled" "$LIBS_110" || return 1
    fi
    if [[ $3 == swap ]]; then
        grep -q -F -- 'proc ::pin3d::swap_partition_labels {part_map} {' "$V3D" && swap_line "$V3D" "$V3D_OLD" "$V3D_NEW" \
            && grep -n -F -- 'swap_partition_labels [::pin3d::choose_partition_orientation' "$V3D" > "$R/orientation_$1.txt" \
            || return 1
    fi
}

trap 'finish_swap $?' EXIT
export -f restore_cache
export R CACHE_SHA EXPECT_BINARIES
start_memory
machine_and_tools
prepare_toolchain || exit $?
step clone_resyn bash -c "git clone -q '$RESYN_URL' '$RESYNP3D_ROOT' && git -C '$RESYNP3D_ROOT' checkout -q $RESYN_COMMIT" \
    || exit 1
echo "ReSynP3D $(git -C "$RESYNP3D_ROOT" rev-parse HEAD)" >> "$R/commits.txt"
git -C "$RESYNP3D_ROOT" apply "$bundle/fast_tier_pin.patch" || { log 'swap-resyn: fast_tier_pin.patch does not apply'; exit 2; }
step fetch_and_patch bash "$RESYNP3D_ROOT/setup/fetch_and_patch.sh" || exit 1
echo "TaiWei-Pin-3D $(git -C "$TAIWEI_ROOT" rev-parse HEAD)" >> "$R/commits.txt"
step restore_cache bash -c restore_cache || { log 'swap-resyn: cached build missing or differs from the pin'; exit 2; }
step apt_tools bash -c 'apt-get update -qq && apt-get install -y -qq --no-install-recommends libhwloc-dev libnuma-dev' \
    || exit 1
step build_tools bash "$RESYNP3D_ROOT/setup/build_tools.sh" tools || exit 1   # binaries present: only ABC's self-test
port_tpu > "$R/port_tpu.log" 2>&1 || { log 'swap-resyn: tpu files or seed differ from the pins'; exit 2; }
echo "tpu files from TaiWei-Pin-3D $PIN3D_COMMIT, seed from resyn-tpu-v1-r2" >> "$R/commits.txt"

fail=0
for spec in "${ARMS[@]}"; do
    IFS=: read -r name run part factor crit <<< "$spec"
    if (( $(left) < ARM_S )); then log "swap-resyn: arm $name skipped, $(left)s left"; fail=1; continue; fi
    set_arm "$name" "$factor" "$part" || { log "swap-resyn: arm $name setup failed"; exit 2; }
    WORK_HOME=$B/w_$name ITL_FAST_CRIT=$crit step "arm_$name" bash "$RESYNP3D_ROOT/run/run_cell.sh" tpu asap7_3D "$run" || fail=1
done
log "swap-resyn: arms ${ARMS[*]} done, fail=$fail"
(( fail == 0 ))
