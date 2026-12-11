"""a9-m3d-stack dry: per stack and ambient, the peak rise and certified margin s* over the G3 maps, against F2F.

    python -B gates/m3d/compare.py <run_dry.sh out dir>   (PYTHONPATH=tools;<opentsense>)
"""
import json
import sys
from pathlib import Path

from f2fet.sweep import _cell_summary


def load(out):
    rows = {}
    for d in sorted(Path(out).glob("margin_*__*")):
        stack, unit = d.name[len("margin_"):].split("__", 1)
        status = (d / "status.txt").read_text().strip()
        if not status.startswith("status=COMPLETE"):
            raise SystemExit(f"{d}: {status}")
        rows.setdefault(stack, {})[unit] = _cell_summary(json.loads((d / "margin.json").read_text()))
    return rows


def summarise(rows):
    if "f2f" not in rows:
        raise SystemExit("no f2f margins to compare against")
    units = sorted(rows["f2f"])
    if any(sorted(r) != units for r in rows.values()):
        raise SystemExit("stacks were not run on the same power units")
    out = {}
    for s in sorted(rows):
        for amb in rows[s][units[0]]:
            cells = [rows[s][u][amb] for u in units]
            peak = [max(c["bottom_peak_K"], c["upper_peak_K"]) - c["T_amb_K"] for c in cells]
            ratio = [rows[s][u][amb]["s_star_stack"] / rows["f2f"][u][amb]["s_star_stack"] for u in units]
            out[f"{s}/{amb}"] = {
                "max_peak_rise_K": max(peak),
                "min_s_star": min(c["s_star_stack"] for c in cells),
                "s_star_vs_f2f_min": min(ratio),
                "s_star_vs_f2f_max": max(ratio),
                "certificates_ok": all(c["certificates_ok"] for c in cells),
            }
    return {"units": units, "summary": out}


if __name__ == "__main__":
    print(json.dumps(summarise(load(sys.argv[1])), indent=1))
