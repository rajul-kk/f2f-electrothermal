"""G4b dry probe: does the left-Perron ranking separate from the leakage ranking on two tiers? Dry G3 units only.

    python gates/g4b/dry_perron.py OUT_DIR [unit ...]        (default: every G3 v3-tt dry unit)

Per unit and ambient, on G4's n16 operator and G3 power dry v3 (TT) maps, with G4's leakage model:
1. Certified stack bracket s* (G4's `_certified_bracket`); the lowest fixed point T* at s_lo (Newton, or Picard when
   classify falls back; recorded as `picard_it`).
2. z = R^T y, taken as the right Perron vector of R^T diag(D) (y = left Perron vector of M = R diag(D)), and
   P = P_leak(T*). Tile sets of k = 26 (5% of 512): top z, top w = z * P, top P, top T*, top D, and the
   bottom z set (control).
3. Two perturbations per set, s* re-bracketed for each:
   - equal power: delta W added to the dynamic power of every tile in the set. First order:
     ds* = -delta * sum_S z / sum_j z_j L_j(T*), with L the unscaled leakage, so top z maximises the drop;
   - leakage scaling: the set's leakage times 1.1 (G101's perturbation), first order ranked by w.
Writes one json per (unit, ambient) as it goes (A17: done units are skipped) and `summary.json` at the end.
Never reads the G3 v4 test windows.
"""
import json
import os
import sys
import time
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT / "gates" / "g4"))
import dry_loop as g4
from opentsense.thermal import electrothermal as et
from opentsense.thermal import runaway

G3_DIR = ROOT / "gates" / "g3" / "record" / "2026-11-23_power_v3"
OPS = ROOT / "gates" / "g4" / "record" / "2026-11-22_dry_v1" / "operators"
G92E = Path("D:/Work/FYP-search/fyp/opentsense/gates/g92e/record/asap7/result.json")
MESH = "n16"
K = 26                      # 5% of 512 tiles
SCALE = 1.1                 # leakage factor on a set (G101)
POWER_FRAC = 0.01           # equal-power perturbation: 1% of total power at T*, split evenly over the K tiles
RTOL = 1e-5                 # bisection; two brackets closer than 2 * RTOL are a tie
SOURCE = "v3-tt"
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


def main(out, units):
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    manifest_sha, _, _, dry_units = g4.G3_POWER_SOURCES[SOURCE]
    bad = [u for u in units if u not in dry_units]
    if bad:
        raise ValueError(f"not G3 {SOURCE} dry units: {bad}")
    pins = g4.G4_DRY_V1_OPERATOR_PINS[MESH]
    r_mat, _, op_rec = g4.load_verified_operator(OPS, MESH, expected_stack_sha=pins["stack_sha256"],
                                                 expected_r_sha=pins["R_sha256"])
    r_op = runaway.operator(r_mat)
    if r_op.min() < 0:
        raise ValueError(f"operator has negative entries: R.min() = {r_op.min():g}")
    curve, _, g92e_sha = g4.load_g92e_rvt_curve(G92E)
    settings = {"source": SOURCE, "power_manifest_sha256": manifest_sha, "R_sha256": op_rec["R_sha256"],
                "g92e_result_sha256": g92e_sha, "K": K, "scale": SCALE, "power_frac": POWER_FRAC, "rtol": RTOL}
    res = {**settings, "tie": 2 * RTOL, "R_min": float(r_op.min()), "units": {}}
    for u in units:
        dyn, anchor, meta = g4.load_g3_unit_power(G3_DIR, u, expected_manifest_sha=manifest_sha)
        for amb, t_amb in g4.AMBIENTS_K.items():
            f = out / f"{u.replace('/', '_')}_{amb}.json"
            if not f.exists():
                t0 = time.perf_counter()
                r = unit(r_op, dyn, anchor, curve, t_amb)
                r.update(unit=u, ambient=amb, maps_sha256=meta["maps_sha256"], settings=settings,
                         wall_s=round(time.perf_counter() - t0, 1))
                tmp = f.with_suffix(".tmp")
                tmp.write_text(json.dumps(r, indent=1, allow_nan=False), encoding="utf-8", newline="\n")
                os.replace(tmp, f)
                print(u, amb, f"{r['wall_s']} s", {k: round(v["power"]["drop"], 5) for k, v in r["sets"].items()},
                      flush=True)
            r = json.loads(f.read_text(encoding="utf-8"))
            if r.get("settings") != settings or r.get("maps_sha256") != meta["maps_sha256"]:
                raise ValueError(f"{f.name}: made with other settings or maps; use a new OUT_DIR (A14)")
            res["units"][f"{u}|{amb}"] = r
    res["complete"] = sorted(units) == sorted(dry_units)   # a subset run is marked, never mistaken for the full set
    tmp = out / "summary.json.tmp"
    tmp.write_text(json.dumps(res, indent=1, allow_nan=False), encoding="utf-8", newline="\n")
    os.replace(tmp, out / "summary.json")
    print("wrote", out / "summary.json", flush=True)


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2:] or list(g4.G3_POWER_SOURCES[SOURCE][3]))
