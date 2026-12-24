"""Tile-level tier-swap heuristics for the certified margin s* on M3D: one-shot z, re-linearised z, sink, hottest.

Each rule swaps the upper and bottom contents fully at chosen (x, y) positions (RQ6's move). One-shot z and hottest
rank once at the start's boundary; re-linearised z swaps BATCH of the positions at a time and recomputes the boundary
before each batch; sink ranks by (R_uu - R_bb)(P_u - P_b), the drop in each tile's own heating with no leakage loop.
Usage: python -B gates/m3d_part/heuristics.py <operator dir> <out.json> <name>=<power dir> ...
"""
import json
import sys
import time
from pathlib import Path

import numpy as np
from f2fet import _g4 as g4
from f2fet import _g4b as dp
from f2fet.margin import load_leak_curve, load_operator_verified, load_power_verified
from opentsense.thermal import electrothermal as et
from opentsense.thermal import runaway

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "rq6"))
from gradient_check import G92E, T_AMB, rules, swap

FRACS = (0.05, 0.10, 0.25)
BATCH = 0.05


def leak_model(curve):
    """Leakage-model factory per anchor vector, as gradient_check builds it."""
    def mk_for(an):
        tile, n = np.arange(len(an)), len(an)
        lw = an[:, None] * curve[None, :]
        return lambda s: et.LeakModel(g4.TEMPS_C, lw, tile, n, s)
    return mk_for


def sink_order(r_diag, dyn, anchor):
    """Positions by the drop in own-tile heating when the contents swap, largest first."""
    m = len(dyn) // 2
    p = dyn + anchor
    gain = (r_diag[m:] - r_diag[:m]) * (p[m:] - p[:m])
    return np.argsort(-gain, kind="stable")


def margin(r_op, dyn, an, mk_for, s0=None):
    """Certified s* of a map; rebracket around s0 when given (cheaper), else a full boundary search."""
    t0 = time.monotonic()
    try:
        b = dp.rebracket(r_op, dyn, mk_for(an), T_AMB, s0) if s0 else dp.boundary(r_op, dyn, mk_for(an), T_AMB)[0]
    except RuntimeError as e:  # a probe near the boundary that neither certificate settles
        return {"s_star": None, "certified": False, "error": str(e)}
    return {"s_star": b["s_star"], "certified": dp.certified(b), "wall_s": round(time.monotonic() - t0, 1)}


def run(r_mat, dyn, anchor, curve):
    r_op, mk_for, m = runaway.operator(r_mat), leak_model(curve), len(dyn) // 2
    b, o, _, z, _, _ = dp.boundary(r_op, dyn, mk_for(anchor), T_AMB)
    s0 = b["s_star"]
    c_t = mk_for(np.ones(len(dyn)))(1.0).tiles(o.T)
    out = {"s_star": s0, "certified": dp.certified(b), "rows": []}
    orders = {"sink": sink_order(np.diag(r_mat), dyn, anchor)}
    for frac in FRACS:
        k = max(1, round(frac * m))
        r = rules(z, c_t, s0, dyn, anchor, o.T, k, np.random.default_rng(0))
        for rule, pos in (("z_oneshot", r["best"]), ("hottest", r["hot"]), ("sink", orders["sink"][:k])):
            nd, na = swap(dyn, anchor, np.asarray(pos), 1.0)
            out["rows"].append({"rule": rule, "frac": frac, **margin(r_op, nd, na, mk_for, s0)})
            print(rule, frac, out["rows"][-1], flush=True)
    d, a, done = dyn, anchor, np.zeros(m, bool)
    for step in range(1, round(max(FRACS) / BATCH) + 1):
        bb, ob, _, zb, _, _ = dp.boundary(r_op, d, mk_for(a), T_AMB)
        cb = mk_for(np.ones(len(d)))(1.0).tiles(ob.T)
        order = [p for p in rules(zb, cb, bb["s_star"], d, a, ob.T, m, np.random.default_rng(0))["best"] if not done[p]]
        pos = np.asarray(order[:max(1, round(step * BATCH * m)) - int(done.sum())])
        done[pos] = True
        d, a = swap(d, a, pos, 1.0)
        res = margin(r_op, d, a, mk_for, bb["s_star"])
        out["rows"].append({"rule": "z_batched", "frac": round(step * BATCH, 2), **res})
        print("z_batched", step * BATCH, res, flush=True)
    return out


def main(argv):
    op_dir, out_path, maps = argv[0], argv[1], dict(a.split("=", 1) for a in argv[2:])
    r_mat, _, op_meta = load_operator_verified(op_dir)
    _, curve, curve_sha = load_leak_curve(G92E)
    doc = {"t_amb_K": T_AMB, "fracs": FRACS, "batch": BATCH, "operator_sha256": op_meta["R_sha256"],
           "leak_curve_sha256": curve_sha, "units": {}}
    for name, pdir in maps.items():
        dyn, anchor, _, p_meta = load_power_verified(pdir)
        doc["units"][name] = {"power_sha256": p_meta["power_sha256"], **run(r_mat, dyn, anchor, curve)}
    doc["complete"] = True
    Path(out_path).write_text(json.dumps(doc, indent=1) + "\n", encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main(sys.argv[1:])
