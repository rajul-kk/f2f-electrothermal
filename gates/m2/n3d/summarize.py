"""One table for the n3d probe from a downloaded run: per arm, final timing, power, DRC, bond vias and the clock tree.

    python -B gates/m2/n3d/summarize.py <unpacked run dir>   (holds record/ and the unpacked flow_results.tgz)
"""
import json
import math
import re
import sys
from pathlib import Path

CASE = "asap7_3D/ibex"
ARMS = {"b": "S2, default CTS", "c": "S2, 3D CTS", "a": "S1, default CTS",
        "e": "S2, 3D CTS + post-CTS repair", "f": "S2, 3D CTS all 3D knobs + post-CTS repair",
        "g": "S2, 3D CTS all 3D knobs, no repair"}
RUNS = {"v1": (("b", "c", "a"), ("b", "c")), "v2": (("e", "f", "g", "b"), ("e", "f"))}   # arms, required arms
SUMMARY = {"wns_ps": "WNS", "tns_ps": "TNS", "power_W": "Total Power", "drc": "DRC Violations",
           "hb_vias": "HB VIA Count (Phys)", "cross_tier_nets": "Cross-Tier Nets (All)", "area_um2": "StdCell Area"}


def _number(text):
    try:
        v = float(text)
    except (TypeError, ValueError):
        return None
    return v if math.isfinite(v) else None


def final_summary(path):
    text = path.read_text(encoding="utf-8")
    out = {}
    for key, label in SUMMARY.items():
        m = re.search(rf"^{re.escape(label)}\s+(\S+)\s*$", text, re.M)
        out[key] = _number(m.group(1)) if m else None
    return out


def period_min(report_log):
    m = re.findall(r"period_min = ([0-9.]+)", report_log.read_text(encoding="utf-8", errors="replace"))
    return _number(m[-1]) if m else None


def clock_tree(def_path):
    """Cells driving a USE CLOCK net in the NETS section (the clock tree's buffers and gates), and those nets."""
    text = def_path.read_text(encoding="utf-8", errors="replace")
    m = re.search(r"^NETS\b(.*?)^END NETS\b", text, re.M | re.S)
    drivers, n_nets = set(), 0
    for stmt in (m.group(1).split(";") if m else ()):
        if not re.search(r"\+\s*USE\s+CLOCK\b", stmt):
            continue
        n_nets += 1
        for inst, pin in re.findall(r"\(\s*(\S+)\s+(\S+)\s*\)", stmt.split("+", 1)[0]):
            if inst != "PIN" and pin in ("Y", "QN", "Q", "GCLK"):
                drivers.add(inst)
    return {"clock_nets": n_nets, "clock_tree_cells": len(drivers)}


def arm_row(run, arm):
    v = f"n3d_{arm}"
    logs, res = run / "record" / "flow_logs" / CASE / v, run / "results" / CASE / v
    files = (logs / "final_summary.txt", logs / "6_report.log", res / "6_final.def")
    row = {"arm": arm, "what": ARMS[arm], "missing": [f.name for f in files if not f.is_file()]}
    if not files[0].is_file():
        return {**row, "status": "missing"}
    row.update(final_summary(files[0]))
    row["period_min_ps"] = period_min(files[1]) if files[1].is_file() else None
    if files[2].is_file():
        row.update(clock_tree(files[2]))
    bad = [k for k in (*SUMMARY, "period_min_ps") if row.get(k) is None]
    row["invalid"] = bad
    row["status"] = "ok" if not (row["missing"] or bad) else "incomplete"
    return row


def main(argv=None):
    run = Path((argv or sys.argv[1:])[0])
    arms, required = RUNS[re.fullmatch(r"n3d-(v\d)-r\d+", (run / "record/run_id.txt").read_text().strip())[1]]
    rows = [arm_row(run, a) for a in arms]
    print(json.dumps(rows, indent=1))
    return 0 if all(r["status"] == "ok" for r in rows if r["arm"] in required) else 1


if __name__ == "__main__":
    sys.exit(main())
