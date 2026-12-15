#!/bin/bash
# a12-resyn-baseline, Ibex (no bar): one Kaggle CPU session. As run_parity.sh, restores S1, builds ReSynP3D's patched
# OpenROAD, ABC and Mt-KaHyPar, and saves that OpenROAD install as resyn_openroad.tgz for later sessions. Then makes
# an Ibex seed with ReSynP3D's own TaiWei flow (ord-3d-flow-2dpart on config2d.mk), adds it as a ReSynP3D case, scales
# the five upper-tier Liberty files by 1.10 (M2b/M2g's scale_lib.py and pins) and runs pin3d and resynp3d on it in
# parallel; then, budget allowing, pin3d with the libraries restored (1.00), the loss the slow tier causes.
# Set G1_RUN_ID (resyn-ibex-v1-r<n>) in the notebook.
set -uo pipefail

script_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd) || exit 2
bundle=$script_dir
OUT=/kaggle/working
B=/tmp/rs
BUDGET_S=41400                 # 11.5 h of the 12 h session
TAR_RESERVE_S=1200
RESYN_URL=https://github.com/shuoren-mike/ReSynP3D.git
RESYN_COMMIT=9abf369592038a9eb5301a0d990f214f5f594ae4
FACTOR=1.10
BASE_ARM_S=7200                # pin3d at 1.00 starts only with this much budget left
R=$OUT/record

if [[ ! ${G1_RUN_ID:-} =~ ^resyn-ibex-v1-r[0-9]+$ ]]; then
    echo 'Set G1_RUN_ID to resyn-ibex-v1-r<n>.' >&2; exit 2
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
sha256sum -- "$script_dir/run_ibex.sh" "$bundle/rs_lib.sh" "$bundle/scale_lib.py" > "$R/script.sha256" || exit 2
source "$bundle/rs_lib.sh" || exit 2

export RESYNP3D_ROOT=$B/resyn ORFS_DIR=$B/orfs TAIWEI_ROOT=$B/taiwei SRC_DIR=$B/src WORK_HOME=$B/work BUILD_JOBS=4
export PATH=$ORFS_DIR/tools/install/OpenROAD/bin:$ORFS_DIR/tools/install/yosys/bin:/opt/abc-phys:/opt/mtkahypar:$PATH
LIBDIR=$TAIWEI_ROOT/platforms/asap7_3D/lib_upper/NLDM
UPPER_LIBS=(asap7sc7p5t_AO_RVT_FF_nldm_211120.upper.lib asap7sc7p5t_INVBUF_RVT_FF_nldm_220122.upper.lib
    asap7sc7p5t_OA_RVT_FF_nldm_211120.upper.lib asap7sc7p5t_SIMPLE_RVT_FF_nldm_211120.upper.lib
    asap7sc7p5t_SEQ_RVT_FF_nldm_220123.upper.lib)
# TaiWei 9e8b632e's upper libraries are byte-identical to 51a19d6's, so a12-diffpart-flow's pins apply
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

libs_are() {   # $1: label, $2: expected hashes
    (cd -- "$LIBDIR" && sha256sum -- "${UPPER_LIBS[@]}") > "$R/upper_libs_$1.sha256" && [[ $(< "$R/upper_libs_$1.sha256") == "$2" ]]
}

finish_ibex() {
    local rc=$1
    trap - EXIT
    finish_common "$rc"
    local w
    for w in work work100; do
        [[ -d $B/$w/exp/asap7_3D/arms/ibex ]] && cp -r -- "$B/$w/exp/asap7_3D/arms/ibex" "$R/arms_$w"
        [[ -d $B/$w/logs ]] && tar -czf "$R/flow_logs_$w.tgz" -C "$B/$w" logs
    done
    { printf 'resyn ibex artifacts: %s\n' "$G1_RUN_ID"
      (cd -- "$OUT" && find record -type f ! -name 'complete.txt*' -print0 | LC_ALL=C sort -z | xargs -0 sha256sum --)
    } > "$R/complete.txt.partial" && mv -- "$R/complete.txt.partial" "$R/complete.txt" \
        || { log 'completion marker could not be written'; rc=1; }
    exit "$rc"
}

build_openroad() {
    cd "$ORFS_DIR" || return 1
    export PATH="$ORFS_DIR/dependencies/bin:$PATH"
    ./tools/OpenROAD/etc/Build.sh -dir="$ORFS_DIR/tools/OpenROAD/build_resyn" -threads=4 \
        -cmake="-D CMAKE_INSTALL_PREFIX=$ORFS_DIR/tools/install/OpenROAD -D Python3_ROOT_DIR=/usr -D Python3_EXECUTABLE=/usr/bin/python3" \
        || return 1
    cmake --build tools/OpenROAD/build_resyn --target install -j 4
}

