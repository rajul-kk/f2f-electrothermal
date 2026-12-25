#!/bin/bash
# rq1-second-design step 1: program power for tpu's 3D layout. The stage's netlist (sim_netlist.py: tier suffixes
# dropped, unclocked flops tied to clk) runs G72's tpu testbench and row checker for W1-W3; each VCD then goes through
# G3's power flow on the same stage, giving per-tier maps at the layout's own 780 ps clock.  bash gates/rq1/tpu_program.sh <out dir>
set -euo pipefail
cd "$(dirname "$0")/../.."
OUT=$(mkdir -p "${1:?out dir}" && cd "$1" && pwd -W 2>/dev/null || pwd)
STAGE=gates/m2/m2n/dry/runs/tt-v2/stage_1p10
OTS=D:/Work/FYP-search/fyp/opentsense
ORFS=openroad/orfs@sha256:55266bc72fd67238407fa0c60da5a7f83c25ea14123829df769437d0dd0649ed
B=build/asap7-tpu/results/asap7/tpu/base
mkdir -p "$OUT/$B" "$OUT/run/stdcell"
cp "$STAGE/6_final.sdc" "$OUT/$B/"
dk() { MSYS_NO_PATHCONV=1 docker run --rm "$@"; }
dk -v "$(cd "$STAGE" && pwd -W):/stage:ro" -v "$OUT:/o" "$ORFS" bash -c \
  "echo 'read_db /stage/6_final.odb; write_verilog /o/net3d.v' > /tmp/w.tcl &&
   /OpenROAD-flow-scripts/tools/install/OpenROAD/bin/openroad -no_init -exit /tmp/w.tcl &&
   cp /OpenROAD-flow-scripts/flow/platforms/asap7/verilog/stdcell/*.v /o/run/stdcell/"
python -B gates/rq1/sim_netlist.py "$OUT/net3d.v" "$OUT/$B/6_final.v" > "$OUT/tied_clock.json"
dk -m 4g -v "$OTS:/ots:ro" -v "$OUT:/o" -w /ots opentsense:g71dev python -B gates/g72/sim.py /o/run /o/build "" W1,W2,W3
export PYTHONPATH="tools;D:/Work/FYP-search/fyp/opentsense"
for w in W1 W2 W3; do
  python -B gates/m3d_part/power.py "$STAGE" "$OUT/power" "$w" "$OUT/run/sim/tpu/$w.vcd" 64.8
done
echo RQ1_TPU_PROGRAM_DONE
