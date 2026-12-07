"""M2e diagnosis (no bars): where does the M2e layout's nominal slowdown sit on its critical paths?

    python -B gates/m2/m2e/diag.py OUT_DIR    -> OUT_DIR/diag.json (+ one Tcl and log per layout)

Three finished layouts at derate 1.00 (all cells nominal), G4c's pinned runner and TT libs, vectorless:
G1b (G4c's v3 stage), M2b v2 (same flow, G1b's partition; `gates/m2/m2b/runs/eval-v2/run`) and M2e
(`gates/m2/m2e/runs/eval-v1/run`). The stages are the evaluators' own, re-hashed against their `.sha256` listings.
For every reg-to-reg endpoint's worst max path within WINDOW_PS of the layout's worst, each data-path step is split
into cell arcs (by the cell's tier) and wire arcs (crossing: driver and load cells on different tiers), plus the
launch arrival (the first point's arrival, the launch flop's output). Reported: the worst path in full and the mean
over the window. A crossing's driver-side load shows in the driving cell's arc, not in its wire arc.
"""
import json
import sys
from itertools import pairwise
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "gates" / "g4c"))
sys.path.insert(0, str(ROOT / "gates" / "m2" / "m2e"))
import dry_probe as dp
import probe as pr
import sta_ir as si

WINDOW_PS = 20.0
STATE = {"df_bot": 1.0, "df_up": 1.0, "wf_bot": 1.0, "wf_up": 1.0, "wf_hb": 1.0}
LAYOUTS = {"g1b": dp.STAGE_DIR,
           "m2b_v2": ROOT / "gates/m2/m2b/runs/eval-v2/run",
           "m2e": ROOT / "gates/m2/m2e/runs/eval-v1/run"}


def tier(master):
    return "up" if master.endswith("_upper") else "bot" if master.endswith("_bottom") else "?"


def kind(inst, master):
    """Which flow step made the cell, from Pin-3D's and ORFS's instance names; `logic` is everything else."""
    for key, tag in (("SPLITBUF", "splitbuf"), ("LTREE", "ltree")):
        if key in inst:
            return tag
    for prefix in ("place", "rebuffer"):
        if inst.startswith(prefix):
            return prefix
    return "other_buf" if master.startswith("BUF") else "logic"


KINDS = ("splitbuf", "ltree", "place", "rebuffer", "other_buf", "logic")


def split_path(pts):
    """Delay split of one path: launch arrival, cell arcs by tier and by kind, wire arcs same-tier or crossing."""
    d = dict(launch_ps=pts[0][1], cell_up=0.0, cell_bot=0.0, cell_other=0.0, wire_same=0.0, wire_cross=0.0,
             crossings=0, buffers=0, cells=0, splitbuf_cells=0, **{f"kind_{k}": 0.0 for k in KINDS})
    driver = pts[0][2]
    for (_, t0, m0), (pin, t1, m1) in pairwise(pts):
        step = t1 - t0
        if si._is_cell_arc(pin):
            d[{"up": "cell_up", "bot": "cell_bot"}.get(tier(m1), "cell_other")] += step
            k = kind(pin.rsplit("/", 1)[0], m1)
            d[f"kind_{k}"] += step
            d["splitbuf_cells"] += k == "splitbuf"
            d["cells"] += 1
            d["buffers"] += m1.startswith("BUF")
            driver = m1
        else:
            cross = tier(driver) != tier(m1)
            d["wire_cross" if cross else "wire_same"] += step
            d["crossings"] += cross
    d["data_ps"] = pts[-1][1] - pts[0][1]
    return d


def check_stage(name, stage):
    if name == "g1b":
        dp.verify_stage()
        return
    listing = stage.parent / f"{stage.name}.sha256"
    for line in listing.read_text().splitlines():
        digest, rel = line.split()
        if pr.hashlib.sha256((stage / rel).read_bytes()).hexdigest() != digest:
            raise ValueError(f"{name}: {rel} differs from {listing}")


def run(name, stage, out):
    check_stage(name, stage)
    tcl = out / f"{name}.tcl"
    body = si.TIMING_BODY % {**STATE, "tiers": si.TIERS_TCL} + pr.DUMP_TCL % {"window": WINDOW_PS}
    tcl.write_text(si.render(si.vectorless_activity(), body), encoding="utf-8", newline="\n")
    text, wall, peak = si.docker_runner(stage, tcl, out / name)
    (out / f"{name}.log").write_text(text, encoding="utf-8", newline="\n")
    p = si.parse_log(text)
    if not p["end_marker"] or p["errors"] or "timing" not in p:
        raise RuntimeError(f"{name}: incomplete state (marker {p['end_marker']}, errors {p['errors'][:3]})")
    paths = pr.parse_paths(text)
    rows = [split_path(pts) for _, pts in paths]
    mean = {k: sum(r[k] for r in rows) / len(rows) for k in rows[0]}
    worst = min(paths, key=lambda sp: sp[0])
    return {"period_min_ps": p["timing"]["period_min_ps"], "wns_ps": p["timing"]["wns_ps"], "paths": len(rows),
            "worst": {"slack_ps": worst[0], **split_path(worst[1]),
                      "points": [[pin, t, m] for pin, t, m in worst[1]]},
            "mean": mean, "wall_s": wall, "peak_bytes": peak}


def main(out):
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    doc = {"window_ps": WINDOW_PS, "state": STATE, "layouts": {}}
    for name, stage in LAYOUTS.items():
        doc["layouts"][name] = run(name, stage, out)
        dp.write_json_atomic(out / "diag.json", doc)
    keys = ("launch_ps", "cell_up", "cell_bot", "wire_same", "wire_cross", "crossings", "splitbuf_cells", "cells",
            "data_ps") + tuple(f"kind_{k}" for k in KINDS)
    for name, r in doc["layouts"].items():
        print(name, r["period_min_ps"], {k: round(r["worst"][k], 2) for k in keys})
        print("   mean", r["paths"], {k: round(r["mean"][k], 2) for k in keys})


if __name__ == "__main__":
    main(sys.argv[1])
