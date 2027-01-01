"""Post-hoc check of v1 and v2 denominators: `full_certified_bracket` called undecided scales runaway.

Usage: python -B gates/a29_25d_contracts/fold_check.py <v1 result.json> <v2 result.json> <out.json>
"""
from __future__ import annotations

import json
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
from f2fet import _g4 as g4
from f2fet import geom
from f2fet.margin import load_leak_curve
from opentsense.thermal import electrothermal as et

from gates.a29_25d_contracts import contracts_gate as g29
from gates.a29_25d_contracts import diagnose_v2 as dg


def safe(R, dyn, anchor, curve, s, h=1e-3):
    """True with a checked upper solution at or below T_cap (Newton from ambient)."""
    n = len(dyn)
    lk = et.LeakModel(g4.TEMPS_C, anchor[:, None] * curve, np.arange(n), n, s)
    T = np.full(n, g29.T_AMB_K)
    for _ in range(60):
        F = g29.T_AMB_K + R @ (dyn + lk.tiles(T)) + 2 * g29.EPS_OUT - T
        if np.abs(F).max() < g29.EPS_OUT / 2:
            return bool(np.all(g29.T_AMB_K + R @ (dyn + lk.tiles(T)) + g29.EPS_OUT <= T))
        d = (lk.tiles(T + h) - lk.tiles(T - h)) / (2 * h)
        step = np.linalg.solve(np.eye(n) - R * d, F)
        if not np.isfinite(step).all() or step.min() < -1e-3 or (T + step).max() > g29.T_CAP_K:
            return False  # from below, Newton only steps down once no operating point is left
        T = T + step
    return False


def bracket(R, dyn, anchor, curve, guess):
    """(safe scale, runaway scale), both proven; runaway is the ambient chain passing T_cap."""
    lo, hi = guess * 0.98, guess * 1.2
    if not safe(R, dyn, anchor, curve, lo):
        raise RuntimeError("lower end not safe")
    while hi / lo - 1 > 5e-4:
        mid = (lo * hi) ** 0.5
        lo, hi = (mid, hi) if safe(R, dyn, anchor, curve, mid) else (lo, mid)
    for f in (1.001, 1.003, 1.01):
        if dg.runaway(R, dyn, anchor, curve, lo * f, 4000):
            return lo, lo * f
    raise RuntimeError(f"no runaway proof within 1% of {lo}")


def check(job):
    """Corrected bracket and kept margin for one recorded package."""
    old, s_hi, s_c, R, dyn, anchor, tiles = job
    curve = load_leak_curve(geom.G92E)[1]
    lo, hi = bracket(R, dyn, anchor, curve, s_hi)
    g29.MAX_ROUNDS = 100  # the gates stopped at 20
    c_lo, c_hi, rounds = s_c, hi, None
    while c_hi / c_lo - 1 > 5e-3:
        mid = (c_lo * c_hi) ** 0.5
        c = g29.run_composable_contract(R, tiles, dyn, anchor, curve, 4, int(len(tiles[0]) ** 0.5), mid)
        if c["status"] == "certified_safe" and c["full_audit_ok"]:
            c_lo, rounds = mid, c["rounds"]
        else:
            c_hi = mid
    return {"name": old, "kept_100_rounds": c_lo / hi, "rounds": rounds, "recorded_s_hi": s_hi, "s_lo": lo, "s_hi": hi, "recorded_s_hi_too_low_by": hi / s_hi - 1,
            "kept_recorded": s_c / s_hi, "kept": s_c / hi}


class _Stop(Exception):
    """Leaves the v1 package loop once its inputs are captured."""


def v1_inputs():
    """(R, dyn, anchor) of the 20 v1 B1 packages, captured from the registered generator."""
    got, real = [], (g29.full_certified_bracket, g29.contract_max_safe)
    g29.full_certified_bracket = lambda R, d, a, c: got.append((R, d, a)) or {"s_hi": 1.0, "s_star": 1.0}
    g29.contract_max_safe = lambda *a, **k: {"s_contract": 0.0, "local_ok": False, "full_audit_ok": False, "rounds": 0}
    try:
        g29.run_b1_unseen_packages(None)
    finally:
        g29.full_certified_bracket, g29.contract_max_safe = real
    return got[::2]


def main(v1_path, v2_path, out_path):
    """Recompute every kept margin against a proven bracket."""
    t0 = time.perf_counter()
    v1 = json.loads(Path(v1_path).read_text(encoding="utf-8"))["b1_unseen_25d"]
    v2 = json.loads(Path(v2_path).read_text(encoding="utf-8"))["b1_routed_12"]
    jobs = [(o["pkg"], o["full"]["s_hi"], o["contract_4x4"]["s_contract"], *x, np.arange(len(x[1])).reshape(-1, 64)) for o, x in zip(v1, v1_inputs(), strict=True)]
    for o in v2:
        dyn, anchor, *_, R, tiles = dg.package(o["name"])
        jobs.append((o["name"], o["s_full_hi"], o["s_contract_4x4"], R, dyn, anchor, tiles))
    with ProcessPoolExecutor(3) as ex:
        rows = []
        for r in ex.map(check, jobs):
            rows.append(r)
            print(round(time.perf_counter() - t0), json.dumps(r), flush=True)
    out = {"post_hoc": True, "v1_b1": rows[:len(v1)], "v2_b1": rows[len(v1):], "wall_s": time.perf_counter() - t0}
    for k in ("v1_b1", "v2_b1"):
        out[k + "_kept"] = {q: {"median": float(np.median([r[q] for r in out[k]])), "min": min(r[q] for r in out[k])}
                            for q in ("kept_recorded", "kept", "kept_100_rounds")}
        print(k, out[k + "_kept"], "worst denominator error", max(r["recorded_s_hi_too_low_by"] for r in out[k]))
    Path(out_path).write_text(json.dumps(out, indent=1) + "\n", encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main(*sys.argv[1:])
