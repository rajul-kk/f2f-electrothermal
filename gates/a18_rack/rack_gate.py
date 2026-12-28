"""a18 rack-sched-gate: Darcy-Weisbach hydraulic + multi-node GPU/HBM rack thermal gate.

Upgrades rack-model-dry to open3d-thermal fidelity:
1. Coupled Darcy-Weisbach parallel-branch hydraulic solver (flow redistribution under branch fouling/valve faults).
2. 3-node physical package per GPU (Logic Die + HBM Stack + Cold-Plate Base) reduced via exact Schur complement.
3. Leakage-slope (gamma) sensitivity bracketing and held-out 4-tier heterogeneous workloads.
Usage: python -B gates/a18_rack/rack_gate.py <out.json>
"""
import json
import sys
import time
from pathlib import Path

import numpy as np
from f2fet import _g4 as g4
from f2fet import _g4b as dp
from f2fet import default_opentsense_root
from f2fet.margin import load_leak_curve
from opentsense.thermal import electrothermal as et
from opentsense.thermal import runaway

G92E = str(default_opentsense_root() / "gates/g92e/record/asap7/result.json")
T_IN_K = 318.15
R_JC_LOGIC = 0.018
R_JC_HBM = 0.035
R_LAT_PKG = 0.25
R_CP_NOM = 0.028
MCP_BRANCH_NOM = 260.0
G_CHASSIS = 1e-4


def solve_manifold_hydraulics(k_branches, q_total):
    """Exact Darcy-Weisbach parallel-branch flow split: Delta_P = K_b * Q_b^2, sum(Q_b) = q_total."""
    k = np.asarray(k_branches, dtype=float)
    inv_sqrt_k = 1.0 / np.sqrt(k)
    q = q_total * inv_sqrt_k / float(np.sum(inv_sqrt_k))
    dp_pa = float(k[0] * q[0] ** 2)
    return q, dp_pa


def pkg_resistance_2x2(r_jc_l=R_JC_LOGIC, r_jc_h=R_JC_HBM, r_lat=R_LAT_PKG):
    """Exact 2x2 local package thermal resistance [logic, hbm] above the shared cold-plate base."""
    g = np.array([[1.0 / r_jc_l + 1.0 / r_lat, -1.0 / r_lat],
                  [-1.0 / r_lat, 1.0 / r_jc_h + 1.0 / r_lat]], dtype=float)
    return np.linalg.inv(g)


def build_multinode_rack_R(n_branches, n_series, q_branches, r_cp_scales=None,
                           mcp_nom=MCP_BRANCH_NOM, r_cp_nom=R_CP_NOM, g_chassis=G_CHASSIS):
    """Build (2N, 2N) active-silicon thermal resistance matrix (logic + HBM per GPU) over a hydraulic manifold."""
    n_gpu = n_branches * n_series
    q_nom_b = 1.0
    if r_cp_scales is None:
        r_cp_scales = np.ones(n_branches, dtype=float)
    r_gpu = np.full((n_gpu, n_gpu), float(g_chassis), dtype=float)
    for b in range(n_branches):
        qb = float(q_branches[b])
        r_conv = float(r_cp_scales[b]) * r_cp_nom * ((q_nom_b / qb) ** 0.8)
        inv_mcp = 1.0 / (mcp_nom * qb)
        for i in range(n_series):
            gi = b * n_series + i
            r_gpu[gi, gi] = r_conv + 0.5 * inv_mcp
            for j in range(i):
                r_gpu[gi, b * n_series + j] = inv_mcp
    # Lift GPU cold-plate matrix to (2N, 2N) active silicon nodes and add exact 2x2 package network per GPU
    R = np.repeat(np.repeat(r_gpu, 2, axis=0), 2, axis=1)
    r_pkg = pkg_resistance_2x2()
    for g in range(n_gpu):
        R[2 * g:2 * g + 2, 2 * g:2 * g + 2] += r_pkg
    return R


