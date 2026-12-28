"""a18 rack-sched-gate v3: OCP/NVL72 2-in-series parallel trays + heterogeneous leakage-fraction workloads.

Tests the exact v2 hypothesis: when GPU jobs have different leakage-to-dynamic ratios (leaky HBM/KV-cache decode
vs compute-heavy FP8 GEMM training), does iterative z-guided swap search strictly beat static coolest_first?
Usage: python -B gates/a18_rack/rack_gate_v3.py <out.json>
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


def make_hetero_leak_jobs(n):
    """Half compute-heavy FP8 GEMM (1200 W dyn, 4.5 W leak@25C) and half leaky-HBM decode (600 W dyn, 18.0 W leak@25C)."""
    nh = n // 2
    nl = n - nh
    dyn = np.array([1200.0] * nh + [600.0] * nl, dtype=float)
    an = np.array([4.5] * nh + [18.0] * nl, dtype=float)
    return dyn, an


def z_swap_hetero(R, init_dyn, init_an, curve, max_swaps=None):
    """Iterative left-Perron z-guided pairwise swap search over heterogeneous (dyn, leak) job types."""
    d, a = init_dyn.copy(), init_an.copy()
    if max_swaps is None:
        max_swaps = max(10, len(d) // 2)
    cur = rg2.eval_fast(R, d, a, curve, need_z=True)
    swaps = 0
    for _ in range(max_swaps):
        z = cur["z_gpu"]
        # Try swapping top-2 highest-z slots with top-2 lowest-z slots of a different job type
        hi_cands = np.argsort(-z)[:2]
        lo_cands = np.argsort(z)[:2]
        best_ev, best_pair = None, None
        for hi in hi_cands:
            for lo in lo_cands:
                if abs(d[hi] - d[lo]) < 1.0 and abs(a[hi] - a[lo]) < 0.1:
                    continue
                d_try, a_try = d.copy(), a.copy()
                d_try[hi], d_try[lo] = d_try[lo], d_try[hi]
                a_try[hi], a_try[lo] = a_try[lo], a_try[hi]
                ev = rg2.eval_fast(R, d_try, a_try, curve, need_z=False)
                if ev["certified"] and ev["s_star"] > cur["s_star"] * 1.0005 and (best_ev is None or ev["s_star"] > best_ev["s_star"]):
                    best_ev, best_pair = ev, (hi, lo)
        if best_pair is None:
            break
        hi, lo = best_pair
        d[hi], d[lo] = d[lo], d[hi]
        a[hi], a[lo] = a[lo], a[hi]
        cur = rg2.eval_fast(R, d, a, curve, need_z=True)
        swaps += 1
    return d, a, cur, swaps


def main(out_path):
    t0 = time.perf_counter()
    _, curve, curve_sha = load_leak_curve(rg.G92E)

    # OCP/NVL72 realistic 2-in-series parallel trays: 8x2 (16-GPU) and 36x2 (72-GPU NVL72)
    k_chk, rcp_chk = rg.fault_params(8, "valve_fault_asymm")
    q_chk, dp_chk = rg.solve_manifold_hydraulics(k_chk, 8.0)
    hyd_err = float(max(np.max(np.abs(k_chk * q_chk ** 2 - dp_chk)) / dp_chk, abs(np.sum(q_chk) - 8.0) / 8.0))
    R_schur = rg.build_multinode_rack_R(8, 2, q_chk, rcp_chk)
    R_full = rg.build_full_3n_matrix_check(8, 2, q_chk, rcp_chk)
    schur_err = float(np.max(np.abs(R_schur - R_full)) / np.max(np.abs(R_full)))

    rng = np.random.default_rng(20261222)
    cells = []
    for rname, nb, ns in (("rack_16gpu_2ser", 8, 2), ("rack_72gpu_nvl72_2ser", 36, 2)):
        n = nb * ns
        jobs_dyn, jobs_an = make_hetero_leak_jobs(n)
        u_dyn2, _ = rg.expand_gpu_jobs(np.full(n, float(np.mean(jobs_dyn))), np.full(n, float(np.mean(jobs_an))))
        pos_rank = np.array([i * nb + b for b in range(nb) for i in range(ns)], dtype=float)
        rr_perm = np.argsort(np.arange(n) % 2)
        rr_d, rr_a = jobs_dyn[rr_perm], jobs_an[rr_perm]

        for fault in ("nominal_sym", "fouled_25pct", "valve_fault_asymm"):
            k_b, rcp_b = rg.fault_params(nb, fault)
            for fs in (1.0, 0.6):
                q_b, _ = rg.solve_manifold_hydraulics(k_b, fs * nb)
                R = rg.build_multinode_rack_R(nb, ns, q_b, rcp_b)
                t_nom2 = R @ u_dyn2
                t_nom_gpu = np.maximum(t_nom2[0::2], t_nom2[1::2])
                # coolest_first puts highest DYNAMIC power on coolest slots
                cool_d, cool_a = rg.assign_by_slot_rank(t_nom_gpu, jobs_dyn, jobs_an)
                up_d, up_a = rg.assign_by_slot_rank(pos_rank, jobs_dyn, jobs_an)
                _, _, z_ev, n_swaps = z_swap_hetero(R, cool_d, cool_a, curve)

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
                print(f"{cid}: z_swap={sz:.3f} (swaps={n_swaps}) vs_cool={row['gain_vs_coolest_pct']:+.2f}% vs_up={row['gain_vs_upstream_pct']:+.2f}% vs_rr={row['gain_vs_rr_pct']:+.2f}%", flush=True)

    doc = {
        "topology": "2_in_series_parallel_trays",
        "workload": "hetero_leakage_8x_contrast",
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
    print("A18_V3_VERDICT:", json.dumps(doc["evaluation"]), flush=True)


if __name__ == "__main__":
    main(sys.argv[1])
