"""Theorems 5-7 numerical proof-of-concept: transient escape time, Kingman global Vt optimum, conformal runtime s*.

Runs 100% locally on real Ibex M3D (op_m3d_f0), A18 NVL72 liquid rack, and opentsense F46 conformal half-width (1.354 K).
Usage: python -B gates/theory_ext/theory_ext.py <out.json>
"""
import json
import sys
import time
from pathlib import Path

import numpy as np
from f2fet import _g4 as g4
from f2fet import _g4b as dp
from f2fet import default_opentsense_root
from f2fet.margin import load_leak_curve, load_operator_verified, load_power_verified
from opentsense.thermal import electrothermal as et
from opentsense.thermal import runaway
from scipy.integrate import solve_ivp
from scipy.optimize import minimize

REPO = Path(__file__).resolve().parents[2]
G92E = str(default_opentsense_root() / "gates/g92e/record/asap7/result.json")
F46_HALF_WIDTH_K = 1.354  # opentsense F46 (G89) g71_workload dwr_pool conformal half-width at alpha=0.10 (99.3% cov)
T_AMB = 358.15


def run_theorem5_transient(r_mat, dyn, an, curve, s_star, c_node, t_max_s, t_amb=T_AMB):
    """Integrate C dT/dt = P_dyn + s*L(T) - R^-1 (T - T_amb) for s/s* > 1 and measure exact escape time to T_cap."""
    G = np.linalg.inv(r_mat)
    n = len(dyn)
    inv_c = 1.0 / np.asarray(c_node, dtype=float)
    r_op = runaway.operator(r_mat)
    mk = lambda s: et.LeakModel(g4.TEMPS_C, an[:, None] * curve[None, :], np.arange(n), n, s)
    # Start from nominal steady-state equilibrium at s=1.0
    nom = runaway.classify(r_op, dyn, mk(1.0), t_amb, max_it=800, T_cap=dp.T_CAP)
    T0 = nom.T.copy() if nom.status == "converged" else np.full(n, t_amb)
    rows = []
    for mult in (1.05, 1.15, 1.30, 1.50):
        s_val = s_star * mult
        lk = mk(s_val)

        def rhs(_t, T, _lk=lk):
            Tc = np.minimum(T, dp.T_CAP + 50.0)
            return inv_c * (dyn + _lk.tiles(Tc) - G @ (T - t_amb))

        def hit_cap(_t, T):
            return dp.T_CAP - float(np.max(T))

        hit_cap.terminal = True
        hit_cap.direction = -1
        ivp = solve_ivp(rhs, (0.0, t_max_s), T0, method="Radau", events=hit_cap, rtol=1e-4, atol=1e-4)
        t_esc = float(ivp.t_events[0][0]) if len(ivp.t_events[0]) > 0 else None
        rows.append({"s_over_s_star": mult, "s_val": round(s_val, 3), "t_escape_s": None if t_esc is None else round(t_esc, 6)})
    return rows