def build_full_3n_matrix_check(n_branches, n_series, q_branches, r_cp_scales=None,
                               mcp_nom=MCP_BRANCH_NOM, r_cp_nom=R_CP_NOM, g_chassis=G_CHASSIS):
    """Assemble and invert the full 3N x 3N (logic, hbm, cold-plate) nodal system for parity validation."""
    n_gpu = n_branches * n_series
    if r_cp_scales is None:
        r_cp_scales = np.ones(n_branches, dtype=float)
    r_gpu = np.full((n_gpu, n_gpu), float(g_chassis), dtype=float)
    for b in range(n_branches):
        qb = float(q_branches[b])
        r_conv = float(r_cp_scales[b]) * r_cp_nom * ((1.0 / qb) ** 0.8)
        inv_mcp = 1.0 / (mcp_nom * qb)
        for i in range(n_series):
            gi = b * n_series + i
            r_gpu[gi, gi] = r_conv + 0.5 * inv_mcp
            for j in range(i):
                r_gpu[gi, b * n_series + j] = inv_mcp
    g_cp = np.linalg.inv(r_gpu)
    # Full 3N system: [logic_0, hbm_0, ..., logic_{N-1}, hbm_{N-1}, cp_0, ..., cp_{N-1}]
    G = np.zeros((3 * n_gpu, 3 * n_gpu), dtype=float)
    G[2 * n_gpu:, 2 * n_gpu:] = g_cp
    gl, gh, glat = 1.0 / R_JC_LOGIC, 1.0 / R_JC_HBM, 1.0 / R_LAT_PKG
    for g in range(n_gpu):
        li, hi, ci = 2 * g, 2 * g + 1, 2 * n_gpu + g
        G[li, li] += gl + glat
        G[li, hi] -= glat
        G[li, ci] -= gl
        G[hi, hi] += gh + glat
        G[hi, li] -= glat
        G[hi, ci] -= gh
        G[ci, ci] += gl + gh
        G[ci, li] -= gl
        G[ci, hi] -= gh
    return np.linalg.inv(G)[:2 * n_gpu, :2 * n_gpu]


def expand_gpu_jobs(gpu_dyn, gpu_an, logic_frac=0.8):
    """Split per-GPU power/leakage into (2N,) [logic, hbm] node vectors."""
    n = len(gpu_dyn)
    dyn = np.empty(2 * n, dtype=float)
    an = np.empty(2 * n, dtype=float)
    dyn[0::2] = logic_frac * gpu_dyn
    dyn[1::2] = (1.0 - logic_frac) * gpu_dyn
    an[0::2] = logic_frac * gpu_an
    an[1::2] = (1.0 - logic_frac) * gpu_an
    return dyn, an


def eval_schedule(R, gpu_dyn, gpu_an, curve, t_in=T_IN_K):
    """Compute certified s*, nominal peak rise, and per-GPU left-Perron z."""
    dyn, an = expand_gpu_jobs(gpu_dyn, gpu_an)
    r_op = runaway.operator(R)
    n2 = len(dyn)
    mk = lambda s: et.LeakModel(g4.TEMPS_C, an[:, None] * curve[None, :], np.arange(n2), n2, s)
    b = None
    for lo in (1e-4, 1.3e-4, 7e-5, 1e-3, 3e-4):
        try:
            b = g4._certified_bracket(r_op, dyn, mk, t_in, lo=lo, hi=1e4, rtol=1e-3, max_it=800, t_cap=dp.T_CAP)
            break
        except RuntimeError as e:
            if "not converged" not in str(e):
                raise
    if b is None:
        raise RuntimeError("certified bracket did not converge")
    o = runaway.classify(r_op, dyn, mk(b["s_lo"]), t_in, max_it=800, T_cap=dp.T_CAP)
    _, D = et.rho(r_op, mk(b["s_lo"]), o.T)
    z2 = np.asarray(et.perron(r_op.T * D[None, :])[2], dtype=float)
    z2 = z2 / float(np.sum(np.abs(z2)))
    z_gpu = z2[0::2] + z2[1::2]
    nom = runaway.classify(r_op, dyn, mk(1.0), t_in, max_it=800, T_cap=dp.T_CAP)
    pk = float(np.max(nom.T) - t_in) if nom.status == "converged" else None
    return {"s_star": float(b["s_star"]), "s_lo": float(b["s_lo"]), "s_hi": float(b["s_hi"]),
            "certified": bool(dp.certified(b)), "nom_peak_rise_K": pk, "z_gpu": z_gpu}


def assign_by_slot_rank(slot_scores, jobs_dyn, jobs_an):
    """Assign heaviest jobs to lowest-score slots."""
    slot_order = np.argsort(slot_scores)
    job_order = np.argsort(-jobs_dyn)
    d = np.zeros_like(jobs_dyn)
    a = np.zeros_like(jobs_an)
    for s, j in zip(slot_order, job_order):
        d[s], a[s] = jobs_dyn[j], jobs_an[j]
    return d, a


