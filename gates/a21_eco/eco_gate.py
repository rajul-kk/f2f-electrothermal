"""High-Vt swap ranking on real routed Ibex and TPU cells, slacks and leakage (bars in README.md).

Usage: python -B gates/a21_eco/eco_gate.py <out.json>
"""
from __future__ import annotations

import gzip
import json
import re
import sys
import time
from pathlib import Path

import numpy as np
from f2fet.margin import load_leak_curve, load_operator_verified, load_power_verified

from o3dt.eco import emit_openroad_eco_tcl, parse_liberty_leakage, run_slack_guarded_eco

REPO = Path(__file__).resolve().parents[2]
PART = REPO / "gates/m3d_part"
sys.path[:0] = [str(PART)]
import hvt_exact as hx
import hvt_study as hs

GUARD_PS, BUDGET = 100.0, 0.10
T_AMBS = (300.0, 358.15, 398.15)
SRAM_LIBS = PART / "runs/sram_libs"
DESIGNS = {
    "ibex": {"run": "hvt_gate_ibex", "power": "gates/m3d_part/runs/power_v0/default",
             "op": "gates/m3d/runs/dry_v2/op_m3d_f0", "pad_um": float(hs.g3.dry_stack.PAD_UM), "record": "ibex.json",
             "workloads": {w: f"gates/m3d/runs/dry_v2/power/{w}" for w in ("crc32__w002", "idle__w002")}},
    "tpu": {"run": "hvt_gate_tpu", "power": "gates/rq6/runs/tpu_v1/power/default",
            "op": "gates/rq6/runs/tpu_v1/op_m3d", "pad_um": 64.8, "record": "tpu.json",
            "workloads": {w: f"gates/rq1/runs/tpu_prog_v2/power/{w}" for w in ("W1", "W3")}},
}


def routed_cells(cfg, ratios):
    """Swappable non-clock cells of a routed design: worst pin slack from OpenSTA, leakage from its power report."""
    log = (REPO / cfg["power"] / "sta.log").read_text(encoding="utf-8")
    joined, _ = hs.g3.join_power_to_tiers(hs.g3.parse_power_report(log, is_vcd=False)[0], hs.rect_rows(log))
    masters = dict(re.findall(r"^RECT (\S+) (\S+) ", log, re.MULTILINE))
    slack = hs.slack_of((PART / "runs" / cfg["run"] / "slack.log").read_text(encoding="utf-8"), masters)
    cells = []
    for r in joined:
        name, master = r["name"], masters[r["name"]]
        if name not in slack or hx.CLOCK_CELL.search(name) or hx.CLOCK_CELL.search(master):
            continue
        base = hs.base_of(master)
        if base in ratios:
            cells.append({"inst": name, "tile": hs.cell_tile(r, cfg["pad_um"]), "rvt": master, "hvt": hx.sram_of(master),
                          "dleak_W": r["power_W"]["leakage"] * (1.0 - ratios[base][1]), "slack_ps": slack[name]})
    return cells


def evaluate(scenarios, retimed, liberty_ok, tcl_ok):
    """Score the bars from the recorded rows."""
    arms = [a for s in scenarios for a in s["arms"].values()]
    b1 = (all(s["base_certified"] for s in scenarios) and all(a["certified"] and a["min_slack_ps"] >= GUARD_PS for a in arms)
          and all(s["eligible_cells"] == retimed[s["design"]]["swapped"] for s in scenarios)
          and all(r["period_change_ps"] <= 1.0 and r["hold_wns_ps"] > 0 for r in retimed.values()))
    gain = {k: [s["gain_z_vs_pct"][k] for s in scenarios] for k in ("temp_rank", "leak_rank", "slack_only")}
    over_base = min(s["arms"]["z_rank"]["gain_vs_base_pct"] for s in scenarios)
    b2 = over_base > 0 and min(gain["slack_only"]) > 0 and float(np.median(gain["temp_rank"])) >= 2.0
    bars = {"b1": b1, "b2": b2, "b3": liberty_ok and tcl_ok}
    return {"verdict": "PASS" if all(bars.values()) else "FAIL", "bars": bars, "min_gain_vs_base_pct": over_base,
            "gain_z_vs_pct": {k: {"min": min(v), "median": float(np.median(v)), "max": max(v)} for k, v in gain.items()}}


