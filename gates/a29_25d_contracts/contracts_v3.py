"""Registered gate a29_25d_contracts v3: contracts on a converged mesh, proven limits and sound baselines.

Usage: python -B gates/a29_25d_contracts/contracts_v3.py <dry|gate> <out.json>
"""
from __future__ import annotations

import json
import subprocess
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
from gates.a29_25d_contracts import contracts_validate_v2 as v2
from gates.a29_25d_contracts import diagnose_v2 as dg

MESH, CCX_MESH = (4, 1), (4, 2)  # (lateral, vertical) cells per tile and layer
MAX_ROUNDS, SLACK_K, RTOL, SEED_B4 = 100, 1e-3, 2e-3, 3301
IBEX, TPU = "gates/m3d/runs/dry_v2/power/", "gates/rq1/runs/tpu_prog_v2/power/"
SOUND = ("contract_1x1", "single_4x4", "single_full", "per_chiplet_4x4")


def packages(mode):
    """(name, shape, gap in tiles, lid mm, [(map, W)] per chiplet); dry repeats two v2 packages."""
    if mode == "dry":
        a, b = (TPU + "W1", 18.0), (IBEX + "default", 14.0)
        return [("dry_mix", "2x2", 2, 0.5, [a, b, b, a]), ("dry_tpu", "2x2", 4, 2.0, [a] * 4)]
    t2, t3 = (TPU + "W2", 20.0), (TPU + "W3", 20.0)
    c1, i3, hot = ((IBEX + m, 12.0) for m in ("crc32__w001", "idle__w003", "default"))
    kinds = (("2x2_mix", "2x2", [t2, c1, i3, t3]), ("2x2_tpu", "2x2", [t2, t3, t3, t2]), ("1x4_mix", "1x4", [hot, t2, t3, i3]))
    return [(f"{n}_g{g / 2:g}_lid{lid:g}", shape, g, lid, chips)
            for n, shape, chips in kinds for g in (3, 5) for lid in (0.75, 1.5)]


def load(pkg):
    """(grid, boxes, chiplet tiles, dyn, leakage anchor) of a package."""
    _, shape, gap, _, chips = pkg
    grid, boxes = dg.boxes_for(shape, gap)
    dyn, anchor = (np.concatenate(x) for x in zip(*(g29._load_routed_tile_map(*c) for c in chips)))
    return grid, boxes, np.arange(len(dyn)).reshape(len(chips), -1), dyn, anchor


