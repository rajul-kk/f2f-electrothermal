"""M2g - G1b TT fixed-point periods at each power scale, from M2i's run summaries.

    python -B gates/m2/m2i/compare_power.py gates/m2/m2i/runs tt tt_x2.5

Each TAG reads runs/g4c_{g1b,m2g}_<TAG>/summary.json. A TAG whose two summaries are not both COMPLETE with every
control passed is reported and skipped.
"""
import hashlib
import json
import sys
from pathlib import Path

CHECKS = ("anchor_ok", "controls_ok", "c0_all_ok", "c1_all_ok", "c5_all_ok", "all_converged")


def compare(runs, tag):
    paths = {lay: Path(runs) / f"g4c_{lay}_{tag}" / "summary.json" for lay in ("g1b", "m2g")}
    s = {lay: json.loads(p.read_text(encoding="utf-8")) for lay, p in paths.items()}
    bad = [f"{lay}:{k}" for lay, d in s.items() for k in ("complete", *CHECKS, *(("c_scale_all_ok",)
           if "power_scale" in d else ())) if d.get(k) is not True]
    bad += [f"{lay}:verdict={d.get('verdict')}" for lay, d in s.items() if d.get("verdict") != "COMPLETE"]
    scales = {lay: d.get("power_scale", 1.0) for lay, d in s.items()}   # summaries before --power-scale are x1
    if scales["g1b"] != scales["m2g"]:
        bad.append(f"power_scale mismatch {scales}")
    out = {"tag": tag, "power_scale": scales["m2g"], "failed_checks": bad,
           "summary_sha256": {lay: hashlib.sha256(p.read_bytes()).hexdigest() for lay, p in paths.items()}}
    if bad:
        return out
    g, m = ({c["unit"]: c for c in s[lay]["cases"]} if isinstance(s[lay]["cases"], list) else s[lay]["cases"]
            for lay in ("g1b", "m2g"))
    gap = {u: m[u]["period_min_ps"] - g[u]["period_min_ps"] for u in g}
    heat = {lay: [c["period_min_ps"] - c["base_period_min_ps"] for c in d.values()] for lay, d in (("g1b", g), ("m2g", m))}
    worst = min(gap, key=gap.get)
    out.update({
        "gap_ps": {"min": min(gap.values()), "max": max(gap.values()), "worst_unit": worst},
        "heat_slowdown_ps": {lay: [min(v), max(v)] for lay, v in heat.items()},
        "worst_window": {lay: {k: d[worst][k] for k in ("period_min_ps", "final_T", "ir_max_V", "s_crit_stack",
                                                       "s_crit_bottom", "s_crit_upper")}
                         for lay, d in (("g1b", g), ("m2g", m))},
        "peak_T_K": {lay: max(max(c["final_T"]["bot_peak_K"], c["final_T"]["up_peak_K"]) for c in d.values())
                     for lay, d in (("g1b", g), ("m2g", m))},
    })
    return out


def main(argv):
    if len(argv) < 2:
        sys.exit(__doc__)
    print(json.dumps([compare(argv[0], tag) for tag in argv[1:]], indent=1))


if __name__ == "__main__":
    main(sys.argv[1:])
