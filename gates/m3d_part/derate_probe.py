"""Static period of the M3D Ibex stage with the 1.10x cell-delay derate on no tier, the upper, both and the bottom tier.
Usage: python -B gates/m3d_part/derate_probe.py <stage dir> <out dir>
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from o3dt import sta as si

BODY = """\
set up {}; set bot {}
foreach c [get_cells *] { if {[string match *_upper [get_property [get_lib_cells -of_objects $c] name]]} { lappend up $c } else { lappend bot $c } }
proc per {tag} { puts "P $tag [sta::find_clk_min_period [sta::find_clock core_clock] 0]" }
proc der {cells f} { foreach e {-early -late} { set_timing_derate -cell_delay $e $f $cells } }
per ideal_none
set_propagated_clock [all_clocks]
per none
der $up 1.10
per upper
der $bot 1.10
per both
der $up 1.0
per bottom
unset_propagated_clock [all_clocks]
der $bot 1.0
der $up 1.10
per ideal_upper
puts "== TIMING"
report_worst_slack -max -digits 4
report_tns -digits 4
report_clock_min_period
"""


def main(stage, out):
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    (out / "probe.tcl").write_text(si.render(si.vectorless_activity(), BODY), encoding="utf-8", newline="\n")
    text, _, _ = si.docker_runner(stage, out / "probe.tcl", out, timeout_s=900)
    (out / "probe.log").write_text(text, encoding="utf-8", newline="\n")
    print("\n".join(ln for ln in text.splitlines() if ln.startswith(("P ", "[ERROR"))))


if __name__ == "__main__":
    main(*sys.argv[1:3])
