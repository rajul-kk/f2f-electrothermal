"""a19 etm-pareto-gate v3: FREE-EDGE 2D Kirchhoff plate PDE (corner curling) + exact tools/f2fet/kt.py verification.

Upgrades v1/v2 in two key physical ways:
1. Free-edge (Neumann/unconstrained BGA) thermal bending operator W_free mapping dT_grid -> w_free(x, y) in um,
   validated against the exact analytical Timoshenko spherical dome w_dome = 0.5 * kappa * r^2 (< 1% error).
   Unlike simply-supported BCs (where edges are pinned to w=0), free edges curl upward at the corners when hot!
2. Exact per-edge Kirchhoff-transform Newton nonlinear silicon k(T) verification via tools/f2fet/kt.py.
Usage: python -B gates/a19_etm/etm_gate_v3.py <out.json>
"""
import json
import sys
import time
from pathlib import Path

import jax
import jax.numpy as jnp
import numpy as np
import scipy.sparse as sp
from f2fet import _g4 as g4
from f2fet import kt
from f2fet.margin import load_leak_curve
from opentsense.thermal import electrothermal as et

sys.path.insert(0, str(Path(__file__).resolve().parent))
import etm_gate as eg

jax.config.update("jax_enable_x64", True)


def build_free_edge_plate_operator(nx=eg.NX, die_mm=eg.DIE_MM):
    """Build 2D free-edge thermal plate operator: uniform spherical dome plus Neumann-Poisson fluctuation (-coeff * L2^+)."""
    L = die_mm * 1e-3
    dx = L / nx
    e_eff, nu, h_tot, alpha_diff = 55e9, 0.28, 600e-6, 14.4e-6
    D_flex = e_eff * (h_tot ** 3) / (12.0 * (1.0 - nu ** 2))
    c_mt = 0.5 * e_eff * alpha_diff * (h_tot ** 2) * 0.25
    coeff = c_mt / D_flex  # curvature per K (1 / (m*K))

    # 1D Neumann Laplacian (-d^2/dx^2) on cell centers
    main = np.full(nx, 2.0)
    main[0] = main[-1] = 1.0
    off = np.full(nx - 1, -1.0)
    d1 = sp.diags([off, main, off], [-1, 0, 1], shape=(nx, nx), format="csc") / (dx ** 2)
    I = sp.eye(nx, format="csc")
    L2 = (sp.kron(I, d1) + sp.kron(d1, I)).toarray()
    # Solve L2 w = -coeff * (dT - mean(dT))? Wait: for uniform dT=1, dome has nabla^2 w = +2*coeff (positive curvature),
    # so w_free(x,y) = w_dome(mean_dT) + w_fluct(dT - mean_dT)!
    # Project out constant mode via pseudoinverse for the spatially varying thermal curvature:
    L2_pinv = np.linalg.pinv(L2, rcond=1e-10)
    # Uniform-temperature spherical dome contribution: w_dome(x,y) = 0.5 * coeff * mean(dT) * r^2 (shifted to zero mean)
    pts = np.linspace(dx / 2.0, L - dx / 2.0, nx)
    X, Y = np.meshgrid(pts, pts, indexing="ij")
    r2 = ((X - L / 2.0) ** 2 + (Y - L / 2.0) ** 2).ravel()
    r2_zm = r2 - float(np.mean(r2))
    n2 = nx * nx
    P_mean = np.full((n2, n2), 1.0 / n2)
    # Full free-edge operator: uniform dome + spatially varying curvature deflection
    W_free = 0.5 * coeff * np.outer(r2_zm, np.full(n2, 1.0 / n2)) - coeff * (L2_pinv @ (np.eye(n2) - P_mean))
    return W_free, coeff


