"""a18 rack-sched-gate v5: Corrected cold-plate scale (L4), cyclic round_robin + alt_leaky_upstream (L200), real beta sweep.

Fixes the 0.028^2 unit bug in v4 fault_params_v4, replaces inverted argsort round_robin with true cyclic dealing plus an
explicit alternating leaky-upstream baseline, and sweeps gamma in (0.7, 1.0, 1.3) for B3 beta_sensitivity.
Usage: python -B gates/a18_rack/rack_gate_v5.py <out.json>
"""
import json
import sys
import time
from pathlib import Path

import numpy as np
from f2fet.margin import load_leak_curve

sys.path.insert(0, str(Path(__file__).resolve().parent))
import rack_gate as rg
import rack_gate_v2 as rg2
import rack_gate_v3 as rg3


def fault_params_v5(nb, fault):
    """Return per-branch hydraulic resistance k_b and dimensionless cold-plate R_cp scale (1.0 = nominal, L4)."""
    k_b = np.ones(nb, dtype=float)
    rcp_scale = np.ones(nb, dtype=float)
    if fault == "nominal_sym":
        return k_b, rcp_scale
    if fault == "multi_branch_fouled":
        for idx, frac in ((0, 0.30), (1, 0.22), (2, 0.15)):
            if idx < nb:
                k_b[idx] = 1.0 + 2.5 * frac
                rcp_scale[idx] = 1.0 + frac
        return k_b, rcp_scale
    if fault == "valve_fault_asymm":
        return rg.fault_params(nb, fault)
    raise ValueError(fault)


def cyclic_round_robin(jobs_dyn, jobs_an):
    """Deal heavy (first half) and leaky (second half) jobs cyclically: [H0, L0, H1, L1, ...] (L200)."""
    n = len(jobs_dyn)
    half = n // 2
    idx = np.empty(n, dtype=int)
    idx[0::2] = np.arange(half)
    idx[1::2] = np.arange(half, n)
    return jobs_dyn[idx], jobs_an[idx]


def alt_leaky_upstream(jobs_dyn, jobs_an):
    """Place leaky jobs on upstream slots (even indices) and heavy jobs on downstream slots (odd indices)."""
    n = len(jobs_dyn)
    half = n // 2
    idx = np.empty(n, dtype=int)
    idx[0::2] = np.arange(half, n)
    idx[1::2] = np.arange(half)
    return jobs_dyn[idx], jobs_an[idx]


