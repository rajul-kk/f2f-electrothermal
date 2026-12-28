"""a18 rack-sched-gate v2: iterative z-guided swap scheduler on Darcy-Weisbach + 3-node GPU/HBM racks.

Usage: python -B gates/a18_rack/rack_gate_v2.py <out.json>
"""
import json
import sys
import time
from pathlib import Path

import numpy as np
from f2fet import _g4 as g4
from f2fet import _g4b as dp
from f2fet.margin import load_leak_curve
from opentsense.thermal import electrothermal as et
from opentsense.thermal import runaway

sys.path.insert(0, str(Path(__file__).resolve().parent))
import rack_gate as rg

G92E = rg.G92E
T_IN_K = rg.T_IN_K


def eval_fast(R, gpu_dyn, gpu_an, curve, t_in=T_IN_K, need_z=False):
    """Certified s* (and optional per-GPU left-Perron z) on the 2N active-silicon operator."""
    dyn, an = rg.expand_gpu_jobs(gpu_dyn, gpu_an)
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
    z_gpu = None
    if need_z:
        o = runaway.classify(r_op, dyn, mk(b["s_lo"]), t_in, max_it=800, T_cap=dp.T_CAP)
        _, D = et.rho(r_op, mk(b["s_lo"]), o.T)
        z2 = np.asarray(et.perron(r_op.T * D[None, :])[2], dtype=float)
        z2 = z2 / float(np.sum(np.abs(z2)))
        z_gpu = z2[0::2] + z2[1::2]
    return {"s_star": float(b["s_star"]), "s_lo": float(b["s_lo"]), "s_hi": float(b["s_hi"]),
            "certified": bool(dp.certified(b)), "z_gpu": z_gpu}


def z_swap_schedule(R, init_dyn, init_an, curve, max_swaps=10):
    """Iterative left-Perron z-guided pairwise swap search starting from coolest_first."""
    d, a = init_dyn.copy(), init_an.copy()
    cur = eval_fast(R, d, a, curve, need_z=True)
    swaps_done = 0
    for _ in range(max_swaps):
        z = cur["z_gpu"]
        # Candidate donors: top-3 highest z*power slots; candidate receivers: lowest-z lighter slots
        hot_order = np.argsort(-(z * d))[:4]
        cool_order = np.argsort(z)
        best_ev, best_pair = None, None
        for hi in hot_order:
            for lo in cool_order:
                if d[lo] >= d[hi] - 1.0:
                    continue
                d_try, a_try = d.copy(), a.copy()
                d_try[hi], d_try[lo] = d_try[lo], d_try[hi]
                a_try[hi], a_try[lo] = a_try[lo], a_try[hi]
                ev = eval_fast(R, d_try, a_try, curve, need_z=False)
                if ev["certified"] and ev["s_star"] > cur["s_star"] * 1.0005 and (best_ev is None or ev["s_star"] > best_ev["s_star"]):
                    best_ev, best_pair = ev, (hi, lo)
                break  # test the single lowest-z lighter slot per hot donor
        if best_pair is None:
            break
        hi, lo = best_pair
        d[hi], d[lo] = d[lo], d[hi]
        a[hi], a[lo] = a[lo], a[hi]
        cur = eval_fast(R, d, a, curve, need_z=True)
        swaps_done += 1
    return d, a, cur, swaps_done


def make_nondegen_jobs(n):
    """37.5% heavy (1200 W), 37.5% medium (600 W), 25% light (150 W) heterogeneous job pool."""
    n_h = (3 * n) // 8
    n_m = (3 * n) // 8
    n_l = n - n_h - n_m
    dyn = np.array([1200.0] * n_h + [600.0] * n_m + [150.0] * n_l, dtype=float)
    an = np.array([10.0] * n_h + [5.0] * n_m + [1.25] * n_l, dtype=float)
    return dyn, an


