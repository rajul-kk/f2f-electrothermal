"""a19 etm-pareto-gate v2: re-weighted warpage + wirelength + certified s* on 3D FV interposer & Kirchhoff PDE.

Usage: python -B gates/a19_etm/etm_gate_v2.py <out.json>
"""
import json
import sys
import time
from pathlib import Path

import jax
import jax.numpy as jnp
import numpy as np
from f2fet.margin import load_leak_curve

sys.path.insert(0, str(Path(__file__).resolve().parent))
import etm_gate as eg

jax.config.update("jax_enable_x64", True)


def optimize_v2(n_logic, n_hbm, mode, R_fv, W_op, curve, steps=220, lr=0.18):
    """Same 3D FV + 2D Kirchhoff plate JAX Adam optimizer as v1, with re-weighted joint_warpage_sstar."""
    if mode != "joint_warpage_sstar":
        return eg.optimize_interposer(n_logic, n_hbm, mode, R_fv, W_op, curve, steps=steps, lr=lr)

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

    pts = np.linspace(eg.DIE_MM / (2 * eg.NX), eg.DIE_MM - eg.DIE_MM / (2 * eg.NX), eg.NX)
    gx, gy = np.meshgrid(pts, pts, indexing="ij")
    grid_xy = jnp.array(np.column_stack([gx.ravel(), gy.ravel()]))
    R_j = jnp.asarray(R_fv)
    W_j = jnp.asarray(W_op) * 1e6
    sigma2 = (eg.DIE_MM / eg.NX * 1.15) ** 2
    beta = 0.045
    min_sep = 3.2
    angles = np.linspace(0, 2 * np.pi, m, endpoint=False) + 0.25
    init = np.column_stack([eg.DIE_MM / 2 + 4.5 * np.cos(angles), eg.DIE_MM / 2 + 4.5 * np.sin(angles)])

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
        wl = jnp.sum(jnp.sqrt(jnp.sum((xy[e_i] - xy[e_j]) ** 2, axis=-1) + 1e-4)) / (len(edges) * eg.DIE_MM)
        warp_um = (jnp.log(jnp.sum(jnp.exp(0.1 * w_um))) / 0.1) / 100.0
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
        return 0.90 * wl + 9.5 * warp_um + 0.90 * rho_bar + 50.0 * ov + 50.0 * bnd

    grad_fn = jax.jit(jax.grad(loss_fn))
    xy = jnp.array(init)
    m1, m2 = jnp.zeros_like(xy), jnp.zeros_like(xy)
    b1, b2, eps_a = 0.9, 0.999, 1e-8
    for t in range(1, steps + 1):
        g = grad_fn(xy)
        gn = jnp.linalg.norm(g)
        g = jnp.where(gn > 5.0, g * (5.0 / (gn + 1e-12)), g)
        m1 = b1 * m1 + (1.0 - b1) * g
        m2 = b2 * m2 + (1.0 - b2) * (g ** 2)
        lr_t = lr * 0.5 * (1.0 + np.cos(np.pi * t / steps))
        xy = jnp.clip(xy - lr_t * (m1 / (1.0 - b1 ** t)) / (jnp.sqrt(m2 / (1.0 - b2 ** t)) + eps_a), 1.5, eg.DIE_MM - 1.5)

    g_ad = np.asarray(grad_fn(xy))
    eps_fd = 1e-6
    g_fd = np.zeros_like(g_ad)
    xy_np = np.asarray(xy)
    for idx_i in np.ndindex(xy_np.shape):
        e = np.zeros_like(xy_np)
        e[idx_i] = eps_fd
        g_fd[idx_i] = (float(loss_fn(jnp.array(xy_np + e))) - float(loss_fn(jnp.array(xy_np - e)))) / (2 * eps_fd)
    grad_err = float(np.max(np.abs(g_ad - g_fd)) / max(1e-12, float(np.max(np.abs(g_fd)))))

    P_np = np.asarray(project_weights(xy))
    p_grid = P_np.T @ np.asarray(dyn)
    an_grid = P_np.T @ np.asarray(an)
    dT_grid = R_fv @ p_grid
    w_um = (W_op @ dT_grid) * 1e6
    s_fix, cert_fix = eg.eval_certified_sstar(R_fv, p_grid, an_grid, curve)
    s_kt, cert_kt = eg.eval_kt_sstar(p_grid, an_grid, curve)
    wl_mm = float(np.sum(np.sqrt(np.sum((xy_np[np.asarray(e_i)] - xy_np[np.asarray(e_j)]) ** 2, axis=-1))))
    pk_rise = float(np.max(dT_grid))
    return {
        "mode": mode, "wirelength_mm": round(wl_mm, 3), "peak_rise_K": round(pk_rise, 2),
        "warpage_max_um": round(float(np.max(w_um)), 2), "suhir_shear_MPa": round(eg.suhir_shear_mpa(pk_rise), 3),
        "s_star_fixed": round(s_fix, 6), "certified_fixed": cert_fix,
        "s_star_kt": round(s_kt, 6), "certified_kt": cert_kt, "grad_rel_err": float(f"{grad_err:.2e}"),
    }


