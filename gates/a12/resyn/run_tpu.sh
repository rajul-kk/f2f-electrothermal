#!/bin/bash
# a12-resyn-baseline, tpu (no bar): one Kaggle CPU session. As run_ibex.sh, but ReSynP3D's OpenROAD, ABC and
# Mt-KaHyPar come from resyn-ibex-v1-r1's cached build (resyn_openroad.tgz, attached kernel output) instead of a 2.5 h
# rebuild, and tpu, which TaiWei 9e8b632e lacks, is ported from Pin-3D 51a19d6 (M2n's input: config, SDC, RTL).
# Arms run one after another (one tpu flow peaked at 22.5 GiB in M2n Probe 2): pin3d and resynp3d with the upper
# tier 1.10x slower, then, budget allowing, pin3d at 1.00.
# Set G1_RUN_ID (resyn-tpu-v1-r<n>) in the notebook.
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
CLOCK_PS=780                   # tpu's constraint.sdc at 51a19d6 (set clk_period 780)
BASE_ARM_S=12600               # pin3d at 1.00 starts only with this much budget left
R=$OUT/record

if [[ ! ${G1_RUN_ID:-} =~ ^resyn-tpu-v1-r[0-9]+$ ]]; then
    echo 'Set G1_RUN_ID to resyn-tpu-v1-r<n>.' >&2; exit 2
fi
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
    | (cd -- "$bundle" && sha256sum -c -) > "$R/sidecars_check.txt" 2>&1; then
    cat "$R/sidecars_check.txt" >&2; exit 2
fi
sha256sum -- "$script_dir/run_tpu.sh" "$bundle/rs_lib.sh" "$bundle/scale_lib.py" > "$R/script.sha256" || exit 2
source "$bundle/rs_lib.sh" || exit 2

export RESYNP3D_ROOT=$B/resyn ORFS_DIR=$B/orfs TAIWEI_ROOT=$B/taiwei SRC_DIR=$B/src WORK_HOME=$B/work BUILD_JOBS=4
export PATH=$ORFS_DIR/tools/install/OpenROAD/bin:$ORFS_DIR/tools/install/yosys/bin:/opt/abc-phys:/opt/mtkahypar:$PATH
LIBDIR=$TAIWEI_ROOT/platforms/asap7_3D/lib_upper/NLDM
UPPER_LIBS=(asap7sc7p5t_AO_RVT_FF_nldm_211120.upper.lib asap7sc7p5t_INVBUF_RVT_FF_nldm_220122.upper.lib
    asap7sc7p5t_OA_RVT_FF_nldm_211120.upper.lib asap7sc7p5t_SIMPLE_RVT_FF_nldm_211120.upper.lib
    asap7sc7p5t_SEQ_RVT_FF_nldm_220123.upper.lib)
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
# the cached binaries, as resyn-ibex-v1-r1 built them (its binaries.sha256)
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

libs_are() {   # $1: label, $2: expected hashes
    (cd -- "$LIBDIR" && sha256sum -- "${UPPER_LIBS[@]}") > "$R/upper_libs_$1.sha256" && [[ $(< "$R/upper_libs_$1.sha256") == "$2" ]]
}

