#!/bin/bash
# G6 reference dry chain after the base (runs/ref_full_v1): the `default` window as a frozen-flow restart, then the
# registration's flow-model (second order) and mesh (2x columns) checks on crc32/w000; each continues if one fails.
#   C:/Users/rajul/.looptools/with_slot.sh D:/Work/open3d-thermal g6-ref-dry medium 2 420 240 gates/g6/runs/ref-dry.log \
#     bash gates/g6/ref/run_dry.sh
cd "$(dirname "$0")/../../.."
bash gates/g6/ref/run_ref.sh window v1 v3-tt default gates/g6/runs/ref_full_v1/case; echo "window_v1 rc=$?"
bash gates/g6/ref/run_ref.sh full v2 v3-tt crc32/w000 --second-order; echo "full_v2 rc=$?"
bash gates/g6/ref/run_ref.sh full v3 v3-tt crc32/w000 --refine 2; echo "full_v3 rc=$?"
