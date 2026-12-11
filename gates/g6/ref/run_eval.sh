#!/bin/bash
# G6 solvers on reference runs: uniform h and each run's h_eff map, in the v6 patched image (evaluate.py solve).
#   bash gates/g6/ref/run_eval.sh OUT REF_OUT...     e.g. gates/g6/runs/eval_dry gates/g6/runs/ref_full_v1
set -euo pipefail
main() {   # one function, so an edit mid-run cannot shift what bash reads next (L20)
[[ $# -ge 2 ]] || { echo 'usage: run_eval.sh OUT REF_OUT...'; exit 2; }
cd "$(dirname "$0")/../../.."
IMG=sha256:a3df16665555139fa329b17bb733f800cf809f55d2f22619e165c84b6f1c39c3
PKG=gates/g4/record/2026-11-22_dry_v1/stage/pkg
OUT=$1
shift
mkdir -p "$OUT"
MSYS_NO_PATHCONV=1 docker run --rm --init --network none --memory 6g --memory-swap 6g --cpus 4 \
  -e OMP_NUM_THREADS=4 -e OPENBLAS_NUM_THREADS=4 -e PYTHONDONTWRITEBYTECODE=1 \
  -e PYTHONPATH="/repo/$PKG" -v "$(pwd -W):/repo:ro" -v "$(pwd -W)/$OUT:/out" \
  "$IMG" python -B /repo/gates/g6/ref/evaluate.py solve /out "${@/#//repo/}"
}
main "$@"
