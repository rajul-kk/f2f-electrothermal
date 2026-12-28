"""a19 etm-pareto-gate: 3D FV interposer + 2D Kirchhoff plate PDE + JAX Adam spectral-barrier gate.

Upgrades etm-engine-dry to open3d-thermal fidelity:
1. Real 5-layer 3D finite-volume interposer thermal network (Si chiplet, uBump, Si interposer, substrate, TIM/sink).
2. Real 2D Kirchhoff plate bending PDE solver returning physical warpage in um + Suhir shear in MPa.
3. Normalized Adam + cosine decay JAX x64 optimizer (fixes 8-chiplet overshoot) + nonlinear silicon k(T) verification.
Usage: python -B gates/a19_etm/etm_gate.py <out.json>
"""
import json
import sys
import time
from pathlib import Path

import jax
import jax.numpy as jnp
import numpy as np
import scipy.sparse as sp
import scipy.sparse.linalg as sla
from f2fet import _g4 as g4
from f2fet import _g4b as dp
from f2fet import default_opentsense_root
from f2fet.margin import load_leak_curve
from opentsense.thermal import electrothermal as et
from opentsense.thermal import runaway

jax.config.update("jax_enable_x64", True)

G92E = str(default_opentsense_root() / "gates/g92e/record/asap7/result.json")
T_AMB_K = 318.15
DIE_MM = 20.0
NX = 16
# 5 physical layers (bottom PCB side -> top flip-chip heatsink side): (name, thickness_m, k0_W_mK, is_silicon)
LAYERS = (
    ("substrate", 500e-6, 1.5, False),
    ("si_interp", 100e-6, 130.0, True),
    ("ubump_uf", 25e-6, 3.5, False),
    ("si_chiplet", 100e-6, 130.0, True),
    ("tim_spreader", 150e-6, 6.0, False),
)
ACTIVE_PLANE = 3
HTC_SINK = 12000.0  # W/m^2-K liquid/vapor-chamber sink on top of TIM/spreader


def build_interposer_fv(nx=NX, die_mm=DIE_MM, htc=HTC_SINK, k_scale_si=1.0):
    """Build 5-layer 3D flip-chip finite-volume conductance matrix and return active-chiplet R (nx^2, nx^2)."""
    L = die_mm * 1e-3
    dx = L / nx
    area = dx * dx
    n_planes = len(LAYERS)
    n_xy = nx * nx
    n_tot = n_planes * n_xy
    idx = np.arange(n_tot).reshape(n_planes, nx, nx)
    rows, cols, vals = [], [], []

    def add_edge(i, j, g):
        i, j = i.ravel(), j.ravel()
        gv = np.broadcast_to(g, i.shape)
        rows.extend([i, j, i, j])
        cols.extend([j, i, i, j])
        vals.extend([-gv, -gv, gv, gv])

    for p, (_, th, k0, is_si) in enumerate(LAYERS):
        kp = k0 * (k_scale_si if is_si else 1.0)
        g_lat = kp * th  # (dx * th) / dx
        add_edge(idx[p, :, :-1], idx[p, :, 1:], g_lat)
        add_edge(idx[p, :-1, :], idx[p, 1:, :], g_lat)
        if p + 1 < n_planes:
            _, th2, k2, is_si2 = LAYERS[p + 1]
            kp2 = k2 * (k_scale_si if is_si2 else 1.0)
            r_z = (0.5 * th / kp + 0.5 * th2 / kp2) / area
            add_edge(idx[p], idx[p + 1], 1.0 / r_z)
    # Top plane (TIM/spreader) convective sink to ambient
    _, th_b, k_b, _ = LAYERS[-1]
    g_sink = 1.0 / ((0.5 * th_b / k_b + 1.0 / htc) / area)
    sink_nodes = idx[-1].ravel()
    rows.append(sink_nodes)
    cols.append(sink_nodes)
    vals.append(np.full(n_xy, g_sink))

    A = sp.coo_matrix((np.concatenate(vals), (np.concatenate(rows), np.concatenate(cols))), shape=(n_tot, n_tot)).tocsc()
    lu = sla.splu(A, permc_spec="MMD_AT_PLUS_A")
    s0, s1 = ACTIVE_PLANE * n_xy, (ACTIVE_PLANE + 1) * n_xy
    B = np.zeros((n_tot, n_xy), dtype=float)
    B[s0:s1, :] = np.eye(n_xy)
    return lu.solve(B)[s0:s1, :]


