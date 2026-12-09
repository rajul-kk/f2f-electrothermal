#!/bin/bash
# C7: G3 Ibex dynamic power maps on C7c's MATRIX-A5 stacks (PACT + 3D-ICE), plus evaluator verdict.
# Usage (mirroring dry/c7/run_c7c.sh):
#   bash gates/c7/run_c7.sh <tag> <g3_record_dir> [extra args for run_c7.py run...]
# Examples:
#   # Cost slice (2 stacks, PACT, 3 windows of power_v5):
#   bash gates/c7/run_c7.sh slice_v1 gates/g3/record/2026-11-26_power_v5 \
#     --stacks fs_kbeol1.2,bs_kbeol1.2_tc50_kbs71 --solvers pact --max-windows 3
#   # Dry run (all 8 stacks, both solvers, 56 windows of power_v5):
#   C:/Users/rajul/.looptools/with_slot.sh D:/Work/open3d-thermal c7-dry medium 2 45 600 gates/c7/c7-dry.log \
#     bash gates/c7/run_c7.sh dry_v1 gates/g3/record/2026-11-26_power_v5
set -euo pipefail
[[ $# -ge 2 ]] || { echo 'usage: run_c7.sh <tag> <g3_record_dir> [run_c7.py args...]'; exit 2; }
TAG="$1"
G3_ARG="$2"
shift 2
[[ $TAG =~ ^[A-Za-z0-9][A-Za-z0-9_.-]*$ ]] || { echo "invalid tag: $TAG"; exit 2; }
G3_DIR="$(cd "$G3_ARG" && pwd)"
[[ -f "$G3_DIR/power_manifest.json" ]] || { echo "$G3_DIR: missing power_manifest.json"; exit 2; }

cd "$(dirname "$0")"
IMG=sha256:76e2685256694157a3b1937008377de4f8554be7b712776f88dbbde878716e98
REC=../../dry/c6/record/2026-11-20_c6_v3
C7C_REF=../../dry/c7/runs/c7c_v3/c7c.json
OUT="runs/c7_${TAG}"
mkdir -p runs
mkdir "$OUT" 2>/dev/null || { echo "$OUT exists: use a new version"; exit 1; }
mkdir -p "$OUT/stage/pkg" "$OUT/stage/g3" "$OUT/work"

cp run_c7.py evaluate.py ../../dry/c7/c7c.py ../../dry/c7/c7a.py ../../dry/c6/c6.py ../g4c/coupled.py \
   "$REC/leak.json" "$OUT/stage/"
cp "$C7C_REF" "$OUT/stage/c7c_v3_ref.json"
tar -xzf "$REC/opentsense_pkg.tgz" -C "$OUT/stage/pkg"

# Stage only power_manifest.json plus per-unit receipt.json and maps_32x32.npz from G3_DIR (~3 MB for v5)
python -B - "$G3_DIR" "$OUT/stage/g3" <<'PY'
import shutil, sys
from pathlib import Path
src, dst = Path(sys.argv[1]), Path(sys.argv[2])
shutil.copy2(src / "power_manifest.json", dst / "power_manifest.json")
res = src / "results"
for name in ("receipt.json", "maps_32x32.npz"):
    for p in sorted(res.rglob(name)):
        rel = p.relative_to(src)
        (dst / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(p, dst / rel)
PY

host_inputs() {
  sha256sum run_c7.py evaluate.py run_c7.sh \
    ../../dry/c7/c7c.py ../../dry/c7/c7a.py ../../dry/c7/c7b_def.py ../../dry/c7/c7b_sources.py \
    ../../dry/c4/pgspice.py ../../dry/c6/c6.py ../g4c/coupled.py \
    "$REC/leak.json" "$REC/opentsense_pkg.tgz" "$C7C_REF" "$G3_DIR/power_manifest.json" \
    ../../dry/c5/record/2026-11-18_c5_v3.json \
    ../../dry/c5/gen/area_L50_p20/geom_VDD.tsv ../../dry/c5/gen/area_L50_p20/geom_VSS.tsv \
    ../../dry/c7/runs/c7b_v2/area_L50_p20/pg_VDD.sp ../../dry/c7/runs/c7b_v2/area_L50_p20/pg_VSS.sp \
    ../../dry/c7/runs/c7b_v2/ring_L50/pg_VDD.sp ../../dry/c7/runs/c7b_v2/ring_L50/pg_VSS.sp \
    ../../dry/c7/runs/c7b_v2/ring_L50_hotspot/pg_VDD.sp ../../dry/c7/runs/c7b_v2/ring_L50_hotspot/pg_VSS.sp \
    ../../dry/c4/record/2026-11-18_c_export/pg_VDD.sp ../../dry/c4/record/2026-11-18_c_export/pg_VSS.sp
}

# Step 1 (host): capture host input hashes, compute 25 C PDN catalog via c7c unchanged, re-verify
host_inputs > "$OUT/host_inputs.sha256"
python -B ../../dry/c7/c7c.py pdn "$OUT/stage/pdn_base.json" > "$OUT/pdn.log" 2>&1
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

# Step 2 (container): PACT + 3D-ICE operators, G3 windows, uniform reproduction check (single-thread BLAS)
HOST_PWD="$(pwd -W 2>/dev/null || pwd)"
s=$(date +%s)
trap 'docker rm -f "c7-$$" > /dev/null 2>&1 || true' EXIT INT TERM
MSYS_NO_PATHCONV=1 timeout -k 10 "${C7_TIMEOUT:-3600}" docker run --rm --init --name "c7-$$" --network none \
    --memory 1500m --memory-swap 1500m \
    -e PYTHONDONTWRITEBYTECODE=1 -e PYTHONPATH=/stage/pkg:/stage \
    -e OMP_NUM_THREADS=1 -e OPENBLAS_NUM_THREADS=1 -e MKL_NUM_THREADS=1 \
    -v "$HOST_PWD/$OUT/stage:/stage:ro" -v "$HOST_PWD/$OUT/work:/work" -v "$HOST_PWD/$OUT:/out" \
    "$IMG" bash -c 'cd /stage && exec python -B run_c7.py run /stage/g3 /stage/leak.json /stage/pdn_base.json /stage/c7c_v3_ref.json /work /out "$@"' _ "$@" \
    > "$OUT/run.log" 2>&1 && drc=0 || drc=$?
eval_extra=()
for arg in "$@"; do
  [[ "$arg" == "--include-default" ]] && eval_extra+=(--include-default)
done
echo "docker rc=$drc after $(( $(date +%s) - s )) s"
if ! manifest | cmp -s - "$OUT/stage.sha256"; then
  echo "staged inputs changed during run" >&2
  exit 3
fi

# Step 3 (host): verify host inputs BEFORE evaluation, pass runner rc, and re-verify after
host_rc=0
if ! host_inputs | cmp -s - "$OUT/host_inputs.sha256"; then
  echo "host inputs changed before evaluate" >&2
  host_rc=3
  eval_extra+=(--host-inputs-mismatch)
fi
eval_py="$OUT/stage/evaluate.py"
[[ -f "$eval_py" ]] || eval_py="evaluate.py"
erc=0
if [[ -f "$OUT/c7.json" ]]; then
  python -B "$eval_py" "$OUT/c7.json" "$OUT/result.json" \
    --g3-manifest "$OUT/stage/g3/power_manifest.json" \
    --runner-rc "$drc" ${eval_extra[@]+"${eval_extra[@]}"} \
    > "$OUT/evaluate.log" 2>&1 || erc=$?
elif (( drc == 0 )); then
  echo "$OUT/c7.json missing after runner exited 0" >&2
  erc=1
fi
if (( host_rc == 0 )) && ! host_inputs | cmp -s - "$OUT/host_inputs.sha256"; then
  echo "host inputs changed during evaluate" >&2
  host_rc=3
  if [[ -f "$OUT/c7.json" ]]; then
    python -B "$eval_py" "$OUT/c7.json" "$OUT/result.json" \
      --g3-manifest "$OUT/stage/g3/power_manifest.json" \
      --runner-rc "$drc" --host-inputs-mismatch ${eval_extra[@]+"${eval_extra[@]}"} \
      >> "$OUT/evaluate.log" 2>&1 || erc=$?
  fi
fi
(( host_rc == 0 )) || exit "$host_rc"
(( drc == 0 )) || exit "$drc"
(( erc == 0 )) || exit "$erc"
echo "c7 ${TAG} done: $OUT/result.json"
