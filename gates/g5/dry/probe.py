"""G5 free probe (dry, no bars): is the folded stack's sensor signal larger than a sensor's error, and do the
right-Perron peak and the temperature peak sit on different tiles? G3 power v3 (TT) dry units only.

    python -B gates/g5/dry/probe.py OUT.json

On G4's n16 operator with G4's leakage model (G92e TT RVT curve), 300 K ambient, per dry unit:
- T at s = 1 (the nominal operating point), per-tier peak rise and spread;
- x = right Perron vector of R diag(D) at that point; its peak tile vs the peak-T tile;
- the certified boundary s*, and T(s) at fractions of s*: the rise since s = 1 at the x-peak and T-peak tiles.
Across units: the between-window std of T per tile (what a field model has to learn). Never reads G3 v4.
"""
import json
import sys
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "gates" / "g4"))
import dry_loop as g4
from opentsense.thermal import electrothermal as et
from opentsense.thermal import runaway

G3_DIR = ROOT / "gates" / "g3" / "record" / "2026-11-23_power_v3"
OPS = ROOT / "gates" / "g4" / "record" / "2026-11-22_dry_v1" / "operators"
G92E = Path("D:/Work/FYP-search/fyp/opentsense/gates/g92e/record/asap7/result.json")
T_AMB = g4.AMBIENTS_K["nominal"]
FRACS = (0.1, 0.3, 0.5, 0.7, 0.9, 0.95, 0.99)
MAX_IT, T_CAP = 400, 1000.0


def solve(r_op, dyn, lk):
    o = runaway.classify(r_op, dyn, lk, T_AMB, max_it=MAX_IT, T_cap=T_CAP)
    if o.status != "converged":
        raise RuntimeError(f"fixed point is {o.status}")
    return o.T


def unit(r_op, dyn, anchor, curve):
    n = len(dyn)
    leak_w = anchor[:, None] * curve[None, :]

    def mk(s):
        return et.LeakModel(g4.TEMPS_C, leak_w, np.arange(n), n, s)

    T1 = solve(r_op, dyn, mk(1.0))
    _, D = et.rho(r_op, mk(1.0), T1)
    x = et.perron(r_op * D[None, :])[2]
    b = g4._certified_bracket(r_op, dyn, mk, T_AMB, lo=1e-2, hi=1e6, rtol=1e-5, max_it=MAX_IT, t_cap=T_CAP)
    ix, it = int(np.argmax(x)), int(np.argmax(T1))
    sweep = []
    for f in FRACS:
        T = solve(r_op, dyn, mk(f * b["s_lo"]))
        sweep.append({"frac": f, "rise_x_K": float(T[ix] - T1[ix]), "rise_T_K": float(T[it] - T1[it]),
                      "max_rise_K": float((T - T1).max()), "argmax_rise": int(np.argmax(T - T1))})
    h = n // 2
    tiers = {name: T1[sl] - T_AMB for name, sl in (("bottom", slice(0, h)), ("upper", slice(h, n)))}
    return T1, {
        "s_star": b["s_star"], "s_lo": b["s_lo"],
        "tier_peak_rise_K": {k: float(v.max()) for k, v in tiers.items()},
        "tier_spread_K": {k: float(v.max() - v.min()) for k, v in tiers.items()},
        "peak_x_tile": ix, "peak_T_tile": it, "x_ratio_xpeak_over_Tpeak": float(x[ix] / x[it]),
        "T_xpeak_minus_Tpeak_K": float(T1[ix] - T1[it]),
        "x_tier_ratio": float(x[h:].mean() / x[:h].mean()), "sweep": sweep,
    }


def main(out):
    t0 = time.perf_counter()
    sha, _, _, units = g4.G3_POWER_SOURCES["v3-tt"]
    pins = g4.G4_DRY_V1_OPERATOR_PINS["n16"]
    r_mat, _, _ = g4.load_verified_operator(OPS, "n16", expected_stack_sha=pins["stack_sha256"],
                                            expected_r_sha=pins["R_sha256"])
    r_op = runaway.operator(r_mat)
    curve, _, _ = g4.load_g92e_rvt_curve(G92E)
    res, fields = {"ambient_K": T_AMB, "units": {}}, []
    for u in units:
        dyn, anchor, _ = g4.load_g3_unit_power(G3_DIR, u, expected_manifest_sha=sha)
        T1, r = unit(r_op, dyn, anchor, curve)
        res["units"][u] = r
        if u != "default":
            fields.append(T1)
        print(u, json.dumps({k: r[k] for k in ("s_star", "tier_peak_rise_K", "peak_x_tile", "peak_T_tile")}),
              flush=True)
    F = np.array(fields)
    sd = F.std(0, ddof=1)
    h = F.shape[1] // 2
    res["between_window_std_K"] = {"bottom_max": float(sd[:h].max()), "bottom_median": float(np.median(sd[:h])),
                                   "upper_max": float(sd[h:].max()), "upper_median": float(np.median(sd[h:]))}
    res["wall_s"] = time.perf_counter() - t0
    Path(out).write_text(json.dumps(res, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main(sys.argv[1])
