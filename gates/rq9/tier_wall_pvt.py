"""Certified tier wall of two folded M3D designs against process leakage and cooling (dry, no bar).

Same fold, stacks and certificate as split.py and cooling_bs.py. The operator is exact but solved on one quarter of the
mirror-symmetric stack (four parity sectors), which turns hours per operator into minutes.
Usage: python -B gates/rq9/tier_wall_pvt.py <work dir> <out.json>
"""
import sys
import time
from pathlib import Path

import numpy as np
import scipy.sparse as sp

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "gates/rq9"), str(ROOT / "dry/c7")]
import cooling_bs
import ntier
import split
from f2fet import _g4 as g4
from f2fet import _g4b as dp
from f2fet import network as nw
from f2fet.margin import load_leak_curve, load_power_verified
from f2fet.stack_power import build_m3d_stack
from opentsense.stack import model
from opentsense.thermal import electrothermal as et
from opentsense.thermal import runaway

TIERS = (2, 3, 4, 5, 6)
CORNERS = {"SS": 0.35, "TT": 1.0, "FF": 4.5}     # assumed leakage multipliers on the TT power maps
# mode: (backside build, bottom sink's htc as a share of the top cooler's)
COOLING = {"frontside": (False, 0.0), "backside_power": (True, 0.0), "dual_10pct": (False, 0.1), "dual_full": (False, 1.0)}
DESIGNS = {
    "ibex": (split.SIDE_UM, {u: f"gates/m3d/runs/dry_v2/power/{u}" for u in ("default", "crc32__w000")}),
    "tpu": (64.8, {u: f"gates/rq1/runs/tpu_prog_v2/power/{u}" for u in ("W1", "W3")}),
}


def fold_geometry(base_um, n):
    """(die side, lid in die widths) at held power density, split.py's rule for any two-tier die side."""
    side = round(base_um * (2 / n) ** 0.5 / 16, 3) * 16
    return side, round(split.LID_WIDTHS * base_um / side)


