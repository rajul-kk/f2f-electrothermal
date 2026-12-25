"""Summarise a12-swap-resyn dry-run arms into one JSON table.

Usage: python summarize.py OUT.json RECORD_DIR [RECORD_DIR ...]
Each RECORD_DIR is a pulled session's record/ (arms_<name>/<run>/{meta.json,judge/...}).
"""
import json
import re
import sys
from pathlib import Path

CLOCK_PS = 780.0
SIGNOFF = re.compile(r"SP_REG2REG_WNS_PS (\S+) SP_REG2REG_TNS_PS (\S+) SP_REG2REG_VIOL (\d+) SP_REG2REG_ENDPOINTS (\d+)")
# arm -> (partition, upper-tier factor, fast-tier pin)
ARMS = {"A": ("swap", 1.10, False), "B": ("swap", 1.10, False), "C": ("swap", 1.10, True),
        "N1": ("keep", 1.10, False), "N2": ("keep", 1.10, False), "R0": ("keep", 1.00, False),
        "K": ("keep", 1.10, True), "P99": ("keep", 1.10, True), "K95": ("keep", 1.10, True), "K80": ("keep", 1.10, True)}


def arm_row(name, run_dir, record):
    """One arm's sign-off numbers and the checks that it ran the configuration its name claims."""
    judge = run_dir / "judge"
    signoff = judge / "signoff.txt"
    m = SIGNOFF.search(signoff.read_text()) if signoff.is_file() else None
    part, factor, pin = ARMS[name]
    if not m:
        return {"arm": name, "run": run_dir.name, "partition": part, "upper_tier": factor,
                "problems": ["no sign-off: the arm did not finish"]}
    wns, tns, viol, ends = float(m[1]), float(m[2]), int(m[3]), int(m[4])
    problems = [] if ends else ["sign-off found no timing paths"]
    if (part == "swap") != (record / f"orientation_{name}.txt").is_file():
        problems.append("orientation patch does not match the arm")
    if factor == 1.10 and not (record / f"upper_libs_{name}_scaled.sha256").is_file():
        problems.append("upper libraries not scaled")
    hook = judge / "hook_summary_iter1.json"
    retier = json.loads(hook.read_text())["retier"] if hook.is_file() else {}
    pin_info = retier.get("info", {}).get("fast_tier_pin")
    if pin != bool(pin_info and pin_info["n_cells"] > 0):
        problems.append("fast-tier pin does not match the arm")
    return {"arm": name, "run": run_dir.name, "partition": part, "upper_tier": factor, "fast_tier_pin": pin_info,
            "new_cells_bottom": retier.get("new_cells_bottom"), "new_cells_upper": retier.get("new_cells_upper"),
            "wns_ps": wns, "tns_ps": tns, "failing": viol, "endpoints": ends, "min_period_ps": CLOCK_PS - wns,
            "cross_tier_nets": json.loads((judge / "hbt.json").read_text())["6_final_def_scan"]["cross_tier_nets"],
            "problems": problems}


def main(out, *records):
    rows = []
    for record in map(Path, records):
        for arm_dir in sorted(record.glob("arms_*")):
            name = arm_dir.name.removeprefix("arms_")
            rows += [arm_row(name, run, record) for run in sorted(p for p in arm_dir.iterdir() if p.is_dir())]
    Path(out).write_text(json.dumps(rows, indent=1) + "\n")
    for r in rows:
        if "wns_ps" not in r:
            print(f"{r['arm']:3} {r['run']:9} {r['problems']}")
            continue
        print(f"{r['arm']:3} {r['run']:9} {r['partition']:4} {r['upper_tier']:.2f} WNS {r['wns_ps']:9.2f} "
              f"period {r['min_period_ps']:8.2f} fail {r['failing']} xtier {r['cross_tier_nets']} {r['problems'] or 'ok'}")


if __name__ == "__main__":
    main(*sys.argv[1:])
