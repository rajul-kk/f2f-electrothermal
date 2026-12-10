#!/bin/bash
# C7d (dry): run c7d.py's configs on the gated C7 run's staged inputs (unchanged, checked against its stage.sha256),
# then C7's evaluator per config (DIAGNOSTIC: not the gated grid).
#   bash dry/c7/run_c7d.sh <tag> CONFIG [CONFIG ...]      e.g. v1 stretch@0.5 stretch@own tile@own
set -euo pipefail
main() {   # one function, so bash parses the whole script before running it (an edit mid-run cannot shift it, L20)
[[ $# -ge 2 ]] || { echo 'usage: run_c7d.sh <tag> CONFIG [CONFIG ...]'; exit 2; }
TAG="$1"; shift
[[ $TAG =~ ^[A-Za-z0-9][A-Za-z0-9_.-]*$ ]] || { echo "invalid tag: $TAG"; exit 2; }
cd "$(dirname "$0")/../.."
STAGE=gates/c7/runs/c7_gated_v1/stage
IMG=sha256:76e2685256694157a3b1937008377de4f8554be7b712776f88dbbde878716e98
OUT="dry/c7/runs/c7d_${TAG}"
stage_ok() {
  [ -z "$(find "$STAGE" ! -type f ! -type d)" ] &&
    (cd "$STAGE" && find . -type f -print0 | LC_ALL=C sort -z | xargs -0 sha256sum) | cmp -s - "$STAGE/../stage.sha256"
}
stage_ok || { echo "$STAGE differs from its stage.sha256 or holds a special file"; exit 3; }
mkdir -p dry/c7/runs
mkdir "$OUT" 2>/dev/null || { echo "$OUT exists: use a new tag"; exit 1; }
mkdir -p "$OUT/work"
cp dry/c7/c7d.py "$OUT/"
sha256sum dry/c7/c7d.py dry/c7/run_c7d.sh "$STAGE/../stage.sha256" > "$OUT/inputs.sha256"
HOST_PWD="$(pwd -W 2>/dev/null || pwd)"
s=$(date +%s)
trap 'docker rm -f "c7d-$$" > /dev/null 2>&1 || true' EXIT INT TERM
MSYS_NO_PATHCONV=1 timeout -k 10 "${C7D_TIMEOUT:-7200}" docker run --rm --init --name "c7d-$$" --network none \
    --memory 1500m --memory-swap 1500m \
    -e PYTHONDONTWRITEBYTECODE=1 -e PYTHONPATH=/stage/pkg:/stage \
    -e OMP_NUM_THREADS=1 -e OPENBLAS_NUM_THREADS=1 -e MKL_NUM_THREADS=1 \
    -v "$HOST_PWD/$STAGE:/stage:ro" -v "$HOST_PWD/$OUT:/out" \
    "$IMG" bash -c 'cd /stage && exec python -B /out/c7d.py /stage/g3 /stage/leak.json /stage/pdn_base.json /stage/c7c_v3_ref.json /out/work /out "$@"' _ "$@" \
    > "$OUT/run.log" 2>&1 && rc=0 || rc=$?
echo "docker rc=$rc after $(( $(date +%s) - s )) s" | tee -a "$OUT/run.log"
stage_ok || { echo "$STAGE changed during the run"; exit 3; }
# No --g3-manifest: these maps are not C7's, so the evaluator must not treat a full grid as the gate.
# One container runs every config, so a nonzero rc marks them all (the run log says which failed).
bad=0
for cfg in "$@"; do
  [[ $cfg == *@* ]] || continue
  d="$OUT/${cfg/@/_}"
  [[ -f "$d/c7.json" ]] || { echo "$cfg: no c7.json"; bad=1; continue; }
  python -B "$STAGE/evaluate.py" "$d/c7.json" "$d/result.json" --runner-rc "$rc" > "$d/evaluate.log" 2>&1 \
    || { echo "$cfg: evaluator failed"; bad=1; }
done
(( rc != 0 )) && exit "$rc"
exit "$bad"
}
main "$@"
