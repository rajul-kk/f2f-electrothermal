"""Stage-1 N-tier stepped-pyramid vs full-rectangle 3D FV tier-wall comparison (2 to 5 tiers, 358.15 K).

Tests whether stepping upper tiers inward (with structural silicon spacers beside them) shifts the N-tier runaway
wall compared to identical full-footprint rectangles at equal total power.
Usage: python -B gates/theory_ext/stepped_tier_wall.py <out.json>
"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

import numpy as np
import scipy.sparse as sp
import scipy.sparse.linalg as sla
from f2fet import _g4 as g4
from f2fet import _g4b as dp
from f2fet import default_opentsense_root
from f2fet.margin import load_leak_curve
from opentsense.thermal import electrothermal as et
from opentsense.thermal import runaway

G92E = str(default_opentsense_root() / "gates/g92e/record/asap7/result.json")


def build_ntier_stepped_R(n_tiers: int, stepped: bool, nx: int = 12, die_mm: float = 4.0, htc: float = 12000.0):
    """Build N-tier M3D stack (2 planes/tier: Si + ILD) with optional stepped-pyramid upper tiers + Si spacers."""
    L = die_mm * 1e-3
    dx = L / nx
    area = dx * dx
    n_xy = nx * nx
    n_planes = 2 * n_tiers - 1  # Si0, ILD0, Si1, ILD1, ..., Si_{N-1} (heatsink on top Si_{N-1})
    idx = np.arange(n_planes * n_xy).reshape(n_planes, nx, nx)
    ths, k_maps, masks = [], [], []
    for t in range(n_tiers):
        # Stepped pyramid: each higher tier shrinks its active footprint by 1 ring (with Si spacer k=130 around it)
        m = np.zeros((nx, nx), dtype=bool)
        pad = t if stepped else 0
        m[pad : nx - pad, pad : nx - pad] = True
        masks.append(m)
        ths.append(20e-6 if t > 0 else 50e-6)
        k_maps.append(np.full((nx, nx), 130.0))
        if t + 1 < n_tiers:
            ths.append(2e-6)
            # Outside the upper tier's active footprint, a stepped stack exposes a direct silicon spacer (k=130) instead of oxide!
            m_next = np.zeros((nx, nx), dtype=bool)
            p2 = (t + 1) if stepped else 0
            m_next[p2 : nx - p2, p2 : nx - p2] = True
            k_maps.append(np.where(m_next, 1.4, 130.0))

    rows, cols, vals = [], [], []

    def add_edge(i, j, g):
        i, j = i.ravel(), j.ravel()
        gv = np.broadcast_to(np.asarray(g).ravel(), i.shape)
        rows.extend([i, j, i, j]); cols.extend([j, i, i, j]); vals.extend([-gv, -gv, gv, gv])

    for p in range(n_planes):
        kp, th = k_maps[p], ths[p]
        kx = 2.0 * kp[:, :-1] * kp[:, 1:] / (kp[:, :-1] + kp[:, 1:])
        ky = 2.0 * kp[:-1, :] * kp[1:, :] / (kp[:-1, :] + kp[1:, :])
        add_edge(idx[p, :, :-1], idx[p, :, 1:], kx * th)
        add_edge(idx[p, :-1, :], idx[p, 1:, :], ky * th)
        if p + 1 < n_planes:
            r_z = (0.5 * th / kp + 0.5 * ths[p + 1] / k_maps[p + 1]) / area
            add_edge(idx[p], idx[p + 1], 1.0 / r_z)
    g_sink = 1.0 / ((0.5 * ths[-1] / k_maps[-1] + 1.0 / htc) / area)
    sn = idx[-1].ravel()
    rows.append(sn); cols.append(sn); vals.append(g_sink.ravel())

    A = sp.coo_matrix((np.concatenate(vals), (np.concatenate(rows), np.concatenate(cols))),
                      shape=(n_planes * n_xy, n_planes * n_xy)).tocsc()
    lu = sla.splu(A, permc_spec="MMD_AT_PLUS_A")
    act_list, tier_counts = [], []
    for t in range(n_tiers):
        nodes_t = idx[2 * t].ravel()[masks[t].ravel()]
        act_list.append(nodes_t)
        tier_counts.append(len(nodes_t))
    act = np.concatenate(act_list)
    B = np.zeros((n_planes * n_xy, len(act)), dtype=float)
    B[act, np.arange(len(act))] = 1.0
    return lu.solve(B)[act, :], tier_counts


def main(out_path: str):
    t0 = time.perf_counter()
    _, curve, curve_sha = load_leak_curve(G92E)
    # Compare both: (a) equal_density (realistic silicon-area power scaling, 0.20 W/mm^2 per tier)
    # and (b) equal_tier_power (constant 2.0 W/tier even as upper tiers shrink)
    rows = []
    for mode in ("equal_density", "equal_tier_power"):
        for n_tiers in (2, 3, 4, 5):
            for stepped in (False, True):
                R, counts = build_ntier_stepped_R(n_tiers, stepped)
                if mode == "equal_density":
                    dyn = np.full(sum(counts), 3.2 / 144.0)  # 0.20 W/mm^2 per active tile
                    an = np.full(sum(counts), 0.02 / 144.0)
                else:
                    dyn = np.concatenate([np.full(c, 2.0 / c) for c in counts])
                    an = np.concatenate([np.full(c, 0.015 / c) for c in counts])
                r_op = runaway.operator(R)
                n_act = len(an)
                mk = lambda s, a=an, m=n_act: et.LeakModel(g4.TEMPS_C, a[:, None] * curve[None, :], np.arange(m), m, s)
                b = g4._certified_bracket(r_op, dyn, mk, 358.15, lo=1e-4, hi=1e5, rtol=1e-3, max_it=800, t_cap=dp.T_CAP)
                nom = runaway.classify(r_op, dyn, mk(1.0), 358.15, max_it=800, T_cap=dp.T_CAP)
                pk = None if nom.status != "converged" else round(float(np.max(nom.T) - 358.15), 2)
                row = {"mode": mode, "tiers": n_tiers, "geometry": "stepped_pyramid" if stepped else "rect_stack",
                       "active_tiles": int(n_act), "s_star": round(float(b["s_star"]), 4),
                       "certified": bool(dp.certified(b)), "nom_peak_rise_K": pk}
                rows.append(row)
                print(f"{mode} T{n_tiers} {row['geometry']}: s*={row['s_star']} pkT={pk}K", flush=True)
    doc = {"t_amb_K": 358.15, "leak_curve_sha256": curve_sha, "cases": rows,
           "wall_s": round(time.perf_counter() - t0, 2), "complete": True}
    out = Path(out_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(doc, indent=1) + "\n", encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main(sys.argv[1])
