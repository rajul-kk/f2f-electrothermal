"""Static what-if (M2m dry, no bar): tpu with whole PEs assigned to tiers by array row or column, same layout.

    python -B gates/m2/m2m/dry/pe_rows_whatif.py STAGE OUT_DIR

Each split names the PEs that go on the slow tier: every cell in the fan-in of those PEs' registers (and the registers)
gets the 1.10 derate, every other cell none, whatever tier it sits on now. Placement and routing are unchanged.
Reports min period, recovery against the same layout with no derate, and the slow set's share of cell area.
"""
import json
import re
import sys
from pathlib import Path

import cone_census as cc

DF = 1.1
SPLITS = {  # name: (axis, slow indices)
    "rows_0_3_slow": ("row", range(0, 4)),
    "rows_0_2_slow": ("row", range(0, 3)),
    "rows_4_7_slow": ("row", range(4, 8)),   # control: the critical rows slowed
    "cols_0_3_slow": ("col", range(0, 4)),   # control: a split blind to the row pattern
}

TCL = """\
set_propagated_clock [all_clocks]
set slow [dict create]
set nreg 0
foreach p [all_registers -data_pins] {
  if {![regexp {g_pe_row\\[(\\d+)\\]\\.g_pe_col\\[(\\d+)\\]} [get_full_name $p] -> r c]} { continue }
  if {[lsearch -exact {%(idx)s} $%(axis)s] < 0} { continue }
  incr nreg
  dict set slow [get_full_name [get_cells -of_objects $p]] 1
  foreach c [get_fanin -to $p -flat -only_cells] { dict set slow [get_full_name $c] 1 }
}
set s {}; set f {}; set a_s 0.0; set a_f 0.0
foreach c [get_cells *] {
  set a [get_property [get_lib_cells -of_objects $c] area]
  if {[dict exists $slow [get_full_name $c]]} { lappend s $c; set a_s [expr {$a_s + $a}] } else { lappend f $c; set a_f [expr {$a_f + $a}] }
}
puts "SPLIT regs=$nreg slow_cells=[llength $s] fast_cells=[llength $f] slow_area=$a_s fast_area=$a_f"
foreach e {-early -late} {
  set_timing_derate -cell_delay $e 1 $f
  set_timing_derate -cell_check $e 1 $f
  set_timing_derate -cell_delay $e %(df)g $s
  set_timing_derate -cell_check $e %(df)g $s
}
puts "== TIMING"
report_worst_slack -max -digits 4
report_tns -digits 4
report_clock_min_period
"""
_SPLIT = re.compile(r"^SPLIT regs=(\d+) slow_cells=(\d+) fast_cells=(\d+) slow_area=(\S+) fast_area=(\S+)", re.M)


def run(stage, out, name, axis, idx, df):
    d = Path(out) / name
    d.mkdir(parents=True, exist_ok=True)
    tcl = d / "split.tcl"
    body = TCL % {"axis": "r" if axis == "row" else "c", "idx": " ".join(map(str, idx)), "df": df}
    tcl.write_text(cc.si.render(cc.si.vectorless_activity(), body), encoding="utf-8", newline="\n")
    text, wall, _ = cc.si.docker_runner(stage, tcl, d, timeout_s=3600)
    (d / "split.log").write_text(text, encoding="utf-8", newline="\n")
    parsed, m = cc.si.parse_log(text), _SPLIT.search(text)
    if not parsed["end_marker"] or parsed["errors"] or not m:
        raise SystemExit(f"{name}: incomplete STA run: {parsed['errors'][:3]}")
    regs, ns, nf, a_s, a_f = int(m[1]), int(m[2]), int(m[3]), float(m[4]), float(m[5])
    if idx and regs == 0:
        raise SystemExit(f"{name}: no PE registers matched")
    return {"period_min_ps": parsed["timing"]["period_min_ps"], "slow_regs": regs, "slow_cells": ns,
            "fast_cells": nf, "slow_area_share": a_s / (a_s + a_f), "wall_s": wall}


def main():
    stage, out = sys.argv[1], sys.argv[2]
    # recovery uses M2n's derated period for this one stage, so refuse any other stage
    dry = cc.ROOT / "gates/m2/m2n/dry/runs/tt-v2/stage_1p10"
    if Path(stage).resolve() != dry.resolve():
        raise SystemExit("pe_rows_whatif.py measures only M2n's dry 1p10 stage (tt-v2/stage_1p10)")
    runs = {"nominal": run(stage, out, "nominal", "row", range(0), 1.0)}
    runs.update({k: run(stage, out, k, ax, idx, DF) for k, (ax, idx) in SPLITS.items()})
    lo = runs["nominal"]["period_min_ps"]
    # the same stage with its upper tier derated, as M2n measured it
    hi = json.loads((cc.ROOT / "gates/m2/m2n/dry/runs/tt-v2/tt_periods.json").read_text())["p_derate_rerun_ps"]
    for r in runs.values():
        r["recovery"] = (hi - r["period_min_ps"]) / (hi - lo)
    (Path(out) / "splits.json").write_text(json.dumps(runs, indent=1) + "\n", encoding="utf-8", newline="\n")
    print(json.dumps({k: (v["period_min_ps"], round(v["recovery"], 3), round(v["slow_area_share"], 3))
                      for k, v in runs.items()}))


if __name__ == "__main__":
    main()
