"""Static what-if (M2m dry, no bar): min period when chosen cells escape the slow tier's derate, same layout.

    python -B gates/m2/m2m/dry/cone_whatif.py STAGE CENSUS_LOG OUT_DIR

Cone sets are the cells on the census's paths within 25/50/100/150 ps of the worst; a random set of non-cone slow-tier
cells of the 150 ps set's size is the can-fail control; "swap" derates the bottom tier instead (a static stand-in for
M2n's swapped run). Placement and routing are unchanged, so moving cells in a real flow can do better or worse.
"""
import argparse
import json
import random
import re
from pathlib import Path

import cone_census as cc

BANDS_PS = (25, 50, 100, 150)
SEED = 20261204

WHATIF_TCL = """\
set_propagated_clock [all_clocks]
set slow_cells [get_cells -filter "ref_name =~ *_%(slow)s"]
set fast_cells [get_cells -filter "ref_name =~ *_%(fast)s"]
set exempt [dict create]
set f [open /out/exempt.txt]
foreach n [split [read $f] "\\n"] { if {$n ne ""} { dict set exempt $n 1 } }
close $f
%(fanin)sset slow {}; set freed {}
foreach c $slow_cells { if {[dict exists $exempt [get_full_name $c]]} { lappend freed $c } else { lappend slow $c } }
puts "EXEMPT asked=[dict size $exempt] freed=[llength $freed]"
set f [open /out/slow_cells.txt w]
foreach c $slow_cells { puts $f [get_full_name $c] }
close $f
foreach e {-early -late} {
  set_timing_derate -cell_delay $e 1 $fast_cells
  set_timing_derate -cell_check $e 1 $fast_cells
  if {[llength $freed]} { set_timing_derate -cell_delay $e 1 $freed; set_timing_derate -cell_check $e 1 $freed }
  set_timing_derate -cell_delay $e %(df)g $slow
  set_timing_derate -cell_check $e %(df)g $slow
}
puts "== TIMING"
report_worst_slack -max -digits 4
report_tns -digits 4
report_clock_min_period
"""


FANIN_TCL = """\
foreach e {-early -late} {
  set_timing_derate -cell_delay $e 1 $fast_cells
  set_timing_derate -cell_delay $e %(df)g $slow_cells
  set_timing_derate -cell_check $e 1 $fast_cells
  set_timing_derate -cell_check $e %(df)g $slow_cells
}
set w [get_property [lindex [find_timing_paths -path_delay max] 0] slack]
set ends [find_timing_paths -path_delay max -group_path_count 1000000 -endpoint_path_count 1 -slack_max [expr {$w + %(band)g}]]
foreach pe $ends {
  set p [get_property $pe endpoint]
  dict set exempt [get_full_name [get_cells -of_objects $p]] 1
  foreach c [get_fanin -to $p -flat -only_cells] { dict set exempt [get_full_name $c] 1 }
}
puts "FANIN endpoints=[llength $ends] cells=[dict size $exempt]"
"""


def period(stage, out, name, exempt, slow="upper", df=1.1, fanin_band=None):
    """Min period with `exempt` cells (names) or, with fanin_band (ps), the whole fan-in of every endpoint within
    that band of the worst slack, left underated on the slow tier."""
    d = Path(out) / name
    d.mkdir(parents=True, exist_ok=True)
    (d / "exempt.txt").write_text("".join(f"{n}\n" for n in sorted(exempt)), encoding="utf-8", newline="\n")
    fast = "bottom" if slow == "upper" else "upper"
    tcl = d / "whatif.tcl"
    fanin = "" if fanin_band is None else FANIN_TCL % {"df": df, "band": fanin_band}
    tcl.write_text(cc.si.render(cc.si.vectorless_activity(),
                                WHATIF_TCL % {"slow": slow, "fast": fast, "df": df, "fanin": fanin}),
                   encoding="utf-8", newline="\n")
    text, wall, _ = cc.si.docker_runner(stage, tcl, d, timeout_s=3600)
    (d / "whatif.log").write_text(text, encoding="utf-8", newline="\n")
    parsed = cc.si.parse_log(text)
    if not parsed["end_marker"] or parsed["errors"]:
        raise SystemExit(f"{name}: incomplete STA run: {parsed['errors'][:3]}")
    freed = int(text.split("freed=", 1)[1].split()[0])
    if exempt and freed != len(exempt):  # every exempt name must be a slow-tier cell of this layout
        raise SystemExit(f"{name}: {len(exempt)} exempt names, {freed} matched slow-tier cells")
    doc = {"period_min_ps": parsed["timing"]["period_min_ps"], "exempt": len(exempt), "freed": freed, "wall_s": wall}
    if fanin_band is not None:
        m = re.search(r"^FANIN endpoints=(\d+) cells=(\d+)", text, re.MULTILINE)
        doc.update(endpoints=int(m.group(1)), cone_cells=int(m.group(2)))
    return doc


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("stage")
    ap.add_argument("census_log")
    ap.add_argument("out")
    a = ap.parse_args()
    paths = cc.parse_paths(Path(a.census_log).read_text(encoding="utf-8"))
    worst = paths[0]["slack"]
    cones = {b: {i for p in paths if p["slack"] <= worst + b for i, t in p["cells"] if t == "up"} for b in BANDS_PS}
    on_paths = {i for p in paths for i, _ in p["cells"]}
    runs = {"nominal": period(a.stage, a.out, "nominal", set(), df=1.0),
            "derated": period(a.stage, a.out, "derated", set())}
    for b, cells in cones.items():
        runs[f"cone_{b}ps"] = period(a.stage, a.out, f"cone_{b}ps", cells)
    slow = (Path(a.out) / "derated" / "slow_cells.txt").read_text(encoding="utf-8").split()
    up_names = sorted(set(slow) - on_paths)
    rnd = set(random.Random(SEED).sample(up_names, min(len(cones[150]), len(up_names))))
    runs["random_150ps_size"] = period(a.stage, a.out, "random_150ps_size", rnd)
    runs["swap"] = period(a.stage, a.out, "swap", set(), slow="bottom")
    for b in BANDS_PS:
        runs[f"fanin_{b}ps"] = period(a.stage, a.out, f"fanin_{b}ps", set(), fanin_band=b)
    lo, hi = runs["nominal"]["period_min_ps"], runs["derated"]["period_min_ps"]
    for r in runs.values():
        r["recovery"] = (hi - r["period_min_ps"]) / (hi - lo)
    (Path(a.out) / "whatif.json").write_text(json.dumps(runs, indent=1) + "\n", encoding="utf-8", newline="\n")
    print(json.dumps({k: (v["period_min_ps"], round(v["recovery"], 3), v["freed"]) for k, v in runs.items()}))


if __name__ == "__main__":
    main()
