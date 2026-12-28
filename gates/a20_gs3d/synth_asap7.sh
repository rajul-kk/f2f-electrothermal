#!/usr/bin/env bash
# Synthesize gates/a20_gs3d/rtl/tile_blend.v to ASAP7 7nm RVT TT in openroad/orfs:latest and write synth_report.json.
# Usage: bash gates/a20_gs3d/synth_asap7.sh [out_json]
set -euo pipefail
OUT="${1:-gates/a20_gs3d/record/2026-12-20_gate_v2/synth_report.json}"
RTL_DIR="$(cd "$(dirname "$0")/rtl" && pwd)"
IMAGE="${ORFS_IMAGE:-openroad/orfs:latest}"

RAW=$(docker run --rm -i -v "${RTL_DIR}:/work" "${IMAGE}" bash -s << 'EOS'
set -e
export PATH="/OpenROAD-flow-scripts/tools/install/yosys/bin:/OpenROAD-flow-scripts/tools/install/OpenROAD/bin:$PATH"
LIB=/OpenROAD-flow-scripts/flow/platforms/asap7/lib/NLDM
LEF=/OpenROAD-flow-scripts/flow/platforms/asap7/lef
mkdir -p /tmp/syn
for f in $LIB/*RVT_TT_nldm*.lib.gz; do gunzip -c "$f" > "/tmp/syn/$(basename "$f" .gz)"; done
cp "$LIB/asap7sc7p5t_SEQ_RVT_TT_nldm_220123.lib" /tmp/syn/
SEQ_LIB="/tmp/syn/asap7sc7p5t_SEQ_RVT_TT_nldm_220123.lib"
LIB_FLAGS=""
for l in /tmp/syn/*.lib; do LIB_FLAGS="$LIB_FLAGS -liberty $l"; done
yosys -p "read_verilog /work/tile_blend.v; synth -top tile_blend; dfflibmap -liberty $SEQ_LIB; abc -D 1000 $LIB_FLAGS; clean; stat $LIB_FLAGS; write_verilog -noattr /tmp/syn/tile_blend_asap7.v" | grep -E "Chip area|sequential elements"
TECH_LEF=$(ls $LEF/*tech*1x*.lef | head -n 1)
CELL_LEF=$(ls $LEF/*_R_1x*.lef | head -n 1)
cat > /tmp/syn/sta.tcl << EOF
read_lef $TECH_LEF
read_lef $CELL_LEF
foreach lib [glob /tmp/syn/*.lib] { read_liberty \$lib }
read_verilog /tmp/syn/tile_blend_asap7.v
link_design tile_blend
create_clock -name clk -period 1000 [get_ports clk]
set_input_delay 100 -clock clk [all_inputs]
set_output_delay 100 -clock clk [all_outputs]
set_power_activity -input -activity 0.25
report_checks -path_delay max -digits 3
report_power -digits 6
EOF
openroad -exit /tmp/syn/sta.tcl | grep -E "data arrival time|Total "
EOS
)

python3 - "$OUT" <<PY
import json, pathlib, re, sys
raw = """$RAW"""
area = float(re.search(r"Chip area for module '\\\\tile_blend':\s*([0-9.]+)", raw).group(1))
seq = float(re.search(r"sequential elements:\s*[0-9.]+\s*\(([0-9.]+)%\)", raw).group(1))
arr = max(float(x) for x in re.findall(r"([0-9.]+)\s+data arrival time", raw))
tot = re.search(r"Total\s+([0-9.eE+-]+)\s+([0-9.eE+-]+)\s+([0-9.eE+-]+)\s+([0-9.eE+-]+)", raw)
p_dyn = float(tot.group(1)) + float(tot.group(2))
p_leak = float(tot.group(3))
doc = {"area_um2": area, "seq_area_pct": seq, "crit_path_ps": arr,
       "p_dyn_1ghz_W": round(p_dyn, 7), "p_leak_25c_W": p_leak, "e_mac_pj": round(p_dyn * 1000.0 / 4.0, 4)}
out = pathlib.Path(sys.argv[1])
out.parent.mkdir(parents=True, exist_ok=True)
out.write_text(json.dumps(doc, indent=1) + "\n", encoding="utf-8")
print(json.dumps(doc))
PY