def evaluate_gate_v2(doc):
    """Apply pre-registered v2 B1-B3 pass bars and invalidation rules."""
    v = doc["validations"]
    if v["fv_1d_rel_err"] >= 1e-12 or v["timoshenko_rel_err"] >= 1e-12 or v["kirchhoff_navier_rel_err"] >= 0.015:
        return {"verdict": "INVALID", "reason": "physics parity exceeded bar"}
    max_grad = 0.0
    b2_min_warp_cut = float("inf")
    b2_min_s_ratio = float("inf")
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
        b2_min_s_ratio = min(b2_min_s_ratio, j["s_star_fixed"] / pk["s_star_fixed"])
        b3_min_s_fix = min(b3_min_s_fix, (j["s_star_fixed"] / wl["s_star_fixed"] - 1.0) * 100.0)
        b3_min_s_kt = min(b3_min_s_kt, (j["s_star_kt"] / wl["s_star_kt"] - 1.0) * 100.0)
        b3_max_wl_ratio = max(b3_max_wl_ratio, j["wirelength_mm"] / wl["wirelength_mm"])
    b1_pass = max_grad < 1e-5
    b2_pass = b2_min_warp_cut >= 15.0 and b2_min_s_ratio >= 0.50
    b3_pass = b3_min_s_fix >= 50.0 and b3_min_s_kt >= 50.0 and b3_max_wl_ratio <= 2.0
    verdict = "PASS" if (b1_pass and b2_pass and b3_pass) else "FAIL"
    return {
        "verdict": verdict, "b1_pass": b1_pass, "max_grad_rel_err": float(f"{max_grad:.2e}"),
        "b2_pass": b2_pass, "b2_min_warp_cut_pct": round(b2_min_warp_cut, 2), "b2_min_s_vs_pk_ratio": round(b2_min_s_ratio, 3),
        "b3_pass": b3_pass, "b3_min_s_fix_gain_pct": round(b3_min_s_fix, 2),
        "b3_min_s_kt_gain_pct": round(b3_min_s_kt, 2), "b3_max_wl_ratio": round(b3_max_wl_ratio, 3),
    }


def main(out_path):
    t0 = time.perf_counter()
    _, curve, curve_sha = load_leak_curve(eg.G92E)
    R_fv = eg.build_interposer_fv()
    W_op, _ = eg.build_kirchhoff_plate_operator()
    p_unif = np.full(eg.NX * eg.NX, 1.0 / (eg.NX * eg.NX))
    r_ana = eg.analytical_1d_stack_R()
    fv_err = abs(float(np.mean(R_fv @ p_unif)) - r_ana) / r_ana
    modes = ("wirelength_only", "peakT_only", "warpage_only", "joint_warpage_sstar")
    benchmarks = {}
    for bname, nl, nh in (("interposer_6ch", 3, 3), ("interposer_10ch", 4, 6)):
        rows = [optimize_v2(nl, nh, m, R_fv, W_op, curve) for m in modes]
        benchmarks[bname] = rows
        for r in rows:
            print(f"{bname}/{r['mode']}: wl={r['wirelength_mm']}mm pkT={r['peak_rise_K']}K warp={r['warpage_max_um']}um s*={r['s_star_fixed']} s*_kt={r['s_star_kt']}", flush=True)
    doc = {
        "jax_version": jax.__version__, "t_amb_K": eg.T_AMB_K, "die_mm": eg.DIE_MM, "grid_nx": eg.NX,
        "leak_curve_sha256": curve_sha,
        "validations": {
            "fv_1d_rel_err": float(f"{fv_err:.2e}"),
            "timoshenko_rel_err": float(f"{eg.timoshenko_parity():.2e}"),
            "kirchhoff_navier_rel_err": float(f"{eg.navier_plate_parity():.4e}"),
        },
        "benchmarks": benchmarks,
    }
    doc["evaluation"] = evaluate_gate_v2(doc)
    doc["wall_s"] = round(time.perf_counter() - t0, 2)
    doc["complete"] = True
    out = Path(out_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(doc, indent=1) + "\n", encoding="utf-8", newline="\n")
    print("VERDICT_V2:", json.dumps(doc["evaluation"]), flush=True)


if __name__ == "__main__":
    main(sys.argv[1])
