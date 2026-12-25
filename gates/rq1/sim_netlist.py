"""Simulation copy of a Pin-3D netlist: tier suffixes dropped so the plain ASAP7 models load, and flops whose clock pin
the layout left unconnected tied to the clock port (else they hold X and spread it); prints the tied flop names as JSON.
Usage: python -B gates/rq1/sim_netlist.py <write_verilog netlist> <out netlist> [clock port]
"""
import json
import re
import sys
from pathlib import Path

TIER = re.compile(r"(_ASAP7_75t_[A-Z]+)_(?:upper|bottom)(?= )")
FLOP = re.compile(r"^(\s*DFF\w+\s+)(\S+)(\s*\()(?![^;]*\.CLK\()", re.MULTILINE)


def convert(text, clock="clk"):
    tied = []

    def tie(m):
        tied.append(m.group(2))
        return f"{m.group(1)}{m.group(2)}{m.group(3)}.CLK({clock}),\n    "
    return FLOP.sub(tie, TIER.sub(r"\1", text)), tied


if __name__ == "__main__":
    out, tied = convert(Path(sys.argv[1]).read_text(encoding="utf-8"), *sys.argv[3:])
    Path(sys.argv[2]).write_text(out, encoding="utf-8", newline="\n")
    print(json.dumps({"tied_clock": tied}))
