"""RQ7 dry: which program pair (one core per tier, same footprint) minimises the certified margin s*, and does
per-tier power rank pairs as s* does? Each tier carries a program's whole folded-core map (G3 bottom + upper, TT),
window w000; the upper core is aligned or rotated 180 degrees.
Usage: python -B gates/rq7/pairing_sweep.py <dry_v2 run dir> <out.json> [workers]
       python -B gates/rq7/pairing_sweep.py <a12 probe run dir> <out.json> <workers> <die side um>
The second form stretches the maps to the probe's die side, power density held.
"""
import json
import sys
from itertools import product
from multiprocessing import Pool
from pathlib import Path

import numpy as np
from opentsense.thermal import electrothermal as et
from opentsense.thermal import runaway
from scipy.stats import spearmanr

from f2fet import _g4 as g4
from f2fet import _g4b as dp
from f2fet.margin import load_leak_curve, load_operator_verified

G3 = Path(__file__).resolve().parents[1] / "g3" / "record"
G92E = "D:/Work/FYP-search/fyp/opentsense/gates/g92e/record/asap7/result.json"
V5_MANIFEST_SHA = "08774ef6e293487be9f3b722891fcb22a53c9ae51c5e0e049a514b512713909a"
SOURCES = {  # record -> (pinned manifest sha, programs)
    "2026-11-23_power_v3": (g4.G3_POWER_V3_MANIFEST_SHA, ("crc32", "idle")),
    "2026-11-23_power_v4": (g4.G3_POWER_V4_MANIFEST_SHA, ("matmult-int", "md5sum", "nsichneu", "qrduino")),
    "2026-11-26_power_v5": (V5_MANIFEST_SHA, (
        "aha-mont64", "depthconv", "edn", "huffbench", "nettle-aes", "nettle-sha256", "picojpeg", "sglib-combined",
        "slre", "statemate", "tarfind", "ud", "wikisort", "xgboost")),
}
STACKS = ("f2f", "m3d_f0")
ORIENTS = ("aligned", "rot180")
T_AMB, RTOL = 300.0, 1e-4
IBEX_SIDE_UM = 52.352

_W = {}


def core_maps(window="w000"):
    """Per program: (dyn, leak anchor) of the whole folded core as one n x n map, with its source hashes."""
    maps = {}
    for rec, (sha, progs) in SOURCES.items():
        for p in progs:
            dyn, anchor, meta = g4.load_g3_unit_power(f"{G3}/{rec}", f"{p}/{window}", expected_manifest_sha=sha)
            m = len(dyn) // 2
            maps[p] = (dyn[:m] + dyn[m:], anchor[:m] + anchor[m:], meta["maps_sha256"])
    return maps


def place(bottom, upper, orient):
    """Stack two n x n flattened maps; rot180 turns the upper core half a turn."""
    if orient == "rot180":
        upper = upper[::-1]
    return np.concatenate([bottom, upper])


def predictors(dyn, anchor):
    m = len(dyn) // 2
    pb, pu = dyn[:m] + anchor[:m], dyn[m:] + anchor[m:]
    return {"total_W": float(pb.sum() + pu.sum()), "column_max_W": float((pb + pu).max()),
            "overlap_W2": float(pb @ pu)}


def op_dirs(run, side):
    """Operator directory per stack: dry_v2's at the Ibex die, or the a12 probe's at another die side."""
    return {s: f"{run}/op_{s}" if side is None else f"{run}/op_{s.split('_')[0]}_{side}" for s in STACKS}


def _init(dirs, curve):
    _W["curve"] = curve
    _W["ops"] = {s: runaway.operator(load_operator_verified(d)[0]) for s, d in dirs.items()}


def s_star(job):
    stack, dyn, anchor = job
    n = len(dyn)
    lw = anchor[:, None] * _W["curve"][None, :]
    mk = lambda s: et.LeakModel(g4.TEMPS_C, lw, np.arange(n), n, s)
    try:
        b = g4._certified_bracket(_W["ops"][stack], dyn, mk, T_AMB, lo=1e-2, hi=1e6, rtol=RTOL, max_it=dp.MAX_IT,
                                  t_cap=dp.T_CAP)
    except RuntimeError as e:  # a probe near the boundary that Newton and Picard both leave unsettled
        return None, False, str(e)
    return b["s_star"], dp.certified(b), None


def summarise(rows):
    out = {}
    for stack, orient in product(STACKS, ORIENTS):
        cell = [r for r in rows if r["stack"] == stack and r["orient"] == orient]
        sel = [r for r in cell if r["certified"]]
        s = np.array([r["s_star"] for r in sel])
        worst = sel[int(np.argmin(s))]
        out[f"{stack}/{orient}"] = {
            "n": len(sel), "uncertified": [(r["bottom"], r["upper"], r["error"]) for r in cell if not r["certified"]],
            "s_min": float(s.min()), "s_max": float(s.max()), "s_median": float(np.median(s)),
            "worst": {k: worst[k] for k in ("bottom", "upper", "s_star", "total_W")},
            "worst_is_max_total": worst["total_W"] == max(r["total_W"] for r in sel),
            "spearman_vs_s_star": {k: float(spearmanr([r[k] for r in sel], s).statistic)
                                   for k in ("total_W", "column_max_W", "overlap_W2")}}
    return out


def main(argv):
    run, out = argv[0], argv[1]
    workers = int(argv[2]) if len(argv) > 2 else 6
    side = argv[3] if len(argv) > 3 else None
    scale = (float(side) / IBEX_SIDE_UM) ** 2 if side else 1.0
    dirs = op_dirs(run, side)
    _, curve, curve_sha = load_leak_curve(G92E)
    maps = core_maps()
    rows, jobs = [], []
    for stack, orient, (a, b) in product(STACKS, ORIENTS, product(sorted(maps), repeat=2)):
        dyn, anchor = (place(maps[a][i], maps[b][i], orient) * scale for i in (0, 1))
        rows.append({"stack": stack, "orient": orient, "bottom": a, "upper": b, **predictors(dyn, anchor)})
        jobs.append((stack, dyn, anchor))
    with Pool(workers, initializer=_init, initargs=(dirs, curve)) as pool:
        for r, (s, ok, err) in zip(rows, pool.imap(s_star, jobs, chunksize=4)):
            r["s_star"], r["certified"], r["error"] = s, ok, err
    ops = {s: load_operator_verified(d)[2]["R_sha256"] for s, d in dirs.items()}
    doc = {"die_side_um": float(side or IBEX_SIDE_UM), "power_scale": scale,
           "t_amb_K": T_AMB, "rtol": RTOL, "window": "w000", "leak_curve_sha256": curve_sha, "operator_sha256": ops,
           "maps_sha256": {p: v[2] for p, v in maps.items()}, "summary": summarise(rows), "pairs": rows}
    with open(out, "w", encoding="utf-8", newline="\n") as f:
        json.dump(doc, f, indent=1)
        f.write("\n")
    print(json.dumps(doc["summary"], indent=1))


if __name__ == "__main__":
    main(sys.argv[1:])