class Pkg:
    """Tile response matrix, powers and the leakage curve, with solves that return only checked bounds."""

    def __init__(self, R, tiles, dyn, anchor, curve):
        self.R, self.tiles, self.dyn, self.anchor, self.curve = R, tiles, dyn, anchor, curve
        self.rounds_total = 0

    def leak(self, s, t):
        """Leakage model at scale s on tiles t."""
        return et.LeakModel(g4.TEMPS_C, self.anchor[t][:, None] * self.curve, np.arange(len(t)), len(t), s)

    def upper(self, s, t, base, start=None, h=1e-3):
        """(U, P(U)) with base + R P(U) + EPS_OUT <= U <= T_CAP on tiles t, or None: Newton from `base` (or `start`, a
        bound for a lower base), then plain fixed-point steps, since Newton can cycle at the leakage table's kinks."""
        R, lk = self.R[np.ix_(t, t)], self.leak(s, t)

        def rhs(T):
            return base + R @ (self.dyn[t] + lk.tiles(T)) + 2 * g29.EPS_OUT

        for newton, its in ((True, 25), (False, 400)):
            T = (base if start is None else start).copy()
            for _ in range(its):
                F = rhs(T) - T
                if np.abs(F).max() < g29.EPS_OUT / 2:
                    P = self.dyn[t] + lk.tiles(T)
                    return (T, P) if np.all(base + R @ P + g29.EPS_OUT <= T) else None
                d = (lk.tiles(T + h) - lk.tiles(T - h)) / (2 * h) if newton else 0
                T = T + (np.linalg.solve(np.eye(len(t)) - R * d, F) if newton else F)
                if not np.isfinite(T).all() or T.max() > g29.T_CAP_K or T.min() < g29.T_AMB_K:
                    break
        return None

    def runaway(self, s, max_it=4000):
        """True when the ambient chain, rounded down, passes T_CAP: no operating point below it."""
        t = np.arange(len(self.dyn))
        lk, T = self.leak(s, t), np.full(len(t), g29.T_AMB_K)
        for _ in range(max_it):
            T = g29.T_AMB_K - g29.EPS_OUT + self.R @ (self.dyn + lk.tiles(T))
            if T.max() > g29.T_CAP_K:
                return True
        return False

    def bracket(self):
        """(safe, runaway) scales within 1%, both checked; raises if either proof is missing."""
        t = np.arange(len(self.dyn))
        lo = bisect(lambda s: self.upper(s, t, np.full(len(t), g29.T_AMB_K)) is not None, 1e-3, 1e3, 5e-4)
        for f in (1.001, 1.003, 1.01):
            if lo and self.runaway(lo * f):
                return lo, lo * f
        raise RuntimeError(f"no two-sided proof near {lo}")

    def coupling(self, zn):
        """Worst-tile response of chiplet v to each zone of chiplet u (zn None: every tile its own zone), and the zones."""
        c = dg.CH if self.tiles.shape[1] == dg.CH**2 else round(self.tiles.shape[1] ** 0.5)
        n = zn or c
        zone = np.kron(np.arange(n * n).reshape(n, n), np.ones((c // n, c // n), int)).ravel()
        return {(v, u): np.stack([self.R[np.ix_(tv, tu[zone == z])].max(axis=1) for z in range(n * n)], 1)
                for v, tv in enumerate(self.tiles) for u, tu in enumerate(self.tiles) if u != v}, zone

    def contract(self, s, C, zone):
        """(U on all tiles, rounds) once every vendor's zone totals close the neighbour heating they assumed, else None."""
        V, dT, got = len(self.tiles), np.zeros(self.tiles.shape), [(None, None)] * len(self.tiles)
        for rounds in range(1, MAX_ROUNDS + 1):
            self.rounds_total += 1
            got = [self.upper(s, t, g29.T_AMB_K + dT[v], got[v][0]) for v, t in enumerate(self.tiles)]
            if any(g is None for g in got):
                return None
            z = [np.bincount(zone, P) for _, P in got]
            need = np.array([sum(C[v, u] @ z[u] for u in range(V) if u != v) for v in range(V)])
            if np.all(need <= dT):
                return np.concatenate([U for U, _ in got]), rounds
            dT = np.maximum(dT, need) + SLACK_K
        return None

    def static(self, s, C, zone, per_chiplet):
        """True when temperature limits (one shared, or one per chiplet) exist that every chiplet obeys with neighbours at theirs."""
        V, lim = len(self.tiles), np.full(len(self.tiles), g29.T_AMB_K)
        for _ in range(MAX_ROUNDS):
            z = [np.bincount(zone, self.dyn[t] + self.leak(s, t).tiles(np.full(len(t), lim[u]))) for u, t in enumerate(self.tiles)]
            got = [self.upper(s, t, g29.T_AMB_K + sum(C[v, u] @ z[u] for u in range(V) if u != v)) for v, t in enumerate(self.tiles)]
            if any(g is None for g in got):
                return False
            peak = np.array([U.max() for U, _ in got])
            if np.all(peak <= lim):
                return True
            lim = np.maximum(lim, peak if per_chiplet else peak.max()) + SLACK_K
        return False

    def audit(self, U, s):
        """Full-package check of a composed bound."""
        P = self.dyn + self.leak(s, np.arange(len(U))).tiles(U)
        return bool(U.max() <= g29.T_CAP_K and np.all(g29.T_AMB_K + self.R @ P + g29.EPS_OUT <= U))


def bisect(ok, lo, hi, rtol):
    """Largest scale found with ok true; 0 when ok(lo) fails."""
    if not ok(lo):
        return 0.0
    while hi / lo - 1 > rtol:
        mid = (lo * hi) ** 0.5
        lo, hi = (mid, hi) if ok(mid) else (lo, mid)
    return lo


def b1(pkg, fem):
    """Kept margin of the 4x4 contract and of every sound baseline on one package, plus its B3 row when `fem`."""
    t0, (grid, boxes, tiles, dyn, anchor) = time.perf_counter(), load(pkg)
    p = Pkg(dg.fvm_R(grid, boxes, pkg[3], *MESH), tiles, dyn, anchor, load_leak_curve(geom.G92E)[1])
    t_R, (lo, hi) = time.perf_counter() - t0, p.bracket()
    row = {"name": pkg[0], "s_lo": lo, "s_hi": hi}
    for key, zn in (("4x4", 4), ("1x1", 1), ("full", None)):
        C, zone = p.coupling(zn)
        if zn:
            p.rounds_total = 0
            s = bisect(lambda x, c=C, z=zone: p.contract(x, c, z) is not None, 1e-3, hi, RTOL)
            total = p.rounds_total
            U, rounds = p.contract(s, C, zone) if s else (np.full(len(dyn), np.inf), 0)
            row[f"contract_{key}"] = {"s": s, "kept": s / hi, "rounds": rounds, "rounds_total": total, "audit_ok": p.audit(U, s), "peak_U_K": U.max()}
        if zn != 1:
            for kind, per in (("single", False), ("per_chiplet", True)):
                s = bisect(lambda x, c=C, z=zone, q=per: p.static(x, c, z, q), 1e-3, hi, RTOL)
                row[f"{kind}_{key}"] = {"s": s, "kept": s / hi}
            if fem and key == "4x4":
                row["b3"] = b3(pkg[0], p, row["contract_4x4"]["s"], C, zone, grid, boxes, pkg[3])
    return row | {"R_s": t_R, "wall_s": time.perf_counter() - t0}


def b2(pkg):
    """ngspice on the unrefined network of one package, at that network's own contract scale."""
    grid, boxes, tiles, dyn, anchor = load(pkg)
    curve = load_leak_curve(geom.G92E)[1]
    p = Pkg(g29.build_25d_package(grid, dg.TILE_M, boxes, pkg[3], dg.HTC_TOP)[0], tiles, dyn, anchor, curve)
    C, zone = p.coupling(4)
    s = bisect(lambda x: p.contract(x, C, zone) is not None, 1e-3, 1e3, RTOL)
    T = v2.solve_py_eq(p.R, dyn, anchor, curve, s)
    net = v2.build_25d_network(grid, dg.TILE_M, boxes, pkg[3], dg.HTC_TOP)
    return {"name": pkg[0], "s": s, **v2.run_ngspice_validation(net, dyn, anchor, curve, s, T, p.contract(s, C, zone)[0])}


def b3(name, p, s, C, zone, grid, boxes, lid_mm):
    """CalculiX on a finer mesh against the gate's own operating point, at the contract scale and equal tile powers."""
    U = p.contract(s, C, zone)[0]
    T, P = p.upper(s, np.arange(len(U)), np.full(len(U), g29.T_AMB_K))
    X = dg.ccx_T(grid, boxes, lid_mm, *CCX_MESH, P)
    a, b = T.max() - g29.T_AMB_K, X.max() - g29.T_AMB_K
    return {"name": name, "s": s, "fvm_peak_rise_K": a, "ccx_peak_rise_K": b, "rel_diff": abs(a - b) / a,
            "tiles_above_U": int((X > U).sum()), "max_ccx_minus_U_K": (X - U).max()}


def b4(seed):
    """v2's k(T) study on new power maps, with the 100-round cap."""
    g29.MAX_ROUNDS = MAX_ROUNDS
    return v2.run_b4_nonlinear_kt(load_leak_curve(geom.G92E)[1], seed)


def evaluate(d):
    """Registered bars on the recorded rows."""
    def med(xs):
        return float(np.median(xs))
    kept, rivals = [r["contract_4x4"]["kept"] for r in d["b1"]], {k: med([r[k]["kept"] for r in d["b1"]]) for k in SOUND}
    unsafe = sum(not r["contract_4x4"]["audit_ok"] or r["contract_4x4"]["s"] > r["s_hi"] for r in d["b1"])
    kt = [r["kept_vs_s_kt_hi"] for r in d["b4"]]
    bars = {
        "b1": len(kept) == 12 and unsafe == 0 and med(kept) >= 0.85 and min(kept) >= 0.75 and med(kept) > max(rivals.values()),
        "b2": len(d["b2"]) == 4 and all(r["converged"] and r["max_abs_diff_vs_py_K"] <= 0.05 and r["tile_violations_vs_U_contract"] == 0
                                        for r in d["b2"]),
        "b3": len(d["b3"]) == 2 and all(r["rel_diff"] <= 0.05 for r in d["b3"]),
        "b4": len(kt) == 4 and not any(r["unsafe"] for r in d["b4"]) and med(kt) >= 0.80 and min(kt) >= 0.70}
    return {"b1_median": med(kept), "b1_min": min(kept), "b1_unsafe": unsafe, "b1_rival_medians": rivals,
            "b1_per_chiplet_full_median": med([r["per_chiplet_full"]["kept"] for r in d["b1"]]),
            "b3_max_rel_diff": max(r["rel_diff"] for r in d["b3"]), "b4_median": med(kt), "b4_min": min(kt),
            "bars": bars, "verdict": "PASS" if all(bars.values()) else "FAIL"}


def main(mode, out_path):
    """Run every study in parallel and write the record."""
    if mode not in ("dry", "gate"):
        raise SystemExit(__doc__)
    subprocess.run(["wsl", "ngspice", "--version"], capture_output=True, check=True)  # a missing tool is INVALID, not FAIL
    t0, pk = time.perf_counter(), packages(mode)
    ends = (pk[0], pk[-1])  # B3 packages: the gate's first (2x2) and last (1x4)
    with ProcessPoolExecutor(4) as ex:
        futs = {"b1": [ex.submit(b1, p, p in ends) for p in pk],
                "b2": [ex.submit(b2, p) for p in pk[:4]], "b4": [ex.submit(b4, SEED_B4)] if mode == "gate" else []}
        doc = {"mode": mode, "mesh": MESH, "ccx_mesh": CCX_MESH}
        for k, fs in futs.items():
            doc[k] = []
            for f in fs:
                r = f.result()
                doc[k] += r if isinstance(r, list) else [r]
                print(round(time.perf_counter() - t0), k, json.dumps(r, default=float), flush=True)
    doc["b3"] = [r.pop("b3") for r in doc["b1"] if "b3" in r]
    if mode == "gate":
        doc["evaluation"] = evaluate(doc)
        print(json.dumps(doc["evaluation"], indent=1))
    doc |= {"wall_s": time.perf_counter() - t0, "complete": True}
    Path(out_path).parent.mkdir(parents=True, exist_ok=True)
    Path(out_path).write_text(json.dumps(doc, indent=1, default=float, allow_nan=False) + "\n", encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main(*sys.argv[1:])
