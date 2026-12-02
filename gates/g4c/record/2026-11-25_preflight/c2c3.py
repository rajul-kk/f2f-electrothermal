"""C2 from PDNSim voltage CSVs (IR ratio per tier at full precision) and C3 from two report_checks paths in a log."""
import csv
import re
import sys
from pathlib import Path

import numpy as np


def drops(path, vnom):
    with open(path, encoding="utf-8") as f:
        return np.array([abs(vnom - float(r["Voltage"])) for r in csv.DictReader(f)])


def c2(out):
    for net, vnom in (("BOT_VDD", 0.7), ("BOT_VSS", 0.0), ("TOP_VDD", 0.7), ("TOP_VSS", 0.0)):
        base = drops(f"{out}/v_base_{net}.csv", vnom)
        for tag in ("bot2", "top2", "restored"):
            d = drops(f"{out}/v_{tag}_{net}.csv", vnom)
            print(f"C2 {net} {tag}: avg x{d.mean() / base.mean():.5f} max x{d.max() / base.max():.5f}")


ROW = re.compile(r"^\s*(-?\d+\.\d+)\s+(-?\d+\.\d+)\s+[\^v]\s+(\S+)\s+\((\S+)\)")


def path(log, tag):
    text = Path(log).read_text(encoding="utf-8")
    sec = text.split(f"== PATH {tag}\n", 1)[1]
    sec = sec[sec.index("Path Group: core_clock"):]
    sec = sec[: sec.index("slack")]
    rows = [m.groups() for m in map(ROW.match, sec.splitlines()) if m]
    return rows


def c3(log):
    a, b = path(log, "base"), path(log, "bot110")
    pa = [r[2] for r in a]
    pb = [r[2] for r in b]
    print("C3 same pin sequence:", pa == pb, len(pa), len(pb))
    if pa != pb:
        return
    for (inc0, _, pin, master), (inc1, _, _, _) in zip(a, b):
        inc0, inc1 = float(inc0), float(inc1)
        tier = "bot" if master.endswith("_bottom") else "up"
        print(f"  {pin:60s} {tier:3s} {inc0:9.4f} {inc1:9.4f} ratio {inc1 / inc0 if inc0 else float('nan'):.5f}")


c2(sys.argv[1])
c3(sys.argv[2])
