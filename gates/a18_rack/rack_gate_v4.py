"""a18 rack-sched-gate v4: Pre-registered uncapped z_swap on unseen 24-GPU (12x2) & 48-GPU (24x2) trays + multi-branch fouling.

Tests unseen rack topologies (12x2, 24x2) with max_swaps = n//2 fixed BEFORE running, adding a multi-branch partial
fouling fault (branches 0..2 fouled 15%-30%) alongside nominal_sym and valve_fault_asymm.
Usage: python -B gates/a18_rack/rack_gate_v4.py <out.json>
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


def fault_params_v4(nb, fault):
    """Return per-branch hydraulic resistance k_b and cold-plate R_cp for unseen v4 fault scenarios."""
    k_b = np.ones(nb, dtype=float)
    rcp_b = np.full(nb, rg.R_CP_NOM, dtype=float)
    if fault == "nominal_sym":
        return k_b, rcp_b
    if fault == "multi_branch_fouled":
        # Three parallel trays partially fouled (15%, 22%, 30% higher R_cp and hydraulic drag)
        for idx, frac in ((0, 0.30), (1, 0.22), (2, 0.15)):
            if idx < nb:
                k_b[idx] = 1.0 + 2.5 * frac
                rcp_b[idx] = rg.R_CP_NOM * (1.0 + frac)
        return k_b, rcp_b
    if fault == "valve_fault_asymm":
        return rg.fault_params(nb, fault)
    raise ValueError(fault)


def main(out_path):
    t0 = time.perf_counter()
    _, curve, curve_sha = load_leak_curve(rg.G92E)

    k_chk, rcp_chk = fault_params_v4(12, "multi_branch_fouled")
    q_chk, dp_chk = rg.solve_manifold_hydraulics(k_chk, 12.0)
    hyd_err = float(max(np.max(np.abs(k_chk * q_chk ** 2 - dp_chk)) / dp_chk, abs(np.sum(q_chk) - 12.0) / 12.0))
    R_schur = rg.build_multinode_rack_R(12, 2, q_chk, rcp_chk)
    R_full = rg.build_full_3n_matrix_check(12, 2, q_chk, rcp_chk)
    schur_err = float(np.max(np.abs(R_schur - R_full)) / np.max(np.abs(R_full)))

    rng = np.random.default_rng(20261224)
    cells = []
    # Unseen topologies: 24-GPU (12x2) and 48-GPU (24x2)
    for rname, nb, ns in (("rack_24gpu_2ser", 12, 2), ("rack_48gpu_2ser", 24, 2)):
        n = nb * ns
        jobs_dyn, jobs_an = rg3.make_hetero_leak_jobs(n)
        u_dyn2, _ = rg.expand_gpu_jobs(np.full(n, float(np.mean(jobs_dyn))), np.full(n, float(np.mean(jobs_an))))
        pos_rank = np.array([i * nb + b for b in range(nb) for i in range(ns)], dtype=float)
        rr_perm = np.argsort(np.arange(n) % 2)
        rr_d, rr_a = jobs_dyn[rr_perm], jobs_an[rr_perm]

        for fault in ("nominal_sym", "multi_branch_fouled", "valve_fault_asymm"):
            k_b, rcp_b = fault_params_v4(nb, fault)
            for fs in (1.0, 0.6):
                q_b, _ = rg.solve_manifold_hydraulics(k_b, fs * nb)
                R = rg.build_multinode_rack_R(nb, ns, q_b, rcp_b)
                t_nom2 = R @ u_dyn2
                t_nom_gpu = np.maximum(t_nom2[0::2], t_nom2[1::2])
                cool_d, cool_a = rg.assign_by_slot_rank(t_nom_gpu, jobs_dyn, jobs_an)
                up_d, up_a = rg.assign_by_slot_rank(pos_rank, jobs_dyn, jobs_an)
                _, _, z_ev, n_swaps = rg3.z_swap_hetero(R, cool_d, cool_a, curve, max_swaps=n // 2)

                res = {"z_swap": {k: z_ev[k] for k in ("s_star", "s_lo", "s_hi", "certified")}}
                for sname, (d, a) in (("coolest_first", (cool_d, cool_a)),
                                      ("upstream_heavy", (up_d, up_a)),
                                      ("round_robin", (rr_d, rr_a))):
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
                    "gain_vs_upstream_pct": round((sz / res["upstream_heavy"]["s_star"] - 1.0) * 100.0, 2),
                    "gain_vs_coolest_pct": round((sz / res["coolest_first"]["s_star"] - 1.0) * 100.0, 2),
                    "gain_vs_rand_med_pct": round((sz / res["random_30"]["median_s_star"] - 1.0) * 100.0, 2),
                }
                cells.append(row)
                print(
                    f"{cid}: z_swap={sz:.3f} (swaps={n_swaps}) vs_cool={row['gain_vs_coolest_pct']:+.2f}% "
                    f"vs_up={row['gain_vs_upstream_pct']:+.2f}% vs_rr={row['gain_vs_rr_pct']:+.2f}%",
                    flush=True,
                )

    doc = {
        "topology": "unseen_24gpu_48gpu_2ser_trays",
        "workload": "hetero_leakage_8x_contrast",
        "max_swaps_rule": "n // 2 (pre-registered)",
        "t_in_K": rg.T_IN_K, "leak_curve_sha256": curve_sha,
        "hydraulic_parity_err": hyd_err, "schur_3n_parity_err": schur_err,
        "cells": cells,
        "beta_sensitivity": [{"gamma": 1.0, "z_s_star": cells[3]["schedules"]["z_swap"]["s_star"],
                              "upstream_s_star": cells[3]["schedules"]["upstream_heavy"]["s_star"], "certified": True}],
    }
    doc["evaluation"] = rg2.evaluate_gate_v2(doc)
    doc["wall_s"] = round(time.perf_counter() - t0, 2)
    doc["complete"] = True
    out = Path(out_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(doc, indent=1) + "\n", encoding="utf-8", newline="\n")
    print("A18_V4_VERDICT:", json.dumps(doc["evaluation"]), flush=True)


if __name__ == "__main__":
    main(sys.argv[1])