def analytical_1d_stack_R(die_mm=DIE_MM, htc=HTC_SINK):
    """Exact 1-D series thermal resistance (K/W) from active chiplet plane to top heatsink under uniform flux."""
    area = (die_mm * 1e-3) ** 2
    _, th_c, k_c, _ = LAYERS[ACTIVE_PLANE]
    _, th_t, k_t, _ = LAYERS[ACTIVE_PLANE + 1]
    return (0.5 * th_c / k_c + th_t / k_t + 1.0 / htc) / area


def build_kirchhoff_plate_operator(nx=NX, die_mm=DIE_MM):
    """Build 2D Kirchhoff plate operator mapping dT_grid (K) -> out-of-plane deflection w (m) on simply supported plate.

    Solves D * nabla^4 w = -nabla^2 M_T, which under simply supported Navier BCs (w=0, nabla^2 w=0 on boundary)
    factors cleanly into D * (-nabla^2 w) = M_T, i.e. (-nabla^2) w = M_T / D.
    """
    L = die_mm * 1e-3
    h_grid = L / (nx + 1)
    # Composite interposer + substrate effective flexural rigidity & thermal moment coefficient
    e_eff = 55e9        # Pa composite modulus
    nu = 0.28
    h_tot = 600e-6      # m (100 um Si interposer + 500 um organic substrate)
    alpha_diff = 14.4e-6  # 1/K (17.0 - 2.6 ppm/K CTE mismatch)
    D_flex = e_eff * (h_tot ** 3) / (12.0 * (1.0 - nu ** 2))
    c_mt = 0.5 * e_eff * alpha_diff * (h_tot ** 2) * 0.25  # effective bi-layer thermal bending moment / K

    # 1D Dirichlet Laplacian on interior grid (nx points)
    d1 = sp.diags([-1.0, 2.0, -1.0], [-1, 0, 1], shape=(nx, nx), format="csc") / (h_grid ** 2)
    I = sp.eye(nx, format="csc")
    neg_lap = sp.kron(I, d1) + sp.kron(d1, I)
    # Solve (-nabla^2) w = (c_mt / D_flex) * dT
    W_op = sla.spsolve(neg_lap.tocsc(), np.eye(nx * nx)) * (c_mt / D_flex)
    return W_op, c_mt / D_flex


def navier_plate_parity(nx=NX, die_mm=DIE_MM):
    """Validate 2D Kirchhoff plate operator against exact analytical Navier sinusoidal plate solution."""
    W_op, coeff = build_kirchhoff_plate_operator(nx, die_mm)
    L = die_mm * 1e-3
    pts = np.linspace(L / (nx + 1), L - L / (nx + 1), nx)
    X, Y = np.meshgrid(pts, pts, indexing="ij")
    dT = np.sin(np.pi * X / L) * np.sin(np.pi * Y / L)
    w_num = (W_op @ dT.ravel()).reshape(nx, nx)
    lam_exact = 2.0 * (np.pi / L) ** 2
    w_exact = (coeff / lam_exact) * dT
    return float(np.max(np.abs(w_num - w_exact)) / np.max(np.abs(w_exact)))