# ReSynP3D's flow on Ibex up to the tier partition (2D platform asap7, copied to results/asap7_3D/ibex/seed), then the
# four files a run needs, gzipped as a ReSynP3D case with the design's own 850 ps clock
make_seed() {
    (source "$RESYNP3D_ROOT/setup/env.sh" && cd "$TAIWEI_ROOT" && export NUM_CORES=4 \
        && USE_FLOW=openroad make DESIGN_CONFIG=designs/asap7_3D/ibex/config2d.mk FLOW_VARIANT=seed ord-3d-flow-2dpart) \
        || return 1
    local seed=$WORK_HOME/results/asap7_3D/ibex/seed in=$RESYNP3D_ROOT/inputs/asap7_3D/ibex f
    mkdir -p "$in" || return 1
    for f in 1_synth.sdc 1_synth.v 2_2_floorplan_io.def 2_2_floorplan_io.v 2_floorplan.sdc mem.json partition.txt; do
        [[ -f $seed/$f ]] || { [[ $f == mem.json || $f == 2_floorplan.sdc ]] && continue; echo "seed lacks $f"; return 1; }
        gzip -9nc -- "$seed/$f" > "$in/$f.gz" || return 1
    done
    printf 'ibex\tasap7_3D\t850\t-\n' >> "$RESYNP3D_ROOT/configs/cells.tsv"
    (cd -- "$seed" && md5sum 2_2_floorplan_io.def 2_2_floorplan_io.v partition.txt 1_synth.sdc) > "$in/INPUT_MD5.txt"
    cp -r -- "$in" "$R/seed_inputs"
}

trap 'finish_ibex $?' EXIT
export -f build_openroad make_seed
export LIBDIR R RESYNP3D_ROOT TAIWEI_ROOT WORK_HOME
start_memory
machine_and_tools
prepare_toolchain || exit $?
step clone_resyn bash -c "git clone -q '$RESYN_URL' '$RESYNP3D_ROOT' && git -C '$RESYNP3D_ROOT' checkout -q $RESYN_COMMIT" \
    || exit 1
echo "ReSynP3D $(git -C "$RESYNP3D_ROOT" rev-parse HEAD)" >> "$R/commits.txt"
step fetch_and_patch bash "$RESYNP3D_ROOT/setup/fetch_and_patch.sh" || exit 1
echo "TaiWei-Pin-3D $(git -C "$TAIWEI_ROOT" rev-parse HEAD)" >> "$R/commits.txt"
step build_openroad bash -c build_openroad || exit 1
step apt_tools bash -c 'apt-get update -qq && apt-get install -y -qq --no-install-recommends libhwloc-dev libnuma-dev' \
    || exit 1
step build_tools bash "$RESYNP3D_ROOT/setup/build_tools.sh" tools || exit 1
sha256sum "$ORFS_DIR/tools/install/OpenROAD/bin/openroad" /opt/abc-phys/abc /opt/mtkahypar/MtKaHyPar \
    > "$R/binaries.sha256" 2>&1
step cache_build tar -czf "$OUT/resyn_openroad.tgz.partial" -C / "${ORFS_DIR#/}/tools/install/OpenROAD" opt/abc-phys \
    opt/mtkahypar && mv -- "$OUT/resyn_openroad.tgz.partial" "$OUT/resyn_openroad.tgz" \
    && (cd -- "$OUT" && sha256sum resyn_openroad.tgz) > "$R/resyn_openroad.sha256" || exit 1

step seed bash -c make_seed || exit 1
libs_are before "$EXPECT_BEFORE" || { log 'resyn ibex: upper libs differ from the pin'; exit 2; }
step scale_libs python3 "$bundle/scale_lib.py" "$FACTOR" "${UPPER_LIBS[@]/#/$LIBDIR/}" || exit 1
libs_are after "$EXPECT_AFTER" || { log 'resyn ibex: scaled libs differ from the pin'; exit 2; }

step arm_pin3d bash "$RESYNP3D_ROOT/run/run_cell.sh" ibex asap7_3D pin3d &
p1=$!
step arm_resynp3d bash "$RESYNP3D_ROOT/run/run_cell.sh" ibex asap7_3D resynp3d &
p2=$!
wait "$p1"; rc1=$?
wait "$p2"; rc2=$?

if (( $(left) > BASE_ARM_S )); then
    git -C "$TAIWEI_ROOT" checkout -- platforms/asap7_3D/lib_upper/NLDM || exit 1
    libs_are restored "$EXPECT_BEFORE" || { log 'resyn ibex: restored libs differ from the pin'; exit 2; }
    WORK_HOME=$B/work100 step arm_pin3d_100 bash "$RESYNP3D_ROOT/run/run_cell.sh" ibex asap7_3D pin3d
    rc3=$?
else
    log "resyn ibex: pin3d at 1.00 skipped, $(left)s left"
    rc3=0
fi
log "resyn ibex: pin3d rc $rc1, resynp3d rc $rc2, pin3d at 1.00 rc $rc3"
(( rc1 == 0 && rc2 == 0 && rc3 == 0 ))