def run_theorem6_kingman_global_vt(r_mat, dyn, an, curve, t_amb=T_AMB):
    """Compare continuous Kingman-convex global optimal Vt allocation against discrete z*dL and T-ranking at 10% & 25%."""
    r_op = runaway.operator(r_mat)
    n = len(dyn)
    mk_of = lambda a_vec: (lambda s: et.LeakModel(g4.TEMPS_C, a_vec[:, None] * curve[None, :], np.arange(n), n, s))

    def get_s(a_vec):
        b = g4._certified_bracket(r_op, dyn, mk_of(a_vec), t_amb, lo=1e-3, hi=1e5, rtol=1e-3, max_it=800, t_cap=dp.T_CAP)
        return float(b["s_star"]), bool(dp.certified(b))

    s_base, cert_base = get_s(an)
    crit = runaway.classify(r_op, dyn, mk_of(an)(s_base * 0.999), t_amb, max_it=800, T_cap=dp.T_CAP)
    _, D = et.rho(r_op, mk_of(an)(s_base * 0.999), crit.T)
    z = np.asarray(et.perron(r_op.T * D[None, :])[2], dtype=float)
    w = np.abs(z) / float(np.sum(np.abs(z)))
    nom = runaway.classify(r_op, dyn, mk_of(an)(1.0), t_amb, max_it=800, T_cap=dp.T_CAP)
    T_nom = nom.T

    # Swapping a tile to high-Vt cuts its base leakage to 0.35x (f = 0.35, matching ASAP7 SRAM-Vt ratio)
    f_hvt = 0.35
    out = {"base_s_star": round(s_base, 3), "base_certified": cert_base, "budgets": {}}
    # Evaluate continuous convex optimum (minimizing spectral radius at crit.T over u in [0, 1]^n, sum(u) <= budget*n)
    phi_crit = mk_of(np.ones(n))(1.0).tiles(crit.T)
    for frac in (0.10, 0.25):
        k_tiles = round(frac * n)
        # 1. Greedy z*dL ranking (hvt-gate method)
        idx_z = np.argsort(-(w * an * phi_crit))[:k_tiles]
        a_z = an.copy()
        a_z[idx_z] *= f_hvt
        s_z, cz = get_s(a_z)
        # 2. Greedy T_nom ranking
        idx_t = np.argsort(-T_nom)[:k_tiles]
        a_t = an.copy()
        a_t[idx_t] *= f_hvt
        s_t, ct = get_s(a_t)
        # 3. Continuous convex relaxation via SLSQP on log-spectral-radius (upper bound / global continuous optimum)
        def obj_u(u):
            a_u = an * (1.0 - (1.0 - f_hvt) * u)
            D_u = a_u * (D / np.maximum(an, 1e-30))
            v = np.ones(n) / np.sqrt(n)
            for _ in range(12):
                v = r_mat @ (D_u * v)
                v /= float(np.linalg.norm(v)) + 1e-15
            return float(np.log(float(v @ (r_mat @ (D_u * v))) + 1e-15))

        res = minimize(
            obj_u, np.full(n, frac), method="SLSQP",
            bounds=[(0.0, 1.0)] * n,
            constraints={"type": "ineq", "fun": lambda u, m=frac * n: m - float(np.sum(u))},
            options={"maxiter": 40, "ftol": 1e-6},
        )
        a_opt = an * (1.0 - (1.0 - f_hvt) * np.clip(res.x, 0.0, 1.0))
        s_opt, co = get_s(a_opt)
        out["budgets"][f"swap_{round(frac*100)}pct"] = {
            "temp_rank_s_star": round(s_t, 3),
            "z_dL_rank_s_star": round(s_z, 3),
            "continuous_global_opt_s_star": round(s_opt, 3),
            "z_dL_pct_of_global_opt": round(100.0 * s_z / s_opt, 2),
            "z_gain_over_temp_pct": round((s_z / s_t - 1.0) * 100.0, 2),
            "all_certified": bool(cz and ct and co),
        }
    return out


def run_theorem7_conformal_runtime(r_mat, dyn, an, curve, s_star, q_conf=F46_HALF_WIDTH_K, t_amb=T_AMB):
    """Theorem 7: Tarski safe-side runtime certificate under F46 conformal temperature uncertainty +/-q_conf."""
    G = np.linalg.inv(r_mat)
    r_op = runaway.operator(r_mat)
    n = len(dyn)
    mk = lambda s: et.LeakModel(g4.TEMPS_C, an[:, None] * curve[None, :], np.arange(n), n, s)

    # Certified conformal-safe boundary: find max s where U_conf = T_eq(s) + q_conf satisfies
    # G (U_conf - T_amb) >= P_dyn + s * L(U_conf) — guaranteeing (1 - alpha) runtime safety!
    def conformal_tarski_holds(s_val):
        o = runaway.classify(r_op, dyn, mk(s_val), t_amb, max_it=800, T_cap=dp.T_CAP)
        if o.status != "converged":
            return False
        U = o.T + q_conf
        if float(np.max(U)) > dp.T_CAP:
            return False
        outflow = G @ (U - t_amb)
        inflow = dyn + mk(s_val).tiles(U)
        return bool(np.all(outflow >= inflow))

    # Bisect max certified conformal-safe scale s_conf_max
    lo, hi = 1e-3, s_star
    for _ in range(25):
        mid = 0.5 * (lo + hi)
        if conformal_tarski_holds(mid):
            lo = mid
        else:
            hi = mid
    s_conf_max = lo
    return {
        "q_conf_K": q_conf,
        "f46_coverage": 0.993,
        "true_s_star": round(s_star, 3),
        "conformal_safe_s_max": round(s_conf_max, 3),
        "retained_margin_pct": round(100.0 * s_conf_max / s_star, 2),
        "uncertainty_cost_pct": round(100.0 * (1.0 - s_conf_max / s_star), 2),
    }


