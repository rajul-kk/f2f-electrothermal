"""Stage-1 non-rectangular, stepped, and EMIB-bridged 3D finite-volume geometry module for f2fet.

Supports arbitrary per-voxel material masks (silicon, air, spacer, organic substrate) with harmonic-mean lateral
conductances across material jumps and active-silicon Schur condensation for certified s* and left-Perron z.
Usage: python -B -m f2fet.geom <out.json>
"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

import numpy as np
import scipy.sparse as sp
import scipy.sparse.linalg as sla
from opentsense.thermal import electrothermal as et
from opentsense.thermal import runaway

from . import _g4 as g4
from . import _g4b as dp
from . import default_opentsense_root
from .margin import load_leak_curve

G92E = str(default_opentsense_root() / "gates/g92e/record/asap7/result.json")
SHAPES = ("rect", "stepped_vcache", "l_shaped", "ring_cutout", "emib_bridge")


def make_mask(shape: str, nx: int = 16) -> np.ndarray:
    """Return boolean (nx, nx) active-silicon mask for the upper tier."""
    m = np.zeros((nx, nx), dtype=bool)
    if shape == "rect":
        m[:, :] = True
    elif shape == "stepped_vcache":
        lo, hi = round(3 * nx / 16), round(13 * nx / 16)
        m[lo:hi, lo:hi] = True
    elif shape == "l_shaped":
        m[:, :] = True
        m[: nx // 2, nx // 2 :] = False
    elif shape == "ring_cutout":
        m[:, :] = True
        lo, hi = round(5 * nx / 16), round(11 * nx / 16)
        m[lo:hi, lo:hi] = False
    elif shape == "emib_bridge":
        # Two separated left/right chiplets connected by a central high-k silicon bridge
        m[:, : round(6 * nx / 16)] = True
        m[:, round(10 * nx / 16) :] = True
        m[round(6 * nx / 16) : round(10 * nx / 16), :] = True
    else:
        raise ValueError(f"unknown geometry shape: {shape!r} (expected one of {SHAPES})")
    return m


def build_masked_stack_R(
    shape: str,
    nx: int = 16,
    die_mm: float = 4.0,
    htc: float = 12000.0,
    spacer_k: float = 130.0,
):
    """Build 3-layer 3D FV conductance matrix with harmonic-mean lateral conductances and return (R_act, n_bot, n_top)."""
    mask_top = make_mask(shape, nx)
    L = die_mm * 1e-3
    dx = L / nx
    area = dx * dx
    n_xy = nx * nx
    ths = (50e-6, 2e-6, 20e-6)
    k_bot = np.full((nx, nx), 1.5 if shape == "emib_bridge" else 130.0)
    if shape == "emib_bridge":
        # Embed localized high-k silicon EMIB bridge in the organic substrate beneath the central gap
        k_bot[round(5 * nx / 16) : round(11 * nx / 16), round(4 * nx / 16) : round(12 * nx / 16)] = 130.0
    k_maps = (k_bot, np.full((nx, nx), 1.4), np.where(mask_top, 130.0, spacer_k))

    n_tot = 3 * n_xy
    idx = np.arange(n_tot).reshape(3, nx, nx)
    rows, cols, vals = [], [], []

    def add_edge(i, j, g):
        i, j = i.ravel(), j.ravel()
        gv = np.broadcast_to(np.asarray(g).ravel(), i.shape)
        rows.extend([i, j, i, j]); cols.extend([j, i, i, j]); vals.extend([-gv, -gv, gv, gv])

    for p in range(3):
        kp, th = k_maps[p], ths[p]
        kx = 2.0 * kp[:, :-1] * kp[:, 1:] / (kp[:, :-1] + kp[:, 1:])
        ky = 2.0 * kp[:-1, :] * kp[1:, :] / (kp[:-1, :] + kp[1:, :])
        add_edge(idx[p, :, :-1], idx[p, :, 1:], kx * th)
        add_edge(idx[p, :-1, :], idx[p, 1:, :], ky * th)
        if p + 1 < 3:
            r_z = (0.5 * th / kp + 0.5 * ths[p + 1] / k_maps[p + 1]) / area
            add_edge(idx[p], idx[p + 1], 1.0 / r_z)

    g_sink = 1.0 / ((0.5 * ths[2] / k_maps[2] + 1.0 / htc) / area)
    sn = idx[2].ravel()
    rows.append(sn); cols.append(sn); vals.append(g_sink.ravel())

    A = sp.coo_matrix((np.concatenate(vals), (np.concatenate(rows), np.concatenate(cols))), shape=(n_tot, n_tot)).tocsc()
    lu = sla.splu(A, permc_spec="MMD_AT_PLUS_A")
    bot_nodes = idx[0].ravel()
    top_nodes = idx[2].ravel()[mask_top.ravel()]
    act = np.concatenate([bot_nodes, top_nodes])
    B = np.zeros((n_tot, len(act)), dtype=float)
    B[act, np.arange(len(act))] = 1.0
    return lu.solve(B)[act, :], len(bot_nodes), len(top_nodes)


def eval_geometry(shape: str, curve, spacer_k: float = 130.0, t_amb: float = 358.15, total_p_w: float = 16.0):
    """Evaluate certified s*, nominal peak rise, and left-Perron z localization on a named geometry."""
    R, nb, nt = build_masked_stack_R(shape, spacer_k=spacer_k)
    dyn = np.concatenate([np.full(nb, 0.5 * total_p_w / nb), np.full(nt, 0.5 * total_p_w / nt)])
    an = np.concatenate([np.full(nb, 0.06 / nb), np.full(nt, 0.06 / nt)])
    r_op = runaway.operator(R)
    n_act = len(an)
    mk = lambda s: et.LeakModel(g4.TEMPS_C, an[:, None] * curve[None, :], np.arange(n_act), n_act, s)
    b = g4._certified_bracket(r_op, dyn, mk, t_amb, lo=1e-4, hi=1e5, rtol=1e-3, max_it=800, t_cap=dp.T_CAP)
    nom = runaway.classify(r_op, dyn, mk(1.0), t_amb, max_it=800, T_cap=dp.T_CAP)
    crit = runaway.classify(r_op, dyn, mk(b["s_lo"]), t_amb, max_it=800, T_cap=dp.T_CAP)
    _, D = et.rho(r_op, mk(b["s_lo"]), crit.T)
    z = np.asarray(et.perron(r_op.T * D[None, :])[2], dtype=float)
    z = np.abs(z) / float(np.sum(np.abs(z)))
    k10 = max(1, round(0.10 * len(z)))
    return {
        "shape": shape, "spacer_k": spacer_k, "active_top_tiles": int(nt),
        "s_star": round(float(b["s_star"]), 4), "certified": bool(dp.certified(b)),
        "nom_peak_rise_K": round(float(np.max(nom.T) - t_amb), 2),
        "z_top_tier_share": round(float(np.sum(z[nb:])), 4),
        "z_top10pct_concentration": round(float(np.sum(np.sort(z)[-k10:])), 4),
    }


def main(out_path: str):
    t0 = time.perf_counter()
    _, curve, curve_sha = load_leak_curve(G92E)
    cases = (
        ("rect", 130.0), ("stepped_vcache", 0.026), ("stepped_vcache", 130.0),
        ("l_shaped", 0.026), ("l_shaped", 130.0), ("ring_cutout", 130.0), ("emib_bridge", 1.5),
    )
    rows = [eval_geometry(sh, curve, sp_k) for sh, sp_k in cases]
    for r in rows:
        print(f"{r['shape']} (k_sp={r['spacer_k']}): s*={r['s_star']} pkT={r['nom_peak_rise_K']}K z_top10={r['z_top10pct_concentration']}", flush=True)
    doc = {"t_amb_K": 358.15, "leak_curve_sha256": curve_sha, "cases": rows,
           "wall_s": round(time.perf_counter() - t0, 2), "complete": True}
    out = Path(out_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(doc, indent=1) + "\n", encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main(sys.argv[1])