def fault_params(nb, fault_name):
    """Return (k_branches, r_cp_scales) for a named manifold fault scenario."""
    k = np.ones(nb, dtype=float)
    rcp = np.ones(nb, dtype=float)
    n_bad = max(1, nb // 4)
    if fault_name == "nominal_sym":
        return k, rcp
    if fault_name == "fouled_25pct":
        k[:n_bad] = 2.2
        rcp[:n_bad] = 1.8
        return k, rcp
    if fault_name == "valve_fault_asymm":
        k[:n_bad] = 4.0
        rcp[:n_bad] = 1.2
        return k, rcp
    raise ValueError(f"unknown fault: {fault_name}")


def evaluate_gate(doc):
    """Apply pre-registered B1-B3 pass bars and invalidation rules."""
    if doc.get("hydraulic_parity_err", 1.0) >= 1e-12 or doc.get("schur_3n_parity_err", 1.0) >= 1e-12:
        return {"verdict": "INVALID", "reason": "physics parity exceeded 1e-12"}
    b1_min_rr = float("inf")
    b1_min_rand = float("inf")
    b2_min_up = float("inf")
    b2_min_cool = float("inf")
    b2_cool_gt15 = 0
    b2_asymm_cells = 0
    for cell in doc["cells"]:
        sc = cell["schedules"]
        for k in ("z_guided", "round_robin", "upstream_heavy", "coolest_first"):
            if not sc[k]["certified"]:
                return {"verdict": "INVALID", "reason": f"uncertified schedule {k} in {cell['id']}"}
        if sc["random_30"]["certified_count"] < 25:
            return {"verdict": "INVALID", "reason": f"random_30 certified < 25 in {cell['id']}"}
        b1_min_rr = min(b1_min_rr, cell["gain_vs_rr_pct"])
        b1_min_rand = min(b1_min_rand, cell["gain_vs_rand_med_pct"])
        if cell["fault"] != "nominal_sym":
            b2_asymm_cells += 1
            b2_min_up = min(b2_min_up, cell["gain_vs_upstream_pct"])
            b2_min_cool = min(b2_min_cool, cell["gain_vs_coolest_pct"])
            if cell["gain_vs_coolest_pct"] >= 1.5:
                b2_cool_gt15 += 1
    beta_ok = all(r["certified"] and r["z_s_star"] > r["upstream_s_star"] for r in doc["beta_sensitivity"])
    b1_pass = b1_min_rr >= 5.0 and b1_min_rand >= 5.0
    b2_pass = b2_min_up >= 3.0 and b2_min_cool >= 0.0 and b2_cool_gt15 >= (b2_asymm_cells // 2)
    b3_pass = beta_ok
    verdict = "PASS" if (b1_pass and b2_pass and b3_pass) else "FAIL"
    return {
        "verdict": verdict,
        "b1_pass": b1_pass,
        "b1_min_vs_rr_pct": round(b1_min_rr, 2),
        "b1_min_vs_rand_med_pct": round(b1_min_rand, 2),
        "b2_pass": b2_pass,
        "b2_min_vs_upstream_pct": round(b2_min_up, 2),
        "b2_min_vs_coolest_pct": round(b2_min_cool, 2),
        "b2_coolest_ge_1p5_count": f"{b2_cool_gt15}/{b2_asymm_cells}",
        "b3_pass": b3_pass,
    }


def main(out_path):
    t0 = time.perf_counter()
    _, curve, curve_sha = load_leak_curve(G92E)

    # 1. Exact hydraulic & 3N Schur parity checks
    k_chk, rcp_chk = fault_params(4, "valve_fault_asymm")
    q_chk, dp_chk = solve_manifold_hydraulics(k_chk, 4.0)
    dp_all = k_chk * (q_chk ** 2)
    hyd_err = float(max(np.max(np.abs(dp_all - dp_chk)) / dp_chk, abs(np.sum(q_chk) - 4.0) / 4.0))
    R_schur = build_multinode_rack_R(4, 4, q_chk, rcp_chk)
    R_full = build_full_3n_matrix_check(4, 4, q_chk, rcp_chk)
    schur_err = float(np.max(np.abs(R_schur - R_full)) / np.max(np.abs(R_full)))

    rng = np.random.default_rng(20261220)
    cells = []
    tiers = np.array([1200.0, 800.0, 400.0, 150.0])
    an_tiers = np.array([10.0, 6.7, 3.3, 1.25])

    for rname, nb, ns in (("rack_16gpu", 4, 4), ("rack_72gpu_nvl72", 18, 4)):
        n = nb * ns
        jobs_dyn = np.repeat(tiers, n // 4)
        jobs_an = np.repeat(an_tiers, n // 4)
        u_dyn = np.full(n, float(np.mean(jobs_dyn)))
        u_an = np.full(n, float(np.mean(jobs_an)))
        u_dyn2, _ = expand_gpu_jobs(u_dyn, u_an)
        for fault in ("nominal_sym", "fouled_25pct", "valve_fault_asymm"):
            k_b, rcp_b = fault_params(nb, fault)
            for fs in (1.0, 0.6):
                q_b, _ = solve_manifold_hydraulics(k_b, fs * nb)
                R = build_multinode_rack_R(nb, ns, q_b, rcp_b)
                # Slot scores: z_guided (left-Perron), coolest_first (static T_nom), upstream_heavy (pos index)
                z_unif = eval_schedule(R, u_dyn, u_an, curve)["z_gpu"]
                t_nom2 = R @ u_dyn2
                t_nom_gpu = np.maximum(t_nom2[0::2], t_nom2[1::2])
                pos_rank = np.array([i * nb + b for b in range(nb) for i in range(ns)], dtype=float)
                rr_idx = np.arange(n)

                sched_inputs = {
                    "z_guided": assign_by_slot_rank(z_unif, jobs_dyn, jobs_an),
                    "coolest_first": assign_by_slot_rank(t_nom_gpu, jobs_dyn, jobs_an),
                    "upstream_heavy": assign_by_slot_rank(pos_rank, jobs_dyn, jobs_an),
                    "round_robin": (jobs_dyn[rr_idx % 4 * (n // 4) + rr_idx // 4],
                                    jobs_an[rr_idx % 4 * (n // 4) + rr_idx // 4]),
                }
                res = {}
                for sname, (d, a) in sched_inputs.items():
                    ev = eval_schedule(R, d, a, curve)
                    res[sname] = {k: ev[k] for k in ("s_star", "s_lo", "s_hi", "certified", "nom_peak_rise_K")}
                rand_s = []
                for _ in range(30):
                    p = rng.permutation(n)
                    ev = eval_schedule(R, jobs_dyn[p], jobs_an[p], curve)
                    if ev["certified"]:
                        rand_s.append(ev["s_star"])
                res["random_30"] = {
                    "certified_count": len(rand_s),
                    "min_s_star": float(min(rand_s)),
                    "median_s_star": float(np.median(rand_s)),
                    "max_s_star": float(max(rand_s)),
                }
                sz = res["z_guided"]["s_star"]
                cid = f"{rname}/{fault}/flow_{round(fs * 100)}pct"
                row = {
                    "id": cid, "rack": rname, "fault": fault, "flow_pct": round(fs * 100),
                    "q_min_branch": round(float(np.min(q_b)), 4), "q_max_branch": round(float(np.max(q_b)), 4),
                    "schedules": res,
                    "gain_vs_rr_pct": round((sz / res["round_robin"]["s_star"] - 1.0) * 100.0, 2),
                    "gain_vs_upstream_pct": round((sz / res["upstream_heavy"]["s_star"] - 1.0) * 100.0, 2),
                    "gain_vs_coolest_pct": round((sz / res["coolest_first"]["s_star"] - 1.0) * 100.0, 2),
                    "gain_vs_rand_med_pct": round((sz / res["random_30"]["median_s_star"] - 1.0) * 100.0, 2),
                }
                cells.append(row)
                print(f"{cid}: z={sz:.3f} vs_up={row['gain_vs_upstream_pct']:+.2f}% vs_cool={row['gain_vs_coolest_pct']:+.2f}% vs_rr={row['gain_vs_rr_pct']:+.2f}%", flush=True)

    # Leakage-slope sensitivity check on rack_16gpu / fouled_25pct / flow_60pct
    nb, ns = 4, 4
    n = nb * ns
    jobs_dyn = np.repeat(tiers, n // 4)
    jobs_an = np.repeat(an_tiers, n // 4)
    u_dyn, u_an = np.full(n, float(np.mean(jobs_dyn))), np.full(n, float(np.mean(jobs_an)))
    k_b, rcp_b = fault_params(nb, "fouled_25pct")
    q_b, _ = solve_manifold_hydraulics(k_b, 0.6 * nb)
    R_s = build_multinode_rack_R(nb, ns, q_b, rcp_b)
    pos_rank = np.array([i * nb + b for b in range(nb) for i in range(ns)], dtype=float)
    up_d, up_a = assign_by_slot_rank(pos_rank, jobs_dyn, jobs_an)
    beta_rows = []
    for gamma in (0.8, 1.0, 1.2):
        c_g = np.power(curve, gamma)
        z_u = eval_schedule(R_s, u_dyn, u_an, c_g)["z_gpu"]
        zd, za = assign_by_slot_rank(z_u, jobs_dyn, jobs_an)
        ez = eval_schedule(R_s, zd, za, c_g)
        eu = eval_schedule(R_s, up_d, up_a, c_g)
        beta_rows.append({
            "gamma": gamma, "z_s_star": round(ez["s_star"], 4), "upstream_s_star": round(eu["s_star"], 4),
            "gain_pct": round((ez["s_star"] / eu["s_star"] - 1.0) * 100.0, 2),
            "certified": bool(ez["certified"] and eu["certified"]),
        })

    doc = {
        "t_in_K": T_IN_K,
        "leak_curve_sha256": curve_sha,
        "hydraulic_parity_err": hyd_err,
        "schur_3n_parity_err": schur_err,
        "cells": cells,
        "beta_sensitivity": beta_rows,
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
