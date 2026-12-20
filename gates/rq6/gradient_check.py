"""RQ6 dry: does the margin's left-Perron sensitivity predict s* after tier swaps at fixed placement?

A move exchanges a fraction alpha of the upper and bottom contents (dynamic power and leakage anchor) at each chosen
(x, y) position, so each tier keeps its area. Prediction: drop = (z.dDyn / s0 + z.dL) / (z.L), from G4b's boundary
(z, L at T*); truth: a recomputed certified bracket.
Usage: python -B gates/rq6/gradient_check.py <dry_v2 run dir> <out.json> [unit ...]
"""
import json
import sys
import time

import numpy as np
from opentsense.thermal import electrothermal as et
from opentsense.thermal import runaway

from f2fet import _g4 as g4
from f2fet import _g4b as dp
from f2fet.margin import load_leak_curve, load_operator_verified, load_power_verified

G92E = "D:/Work/FYP-search/fyp/opentsense/gates/g92e/record/asap7/result.json"
STACKS = ("f2f", "m3d_f0")
UNITS = ("default", "crc32__w000", "idle__w000")
T_AMB = 300.0
FRACS = (0.05, 0.25, 1.0)
ALPHAS = (0.5, 1.0)
SEED = 6


def swap(dyn, anchor, pos, alpha):
    """Exchange alpha of upper and bottom contents at positions pos; returns new (dyn, anchor)."""
    m = len(dyn) // 2
    out = []
    for v in (dyn, anchor):
        v = v.copy()
        b, u = v[pos].copy(), v[pos + m].copy()
        v[pos], v[pos + m] = b + alpha * (u - b), u + alpha * (b - u)
        out.append(v)
    return out


def predict(z, L, c_T, s0, d_dyn, d_anchor):
    """First-order relative s* drop for a power change; c_T is the leakage per anchor watt at T*."""
    return float((z @ d_dyn / s0 + z @ (d_anchor * c_T)) / (z @ L))


def rules(z, c_T, s0, dyn, anchor, T, k, rng):
    """Position sets by rule; 'best' are the full swaps predicted to raise s* most."""
    m = len(dyn) // 2
    zb, zu, cb, cu = z[:m], z[m:], c_T[:m], c_T[m:]
    per = (zb - zu) * (dyn[m:] - dyn[:m]) / s0 + (anchor[m:] - anchor[:m]) * (zb * cb - zu * cu)
    order = np.argsort(per, kind="stable")
    return {"best": order[:k], "worst": order[::-1][:k], "hot": np.argsort(-np.maximum(T[:m], T[m:]), kind="stable")[:k],
            "random": rng.choice(m, size=k, replace=False)}


def run_unit(r_op, dyn, anchor, curve):
    tile, n = np.arange(len(dyn)), len(dyn)

    def mk_for(an):
        lw = an[:, None] * curve[None, :]
        return lambda s: et.LeakModel(g4.TEMPS_C, lw, tile, n, s)

    b, o, D, z, x, L = dp.boundary(r_op, dyn, mk_for(anchor), T_AMB)
    s0 = b["s_star"]
    c_T = mk_for(np.ones(n))(1.0).tiles(o.T)
    rng = np.random.default_rng(SEED)
    rows, seen = [], set()
    m = n // 2
    for frac in FRACS:
        k = max(1, round(frac * m))
        for rule, pos in rules(z, c_T, s0, dyn, anchor, o.T, k, rng).items():
            key_pos = tuple(sorted(int(p) for p in pos))
            for alpha in ALPHAS:
                if (key_pos, alpha) in seen:
                    continue
                seen.add((key_pos, alpha))
                nd, na = swap(dyn, anchor, np.asarray(pos), alpha)
                pred = predict(z, L, c_T, s0, nd - dyn, na - anchor)
                t0 = time.monotonic()
                row = {"frac": frac, "k": k, "rule": rule, "alpha": alpha, "pred_drop": pred}
                try:
                    nb = dp.rebracket(r_op, nd, mk_for(na), T_AMB, s0)
                except RuntimeError as e:  # a probe near the boundary that Newton and Picard both leave unsettled
                    rows.append({**row, "drop": None, "abs_err": None, "certified": False, "error": str(e)})
                    continue
                drop = 1 - nb["s_star"] / s0
                rows.append({**row, "drop": drop, "abs_err": abs(pred - drop), "certified": dp.certified(nb),
                             "wall_s": round(time.monotonic() - t0, 2)})
    return {"s_star": s0, "certified": dp.certified(b), "peak_T_K": float(o.T.max()), "moves": rows}


def main(argv):
    run, out = argv[0], argv[1]
    units = argv[2:] or UNITS
    _, curve, curve_sha = load_leak_curve(G92E)
    doc = {"t_amb_K": T_AMB, "fracs": FRACS, "alphas": ALPHAS, "seed": SEED, "leak_curve_sha256": curve_sha,
           "stacks": {}}
    for s in STACKS:
        r_mat, _, op_meta = load_operator_verified(f"{run}/op_{s}")
        r_op = runaway.operator(r_mat)
        doc["stacks"][s] = {"operator_sha256": op_meta["R_sha256"], "stack_sha256": op_meta["stack_sha256"], "units": {}}
        for u in units:
            dyn, anchor, _, p_meta = load_power_verified(f"{run}/power/{u}")
            res = run_unit(r_op, dyn, anchor, curve)
            doc["stacks"][s]["units"][u] = {"power_sha256": p_meta["power_sha256"], **res}
            print(s, u, "s*", round(res["s_star"], 3), "moves", len(res["moves"]), flush=True)
    with open(out, "w", encoding="utf-8", newline="\n") as f:
        json.dump(doc, f, indent=1)
        f.write("\n")


if __name__ == "__main__":
    main(sys.argv[1:])
