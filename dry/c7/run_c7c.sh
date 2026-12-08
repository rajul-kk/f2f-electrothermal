#!/bin/bash
# C7c (dry, no bars): coupled power-temperature-IR fixed point on synthetic MATRIX-A5 stacks (PACT + 3D-ICE).
# Usage (under a medium slot, 1.5 GB container, ~4-10 min expected, 30 min deadline):
#   C:/Users/rajul/.looptools/with_slot.sh D:/Work/open3d-thermal c7c medium 2 35 600 dry/c7/c7c-v3.log \
#     bash dry/c7/run_c7c.sh v3
set -euo pipefail
TAG="${1:-v1}"
[[ $# -le 1 && $TAG =~ ^v[1-9][0-9]*$ ]] || { echo 'usage: run_c7c.sh [vN]'; exit 2; }
cd "$(dirname "$0")"
IMG=sha256:76e2685256694157a3b1937008377de4f8554be7b712776f88dbbde878716e98
REC=../c6/record/2026-11-20_c6_v3
OUT="runs/c7c_${TAG}"
mkdir -p runs
mkdir "$OUT" 2>/dev/null || { echo "$OUT exists: use a new version"; exit 1; }
mkdir -p "$OUT/stage/pkg" "$OUT/work"
cp c7c.py c7a.py ../c6/c6.py ../../gates/g4c/coupled.py "$REC/leak.json" "$OUT/stage/"
tar -xzf "$REC/opentsense_pkg.tgz" -C "$OUT/stage/pkg"

host_inputs() {
  sha256sum c7c.py run_c7c.sh c7a.py c7b_def.py c7b_sources.py ../c4/pgspice.py ../c6/c6.py ../../gates/g4c/coupled.py \
    "$REC/leak.json" "$REC/opentsense_pkg.tgz" \
    ../c5/record/2026-11-18_c5_v3.json \
    ../c5/gen/area_L50_p20/geom_VDD.tsv ../c5/gen/area_L50_p20/geom_VSS.tsv \
    runs/c7b_v2/area_L50_p20/pg_VDD.sp runs/c7b_v2/area_L50_p20/pg_VSS.sp \
    runs/c7b_v2/ring_L50/pg_VDD.sp runs/c7b_v2/ring_L50/pg_VSS.sp \
    runs/c7b_v2/ring_L50_hotspot/pg_VDD.sp runs/c7b_v2/ring_L50_hotspot/pg_VSS.sp \
    ../c4/record/2026-11-18_c_export/pg_VDD.sp ../c4/record/2026-11-18_c_export/pg_VSS.sp
}

# Step 1 (host): capture host input hashes before solve, compute 25 C PDN metrics, re-verify after
host_inputs > "$OUT/host_inputs.sha256"
python -B c7c.py pdn "$OUT/stage/pdn_base.json" > "$OUT/pdn.log" 2>&1
if ! host_inputs | cmp -s - "$OUT/host_inputs.sha256"; then
  echo "host inputs changed during PDN solve" >&2
  exit 3
fi

[ -z "$(find "$OUT/stage" ! -type f ! -type d)" ] || { echo "$OUT/stage holds a symlink or special file"; exit 2; }
manifest() { (cd "$OUT/stage" && find . -type f -print0 | LC_ALL=C sort -z | xargs -0 sha256sum); }
manifest > "$OUT/stage.sha256"
{
  echo "image $IMG"
  cat "$OUT/host_inputs.sha256"
  sha256sum "$OUT/stage/pdn_base.json"
} > "$OUT/inputs.sha256"

# Step 2 (container): PACT + 3D-ICE operators, coupled loop, and s_crit_from_nominal (single-thread BLAS)
s=$(date +%s)
trap 'docker rm -f "c7c-$$" > /dev/null 2>&1 || true' EXIT INT TERM
MSYS_NO_PATHCONV=1 timeout -k 10 1800 docker run --rm --init --name "c7c-$$" --network none \
    --memory 1500m --memory-swap 1500m \
    -e PYTHONDONTWRITEBYTECODE=1 -e PYTHONPATH=/stage/pkg:/stage \
    -e OMP_NUM_THREADS=1 -e OPENBLAS_NUM_THREADS=1 -e MKL_NUM_THREADS=1 \
    -v "$(pwd -W)/$OUT/stage:/stage:ro" -v "$(pwd -W)/$OUT/work:/work" -v "$(pwd -W)/$OUT:/out" \
    "$IMG" bash -c 'cd /stage && python -B c7c.py run /stage/leak.json /stage/pdn_base.json /work /out' \
    > "$OUT/run.log" 2>&1 && drc=0 || drc=$?
echo "docker rc=$drc after $(( $(date +%s) - s )) s"
if ! manifest | cmp -s - "$OUT/stage.sha256"; then
  echo "staged inputs changed during run" >&2
  exit 3
fi
(( drc == 0 )) || exit "$drc"

# Step 3 (host): direct SPICE re-solve check (uniform + spatial rho(T)), re-verify host inputs, and summary
python -B c7c.py verify "$OUT/c7c.json" > "$OUT/verify.log" 2>&1
if ! host_inputs | cmp -s - "$OUT/host_inputs.sha256"; then
  echo "host inputs changed during verify" >&2
  exit 3
fi
python -B c7c.py summary "$OUT/c7c.json" "$OUT/summary.md" > "$OUT/summary.log" 2>&1
echo "c7c ${TAG} done: $OUT/summary.md"