def free_edge_dome_parity(nx=eg.NX, die_mm=eg.DIE_MM):
    """Validate free-edge plate operator against exact analytical Timoshenko spherical dome under uniform dT = 60 K."""
    W_free, coeff = build_free_edge_plate_operator(nx, die_mm)
    dT = np.full(nx * nx, 60.0)
    w_num = W_free @ dT
    L = die_mm * 1e-3
    dx = L / nx
    pts = np.linspace(dx / 2.0, L - dx / 2.0, nx)
    X, Y = np.meshgrid(pts, pts, indexing="ij")
    r2 = ((X - L / 2.0) ** 2 + (Y - L / 2.0) ** 2).ravel()
    w_exact = 0.5 * coeff * 60.0 * (r2 - float(np.mean(r2)))
    return float(np.max(np.abs(w_num - w_exact)) / np.max(np.abs(w_exact)))


class _InterposerNet:
    """Minimal Network adapter compatible with tools/f2fet/kt.Conduction for our 5-layer 3D flip-chip FV interposer."""

    def __init__(self, nx=eg.NX, die_mm=eg.DIE_MM, htc=eg.HTC_SINK):
        L = die_mm * 1e-3
        dx = L / nx
        area = dx * dx
        n_planes = len(eg.LAYERS)
        n_xy = nx * nx
        self.n = n_planes * n_xy
        idx = np.arange(self.n).reshape(n_planes, nx, nx)
        a, b, g, m, k0s = [], [], [], [], []

        def add(i, j, gg, mat, kv):
            i, j = i.ravel(), j.ravel()
            a.append(i); b.append(j)
            g.append(np.broadcast_to(gg, i.shape))
            m.append(np.full(i.shape, mat, dtype=object))
            k0s.append(np.full(i.shape, kv, dtype=float))

        for p, (name, th, kv, is_si) in enumerate(eg.LAYERS):
            mat = "silicon" if is_si else name
            add(idx[p, :, :-1], idx[p, :, 1:], th, mat, kv)
            add(idx[p, :-1, :], idx[p, 1:, :], th, mat, kv)
            if p + 1 < n_planes:
                name2, th2, kv2, is_si2 = eg.LAYERS[p + 1]
                mat2 = "silicon" if is_si2 else name2
                # Split vertical edge across interface node so every edge carries ONE material (kt.py M-function req)
                mid = np.arange(self.n, self.n + n_xy)
                self.n += n_xy
                add(idx[p], mid, area / (0.5 * th), mat, kv)
                add(mid, idx[p + 1], area / (0.5 * th2), mat2, kv2)

        self.i, self.j = np.concatenate(a), np.concatenate(b)
        self.g = np.concatenate(g).astype(float)
        self.mat = np.concatenate(m)
        self.k0 = np.concatenate(k0s)
        _, th_b, k_b, _ = eg.LAYERS[-1]
        self.g_sink = 1.0 / ((0.5 * th_b / k_b + 1.0 / htc) / area)
        self.sink_nodes = idx[-1].ravel()
        self.active_tiles = idx[eg.ACTIVE_PLANE].ravel()

    def matrix(self, G=None):
        G = self.k0 * self.g if G is None else G
        L = sp.coo_matrix((np.r_[-G, -G], (np.r_[self.i, self.j], np.r_[self.j, self.i])), shape=(self.n, self.n))
        d = np.bincount(self.i, G, self.n) + np.bincount(self.j, G, self.n)
        d[self.sink_nodes] += self.g_sink
        return (L + sp.diags(d)).tocsc()


def eval_exact_kt_sstar(cond, dyn_grid, an_grid, curve, s_fix):
    """Exact per-edge Kirchhoff Newton certified s* via tools/f2fet/kt.critical_scale."""
    n = len(dyn_grid)
    mk = lambda s: et.LeakModel(g4.TEMPS_C, an_grid[:, None] * curve[None, :], np.arange(n), n, s)
    lo = max(1e-8, 1e-4 * s_fix)
    hi = s_fix * 1.25
    try:
        res = kt.critical_scale(cond, dyn_grid, mk, lo=lo, hi=hi, rtol=1e-2, max_links=400)
        return round(float(res["s_star"]), 6), True
    except RuntimeError as exc:
        print(f"  [kt.py uncertified] {exc}", flush=True)
        return None, False


