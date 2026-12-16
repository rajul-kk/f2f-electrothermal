"""G4b left-Perron probe, from gates/g4b/dry_perron.py (full file in git history: docs/frozen-code.md)."""
import numpy as np
from . import _g4 as g4
from opentsense.thermal import electrothermal as et
from opentsense.thermal import runaway

K = 26                      # 5% of 512 tiles
SCALE = 1.1                 # leakage factor on a set (G101)
POWER_FRAC = 0.01           # equal-power perturbation: 1% of total power at T*, split evenly over the K tiles
RTOL = 1e-5                 # bisection; two brackets closer than 2 * RTOL are a tie
MAX_IT, T_CAP = 400, 1000.0


def boundary(r_op, dyn, mk, t_amb):
    """Certified stack bracket and, at s_lo, T*, D, z, x and the unscaled leakage L(T*)."""
    b = g4._certified_bracket(r_op, dyn, mk, t_amb, lo=1e-2, hi=1e6, rtol=RTOL, max_it=MAX_IT, t_cap=T_CAP)
    lk = mk(b["s_lo"])
    o = runaway.classify(r_op, dyn, lk, t_amb, max_it=MAX_IT, T_cap=T_CAP)
    if o.status != "converged":
        raise RuntimeError(f"fixed point at s_lo is {o.status}")
    _, D = et.rho(r_op, lk, o.T)
    if D.min() < 0:   # the Perron argument needs M = R diag(D) >= 0
        raise RuntimeError(f"negative leakage slope at s_lo: D.min() = {D.min():g}")
    zr = et.perron(r_op.T * D[None, :])
    xr = et.perron(r_op * D[None, :])
    if zr is None or xr is None:
        raise RuntimeError("Perron bracket did not close")
    return b, o, D, zr[2], xr[2], mk(1.0).tiles(o.T)


def top(v):
    return np.argsort(-v, kind="stable")[:K]


def rebracket(r_op, dyn, mk, t_amb, s_star):
    return g4._certified_bracket(r_op, dyn, mk, t_amb, lo=0.5 * s_star, hi=1.5 * s_star, rtol=RTOL,
                                 max_it=MAX_IT, t_cap=T_CAP)


def unit(r_op, dyn, anchor, curve, t_amb):
    n = len(dyn)
    tile = np.arange(n)
    leak_w = anchor[:, None] * curve[None, :]

    def mk(s, f=None):
        return et.LeakModel(g4.TEMPS_C, leak_w if f is None else leak_w * f[:, None], tile, n, s)

    b, o, D, z, x, L = boundary(r_op, dyn, mk, t_amb)
    T = o.T
    s0 = b["s_star"]
    P = b["s_lo"] * L                                  # leakage at the boundary
    w = z * P
    sets = {"z": top(z), "w": top(w), "leak": top(P), "hot": top(T), "slope": top(D),
            "zlow": top(-z)}   # can-fail control: must lose to leak under equal power
    total = float((dyn + P).sum())
    delta = POWER_FRAC * total / K
    zl = float(z @ L)
    out = {"T_amb_K": t_amb, "base": b, "picard_it": int(o.picard_it), "D_min": float(D.min()),
           "peak_T_K": float(T.max()), "delta_W": delta, "total_power_W": total,
           "peak_T_tile": int(np.argmax(T)), "peak_x_tile": int(np.argmax(x)),
           "z_tier_ratio": float(z[n // 2:].mean() / z[:n // 2].mean()), "sets": {}}
    for name, S in sets.items():
        inS = np.isin(tile, S)
        f_set = np.where(inS, SCALE, 1.0)
        bp = rebracket(r_op, dyn + delta * inS, mk, t_amb, s0)
        bl = rebracket(r_op, dyn, lambda s, f=f_set: mk(s, f), t_amb, s0)
        phi_w = float(w[S].sum() / w.sum())
        out["sets"][name] = {
            "tiles": [int(j) for j in S],
            "bottom_share": float(np.mean(S < n // 2)),
            "overlap": {m: len(set(S) & set(sets[m])) for m in sets},
            "power": {"s_star": bp["s_star"], "drop": 1 - bp["s_star"] / s0,
                      "pred": float(delta * z[S].sum() / zl / s0), "certified": certified(bp)},
            "leak": {"s_star": bl["s_star"], "drop": 1 - bl["s_star"] / s0,
                     "pred": float(1 - 1 / (1 + (SCALE - 1) * phi_w)), "certified": certified(bl)},
        }
    return out


def certified(b):
    return bool(b["s_lo_upper_solution_certified"] and b["s_hi_tarski_runaway_certified"]
                and b["not_converged_probes"] == 0)