def evaluate_gate_v2(doc):
    """Apply pre-registered v2 B1-B3 pass bars and invalidation rules."""
    if doc.get("hydraulic_parity_err", 1.0) >= 1e-12 or doc.get("schur_3n_parity_err", 1.0) >= 1e-12:
        return {"verdict": "INVALID", "reason": "physics parity exceeded 1e-12"}
    b1_min_rr = float("inf")
    b1_min_rand = float("inf")
    b2_min_up = float("inf")
    b2_min_cool = float("inf")
    b2_strict_cool = 0
    for cell in doc["cells"]:
        sc = cell["schedules"]
        for k in ("z_swap", "round_robin", "upstream_heavy", "coolest_first"):
            if not sc[k]["certified"]:
                return {"verdict": "INVALID", "reason": f"uncertified {k} in {cell['id']}"}
        if sc["random_30"]["certified_count"] < 25:
            return {"verdict": "INVALID", "reason": f"random_30 < 25 in {cell['id']}"}
        b1_min_rr = min(b1_min_rr, cell["gain_vs_rr_pct"])
        b1_min_rand = min(b1_min_rand, cell["gain_vs_rand_med_pct"])
        b2_min_cool = min(b2_min_cool, cell["gain_vs_coolest_pct"])
        if cell["gain_vs_coolest_pct"] > 0.0:
            b2_strict_cool += 1
        if cell["fault"] != "nominal_sym":
            b2_min_up = min(b2_min_up, cell["gain_vs_upstream_pct"])
    beta_ok = all(r["certified"] and r["z_s_star"] > r["upstream_s_star"] for r in doc["beta_sensitivity"])
    b1_pass = b1_min_rr >= 5.0 and b1_min_rand >= 10.0
    b2_pass = b2_min_up >= 100.0 and b2_min_cool >= 0.0 and b2_strict_cool >= 1
    b3_pass = beta_ok
    verdict = "PASS" if (b1_pass and b2_pass and b3_pass) else "FAIL"
    return {
        "verdict": verdict,
        "b1_pass": b1_pass, "b1_min_vs_rr_pct": round(b1_min_rr, 2), "b1_min_vs_rand_med_pct": round(b1_min_rand, 2),
        "b2_pass": b2_pass, "b2_min_vs_upstream_pct": round(b2_min_up, 2),
        "b2_min_vs_coolest_pct": round(b2_min_cool, 2), "b2_strict_over_coolest_cells": b2_strict_cool,
        "b3_pass": b3_pass,
    }