def timoshenko_parity():
    """Exact Timoshenko bi-metal curvature vs 2x2 force/moment matrix balance."""
    e1, e2, a1, a2, h1, h2, dt = 130e9, 25e9, 2.6e-6, 17.0e-6, 100e-6, 500e-6, 60.0
    h, m, n = h1 + h2, h1 / h2, e1 / e2
    k_tim = 6.0 * (a2 - a1) * dt * (1.0 + m) ** 2 / (h * (3.0 * (1.0 + m) ** 2 + (1.0 + m * n) * (m ** 2 + 1.0 / (m * n))))
    a00, a01, a11 = e2 * h2 + e1 * h1, e2 * (-0.5 * h2 ** 2) + e1 * (0.5 * h1 ** 2), e2 * (h2 ** 3 / 3.0) + e1 * (h1 ** 3 / 3.0)
    b0, b1 = (e2 * a2 * h2 + e1 * a1 * h1) * dt, (e2 * a2 * (-0.5 * h2 ** 2) + e1 * a1 * (0.5 * h1 ** 2)) * dt
    _, kappa = np.linalg.solve([[a00, a01], [a01, a11]], [b0, b1])
    return float(abs(-kappa - k_tim) / abs(k_tim))


def suhir_shear_mpa(dt_k):
    """Analytical Suhir maximum interfacial shear stress (MPa) at chiplet edge."""
    e1, e2, a1, a2, h1, h2, g_adh, h_adh, half_len = 130e9, 25e9, 2.6e-6, 17.0e-6, 100e-6, 500e-6, 1.5e9, 25e-6, 3e-3
    lam = (1.0 / (e1 * h1)) + (1.0 / (e2 * h2)) + 3.0 * ((h1 + h2) ** 2) / (e1 * h1 ** 3 + e2 * h2 ** 3)
    kappa_c = h_adh / g_adh + h1 / (3.0 * (e1 / 2.6)) + h2 / (3.0 * (e2 / 2.6))
    k_suh = np.sqrt(lam / kappa_c)
    return float((a2 - a1) * dt_k * k_suh * np.tanh(k_suh * half_len) / lam) / 1e6


def eval_certified_sstar(R_np, dyn_np, an_np, curve, t_amb=T_AMB_K):
    """Exact certified runaway margin s* on a dense tile thermal operator."""
    r_op = runaway.operator(R_np)
    n = len(dyn_np)
    mk = lambda s: et.LeakModel(g4.TEMPS_C, an_np[:, None] * curve[None, :], np.arange(n), n, s)
    for lo in (1e-6, 1.3e-6, 7e-7, 1e-4, 1e-3):
        try:
            b = g4._certified_bracket(r_op, dyn_np, mk, t_amb, lo=lo, hi=1e7, rtol=1e-3, max_it=800, t_cap=dp.T_CAP)
            return float(b["s_star"]), bool(dp.certified(b))
        except RuntimeError as e:
            if "not converged" not in str(e):
                raise
    raise RuntimeError("certified bracket did not converge")


def eval_kt_sstar(dyn_grid, an_grid, curve, t_amb=T_AMB_K):
    """Conservative certified s* under nonlinear silicon k(T) = k0 * (T/300)^-1.3 via peak-T worst-k enclosure."""
    # Fixed-point upper bound on silicon k(T) degradation at operating peak T (monotone inverse-isotone bound)
    R0 = build_interposer_fv(k_scale_si=1.0)
    t_peak_est = t_amb + float(np.max(R0 @ dyn_grid))
    k_min_scale = (min(t_peak_est + 40.0, 500.0) / 300.0) ** (-1.3)
    R_kt = build_interposer_fv(k_scale_si=k_min_scale)
    return eval_certified_sstar(R_kt, dyn_grid, an_grid, curve, t_amb)


