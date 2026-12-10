#!/bin/bash
# C7e (dry): synthetic cluster-pattern sweep via run_c7d.sh (4 stacks, 1 window, both solvers).
#   bash dry/c7/run_c7e.sh <tag> [extra run_c7.py options]
set -euo pipefail
main() {
[[ $# -ge 1 ]] || { echo 'usage: run_c7e.sh <tag> [run_c7.py options]'; exit 2; }
TAG="$1"; shift
CFGS=()
for d in 0.5 2 5; do
  CFGS+=("uniform@${d}")
  for c in 2 5 10 20; do
    for f in 5 15 50; do
      CFGS+=("cluster-c${c}-f${f}@${d}")
    done
  done
done
exec bash "$(dirname "$0")/run_c7d.sh" "c7e_${TAG}" "${CFGS[@]}" \
  --stacks fs_kbeol0.6,bs_kbeol0.6_tc50_kbs71,fs_kbeol3.0,bs_kbeol3.0_tc50_kbs71 \
  --max-windows 1 "$@"
}
main "$@"