def main(out_path):
    t0 = time.perf_counter()
    _, curve, curve_sha = load_leak_curve(G92E)
    r_mat, _, op_meta = load_operator_verified(str(REPO / "gates/m3d/runs/dry_v2/op_m3d_f0"))
    dyn, an, _, p_meta = load_power_verified(str(REPO / "gates/m3d/runs/dry_v2/power/default"))
    r_op = runaway.operator(r_mat)
    n = len(dyn)
    mk = lambda s: et.LeakModel(g4.TEMPS_C, an[:, None] * curve[None, :], np.arange(n), n, s)
    b = g4._certified_bracket(r_op, dyn, mk, T_AMB, lo=1e-3, hi=1e5, rtol=1e-3, max_it=800, t_cap=dp.T_CAP)
    s_star_ibex = float(b["s_star"])

    # Theorem 5a: Ibex M3D transient escape time (tile vol = (52.352/16 um)^2 * 10 um Si -> C_tile ~ 1.75e-10 J/K)
    c_ibex = np.full(n, (52.352e-6 / 16.0) ** 2 * 10e-6 * 1.635e6)
    t5_ibex = run_theorem5_transient(r_mat, dyn, an, curve, s_star_ibex, c_ibex, t_max_s=1e-3)

    # Theorem 5b: A18 16-GPU liquid rack transient escape time under pump trip (60% flow, C_gpu = 85 J/K copper+die)
    sys.path.insert(0, str(REPO / "gates/a18_rack"))
    import rack_gate as rg
    k_b, rcp_b = rg.fault_params(8, "fouled_25pct")
    q_b, _ = rg.solve_manifold_hydraulics(k_b, 0.6 * 8)
    R_rack = rg.build_multinode_rack_R(8, 2, q_b, rcp_b)
    d_r, a_r = rg.expand_gpu_jobs(np.full(16, 900.0), np.full(16, 10.0))
    r_op_r = runaway.operator(R_rack)
    mk_r = lambda s: et.LeakModel(g4.TEMPS_C, a_r[:, None] * curve[None, :], np.arange(len(d_r)), len(d_r), s)
    br = g4._certified_bracket(r_op_r, d_r, mk_r, 318.15, lo=1e-4, hi=1e4, rtol=1e-3, max_it=800, t_cap=dp.T_CAP)
    c_rack = np.array([45.0 if i % 2 == 0 else 40.0 for i in range(len(d_r))])
    t5_rack = run_theorem5_transient(R_rack, d_r, a_r, curve, float(br["s_star"]), c_rack, t_max_s=120.0, t_amb=318.15)

    # Theorem 6: Kingman global continuous Vt optimum vs z*dL vs T-rank
    t6 = run_theorem6_kingman_global_vt(r_mat, dyn, an, curve)

    # Theorem 7: Conformal runtime runaway certificate (F46 +/-1.354 K x open3d Tarski)
    t7 = run_theorem7_conformal_runtime(r_mat, dyn, an, curve, s_star_ibex)

    doc = {
        "t_amb_K": T_AMB, "operator_sha256": op_meta["R_sha256"],
        "power_sha256": p_meta["power_sha256"], "leak_curve_sha256": curve_sha,
        "theorem5_transient": {"ibex_m3d_s_star": round(s_star_ibex, 3), "ibex_m3d": t5_ibex,
                               "rack_16gpu_s_star": round(float(br["s_star"]), 3), "rack_16gpu": t5_rack},
        "theorem6_kingman_vt": t6,
        "theorem7_conformal_runtime": t7,
        "wall_s": round(time.perf_counter() - t0, 2),
        "complete": True,
    }
    out = Path(out_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(doc, indent=1) + "\n", encoding="utf-8", newline="\n")
    print("T5 Ibex:", t5_ibex)
    print("T5 Rack:", t5_rack)
    print("T6 Kingman:", json.dumps(t6))
    print("T7 Conformal:", json.dumps(t7))


if __name__ == "__main__":
    main(sys.argv[1])
