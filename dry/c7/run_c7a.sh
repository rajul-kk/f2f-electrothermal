#!/bin/bash
# C7a (c7a.py) in c6's image with c6 v3's archived OpenTSense package. Medium slot (1.5 GB container, as c6):
# (expected minutes 100 so the slot outlives the 90-minute docker deadline):
#   C:/Users/rajul/.looptools/with_slot.sh D:/Work/open3d-thermal c7a medium 2 100 600 dry/c7/c7a-vN.log \
#     bash dry/c7/run_c7a.sh vN
set -euo pipefail
[[ $# == 1 && $1 =~ ^v[1-9][0-9]*$ ]] || { echo 'usage: run_c7a.sh vN'; exit 2; }
cd "$(dirname "$0")"
IMG=sha256:76e2685256694157a3b1937008377de4f8554be7b712776f88dbbde878716e98
REC=../c6/record/2026-11-20_c6_v3
OUT=runs/c7a_$1
[[ ! -e $OUT ]] || { echo "$OUT exists: use a new version"; exit 1; }
mkdir -p "$OUT/stage/pkg" "$OUT/work"
cp c7a.py ../c6/c6.py "$OUT/stage/"
tar -xzf "$REC/opentsense_pkg.tgz" -C "$OUT/stage/pkg"
sha256sum c7a.py run_c7a.sh ../c6/c6.py "$REC/opentsense_pkg.tgz" > "$OUT/inputs.sha256"
echo "image $IMG" >> "$OUT/inputs.sha256"
s=$(date +%s)
trap 'docker rm -f "c7a-$$" > /dev/null 2>&1 || true' EXIT INT TERM   # timeout or a kill stops only the client
MSYS_NO_PATHCONV=1 timeout -k 10 5400 docker run --rm --init --name "c7a-$$" --network none --memory 1500m --memory-swap 1500m \
    -e PYTHONDONTWRITEBYTECODE=1 -e PYTHONPATH=/stage/pkg:/stage \
    -v "$(pwd -W)/$OUT/stage:/stage:ro" -v "$(pwd -W)/$OUT/work:/work" -v "$(pwd -W)/$OUT:/out" \
    "$IMG" bash -c 'cd /stage && python -B c7a.py run /work /out/c7a.json' > "$OUT/run.log" 2>&1 && rc=0 || rc=$?
echo "docker rc=$rc after $(( $(date +%s) - s )) s"
(( rc == 0 )) || exit "$rc"
python -B c7a.py compare "$OUT/c7a.json" "$REC/c6.json" "$OUT/compare.json" > "$OUT/compare.log" 2>&1 && rc=0 || rc=$?
echo "compare rc=$rc"
exit "$rc"
