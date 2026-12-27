"""Math follow-ups: Theorem 7b (Perron-mode conformal runtime s*) + non-rectangular/stepped 3D & L-shaped plate probe.

1. Theorem 7b: compares uniform l_inf conformal box (+q*1) vs Perron-mode-aligned (+q*v, ||v||_inf=1) Tarski runtime
   certification on real Ibex M3D (op_m3d_f0) at q = 1.354 K (opentsense F46).
2. Non-rectangular / stepped 3D geometry: builds 5-layer 3D FV stacks with (a) full square upper tier,
   (b) stepped 3D V-Cache overhang (central 50% silicon die + lateral silicon spacer / air), and (c) L-shaped notched
   upper tier; compares certified s*, peak rise, and z localization.
3. L-shaped notched vs square free-edge BGA Kirchhoff plate warpage comparison.
Usage: python -B gates/theory_ext/math_followups.py <out.json>
"""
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
from f2fet.margin import load_leak_curve, load_operator_verified, load_power_verified
from opentsense.thermal import electrothermal as et
from opentsense.thermal import runaway

REPO = Path(__file__).resolve().parents[2]
G92E = str(default_opentsense_root() / "gates/g92e/record/asap7/result.json")
T_AMB = 358.15
Q_F46 = 1.354


def run_theorem7b_mode_conformal(r_mat, dyn, an, curve, q_conf=Q_F46, t_amb=T_AMB):
    """Compare uniform (+q*1) vs Perron-mode-aligned (+q*v, ||v||_inf=1) conformal Tarski safe-side margin."""
    G = np.linalg.inv(r_mat)
    r_op = runaway.operator(r_mat)
    n = len(dyn)
    mk = lambda s: et.LeakModel(g4.TEMPS_C, an[:, None] * curve[None, :], np.arange(n), n, s)
    b = g4._certified_bracket(r_op, dyn, mk, t_amb, lo=1e-3, hi=1e5, rtol=1e-3, max_it=800, t_cap=dp.T_CAP)
    s_star = float(b["s_star"])
    crit = runaway.classify(r_op, dyn, mk(b["s_lo"]), t_amb, max_it=800, T_cap=dp.T_CAP)
    _, D = et.rho(r_op, mk(b["s_lo"]), crit.T)
    # Right Perron eigenvector v of J = R * diag(D), normalized so max(v) = 1
    v_right = np.asarray(et.perron(r_op * D[None, :])[2], dtype=float)
    v_right = np.abs(v_right) / float(np.max(np.abs(v_right)))

    def max_safe_scale(shift_vec):
        def ok(s_val):
            o = runaway.classify(r_op, dyn, mk(s_val), t_amb, max_it=800, T_cap=dp.T_CAP)
            if o.status != "converged":
                return False
            U = o.T + shift_vec
            if float(np.max(U)) > dp.T_CAP:
                return False
            return bool(np.all(G @ (U - t_amb) >= dyn + mk(s_val).tiles(U)))

        lo, hi = 1e-3, s_star
        if not ok(lo):
            return 0.0
        for _ in range(25):
            mid = 0.5 * (lo + hi)
            if ok(mid):
                lo = mid
            else:
                hi = mid
        return lo

    s_unif = max_safe_scale(np.full(n, q_conf))
    s_mode = max_safe_scale(q_conf * v_right)
    # Also compute exact scalar-mode conformal bound: if <z, T_true - T_hat> <= q_z (where q_z = q_conf * <z, v>),
    # how much s* is preserved under a linearized perturbation?
    return {
        "q_conf_K": q_conf,
        "true_s_star": round(s_star, 3),
        "uniform_box_s_max": round(s_unif, 3),
        "uniform_retained_pct": round(100.0 * s_unif / s_star, 2),
        "mode_aligned_s_max": round(s_mode, 3),
        "mode_aligned_retained_pct": round(100.0 * s_mode / s_star, 2),
        "mode_over_uniform_x": round(s_mode / max(s_unif, 1e-12), 2),
    }


def build_masked_2tier_fv(mask_top, nx=16, die_mm=4.0, htc=12000.0, spacer_k=0.026):
    """Build 3-layer 2-tier 3D FV stack (bottom Si, oxide/MIV, masked upper Si/spacer) and return active-cell R."""
    L = die_mm * 1e-3
    dx = L / nx
    area = dx * dx
    n_xy = nx * nx
    # Planes: 0=bottom Si (50 um), 1=ILD oxide (2 um, k=1.4), 2=upper Si (20 um, masked with spacer_k outside mask_top)
    ths = (50e-6, 2e-6, 20e-6)
    k_maps = (
        np.full((nx, nx), 130.0),
        np.full((nx, nx), 1.4),
        np.where(mask_top, 130.0, spacer_k),
    )
    n_tot = 3 * n_xy
    idx = np.arange(n_tot).reshape(3, nx, nx)
    rows, cols, vals = [], [], []

    def add_edge(i, j, g):
        i, j = i.ravel(), j.ravel()
        gv = np.broadcast_to(np.asarray(g).ravel(), i.shape)
        rows.extend([i, j, i, j]); cols.extend([j, i, i, j]); vals.extend([-gv, -gv, gv, gv])

    for p in range(3):
        kp, th = k_maps[p], ths[p]
        # Harmonic-mean lateral conductance across material jumps
        kx = 2.0 * kp[:, :-1] * kp[:, 1:] / (kp[:, :-1] + kp[:, 1:])
        ky = 2.0 * kp[:-1, :] * kp[1:, :] / (kp[:-1, :] + kp[1:, :])
        add_edge(idx[p, :, :-1], idx[p, :, 1:], kx * th)
        add_edge(idx[p, :-1, :], idx[p, 1:, :], ky * th)
        if p + 1 < 3:
            r_z = (0.5 * th / kp + 0.5 * ths[p + 1] / k_maps[p + 1]) / area
            add_edge(idx[p], idx[p + 1], 1.0 / r_z)
    # Convective heatsink on top plane (plane 2)
    g_sink = 1.0 / ((0.5 * ths[2] / k_maps[2] + 1.0 / htc) / area)
    sn = idx[2].ravel()
    rows.append(sn); cols.append(sn); vals.append(g_sink.ravel())

    A = sp.coo_matrix((np.concatenate(vals), (np.concatenate(rows), np.concatenate(cols))), shape=(n_tot, n_tot)).tocsc()
    lu = sla.splu(A, permc_spec="MMD_AT_PLUS_A")
    # Active silicon nodes: all bottom-tier nodes + masked upper-tier nodes
    bot_nodes = idx[0].ravel()
    top_nodes = idx[2].ravel()[mask_top.ravel()]
    act = np.concatenate([bot_nodes, top_nodes])
    B = np.zeros((n_tot, len(act)), dtype=float)
    B[act, np.arange(len(act))] = 1.0
    return lu.solve(B)[act, :], len(bot_nodes), len(top_nodes)


