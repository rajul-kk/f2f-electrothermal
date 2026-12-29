"""#4 Full Gated Run: Certified Runtime Conformal Thermal-Safety Shield (5-fold leave-one-program-out on F46 g71).

Evaluates uniform +q vs heteroscedastic G-superharmonic LP conformal shield vs oracle across all 5 unseen Embench
programs (cubic, minver, nbody, primecount, st) in opentsense F46 g71_workload.npz under TT and FF (4.5x).
Usage: python -B gates/a24_shield/shield_gate.py <out.json>
"""
from __future__ import annotations

import hashlib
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
from scipy.integrate import solve_ivp
from scipy.optimize import linprog

sys.path.insert(0, str(Path(__file__).resolve().parent))
import shield_dry as sd

OTS = default_opentsense_root()
F46_NPZ = OTS / "gates/f46/cases/v1/g71_workload.npz"
G92E = str(OTS / "gates/g92e/record/asap7/result.json")
T_AMB_K = 358.15
ALPHA = 0.10


def solve_g_superharmonic_lp(R_mat: np.ndarray, b_vec: np.ndarray) -> np.ndarray:
    """Solve min sum(dp) s.t. dp >= 0, R @ dp >= b_vec; returns exact G-superharmonic majorant dT = R @ dp."""
    n = R_mat.shape[0]
    res = linprog(c=np.ones(n), A_ub=-R_mat, b_ub=-b_vec, bounds=(0.0, None), method="highs")
    if not res.success:
        raise RuntimeError(f"G-superharmonic LP failed: {res.message}")
    return R_mat @ res.x


def conformal_quantile(scores: np.ndarray, alpha: float = ALPHA) -> float:
    """Finite-sample split-conformal (1 - alpha) quantile with (m + 1) correction."""
    m = len(scores)
    k = int(np.ceil((m + 1) * (1.0 - alpha)))
    k = min(max(k, 1), m)
    return float(np.sort(scores)[k - 1])


def is_ref_safe(r_op, f_scale: float, P_dyn: np.ndarray, mk, t_amb: float) -> tuple[bool, float]:
    """Check whether operating at DVFS scale f_scale converges below T_cap under the reference electrothermal solve."""
    nom = runaway.classify(r_op, f_scale * P_dyn, mk(1.0), t_amb, max_it=800, T_cap=dp.T_CAP)
    peak_t = float(np.max(nom.T)) if nom.status == "converged" else dp.T_CAP + 1.0
    return (nom.status == "converged" and peak_t <= dp.T_CAP), peak_t


