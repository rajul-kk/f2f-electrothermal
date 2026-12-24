#!/bin/bash
# rq6-margin-assign step 3: lp_cut on tpu (cut cap 5x TritonPart's) with the margin term of one stack at lambda 0,
# 10 and 100 ps per % of s*, the stack's top-10% gain tiles freed.  bash gates/rq6/run_assign.sh <tpu run dir> <stack>
set -euo pipefail
cd "$(dirname "$0")/../.."
T=${1:?tpu run dir}; S=${2:?stack}
P=gates/a12/diffpart/runs/part_in/results/asap7_3D/tpu/openroad
LEF=gates/g2/record/2026-11-22_dry_v3/stage/pin3d/platforms/asap7_3D/lef_bottom
export PYTHONPATH="gates/g5/runs/otsnap;tools"
for lam in 0 10 100; do
    python -B gates/a12/diffpart/lp_cut.py "$T/assign_$S/lam$lam" "$P/partition.txt" "$P/2_2_floorplan_io.v" "$LEF" \
        --caps 2115 --rounds 2 --time-limit 600 --gain "$T/gain_$S/gain.json" --lam "$lam" \
        --extra-free "$T/gain_$S/extra_free.txt"
done
echo RQ6_ASSIGN_DONE