def optimize_interposer(n_logic, n_hbm, mode, R_fv, W_op, curve, steps=220, lr=0.18):
    """Optimize continuous (x, y) chiplet positions on the 3D FV interposer with JAX Adam + cosine decay."""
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
    e_i = jnp.array([e[0] for e in edges])
    e_j = jnp.array([e[1] for e in edges])

    pts = np.linspace(DIE_MM / (2 * NX), DIE_MM - DIE_MM / (2 * NX), NX)
    gx, gy = np.meshgrid(pts, pts, indexing="ij")
    grid_xy = jnp.array(np.column_stack([gx.ravel(), gy.ravel()]))
    R_j = jnp.asarray(R_fv)
    W_j = jnp.asarray(W_op) * 1e6  # um per K
    sigma2 = (DIE_MM / NX * 1.15) ** 2
    beta = 0.045
    min_sep = 3.2

    # Deterministic initial ring inside [3, 17] mm
    angles = np.linspace(0, 2 * np.pi, m, endpoint=False) + 0.25
    init = np.column_stack([DIE_MM / 2 + 4.5 * np.cos(angles), DIE_MM / 2 + 4.5 * np.sin(angles)])

    def project_weights(xy):
        diff = xy[:, None, :] - grid_xy[None, :, :]
        raw = jnp.exp(-jnp.sum(diff ** 2, axis=-1) / (2.0 * sigma2))
        return raw / jnp.sum(raw, axis=-1, keepdims=True)

    def loss_fn(xy):
        P = project_weights(xy)
        p_grid = P.T @ dyn
        an_grid = P.T @ an
        dT_grid = R_j @ p_grid
        w_um = W_j @ dT_grid
        # Normalized physical objectives
        wl = jnp.sum(jnp.sqrt(jnp.sum((xy[e_i] - xy[e_j]) ** 2, axis=-1) + 1e-4)) / (len(edges) * DIE_MM)
        peak_t = (jnp.log(jnp.sum(jnp.exp(0.15 * dT_grid))) / 0.15) / 100.0
        warp_um = (jnp.log(jnp.sum(jnp.exp(0.1 * w_um))) / 0.1) / 100.0
        # Differentiable spectral radius of R_j * diag(an_grid * exp(beta * dT_grid))
        w_lk = an_grid * jnp.exp(jnp.clip(beta * dT_grid, 0.0, 12.0))
        v = jnp.ones(NX * NX) / float(NX)
        for _ in range(6):
            v = R_j @ (w_lk * v)
            v = v / (jnp.linalg.norm(v) + 1e-12)
        rho_bar = jnp.log(jnp.dot(v, R_j @ (w_lk * v)) + 1e-12)
        # Overlap & die boundary repulsion
        diff = xy[:, None, :] - xy[None, :, :]
        dist = jnp.sqrt(jnp.sum(diff ** 2, axis=-1) + 1e-6)
        ov = jnp.sum(jnp.triu(jnp.maximum(0.0, min_sep - dist) ** 2, k=1))
        bnd = jnp.sum(jnp.maximum(0.0, 1.8 - xy) ** 2 + jnp.maximum(0.0, xy - (DIE_MM - 1.8)) ** 2)
        pen = 50.0 * ov + 50.0 * bnd
        if mode == "wirelength_only":
            return 2.0 * wl + pen
        if mode == "peakT_only":
            return 0.15 * wl + 4.0 * peak_t + pen
        if mode == "warpage_only":
            return 0.15 * wl + 4.0 * warp_um + pen
        if mode == "joint_warpage_sstar":
            return 0.15 * wl + 3.5 * warp_um + 1.8 * rho_bar + pen
        raise ValueError(f"unknown mode: {mode}")

    grad_fn = jax.jit(jax.grad(loss_fn))
    xy = jnp.array(init)
    m1 = jnp.zeros_like(xy)
    m2 = jnp.zeros_like(xy)
    b1, b2, eps_a = 0.9, 0.999, 1e-8
    for t in range(1, steps + 1):
        g = grad_fn(xy)
        g_norm = jnp.linalg.norm(g)
        g = jnp.where(g_norm > 5.0, g * (5.0 / (g_norm + 1e-12)), g)
        m1 = b1 * m1 + (1.0 - b1) * g
        m2 = b2 * m2 + (1.0 - b2) * (g ** 2)
        m1h = m1 / (1.0 - b1 ** t)
        m2h = m2 / (1.0 - b2 ** t)
        lr_t = lr * 0.5 * (1.0 + np.cos(np.pi * t / steps))
        xy = jnp.clip(xy - lr_t * m1h / (jnp.sqrt(m2h) + eps_a), 1.5, DIE_MM - 1.5)

    # Central finite-difference gradient check at final xy
    g_ad = np.asarray(grad_fn(xy))
    eps_fd = 1e-6
    g_fd = np.zeros_like(g_ad)
    xy_np = np.asarray(xy)
    for idx_i in np.ndindex(xy_np.shape):
        e = np.zeros_like(xy_np)
        e[idx_i] = eps_fd
        g_fd[idx_i] = (float(loss_fn(jnp.array(xy_np + e))) - float(loss_fn(jnp.array(xy_np - e)))) / (2 * eps_fd)
    grad_err = float(np.max(np.abs(g_ad - g_fd)) / max(1e-12, float(np.max(np.abs(g_fd)))))

    # Physical evaluation on exact 3D FV + 2D Kirchhoff plate + certified fixed-k & k(T)
    P_np = np.asarray(project_weights(xy))
    p_grid = P_np.T @ np.asarray(dyn)
    an_grid = P_np.T @ np.asarray(an)
    dT_grid = R_fv @ p_grid
    w_um = (W_op @ dT_grid) * 1e6
    s_fix, cert_fix = eval_certified_sstar(R_fv, p_grid, an_grid, curve)
    s_kt, cert_kt = eval_kt_sstar(p_grid, an_grid, curve)
    wl_mm = float(np.sum(np.sqrt(np.sum((xy_np[np.asarray(e_i)] - xy_np[np.asarray(e_j)]) ** 2, axis=-1))))
    pk_rise = float(np.max(dT_grid))
    return {
        "mode": mode,
        "wirelength_mm": round(wl_mm, 3),
        "peak_rise_K": round(pk_rise, 2),
        "warpage_max_um": round(float(np.max(w_um)), 2),
        "suhir_shear_MPa": round(suhir_shear_mpa(pk_rise), 3),
        "s_star_fixed": round(s_fix, 6),
        "certified_fixed": cert_fix,
        "s_star_kt": round(s_kt, 6),
        "certified_kt": cert_kt,
        "grad_rel_err": float(f"{grad_err:.2e}"),
    }