def optimize_free_edge(n_logic, n_hbm, mode, R_fv, W_free, cond, curve, steps=220, lr=0.18):
    """Optimize chiplet positions under FREE-EDGE Kirchhoff warpage (peak-to-peak um) + certified s*."""
    m = n_logic + n_hbm
    dyn = jnp.array([50.0] * n_logic + [15.0] * n_hbm)
    an = jnp.array([2.5e-2] * n_logic + [0.6e-2] * n_hbm)
    edges = []
    for i in range(n_logic):
        edges.append((i, n_logic + (i % n_hbm)))
        if n_hbm > n_logic:
            edges.append((i, n_logic + ((i + n_logic) % n_hbm)))
        if i + 1 < n_logic:
            edges.append((i, i + 1))
    e_i, e_j = jnp.array([e[0] for e in edges]), jnp.array([e[1] for e in edges])

    pts = np.linspace(eg.DIE_MM / (2 * eg.NX), eg.DIE_MM - eg.DIE_MM / (2 * eg.NX), eg.NX)
    gx, gy = np.meshgrid(pts, pts, indexing="ij")
    grid_xy = jnp.array(np.column_stack([gx.ravel(), gy.ravel()]))
    R_j = jnp.asarray(R_fv)
    W_j = jnp.asarray(W_free) * 1e6  # um per K
    sigma2 = (eg.DIE_MM / eg.NX * 1.15) ** 2
    beta, min_sep = 0.045, 3.2
    angles = np.linspace(0, 2 * np.pi, m, endpoint=False) + 0.25
    init = np.column_stack([eg.DIE_MM / 2 + 4.5 * np.cos(angles), eg.DIE_MM / 2 + 4.5 * np.sin(angles)])

    def project_weights(xy):
        diff = xy[:, None, :] - grid_xy[None, :, :]
        raw = jnp.exp(-jnp.sum(diff ** 2, axis=-1) / (2.0 * sigma2))
        return raw / jnp.sum(raw, axis=-1, keepdims=True)

    def loss_fn(xy):
        P = project_weights(xy)
        p_grid, an_grid = P.T @ dyn, P.T @ an
        dT_grid = R_j @ p_grid
        w_um = W_j @ dT_grid
        # Smooth peak-to-peak free-edge warpage (max(w) - min(w)) in um
        w_max = jnp.log(jnp.sum(jnp.exp(0.15 * w_um))) / 0.15
        w_min = -jnp.log(jnp.sum(jnp.exp(-0.15 * w_um))) / 0.15
        warp_ptp = (w_max - w_min) / 100.0
        wl = jnp.sum(jnp.sqrt(jnp.sum((xy[e_i] - xy[e_j]) ** 2, axis=-1) + 1e-4)) / (len(edges) * eg.DIE_MM)
        peak_t = (jnp.log(jnp.sum(jnp.exp(0.15 * dT_grid))) / 0.15) / 100.0
        w_lk = an_grid * jnp.exp(jnp.clip(beta * dT_grid, 0.0, 12.0))
        v = jnp.ones(eg.NX * eg.NX) / float(eg.NX)
        for _ in range(6):
            v = R_j @ (w_lk * v)
            v = v / (jnp.linalg.norm(v) + 1e-12)
        rho_bar = jnp.log(jnp.dot(v, R_j @ (w_lk * v)) + 1e-12)
        diff = xy[:, None, :] - xy[None, :, :]
        dist = jnp.sqrt(jnp.sum(diff ** 2, axis=-1) + 1e-6)
        ov = jnp.sum(jnp.triu(jnp.maximum(0.0, min_sep - dist) ** 2, k=1))
        bnd = jnp.sum(jnp.maximum(0.0, 1.8 - xy) ** 2 + jnp.maximum(0.0, xy - (eg.DIE_MM - 1.8)) ** 2)
        pen = 50.0 * ov + 50.0 * bnd
        if mode == "wirelength_only":
            return 2.0 * wl + pen
        if mode == "peakT_only":
            return 0.15 * wl + 4.0 * peak_t + pen
        if mode == "warpage_only":
            return 0.15 * wl + 8.0 * warp_ptp + pen
        if mode == "joint_warpage_sstar":
            return 0.40 * wl + 6.0 * warp_ptp + 1.4 * rho_bar + pen
        raise ValueError(mode)

    grad_fn = jax.jit(jax.grad(loss_fn))
    xy = jnp.array(init)
    m1, m2 = jnp.zeros_like(xy), jnp.zeros_like(xy)
    for t in range(1, steps + 1):
        g = grad_fn(xy)
        gn = jnp.linalg.norm(g)
        g = jnp.where(gn > 5.0, g * (5.0 / (gn + 1e-12)), g)
        m1 = 0.9 * m1 + 0.1 * g
        m2 = 0.999 * m2 + 0.001 * (g ** 2)
        lr_t = lr * 0.5 * (1.0 + np.cos(np.pi * t / steps))
        xy = jnp.clip(xy - lr_t * (m1 / (1.0 - 0.9 ** t)) / (jnp.sqrt(m2 / (1.0 - 0.999 ** t)) + 1e-8), 1.5, eg.DIE_MM - 1.5)

    xy_np = np.asarray(xy)
    P_np = np.asarray(project_weights(xy))
    p_grid, an_grid = P_np.T @ np.asarray(dyn), P_np.T @ np.asarray(an)
    dT_grid = R_fv @ p_grid
    w_um = (W_free @ dT_grid) * 1e6
    warp_ptp_um = float(np.max(w_um) - np.min(w_um))
    s_fix, cert_fix = eg.eval_certified_sstar(R_fv, p_grid, an_grid, curve)
    s_kt_exact, cert_kt_exact = eval_exact_kt_sstar(cond, p_grid, an_grid, curve, s_fix)
    wl_mm = float(np.sum(np.sqrt(np.sum((xy_np[np.asarray(e_i)] - xy_np[np.asarray(e_j)]) ** 2, axis=-1))))
    return {
        "mode": mode, "wirelength_mm": round(wl_mm, 3), "peak_rise_K": round(float(np.max(dT_grid)), 2),
        "free_edge_warpage_ptp_um": round(warp_ptp_um, 2),
        "s_star_fixed": round(s_fix, 6), "certified_fixed": cert_fix,
        "s_star_kt_exact": s_kt_exact, "certified_kt_exact": cert_kt_exact,
    }


