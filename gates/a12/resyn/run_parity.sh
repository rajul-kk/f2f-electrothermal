#!/bin/bash
# a12-resyn-baseline parity (no bar): one Kaggle CPU session. Restores S1 (ORFS-Research 568eb04, OpenROAD-Research
# 305d3ba2: the commits ReSynP3D pins), rebuilds OpenROAD with ReSynP3D's one OpenROAD patch, builds its patched ABC
# and Mt-KaHyPar with its own scripts, then runs its smallest ASAP7 case (dynamic_node, both runs: pin3d and
# resynp3d) and compares with its published table (tools/compare_results.py against expected/main_table.tsv).
# Set G1_RUN_ID (resyn-par-v1-r<n>) in the notebook.
set -uo pipefail

script_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd) || exit 2
bundle=$script_dir
OUT=/kaggle/working
B=/tmp/rs
BUDGET_S=41400                 # 11.5 h of the 12 h session
TAR_RESERVE_S=1200
RESYN_URL=https://github.com/shuoren-mike/ReSynP3D.git
RESYN_COMMIT=9abf369592038a9eb5301a0d990f214f5f594ae4
CASE=(dynamic_node asap7_3D)
R=$OUT/record

if [[ ! ${G1_RUN_ID:-} =~ ^resyn-par-v1-r[0-9]+$ ]]; then
    echo 'Set G1_RUN_ID to resyn-par-v1-r<n>.' >&2; exit 2
fi
if ! mkdir "$R"; then
    echo 'the parity run requires a fresh Kaggle output directory.' >&2; exit 2
fi
echo "$G1_RUN_ID" > "$R/run_id.txt"
if [[ $(nproc) != 4 ]] || ! mkdir "$B"; then
    echo 'the parity run requires four CPU threads and a fresh /tmp/rs.' | tee "$R/preflight_error.txt" >&2; exit 2
fi
if ! printf '%s\n' '43bddc33bf472264c177e2295fd810deaa7f908d143f0afb08108cbcb3920522  rs_lib.sh' \
    | (cd -- "$bundle" && sha256sum -c -) > "$R/sidecars_check.txt" 2>&1; then
    cat "$R/sidecars_check.txt" >&2; exit 2
fi
sha256sum -- "$script_dir/run_parity.sh" "$bundle/rs_lib.sh" > "$R/script.sha256" || exit 2
source "$bundle/rs_lib.sh" || exit 2

export RESYNP3D_ROOT=$B/resyn ORFS_DIR=$B/orfs TAIWEI_ROOT=$B/taiwei SRC_DIR=$B/src WORK_HOME=$B/work BUILD_JOBS=4
# as ReSynP3D's Dockerfile: the tools on PATH (the patched ABC and Mt-KaHyPar install under /opt by its scripts)
export PATH=$ORFS_DIR/tools/install/OpenROAD/bin:$ORFS_DIR/tools/install/yosys/bin:/opt/abc-phys:/opt/mtkahypar:$PATH

finish_parity() {
    local rc=$1
    trap - EXIT
    finish_common "$rc"
    local arms=$WORK_HOME/exp/${CASE[1]}/arms/${CASE[0]}
    [[ -d $arms ]] && cp -r -- "$arms" "$R/arms"
    { printf 'resyn parity artifacts: %s\n' "$G1_RUN_ID"
      (cd -- "$OUT" && find record -type f ! -name 'complete.txt*' -print0 | LC_ALL=C sort -z | xargs -0 sha256sum --)
    } > "$R/complete.txt.partial" && mv -- "$R/complete.txt.partial" "$R/complete.txt" \
        || { log 'completion marker could not be written'; rc=1; }
    exit "$rc"
}

# OpenROAD with ReSynP3D's patch, ORFS's own Build.sh (as build_openroad.sh does), installed over S1's tree
build_openroad() {
    cd "$ORFS_DIR" || return 1
    export PATH="$ORFS_DIR/dependencies/bin:$PATH"
    ./tools/OpenROAD/etc/Build.sh -dir="$ORFS_DIR/tools/OpenROAD/build_resyn" -threads=4 \
        -cmake="-D CMAKE_INSTALL_PREFIX=$ORFS_DIR/tools/install/OpenROAD -D Python3_ROOT_DIR=/usr -D Python3_EXECUTABLE=/usr/bin/python3" \
        || return 1
    cmake --build tools/OpenROAD/build_resyn --target install -j 4
}

trap 'finish_parity $?' EXIT
export -f build_openroad
start_memory
machine_and_tools
prepare_toolchain || exit $?
step clone_resyn bash -c "git clone -q '$RESYN_URL' '$RESYNP3D_ROOT' && git -C '$RESYNP3D_ROOT' checkout -q $RESYN_COMMIT" \
    || exit 1
echo "ReSynP3D $(git -C "$RESYNP3D_ROOT" rev-parse HEAD)" >> "$R/commits.txt"
step fetch_and_patch bash "$RESYNP3D_ROOT/setup/fetch_and_patch.sh" || exit 1
git -C "$ORFS_DIR/tools/OpenROAD" diff --stat > "$R/openroad_patch_stat.txt" 2>&1
step build_openroad bash -c build_openroad || exit 1
step apt_tools bash -c 'apt-get update -qq && apt-get install -y -qq --no-install-recommends libhwloc-dev libnuma-dev' \
    || exit 1
step build_tools bash "$RESYNP3D_ROOT/setup/build_tools.sh" tools || exit 1
sha256sum "$ORFS_DIR/tools/install/OpenROAD/bin/openroad" /opt/abc-phys/abc /opt/mtkahypar/MtKaHyPar \
    > "$R/binaries.sha256" 2>&1
step run_cell bash "$RESYNP3D_ROOT/run/run_cell.sh" "${CASE[@]}" both
cell_rc=$?
step compare python3 "$RESYNP3D_ROOT/tools/compare_results.py" --root "$WORK_HOME"
compare_rc=$?
log "parity: run_cell rc $cell_rc, compare rc $compare_rc"
(( cell_rc == 0 && compare_rc == 0 ))