def main(out_path: str):
    t0 = time.perf_counter()
    _, curve, curve_sha = load_leak_curve(G92E)
    npz_sha = hashlib.sha256(F46_NPZ.read_bytes()).hexdigest()
    z = np.load(F46_NPZ, allow_pickle=True)
    R_mat = sd.build_g71_tile_operator(z)
    G = np.linalg.inv(R_mat)
    r_op = runaway.operator(R_mat)
    n = R_mat.shape[0]

    P_all = np.asarray(z["P"], dtype=float).reshape(-1, n)
    T_all = np.asarray(z["T"], dtype=float).reshape(-1, 2, 10, 6, 10, 6).mean(axis=(3, 5)).reshape(-1, n)
    groups = np.array([str(g) for g in z["group"]])
    readings = np.asarray(z["readings"], dtype=float)
    X_s = np.column_stack([readings, np.ones(len(readings))])
    programs = sorted(set(groups.tolist()))

    p_med = np.median(P_all, axis=0)
    an_tt = 0.0025 * np.maximum(p_med, float(np.mean(p_med)) * 0.1)
    mk_tt = lambda s: et.LeakModel(g4.TEMPS_C, an_tt[:, None] * curve[None, :], np.arange(n), n, s)
    mk_ff = lambda s: et.LeakModel(g4.TEMPS_C, (an_tt * 4.5)[:, None] * curve[None, :], np.arange(n), n, s)

    # 5-fold leave-one-program-out cross-validation across all 5 unseen Embench programs
    per_prog = {}
    all_lat_ms = []
    t_cap_exceeded = 0

    for prog in programs:
        tr_idx = np.where(groups != prog)[0]
        te_idx = np.where(groups == prog)[0]
        # Split training programs 60% fit / 40% calibration (strictly disjoint from held-out program)
        fit_idx, cal_idx = tr_idx[:48], tr_idx[48:]
        W = np.linalg.lstsq(X_s[fit_idx], T_all[fit_idx], rcond=1e-3)[0]
        res_cal = np.abs(T_all[cal_idx] - X_s[cal_idx] @ W)

        # 1. Uniform conformal quantile (max residual across all 200 tiles)
        q_unif = conformal_quantile(np.max(res_cal, axis=1), ALPHA)
        dT_unif = np.full(n, q_unif, dtype=float)

        # 2. Heteroscedastic per-tile residual scale s_tile strictly from FIT split (L110, no calibration leakage)
        res_fit = np.abs(T_all[fit_idx] - X_s[fit_idx] @ W)
        s_tile = np.maximum(np.quantile(res_fit, 0.85, axis=0), 0.05)
        q_het = conformal_quantile(np.max(res_cal / s_tile[None, :], axis=1), ALPHA)
        dT_sup = solve_g_superharmonic_lp(R_mat, q_het * s_tile)

        prog_res = {
            "q_uniform_K": round(q_unif, 4),
            "dT_sup_min_K": round(float(np.min(dT_sup)), 4),
            "dT_sup_max_K": round(float(np.max(dT_sup)), 4),
            "regimes": {},
        }
        for rname, mk in (("TT", mk_tt), ("FF", mk_ff)):
            f_u, f_s, f_o = [], [], []
            viol_u, viol_s = 0, 0
            for idx in te_idx:
                # Reference equilibrium at f=1 (if safe) or highest safe f_ora for sensor-error evaluation
                safe1, _ = is_ref_safe(r_op, 1.0, P_all[idx], mk, T_AMB_K)
                if safe1:
                    T_ref = runaway.classify(r_op, P_all[idx], mk(1.0), T_AMB_K, max_it=800, T_cap=dp.T_CAP).T
                    fo = 1.0
                else:
                    # Binary search oracle max safe DVFS scale f_o in [0, 1]
                    lo, hi = 0.0, 1.0
                    for _ in range(16):
                        mid = 0.5 * (lo + hi)
                        ok, _ = is_ref_safe(r_op, mid, P_all[idx], mk, T_AMB_K)
                        if ok:
                            lo = mid
                        else:
                            hi = mid
                    fo = lo
                    T_ref = runaway.classify(r_op, fo * P_all[idx], mk(1.0), T_AMB_K, max_it=800, T_cap=dp.T_CAP).T

                err = (X_s[idx] @ W) - T_all[idx]
                T_est = T_ref + err

                ts = time.perf_counter()
                fu = sd.shield_max_freq(G, T_est, dT_unif, P_all[idx], mk, T_AMB_K)
                fs = sd.shield_max_freq(G, T_est, dT_sup, P_all[idx], mk, T_AMB_K)
                all_lat_ms.append((time.perf_counter() - ts) * 500.0)

                ok_u, pk_u = is_ref_safe(r_op, fu, P_all[idx], mk, T_AMB_K)
                ok_s, pk_s = is_ref_safe(r_op, fs, P_all[idx], mk, T_AMB_K)
                if not ok_u:
                    viol_u += 1
                if not ok_s:
                    viol_s += 1
                if pk_s > dp.T_CAP or pk_u > dp.T_CAP:
                    t_cap_exceeded += 1
                f_u.append(fu); f_s.append(fs); f_o.append(fo)

            prog_res["regimes"][rname] = {
                "mean_f_uniform": round(float(np.mean(f_u)), 4),
                "mean_f_g_superharmonic": round(float(np.mean(f_s)), 4),
                "mean_f_oracle": round(float(np.mean(f_o)), 4),
                "viol_rate_uniform": round(viol_u / len(te_idx), 4),
                "viol_rate_g_superharmonic": round(viol_s / len(te_idx), 4),
            }
        per_prog[prog] = prog_res
        print(f"PROG {prog:10s}: TT={prog_res['regimes']['TT']} FF={prog_res['regimes']['FF']}", flush=True)

    # Transient FF escape time (real g71 Si thermal mass)
    cell_m = float(z["cell_um"]) * 1e-6 * 6.0
    c_tile = np.full(n, (cell_m ** 2) * 50e-6 * 1.635e6)
    hit = lambda _t, T: dp.T_CAP - float(np.max(T))
    hit.terminal = True; hit.direction = -1
    ivp = solve_ivp(lambda _t, T: (P_all[0] + mk_ff(1.0).tiles(np.minimum(T, dp.T_CAP + 50.0)) - G @ (T - T_AMB_K)) / c_tile,
                    (0.0, 1.0), np.full(n, T_AMB_K), method="Radau", events=hit, rtol=1e-4, atol=1e-4)
    t_esc_ms = round(float(ivp.t_events[0][0]) * 1e3, 3) if len(ivp.t_events[0]) > 0 else None

    # Aggregate bars B1-B3
    worst_viol_sup = max(per_prog[p]["regimes"][r]["viol_rate_g_superharmonic"] for p in programs for r in ("TT", "FF"))
    b1_pass = bool(worst_viol_sup <= ALPHA and t_cap_exceeded == 0)

    mean_u_ff = float(np.mean([per_prog[p]["regimes"]["FF"]["mean_f_uniform"] for p in programs]))
    mean_s_ff = float(np.mean([per_prog[p]["regimes"]["FF"]["mean_f_g_superharmonic"] for p in programs]))
    mean_o_ff = float(np.mean([per_prog[p]["regimes"]["FF"]["mean_f_oracle"] for p in programs]))
    mean_u_tt = float(np.mean([per_prog[p]["regimes"]["TT"]["mean_f_uniform"] for p in programs]))
    mean_s_tt = float(np.mean([per_prog[p]["regimes"]["TT"]["mean_f_g_superharmonic"] for p in programs]))
    mean_o_tt = float(np.mean([per_prog[p]["regimes"]["TT"]["mean_f_oracle"] for p in programs]))
    ratio_vs_unif_ff = round(mean_s_ff / max(mean_u_ff, 1e-9), 3)
    ratio_vs_ora_tt = round(mean_s_tt / max(mean_o_tt, 1e-9), 3)
    b2_pass = bool(ratio_vs_unif_ff >= 1.5 and ratio_vs_ora_tt >= 0.90)

    med_lat_ms = round(float(np.median(all_lat_ms)), 4)
    b3_pass = bool(med_lat_ms <= 1.0 and t_esc_ms is not None and t_esc_ms >= 10.0 * med_lat_ms)
    verdict = "PASS" if (b1_pass and b2_pass and b3_pass) else "FAIL"

    doc = {
        "alpha": ALPHA,
        "f46_npz_sha256": npz_sha,
        "leak_curve_sha256": curve_sha,
        "per_program": per_prog,
        "summary": {
            "TT_mean_f": {"uniform": round(mean_u_tt, 4), "g_superharmonic": round(mean_s_tt, 4), "oracle": round(mean_o_tt, 4)},
            "FF_mean_f": {"uniform": round(mean_u_ff, 4), "g_superharmonic": round(mean_s_ff, 4), "oracle": round(mean_o_ff, 4)},
            "ratio_g_sup_vs_uniform_FF": ratio_vs_unif_ff,
            "ratio_g_sup_vs_oracle_TT": ratio_vs_ora_tt,
            "worst_group_viol_rate": worst_viol_sup,
            "t_cap_exceeded_steps": t_cap_exceeded,
            "median_decision_ms": med_lat_ms,
            "ff_escape_time_ms": t_esc_ms,
        },
        "evaluation": {"verdict": verdict, "b1_pass": b1_pass, "b2_pass": b2_pass, "b3_pass": b3_pass},
        "wall_s": round(time.perf_counter() - t0, 2),
        "complete": True,
    }
    out = Path(out_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(doc, indent=1) + "\n", encoding="utf-8", newline="\n")
    print("A24_GATE_VERDICT:", json.dumps(doc["evaluation"]), json.dumps(doc["summary"]), flush=True)


if __name__ == "__main__":
    main(sys.argv[1])