def operator(stack, names, bottom_share=0.0):
    """ntier.tile_operator's R from four quarter-size solves; bottom_share adds a sink on the stack's bottom face."""
    net = nw.Network(stack)
    ny, nx = net.ny, net.nx
    n_grid = net.sink_nodes[-1] + 1
    A = net.matrix().tocsr()
    mid = A[n_grid:, n_grid:].diagonal()           # interface nodes touch only grid nodes, so they eliminate exactly
    up = A[:n_grid, n_grid:]
    A = (A[:n_grid, :n_grid] - up @ sp.diags(1 / mid) @ up.T).tocsr()
    if bottom_share:
        extra = np.zeros(n_grid)
        extra[:ny * nx] = bottom_share * net.g_sink
        A = A + sp.diags(extra)
    idx = np.arange(n_grid).reshape(-1, ny, nx)
    for mirror in (idx[:, ::-1, :].ravel(), idx[:, :, ::-1].ravel()):
        if abs(A[mirror][:, mirror] - A).max() > 1e-9 * abs(A).max():
            raise ValueError("stack is not mirror-symmetric")
    quarter = idx[:, :ny // 2, :nx // 2]
    cols = np.arange(quarter.size)
    t = split.tiles(net, names)
    R = np.zeros((len(t), len(t)))
    for sy in (1, -1):
        for sx in (1, -1):
            images = ((idx, 1), (idx[:, ::-1, :], sy), (idx[:, :, ::-1], sx), (idx[:, ::-1, ::-1], sy * sx))
            P = sp.csr_matrix((np.repeat([0.5 * s for _, s in images], quarter.size),
                               (np.concatenate([m[:, :ny // 2, :nx // 2].ravel() for m, _ in images]), np.tile(cols, 4))),
                              shape=(n_grid, quarter.size))
            Pt = P[t]
            used = np.unique(Pt.indices)
            rhs = np.zeros((quarter.size, len(used)))
            rhs[used, np.arange(len(used))] = 1.0
            X = nw.factor((P.T @ A @ P).tocsc()).solve(rhs)[used]
            R += Pt[:, used] @ (Pt[:, used] @ X.T).T
    return R


def margins(r_op, dyn, anchor, curve, t_amb):
    """Certified TT bracket; a uniform leakage multiplier m divides it by m exactly, since s and m enter as s * m."""
    n = len(dyn)
    b = g4._certified_bracket(
        r_op, dyn, lambda s: et.LeakModel(g4.TEMPS_C, anchor[:, None] * curve[None, :], np.arange(n), n, s), t_amb,
        lo=1e-3, hi=1e6, rtol=ntier.RTOL, max_it=dp.MAX_IT, t_cap=dp.T_CAP)
    return {"certified": dp.certified(b),
            "corners": {c: {"s_lo": b["s_lo"] / m, "s_hi": b["s_hi"] / m} for c, m in CORNERS.items()}}


def wall(by_tier):
    """Last tier count certified safe at nominal leakage (s_lo >= 1) and first certified runaway (s_hi < 1)."""
    safe = [n for n, b in by_tier.items() if b["s_lo"] >= 1]
    gone = [n for n, b in by_tier.items() if b["s_hi"] < 1]
    return {"last_safe": max(safe, default=None), "first_runaway": min(gone, default=None)}


def walls(rows):
    """Wall per design, cooling, unit, ambient and corner from the per-case rows."""
    by = {}
    for r in rows:
        for key, m in r["margins"].items():
            for corner, b in m["corners"].items():
                by.setdefault(f"{r['design']}/{r['cooling']}/{key}/{corner}", {})[r["tiers"]] = b
    return {k: wall(v) for k, v in by.items()}


def main(work, out):
    t0 = time.perf_counter()
    _, curve, curve_sha = load_leak_curve(ntier.G92E)
    doc = {"rtol": ntier.RTOL, "leak_curve_sha256": curve_sha, "corner_leakage": CORNERS,
           "cooling": {k: {"backside_build": b, "bottom_htc_share": s} for k, (b, s) in COOLING.items()}, "rows": []}
    for n in TIERS:
        for design, (base_um, units) in DESIGNS.items():
            side, lid = fold_geometry(base_um, n)
            folder = Path(work) / f"{design}_n{n}"
            meta = build_m3d_stack(folder, n=16, die_side_um=side, lid_widths=lid)
            front = ntier.ntier(model.load(str(folder / "stack.yaml")), n)
            powers = {u: load_power_verified(ROOT / p) for u, p in units.items()}
            for cooling, (backside, share) in COOLING.items():
                t1 = time.perf_counter()
                stack = cooling_bs.backside(front, 50, 71) if backside else front
                r_op = runaway.operator(operator(stack, ntier.dies(n), share))
                row = {"tiers": n, "design": design, "cooling": cooling, "die_side_um": side, "lid_widths": lid,
                       "stack_sha256": meta["stack_sha256"], "margins": {}, "power": {}}
                for u, (dyn2, an2, _, p_meta) in powers.items():
                    dyn, an = split.folded(dyn2, n), split.folded(an2, n)
                    row["power"][u] = {"dyn_W": float(dyn.sum()), "leak_25C_W": float(an.sum()),
                                       "sha256": p_meta["power_sha256"]}
                    for t_amb in ntier.T_AMBS:
                        row["margins"][f"{u}@{t_amb:g}K"] = margins(r_op, dyn, an, curve, t_amb)
                row["wall_s"] = round(time.perf_counter() - t1, 1)
                doc["rows"].append(row)
                print(n, design, cooling, {k: round(m["corners"]["TT"]["s_lo"], 4) for k, m in row["margins"].items()},
                      row["wall_s"], flush=True)
                split._write(out, doc)
    doc["walls"] = walls(doc["rows"])
    doc["all_certified"] = all(m["certified"] for r in doc["rows"] for m in r["margins"].values())
    doc["wall_s"] = round(time.perf_counter() - t0, 1)
    doc["complete"] = True
    split._write(out, doc)


if __name__ == "__main__":
    main(*sys.argv[1:3])
