#!/bin/bash
# C7f (dry, no bars): G6 uneven top-cooling map on C7's staged inputs in the v6 patched solver image.
#   bash dry/c7/run_c7f.sh <tag> [extra c7f.py / run_c7.py options]
# Arms: control (no factor env vars), unit (all-ones factor), g6_0.5 (G6 map @ 0.5 W/mm^2), g6_own (G6 map @ own).
set -euo pipefail
main() {   # one function, so bash parses the whole script before running it (L20)
[[ $# -ge 1 ]] || { echo 'usage: run_c7f.sh <tag> [extra c7f.py / run_c7.py options]'; exit 2; }
TAG="$1"; shift
[[ $TAG =~ ^[A-Za-z0-9][A-Za-z0-9_.-]*$ ]] || { echo "invalid tag: $TAG"; exit 2; }
cd "$(dirname "$0")/../.."
STAGE=gates/c7/runs/c7_gated_v1/stage
H_EFF=gates/g6/runs/coarse_v3/h_eff_n16.npy
H_EFF_SHA=7552e899da73c7290c34a1118eca3d05d7d9f3954638d4aca56c49ad88055c19
IMG=sha256:a3df16665555139fa329b17bb733f800cf809f55d2f22619e165c84b6f1c39c3
OUT="dry/c7/runs/c7f_${TAG}"

stage_ok() {
  [ -z "$(find "$STAGE" ! -type f ! -type d)" ] &&
    (cd "$STAGE" && find . -type f -print0 | LC_ALL=C sort -z | xargs -0 sha256sum) | cmp -s - "$STAGE/../stage.sha256"
}
stage_ok || { echo "$STAGE differs from its stage.sha256 or holds a special file"; exit 3; }
[ -f "$H_EFF" ] || { echo "missing $H_EFF"; exit 3; }
got_sha="$(sha256sum "$H_EFF" | awk '{print $1}')"
[[ "$got_sha" == "$H_EFF_SHA" ]] || { echo "$H_EFF sha256 $got_sha != expected $H_EFF_SHA"; exit 3; }

GRID=16
prev=""
for arg in "$@"; do
  if [[ "$prev" == "--grid" ]]; then GRID="$arg"; prev=""; continue; fi
  case "$arg" in
    --grid) prev="--grid" ;;
    --grid=*) GRID="${arg#--grid=}" ;;
  esac
done

mkdir -p dry/c7/runs
mkdir "$OUT" 2>/dev/null || { echo "$OUT exists: use a new tag"; exit 1; }
cp dry/c7/c7d.py dry/c7/c7f.py "$OUT/"
python -B "$OUT/c7f.py" factor "$H_EFF" "$OUT" --grid "$GRID" > "$OUT/factor.json"
sha256sum dry/c7/c7f.py dry/c7/c7d.py dry/c7/run_c7f.sh "$STAGE/../stage.sha256" \
  "$H_EFF" "$OUT/factor_unit.txt" "$OUT/factor_g6.txt" > "$OUT/inputs.sha256"

HOST_PWD="$(pwd -W 2>/dev/null || pwd)"
trap 'for lb in control unit g6; do docker rm -f "c7f-${lb}-$$" > /dev/null 2>&1 || true; done' EXIT INT TERM

run_box() {
  local label="$1" factor_file="$2"; shift 2
  local env_args=()
  if [[ -n "$factor_file" ]]; then
    env_args=(
      -e "PACT_TOP_HTC_FACTOR=/out/${factor_file}"
      -e "TDICE_TOP_HTC_FACTOR=/out/${factor_file}"
      -e "HOTSPOT_SINK_HTC_FACTOR=/out/${factor_file}"
    )
  fi
  local s rc
  s=$(date +%s)
  MSYS_NO_PATHCONV=1 timeout -k 10 "${C7F_TIMEOUT:-7200}" docker run --rm --init --name "c7f-${label}-$$" \
    --network none --memory 1500m --memory-swap 1500m \
    -e PYTHONDONTWRITEBYTECODE=1 -e PYTHONPATH=/stage/pkg:/stage:/out \
    -e OMP_NUM_THREADS=1 -e OPENBLAS_NUM_THREADS=1 -e MKL_NUM_THREADS=1 \
    ${env_args[@]+"${env_args[@]}"} \
    -v "$HOST_PWD/$STAGE:/stage:ro" -v "$HOST_PWD/$OUT:/out" \
    "$IMG" bash -c 'cd /stage && exec python -B /out/c7f.py run /stage/g3 /stage/leak.json /stage/pdn_base.json /stage/c7c_v3_ref.json /tmp/work /out "$@"' _ "$@" \
    >> "$OUT/run.log" 2>&1 && rc=0 || rc=$?
  echo "docker[$label] rc=$rc after $(( $(date +%s) - s )) s" | tee -a "$OUT/run.log"
  return "$rc"
}

rc_ctrl=0; run_box control "" "control=stretch@0.5" "$@" || rc_ctrl=$?
rc_unit=0; run_box unit "factor_unit.txt" "unit=stretch@0.5" "$@" || rc_unit=$?
rc_g6=0;   run_box g6 "factor_g6.txt" "g6_0.5=stretch@0.5" "g6_own=stretch@own" "$@" || rc_g6=$?

stage_ok || { echo "$STAGE changed during the run"; exit 3; }

bad=0
eval_arm() {
  local arm="$1" arm_rc="$2" d="$OUT/$1"
  [[ -f "$d/c7.json" ]] || { echo "$arm: no c7.json"; bad=1; return; }
  python -B "$STAGE/evaluate.py" "$d/c7.json" "$d/result.json" --runner-rc "$arm_rc" > "$d/evaluate.log" 2>&1 \
    || { echo "$arm: evaluator failed"; bad=1; }
}
eval_arm control "$rc_ctrl"
eval_arm unit "$rc_unit"
eval_arm g6_0.5 "$rc_g6"
eval_arm g6_own "$rc_g6"

python -B dry/c7/summarize_c7d.py "$OUT" > "$OUT/summary.md" || bad=1

(( rc_ctrl != 0 )) && exit "$rc_ctrl"
(( rc_unit != 0 )) && exit "$rc_unit"
(( rc_g6 != 0 )) && exit "$rc_g6"
exit "$bad"
}
main "$@"
