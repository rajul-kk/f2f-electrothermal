#!/bin/bash
# Run compare_screen.py on one coarse run: solvers in the v6 patched image, then the host summary.
#   bash gates/g6/coarse/run_screen.sh <tag>      e.g. v3 -> gates/g6/runs/coarse_v3
set -euo pipefail
main() {   # one function, so an edit mid-run cannot shift what bash reads next (L20)
[[ $# -eq 1 && $1 =~ ^[A-Za-z0-9_.-]+$ ]] || { echo 'usage: run_screen.sh <tag>'; exit 2; }
cd "$(dirname "$0")/../../.."
IMG=sha256:a3df16665555139fa329b17bb733f800cf809f55d2f22619e165c84b6f1c39c3
PKG=gates/g4/record/2026-11-22_dry_v1/stage/pkg
OUT="gates/g6/runs/coarse_$1"
[ -f "$OUT/h_eff_n16.npy" ] || { echo "$OUT has no h_eff_n16.npy (post.py did not pass)"; exit 3; }
MSYS_NO_PATHCONV=1 docker run --rm --init --network none --memory 6g --memory-swap 6g --cpus 4 \
  -e OMP_NUM_THREADS=4 -e OPENBLAS_NUM_THREADS=4 -e PYTHONDONTWRITEBYTECODE=1 \
  -e PYTHONPATH="/repo/$PKG" -v "$(pwd -W):/repo:ro" -v "$(pwd -W)/$OUT:/out" \
  "$IMG" python -B /repo/gates/g6/coarse/compare_screen.py run /out /out/h_eff_n16.npy
PYTHONPATH="$PKG" python -B gates/g6/coarse/compare_screen.py compare "$OUT"
}
main "$@"