def main(out_path):
    t0 = time.perf_counter()
    _, curve, curve_sha = load_leak_curve(G92E)

    k_chk, rcp_chk = rg.fault_params(4, "valve_fault_asymm")
    q_chk, dp_chk = rg.solve_manifold_hydraulics(k_chk, 4.0)
    dp_all = k_chk * (q_chk ** 2)
    hyd_err = float(max(np.max(np.abs(dp_all - dp_chk)) / dp_chk, abs(np.sum(q_chk) - 4.0) / 4.0))
    R_schur = rg.build_multinode_rack_R(4, 4, q_chk, rcp_chk)
    R_full = rg.build_full_3n_matrix_check(4, 4, q_chk, rcp_chk)
    schur_err = float(np.max(np.abs(R_schur - R_full)) / np.max(np.abs(R_full)))

    rng = np.random.default_rng(20261221)
    cells = []
    for rname, nb, ns in (("rack_16gpu", 4, 4), ("rack_72gpu_nvl72", 18, 4)):
        n = nb * ns
        jobs_dyn, jobs_an = make_nondegen_jobs(n)
        u_dyn, u_an = np.full(n, float(np.mean(jobs_dyn))), np.full(n, float(np.mean(jobs_an)))
        u_dyn2, _ = rg.expand_gpu_jobs(u_dyn, u_an)
        pos_rank = np.array([i * nb + b for b in range(nb) for i in range(ns)], dtype=float)
        # Round-robin: cyclic deal of [heavy, medium, light] across sequential slot indices (0..n-1)
        rr_perm = np.argsort(np.arange(n) % 3)
        rr_d, rr_a = jobs_dyn[rr_perm], jobs_an[rr_perm]

        for fault in ("nominal_sym", "fouled_25pct", "valve_fault_asymm"):
            k_b, rcp_b = rg.fault_params(nb, fault)
            for fs in (1.0, 0.6):
                q_b, _ = rg.solve_manifold_hydraulics(k_b, fs * nb)
                R = rg.build_multinode_rack_R(nb, ns, q_b, rcp_b)
                t_nom2 = R @ u_dyn2
                t_nom_gpu = np.maximum(t_nom2[0::2], t_nom2[1::2])
                cool_d, cool_a = rg.assign_by_slot_rank(t_nom_gpu, jobs_dyn, jobs_an)
                up_d, up_a = rg.assign_by_slot_rank(pos_rank, jobs_dyn, jobs_an)
                _, _, z_ev, n_swaps = z_swap_schedule(R, cool_d, cool_a, curve)

                res = {"z_swap": {k: z_ev[k] for k in ("s_star", "s_lo", "s_hi", "certified")}}
                for sname, (d, a) in (("coolest_first", (cool_d, cool_a)),
                                      ("upstream_heavy", (up_d, up_a)),
                                      ("round_robin", (rr_d, rr_a))):
                    ev = eval_fast(R, d, a, curve, need_z=False)
                    res[sname] = {k: ev[k] for k in ("s_star", "s_lo", "s_hi", "certified")}
                rand_s = []
                for _ in range(30):
                    p = rng.permutation(n)
                    ev = eval_fast(R, jobs_dyn[p], jobs_an[p], curve, need_z=False)
                    if ev["certified"]:
                        rand_s.append(ev["s_star"])
                res["random_30"] = {
                    "certified_count": len(rand_s), "min_s_star": float(min(rand_s)),
                    "median_s_star": float(np.median(rand_s)), "max_s_star": float(max(rand_s)),
                }
                sz = res["z_swap"]["s_star"]
                cid = f"{rname}/{fault}/flow_{round(fs * 100)}pct"
                row = {
                    "id": cid, "rack": rname, "fault": fault, "flow_pct": round(fs * 100), "swaps_accepted": n_swaps,
                    "schedules": res,
                    "gain_vs_rr_pct": round((sz / res["round_robin"]["s_star"] - 1.0) * 100.0, 2),
                    "gain_vs_upstream_pct": round((sz / res["upstream_heavy"]["s_star"] - 1.0) * 100.0, 2),
                    "gain_vs_coolest_pct": round((sz / res["coolest_first"]["s_star"] - 1.0) * 100.0, 2),
                    "gain_vs_rand_med_pct": round((sz / res["random_30"]["median_s_star"] - 1.0) * 100.0, 2),
                }
                cells.append(row)
                print(f"{cid}: z_swap={sz:.3f} (swaps={n_swaps}) vs_up={row['gain_vs_upstream_pct']:+.2f}% vs_cool={row['gain_vs_coolest_pct']:+.2f}% vs_rr={row['gain_vs_rr_pct']:+.2f}%", flush=True)

    # Leakage-slope sensitivity check on rack_16gpu / fouled_25pct / flow_60pct
    nb, ns = 4, 4
    n = nb * ns
    jobs_dyn, jobs_an = make_nondegen_jobs(n)
    u_dyn2, _ = rg.expand_gpu_jobs(np.full(n, float(np.mean(jobs_dyn))), np.full(n, float(np.mean(jobs_an))))
    k_b, rcp_b = rg.fault_params(nb, "fouled_25pct")
    q_b, _ = rg.solve_manifold_hydraulics(k_b, 0.6 * nb)
    R_s = rg.build_multinode_rack_R(nb, ns, q_b, rcp_b)
    t_nom2 = R_s @ u_dyn2
    cool_d, cool_a = rg.assign_by_slot_rank(np.maximum(t_nom2[0::2], t_nom2[1::2]), jobs_dyn, jobs_an)
    pos_rank = np.array([i * nb + b for b in range(nb) for i in range(ns)], dtype=float)
    up_d, up_a = rg.assign_by_slot_rank(pos_rank, jobs_dyn, jobs_an)
    beta_rows = []
    for gamma in (0.8, 1.0, 1.2):
        c_g = np.power(curve, gamma)
        _, _, ez, _ = z_swap_schedule(R_s, cool_d, cool_a, c_g)
        eu = eval_fast(R_s, up_d, up_a, c_g, need_z=False)
        beta_rows.append({
            "gamma": gamma, "z_s_star": round(ez["s_star"], 4), "upstream_s_star": round(eu["s_star"], 4),
            "gain_pct": round((ez["s_star"] / eu["s_star"] - 1.0) * 100.0, 2),
            "certified": bool(ez["certified"] and eu["certified"]),
        })

    doc = {
        "t_in_K": T_IN_K, "leak_curve_sha256": curve_sha,
        "hydraulic_parity_err": hyd_err, "schur_3n_parity_err": schur_err,
        "cells": cells, "beta_sensitivity": beta_rows,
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
