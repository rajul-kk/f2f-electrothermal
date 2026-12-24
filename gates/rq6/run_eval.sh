#!/bin/bash
# rq6-margin-assign: per-cell gains for each stack (prep, dynamic power at 1.0 for the unscaled record and at 0.2082),
# then the certified s* of TritonPart's split, M2g's swap and each lambda's last-round partition (eval).
# bash gates/rq6/run_eval.sh <tpu run dir> prep|eval
set -euo pipefail
cd "$(dirname "$0")/../.."
T=${1:?tpu run dir}; STEP=${2:?prep or eval}
P=gates/a12/diffpart/runs/part_in/results/asap7_3D/tpu/openroad/partition.txt
export PYTHONPATH="gates/g5/runs/otsnap;tools"
for s in f2f m3d; do
    if [ "$STEP" = prep ]; then
        python -B gates/rq6/margin_assign.py prep "$T/power/default" "$T/op_$s" 64.8 1.0 "$T/gain_unscaled_$s" 0.10
        python -B gates/rq6/margin_assign.py prep "$T/power/default" "$T/op_$s" 64.8 0.2082 "$T/gain_$s" 0.10
    else
        python -B gates/rq6/margin_assign.py eval "$T/power/default" "$T/op_$s" 64.8 0.2082 "$P" "$T/eval_$s.json" \
            $(for l in 0 10 100; do printf 'lam%s=%s ' "$l" "$T/assign_$s/lam$l/cap2115_r1/partition.txt"; done)
    fi
done
