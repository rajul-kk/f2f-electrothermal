#!/bin/bash
# C7b: every c5 v3 case (dry/c5/gen/<case>) through PDNSim in G97's ORFS image, then compared with c5's record.
# Medium slot (2.5 GB container, as c4's export):
#   C:/Users/rajul/.looptools/with_slot.sh D:/Work/open3d-thermal c7b medium 3 90 600 dry/c7/c7b-vN.log \
#     bash dry/c7/run_c7b.sh vN
set -euo pipefail
[[ $# == 1 && $1 =~ ^v[1-9][0-9]*$ ]] || { echo 'usage: run_c7b.sh vN'; exit 2; }
cd "$(dirname "$0")"
IMG=openroad/orfs@sha256:55266bc72fd67238407fa0c60da5a7f83c25ea14123829df769437d0dd0649ed   # c4's (G97's) image
KIT=$(cd ../../../open3d-thermal-ext/matrix-a5-lef/MATRIX_A5_CFET_base && pwd -W)
REC=../c5/record/2026-11-18_c5_v3.json
OUT=runs/c7b_$1
[[ ! -e $OUT ]] || { echo "$OUT exists: use a new version"; exit 1; }
mkdir -p "$OUT"
sha256sum c7b_def.py c7b.tcl run_c7b.sh "$REC" > "$OUT/inputs.sha256"
sha256sum ../c5/gen/*/* >> "$OUT/inputs.sha256"   # gen/ is untracked and rewritten by c5 runs
echo "image $IMG" >> "$OUT/inputs.sha256"
trap 'docker rm -f "c7b-$$" > /dev/null 2>&1 || true' EXIT INT TERM   # timeout or a kill stops only the client
for gen in ../c5/gen/*/; do
    case=$(basename "$gen")
    c=$OUT/$case
    python -B c7b_def.py write "${gen%/}" "$c" "$REC" > "$c.write.json"
    s=$(date +%s)
    MSYS_NO_PATHCONV=1 timeout -k 10 1800 docker run --rm --init --name "c7b-$$" --network none --memory 2500m \
        --memory-swap 2500m -v "$KIT:/kit:ro" -v "$(pwd -W)/$c:/case" -v "$(pwd -W)/c7b.tcl:/c7b.tcl:ro" \
        -e KIT=/kit -e CASE=/case -e OUT=/case "$IMG" \
        /OpenROAD-flow-scripts/tools/install/OpenROAD/bin/openroad -no_init -exit /c7b.tcl > "$c/run.log" 2>&1 \
        && rc=0 || rc=$?
    echo "$case rc=$rc wall_s=$(( $(date +%s) - s ))"
    (( rc == 0 )) || exit "$rc"
    python -B c7b_def.py compare "$c" "$REC" "$case" "$c/compare.json" > /dev/null
    rm -f "$c/grid.def" "$c/setup.tcl"   # large; `c7b_def.py write` regenerates them from c5's gen files
done
echo "all cases done"