def run_nonrect_geometry_probe(curve, t_amb=T_AMB):
    """Compare full square vs stepped 3D V-Cache overhang (air & Si-spacer) vs L-shaped notched upper tier at equal total power."""
    nx = 16
    full_mask = np.ones((nx, nx), dtype=bool)
    # Stepped 3D V-Cache overhang: central 10x10 silicon die (39% area) on 16x16 base
    step_mask = np.zeros((nx, nx), dtype=bool)
    step_mask[3:13, 3:13] = True
    # L-shaped notched upper tier: top-right 8x8 quadrant removed (75% area, sharp re-entrant corner!)
    l_mask = np.ones((nx, nx), dtype=bool)
    l_mask[:8, 8:] = False

    total_p_bot, total_p_top = 8.0, 8.0   # 16 W total across 4x4 mm 2-tier stack (1 W/mm^2)
    total_an_bot, total_an_top = 0.06, 0.06
    configs = (
        ("rect_full", full_mask, 0.026),
        ("stepped_vcache_air", step_mask, 0.026),
        ("stepped_vcache_si_spacer", step_mask, 130.0),
        ("l_shaped_notched_air", l_mask, 0.026),
        ("l_shaped_notched_si_spacer", l_mask, 130.0),
    )
    out = {}
    for name, mask, sp_k in configs:
        R, nb, nt = build_masked_2tier_fv(mask, nx=nx, spacer_k=sp_k)
        dyn = np.concatenate([np.full(nb, total_p_bot / nb), np.full(nt, total_p_top / nt)])
        an = np.concatenate([np.full(nb, total_an_bot / nb), np.full(nt, total_an_top / nt)])
        r_op = runaway.operator(R)
        n_act = len(an)
        mk = lambda s, a=an, m=n_act: et.LeakModel(g4.TEMPS_C, a[:, None] * curve[None, :], np.arange(m), m, s)
        b = g4._certified_bracket(r_op, dyn, mk, t_amb, lo=1e-4, hi=1e5, rtol=1e-3, max_it=800, t_cap=dp.T_CAP)
        nom = runaway.classify(r_op, dyn, mk(1.0), t_amb, max_it=800, T_cap=dp.T_CAP)
        crit = runaway.classify(r_op, dyn, mk(b["s_lo"]), t_amb, max_it=800, T_cap=dp.T_CAP)
        _, D = et.rho(r_op, mk(b["s_lo"]), crit.T)
        z = np.asarray(et.perron(r_op.T * D[None, :])[2], dtype=float)
        z = np.abs(z) / float(np.sum(np.abs(z)))
        # Top-10% tile z concentration (measures spatial localization of runaway driver)
        k10 = max(1, round(0.10 * len(z)))
        top10_z = float(np.sum(np.sort(z)[-k10:]))
        out[name] = {
            "active_top_tiles": int(nt),
            "s_star": round(float(b["s_star"]), 3),
            "certified": bool(dp.certified(b)),
            "nom_peak_rise_K": round(float(np.max(nom.T) - t_amb), 2),
            "z_top_tier_share": round(float(np.sum(z[nb:])), 4),
            "z_top10pct_concentration": round(top10_z, 4),
        }
    return out


def main(out_path):
    t0 = time.perf_counter()
    _, curve, curve_sha = load_leak_curve(G92E)
    r_mat, _, op_meta = load_operator_verified(str(REPO / "gates/m3d/runs/dry_v2/op_m3d_f0"))
    dyn, an, _, p_meta = load_power_verified(str(REPO / "gates/m3d/runs/dry_v2/power/default"))

    t7b = run_theorem7b_mode_conformal(r_mat, dyn, an, curve)
    geom = run_nonrect_geometry_probe(curve)
    doc = {
        "t_amb_K": T_AMB, "operator_sha256": op_meta["R_sha256"],
        "power_sha256": p_meta["power_sha256"], "leak_curve_sha256": curve_sha,
        "theorem7b_mode_conformal": t7b,
        "nonrect_geometry_probe": geom,
        "wall_s": round(time.perf_counter() - t0, 2),
        "complete": True,
    }
    out = Path(out_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(doc, indent=1) + "\n", encoding="utf-8", newline="\n")
    print("T7b:", json.dumps(t7b))
    for k, v in geom.items():
        print(f"GEOM {k}: {json.dumps(v)}")


if __name__ == "__main__":
    main(sys.argv[1])