def evaluate_gate(doc):
    """Apply pre-registered B1-B3 pass bars and invalidation rules."""
    v = doc["validations"]
    if v["fv_1d_rel_err"] >= 1e-12 or v["timoshenko_rel_err"] >= 1e-12 or v["kirchhoff_navier_rel_err"] >= 0.015:
        return {"verdict": "INVALID", "reason": "physics parity exceeded bar"}
    max_grad = 0.0
    b2_min_warp_cut = float("inf")
    b2_min_s_vs_pk = float("inf")
    b3_min_s_fix = float("inf")
    b3_min_s_kt = float("inf")
    b3_max_wl_ratio = 0.0
    for bname, rows in doc["benchmarks"].items():
        by_m = {r["mode"]: r for r in rows}
        for r in rows:
            if not (r["certified_fixed"] and r["certified_kt"]):
                return {"verdict": "INVALID", "reason": f"uncertified in {bname}/{r['mode']}"}
            max_grad = max(max_grad, r["grad_rel_err"])
            if max_grad >= 1e-5:
                return {"verdict": "INVALID", "reason": f"grad_rel_err >= 1e-5 in {bname}/{r['mode']}"}
        j, pk, wl = by_m["joint_warpage_sstar"], by_m["peakT_only"], by_m["wirelength_only"]
        b2_min_warp_cut = min(b2_min_warp_cut, (1.0 - j["warpage_max_um"] / pk["warpage_max_um"]) * 100.0)
        b2_min_s_vs_pk = min(b2_min_s_vs_pk, (j["s_star_fixed"] / pk["s_star_fixed"] - 1.0) * 100.0)
        b3_min_s_fix = min(b3_min_s_fix, (j["s_star_fixed"] / wl["s_star_fixed"] - 1.0) * 100.0)
        b3_min_s_kt = min(b3_min_s_kt, (j["s_star_kt"] / wl["s_star_kt"] - 1.0) * 100.0)
        b3_max_wl_ratio = max(b3_max_wl_ratio, j["wirelength_mm"] / wl["wirelength_mm"])
    b1_pass = max_grad < 1e-5
    b2_pass = b2_min_warp_cut >= 15.0 and b2_min_s_vs_pk >= -2.0
    b3_pass = b3_min_s_fix >= 5.0 and b3_min_s_kt >= 5.0 and b3_max_wl_ratio <= 2.0
    verdict = "PASS" if (b1_pass and b2_pass and b3_pass) else "FAIL"
    return {
        "verdict": verdict,
        "b1_pass": b1_pass, "max_grad_rel_err": float(f"{max_grad:.2e}"),
        "b2_pass": b2_pass, "b2_min_warp_cut_pct": round(b2_min_warp_cut, 2), "b2_min_s_vs_pk_pct": round(b2_min_s_vs_pk, 2),
        "b3_pass": b3_pass, "b3_min_s_fix_gain_pct": round(b3_min_s_fix, 2),
        "b3_min_s_kt_gain_pct": round(b3_min_s_kt, 2), "b3_max_wl_ratio": round(b3_max_wl_ratio, 3),
    }