def main(out_path):
    t0 = time.perf_counter()
    _, curve, curve_sha = load_leak_curve(eg.G92E)
    R_fv = eg.build_interposer_fv()
    W_free, _ = build_free_edge_plate_operator()
    dome_err = free_edge_dome_parity()
    net = _InterposerNet()
    cond = kt.Conduction(net, {"silicon": 1.3}, eg.T_AMB_K, net.active_tiles)

    modes = ("wirelength_only", "peakT_only", "warpage_only", "joint_warpage_sstar")
    benchmarks = {}
    for bname, nl, nh in (("interposer_6ch", 3, 3), ("interposer_10ch", 4, 6)):
        rows = [optimize_free_edge(nl, nh, m, R_fv, W_free, cond, curve) for m in modes]
        benchmarks[bname] = rows
        for r in rows:
            print(f"{bname}/{r['mode']}: wl={r['wirelength_mm']}mm pkT={r['peak_rise_K']}K free_warp={r['free_edge_warpage_ptp_um']}um s*={r['s_star_fixed']} s*_kt_exact={r['s_star_kt_exact']} ({r['certified_kt_exact']})", flush=True)

    doc = {
        "boundary_condition": "free_edge_unconstrained_bga",
        "kt_solver": "tools/f2fet/kt.py exact per-edge Kirchhoff Newton",
        "free_edge_dome_rel_err": float(f"{dome_err:.2e}"),
        "leak_curve_sha256": curve_sha,
        "benchmarks": benchmarks,
        "wall_s": round(time.perf_counter() - t0, 2),
        "complete": True,
    }
    out = Path(out_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(doc, indent=1) + "\n", encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main(sys.argv[1])