finish_tpu() {
    local rc=$1
    trap - EXIT
    finish_common "$rc"
    local w
    for w in work work100; do
        [[ -d $B/$w/exp/asap7_3D/arms/tpu ]] && cp -r -- "$B/$w/exp/asap7_3D/arms/tpu" "$R/arms_$w"
        [[ -d $B/$w/logs ]] && tar -czf "$R/flow_logs_$w.tgz" -C "$B/$w" logs
    done
    { printf 'resyn tpu artifacts: %s\n' "$G1_RUN_ID"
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

port_tpu() {
    git -C "$TAIWEI_ROOT" checkout -q "$PIN3D_COMMIT" -- designs/asap7_3D/tpu designs/src/tpu/asap7 || return 1
    (cd -- "$TAIWEI_ROOT" && sha256sum -c -) <<< "$TPU_FILES" || return 1
    # set as ReSynP3D's flow patch sets its own design configs: its route-iteration budget reaches tpu, and the
    # post-CTS repair stays off because the base flow's detailed_placement there places both tiers on one die
    # (r1: DPL-0036 in every arm)
    local cfg=$TAIWEI_ROOT/designs/asap7_3D/tpu/config.mk
    swap_line "$cfg" 'export DETAILED_ROUTE_END_ITERATION = 20' 'export DETAILED_ROUTE_END_ITERATION ?= $(PIN3D_DR_END_ITER)' &&
        swap_line "$cfg" 'export SKIP_INCREMENTAL_REPAIR = 0' 'export SKIP_INCREMENTAL_REPAIR = 1' &&
        cp -- "$cfg" "$R/tpu_config.mk"
}

# swap_line FILE OLD NEW: replace the one line exactly OLD with NEW, or fail
swap_line() {
    [[ $(grep -cxF -- "$2" "$1") == 1 ]] || return 1
    awk -v o="$2" -v n="$3" '$0 == o { $0 = n } 1' "$1" > "$1.tmp" && mv -- "$1.tmp" "$1" && grep -qxF -- "$3" "$1"
}

# ReSynP3D's flow on tpu up to the tier partition (2D platform asap7), then the files a run needs, gzipped as a
# ReSynP3D case with tpu's own clock
make_seed() {
    (source "$RESYNP3D_ROOT/setup/env.sh" && cd "$TAIWEI_ROOT" && export NUM_CORES=4 \
        && USE_FLOW=openroad make DESIGN_CONFIG=designs/asap7_3D/tpu/config2d.mk FLOW_VARIANT=seed ord-3d-flow-2dpart) \
        || return 1
    local seed=$WORK_HOME/results/asap7_3D/tpu/seed in=$RESYNP3D_ROOT/inputs/asap7_3D/tpu f
    mkdir -p "$in" || return 1
    for f in 1_synth.sdc 1_synth.v 2_2_floorplan_io.def 2_2_floorplan_io.v 2_floorplan.sdc mem.json partition.txt; do
        [[ -f $seed/$f ]] || { [[ $f == mem.json || $f == 2_floorplan.sdc ]] && continue; echo "seed lacks $f"; return 1; }
        gzip -9nc -- "$seed/$f" > "$in/$f.gz" || return 1
    done
    printf 'tpu\tasap7_3D\t%s\t-\n' "$CLOCK_PS" >> "$RESYNP3D_ROOT/configs/cells.tsv"
    (cd -- "$seed" && md5sum 2_2_floorplan_io.def 2_2_floorplan_io.v partition.txt 1_synth.sdc) > "$in/INPUT_MD5.txt"
    cp -r -- "$in" "$R/seed_inputs"
}

trap 'finish_tpu $?' EXIT
export -f restore_cache port_tpu swap_line make_seed
export LIBDIR R RESYNP3D_ROOT TAIWEI_ROOT WORK_HOME CACHE_SHA EXPECT_BINARIES TPU_FILES PIN3D_COMMIT CLOCK_PS
start_memory
machine_and_tools
prepare_toolchain || exit $?
step clone_resyn bash -c "git clone -q '$RESYN_URL' '$RESYNP3D_ROOT' && git -C '$RESYNP3D_ROOT' checkout -q $RESYN_COMMIT" \
    || exit 1
echo "ReSynP3D $(git -C "$RESYNP3D_ROOT" rev-parse HEAD)" >> "$R/commits.txt"
step fetch_and_patch bash "$RESYNP3D_ROOT/setup/fetch_and_patch.sh" || exit 1
echo "TaiWei-Pin-3D $(git -C "$TAIWEI_ROOT" rev-parse HEAD)" >> "$R/commits.txt"
step restore_cache bash -c restore_cache || { log 'resyn tpu: cached build missing or differs from the pin'; exit 2; }
step apt_tools bash -c 'apt-get update -qq && apt-get install -y -qq --no-install-recommends libhwloc-dev libnuma-dev' \
    || exit 1
step build_tools bash "$RESYNP3D_ROOT/setup/build_tools.sh" tools || exit 1   # binaries present: only ABC's self-test
step port_tpu bash -c port_tpu || { log 'resyn tpu: ported tpu files differ from the pin'; exit 2; }
echo "tpu files from TaiWei-Pin-3D $PIN3D_COMMIT" >> "$R/commits.txt"

step seed bash -c make_seed || exit 1
libs_are before "$EXPECT_BEFORE" || { log 'resyn tpu: upper libs differ from the pin'; exit 2; }
step scale_libs python3 "$bundle/scale_lib.py" "$FACTOR" "${UPPER_LIBS[@]/#/$LIBDIR/}" || exit 1
libs_are after "$EXPECT_AFTER" || { log 'resyn tpu: scaled libs differ from the pin'; exit 2; }

step arm_pin3d bash "$RESYNP3D_ROOT/run/run_cell.sh" tpu asap7_3D pin3d
rc1=$?
step arm_resynp3d bash "$RESYNP3D_ROOT/run/run_cell.sh" tpu asap7_3D resynp3d
rc2=$?

if (( $(left) > BASE_ARM_S )); then
    git -C "$TAIWEI_ROOT" checkout -- platforms/asap7_3D/lib_upper/NLDM || exit 1
    libs_are restored "$EXPECT_BEFORE" || { log 'resyn tpu: restored libs differ from the pin'; exit 2; }
    WORK_HOME=$B/work100 step arm_pin3d_100 bash "$RESYNP3D_ROOT/run/run_cell.sh" tpu asap7_3D pin3d
    rc3=$?
else
    log "resyn tpu: pin3d at 1.00 skipped, $(left)s left"
    rc3=0
fi
log "resyn tpu: pin3d rc $rc1, resynp3d rc $rc2, pin3d at 1.00 rc $rc3"
(( rc1 == 0 && rc2 == 0 && rc3 == 0 ))