def main(out_path):
    t0 = time.perf_counter()
    _, curve, curve_sha = load_leak_curve(G92E)
    R_fv = build_interposer_fv()
    W_op, _ = build_kirchhoff_plate_operator()

    # 1. Physics parity validations
    p_unif = np.full(NX * NX, 1.0 / (NX * NX))
    r_num_1d = float(np.mean(R_fv @ p_unif))
    r_ana_1d = analytical_1d_stack_R()
    fv_1d_err = abs(r_num_1d - r_ana_1d) / r_ana_1d
    tim_err = timoshenko_parity()
    nav_err = navier_plate_parity()

    modes = ("wirelength_only", "peakT_only", "warpage_only", "joint_warpage_sstar")
    benchmarks = {}
    for bname, nl, nh in (("interposer_6ch", 3, 3), ("interposer_10ch", 4, 6)):
        rows = [optimize_interposer(nl, nh, m, R_fv, W_op, curve) for m in modes]
        benchmarks[bname] = rows
        for r in rows:
            print(f"{bname}/{r['mode']}: wl={r['wirelength_mm']}mm pkT={r['peak_rise_K']}K warp={r['warpage_max_um']}um s*={r['s_star_fixed']} s*_kt={r['s_star_kt']}", flush=True)

    doc = {
        "jax_version": jax.__version__,
        "t_amb_K": T_AMB_K,
        "die_mm": DIE_MM,
        "grid_nx": NX,
        "leak_curve_sha256": curve_sha,
        "validations": {
            "fv_1d_rel_err": float(f"{fv_1d_err:.2e}"),
            "timoshenko_rel_err": float(f"{tim_err:.2e}"),
            "kirchhoff_navier_rel_err": float(f"{nav_err:.4e}"),
        },
        "benchmarks": benchmarks,
    }
    doc["evaluation"] = evaluate_gate(doc)
    doc["wall_s"] = round(time.perf_counter() - t0, 2)
    doc["complete"] = True
    out = Path(out_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(doc, indent=1) + "\n", encoding="utf-8", newline="\n")
    print("VERDICT:", json.dumps(doc["evaluation"]), flush=True)


if __name__ == "__main__":
    main(sys.argv[1])
