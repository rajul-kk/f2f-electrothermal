#!/bin/bash
# G5 run: fields, scores, evaluator. dry = cal programs only (population("dry") cannot return test rows); gated = the
# one sealed run (registration.md), which first checks the code against registered.sha256.
#   C:/Users/rajul/.looptools/with_slot.sh D:/Work/open3d-thermal g5-<mode> medium 2 60 240 gates/g5/<mode>-vN.log \
#     bash gates/g5/run.sh <dry|gated> vN
# A new run directory per run (A14): an existing one is refused.
set -euo pipefail
[[ $# == 2 && $1 =~ ^(dry|gated)$ && $2 =~ ^v[1-9][0-9]*$ ]] || { echo 'usage: run.sh dry|gated vN'; exit 2; }
cd "$(dirname "$0")/../.."
OUT=gates/g5/runs/$1_$2
[[ ! -e $OUT ]] || { echo "$OUT exists: use a new version (the gated run is done once)"; exit 1; }
export PYTHONPATH=gates/g5/runs/otsnap OMP_NUM_THREADS=2 OPENBLAS_NUM_THREADS=2 MKL_NUM_THREADS=2
(cd gates/g5/runs/otsnap && sha256sum -c --quiet ../otsnap.sha256)
[[ $1 == dry ]] || sha256sum -c --quiet gates/g5/registered.sha256
mkdir -p "$OUT"
sha256sum gates/g5/g5.py gates/g5/evaluate.py gates/g4/dry_loop.py gates/g5/run.sh > "$OUT/inputs.sha256"
[[ $1 == dry ]] || sha256sum gates/g5/registration.md >> "$OUT/inputs.sha256"
python -B gates/g5/g5.py fields "$OUT" "$1"
python -B gates/g5/g5.py score "$OUT" "$1"
python -B gates/g5/evaluate.py "$OUT" "$1"