def main(out_path):
    t0 = time.perf_counter()
    _, curve, curve_sha = load_leak_curve(rg.G92E)

    k_chk, rcp_chk = fault_params_v5(12, "multi_branch_fouled")
    q_chk, dp_chk = rg.solve_manifold_hydraulics(k_chk, 12.0)
    hyd_err = float(max(np.max(np.abs(k_chk * q_chk ** 2 - dp_chk)) / dp_chk, abs(np.sum(q_chk) - 12.0) / 12.0))
    R_schur = rg.build_multinode_rack_R(12, 2, q_chk, rcp_chk)
    R_full = rg.build_full_3n_matrix_check(12, 2, q_chk, rcp_chk)
    schur_err = float(np.max(np.abs(R_schur - R_full)) / np.max(np.abs(R_full)))

    rng = np.random.default_rng(20261225)
    cells = []
    for rname, nb, ns in (("rack_24gpu_2ser", 12, 2), ("rack_48gpu_2ser", 24, 2)):
        n = nb * ns
        jobs_dyn, jobs_an = rg3.make_hetero_leak_jobs(n)
        u_dyn2, _ = rg.expand_gpu_jobs(np.full(n, float(np.mean(jobs_dyn))), np.full(n, float(np.mean(jobs_an))))
        pos_rank = np.array([i * nb + b for b in range(nb) for i in range(ns)], dtype=float)
        rr_d, rr_a = cyclic_round_robin(jobs_dyn, jobs_an)
        alt_d, alt_a = alt_leaky_upstream(jobs_dyn, jobs_an)

        for fault in ("nominal_sym", "multi_branch_fouled", "valve_fault_asymm"):
            k_b, rcp_scale = fault_params_v5(nb, fault)
            for fs in (1.0, 0.6):
                q_b, _ = rg.solve_manifold_hydraulics(k_b, fs * nb)
                R = rg.build_multinode_rack_R(nb, ns, q_b, rcp_scale)
                t_nom2 = R @ u_dyn2
                t_nom_gpu = np.maximum(t_nom2[0::2], t_nom2[1::2])
                cool_d, cool_a = rg.assign_by_slot_rank(t_nom_gpu, jobs_dyn, jobs_an)
                up_d, up_a = rg.assign_by_slot_rank(pos_rank, jobs_dyn, jobs_an)
                _, _, z_ev, n_swaps = rg3.z_swap_hetero(R, cool_d, cool_a, curve, max_swaps=n // 2)

                res = {"z_swap": {k: z_ev[k] for k in ("s_star", "s_lo", "s_hi", "certified")}}
                for sname, (d, a) in (
                    ("coolest_first", (cool_d, cool_a)),
                    ("upstream_heavy", (up_d, up_a)),
                    ("round_robin", (rr_d, rr_a)),
                    ("alt_leaky_upstream", (alt_d, alt_a)),
                ):
                    ev = rg2.eval_fast(R, d, a, curve, need_z=False)
                    res[sname] = {k: ev[k] for k in ("s_star", "s_lo", "s_hi", "certified")}
                rand_s = []
                for _ in range(30):
                    p = rng.permutation(n)
                    ev = rg2.eval_fast(R, jobs_dyn[p], jobs_an[p], curve, need_z=False)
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
                    "gain_vs_alt_leaky_pct": round((sz / res["alt_leaky_upstream"]["s_star"] - 1.0) * 100.0, 2),
                    "gain_vs_upstream_pct": round((sz / res["upstream_heavy"]["s_star"] - 1.0) * 100.0, 2),
                    "gain_vs_coolest_pct": round((sz / res["coolest_first"]["s_star"] - 1.0) * 100.0, 2),
                    "gain_vs_rand_med_pct": round((sz / res["random_30"]["median_s_star"] - 1.0) * 100.0, 2),
                }
                cells.append(row)
                print(
                    f"{cid}: z={sz:.3f} (swaps={n_swaps}) vs_cool={row['gain_vs_coolest_pct']:+.2f}% "
                    f"vs_rr={row['gain_vs_rr_pct']:+.2f}% vs_alt={row['gain_vs_alt_leaky_pct']:+.2f}% "
                    f"vs_up={row['gain_vs_upstream_pct']:+.2f}%",
                    flush=True,
                )

    # Real B3 sensitivity sweep across gamma in (0.7, 1.0, 1.3) on 24-GPU multi_branch_fouled @ 60% flow
    k_b, rcp_scale = fault_params_v5(12, "multi_branch_fouled")
    q_b, _ = rg.solve_manifold_hydraulics(k_b, 0.6 * 12)
    R_b3 = rg.build_multinode_rack_R(12, 2, q_b, rcp_scale)
    jd_b3, ja_b3 = rg3.make_hetero_leak_jobs(24)
    pos_b3 = np.array([i * 12 + b for b in range(12) for i in range(2)], dtype=float)
    beta_sens = []
    for gamma in (0.7, 1.0, 1.3):
        ja_g = ja_b3 * gamma
        u_d2, _ = rg.expand_gpu_jobs(np.full(24, float(np.mean(jd_b3))), np.full(24, float(np.mean(ja_g))))
        t_n2 = R_b3 @ u_d2
        cd, ca = rg.assign_by_slot_rank(np.maximum(t_n2[0::2], t_n2[1::2]), jd_b3, ja_g)
        ud, ua = rg.assign_by_slot_rank(pos_b3, jd_b3, ja_g)
        _, _, z_g, _ = rg3.z_swap_hetero(R_b3, cd, ca, curve, max_swaps=12)
        u_g = rg2.eval_fast(R_b3, ud, ua, curve, need_z=False)
        beta_sens.append({
            "gamma": gamma, "z_s_star": z_g["s_star"], "upstream_s_star": u_g["s_star"],
            "certified": bool(z_g["certified"] and u_g["certified"]),
        })

    doc = {
        "topology": "unseen_24gpu_48gpu_2ser_trays",
        "workload": "hetero_leakage_8x_contrast",
        "max_swaps_rule": "n // 2",
        "t_in_K": rg.T_IN_K, "leak_curve_sha256": curve_sha,
        "hydraulic_parity_err": hyd_err, "schur_3n_parity_err": schur_err,
        "cells": cells,
        "beta_sensitivity": beta_sens,
    }
    doc["evaluation"] = rg2.evaluate_gate_v2(doc)
    doc["wall_s"] = round(time.perf_counter() - t0, 2)
    doc["complete"] = True
    out = Path(out_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(doc, indent=1, allow_nan=False) + "\n", encoding="utf-8", newline="\n")
    print(f"VERDICT={doc['evaluation']['verdict']} WALL={doc['wall_s']}s")


if __name__ == "__main__":
    main(sys.argv[1])