def main(out_path: str):
    t0 = time.perf_counter()
    out = Path(out_path)
    _, curve, curve_sha = load_leak_curve(hs.G92E)
    ratios = hs.ratios(SRAM_LIBS)
    scenarios, retimed, tcl_ok, used = [], {}, True, set()
    for design, cfg in DESIGNS.items():
        cells = routed_cells(cfg, ratios)
        used |= {c["hvt"].rsplit("_", 1)[0] for c in cells}
        record = json.loads((PART / "record/2026-12-19_hvt_gate" / cfg["record"]).read_text(encoding="utf-8"))
        pool = next(r for r in record["rows"] if r["arm"] == "all_g100")
        retimed[design] = {k: pool[k] for k in ("swapped", "period_change_ps", "hold_wns_ps", "erc_violators")}
        retimed[design]["s_ratio_300K"] = pool["margins"]["300K"]["s_ratio"]
        r_mat, _, op_meta = load_operator_verified(REPO / cfg["op"])
        dyn0, anchor0, _, p0 = load_power_verified(REPO / cfg["power"])
        units = {"default": (dyn0 * record["dyn_scale"], anchor0, None, p0)}
        units |= {w: load_power_verified(REPO / p) for w, p in cfg["workloads"].items()}
        for unit, (dyn, an, _, p_meta) in units.items():
            scale = np.divide(an, anchor0, out=np.zeros_like(an), where=anchor0 > 0)
            here = [dict(c, dleak_W=c["dleak_W"] * float(scale[c["tile"]])) for c in cells]
            for t_amb in T_AMBS:
                res = run_slack_guarded_eco(r_mat, dyn, an, curve, t_amb, here, GUARD_PS, BUDGET)
                picked = res.pop("selected_z_cells")
                if unit == "default" and t_amb == 358.15:
                    txt = emit_openroad_eco_tcl(picked, out.parent / f"{design}_default_358K.tcl")
                    tcl_ok &= txt.count("replace_cell [get_cells {") == res["arms"]["z_rank"]["swaps"]
                scenarios.append({"design": design, "workload": unit, "t_amb_K": t_amb,
                                  "operator_sha256": op_meta["R_sha256"], "power_sha256": p_meta["power_sha256"], **res})
                print(design, unit, t_amb, f"base {res['base_s_star']:.4g}",
                      {k: round(a["gain_vs_base_pct"], 2) for k, a in res["arms"].items()},
                      {k: round(v, 3) for k, v in res["gain_z_vs_pct"].items()}, flush=True)
    liberty = {}
    for p in sorted(SRAM_LIBS.glob("*_SRAM_TT_*")):
        raw = p.read_bytes()
        liberty |= parse_liberty_leakage((gzip.decompress(raw) if p.suffix == ".gz" else raw).decode())
    doc = {"guard_ps": GUARD_PS, "budget_frac": BUDGET, "leak_curve_sha256": curve_sha, "retimed_pool": retimed,
           "masters_found_in_liberty": [len(used & set(liberty)), len(used)], "scenarios": scenarios,
           "evaluation": evaluate(scenarios, retimed, used <= set(liberty), tcl_ok),
           "wall_s": round(time.perf_counter() - t0, 2), "complete": True}
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(doc, indent=1, allow_nan=False) + "\n", encoding="utf-8", newline="\n")
    print(json.dumps(doc["evaluation"]), flush=True)


if __name__ == "__main__":
    main(sys.argv[1])
