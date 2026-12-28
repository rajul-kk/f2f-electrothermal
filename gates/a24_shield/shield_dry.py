"""#4 Dry Run: Certified Runtime Conformal Thermal-Safety Shield on real opentsense F46 g71 Embench data (dry, no bar).

Verifies exact operator/design match with F46 g71_workload.npz (100 windows across 5 unseen Embench programs:
cubic, minver, nbody, primecount, st), benchmarks uniform +q vs G-superharmonic conformal vs oracle shields,
measures per-step CPU decision latency (<= 1 ms target) and silicon transient escape time.
Usage: python -B gates/a24_shield/shield_dry.py <out.json>
"""
from __future__ import annotations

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

OTS = default_opentsense_root()
F46_NPZ = OTS / "gates/f46/cases/v1/g71_workload.npz"
F46_RES = OTS / "gates/f46/record/gated/result.json"
G92E = str(OTS / "gates/g92e/record/asap7/result.json")
T_AMB_K = 358.15


def build_g71_tile_operator(z):
    """Aggregate F46 g71 impulse response R (200, 2, 60, 60) into exact 200x200 tile-to-tile matrix (2 tiers x 10x10)."""
    # R[j, tier, y, x] is temperature rise on (tier, 60x60) per 1 W on power tile j (0..199).
    R_raw = np.asarray(z["R"], dtype=float)  # (200, 2, 60, 60)
    # Bin 60x60 fine grid -> 10x10 power tiles (6x6 fine cells per tile)
    R_bin = R_raw.reshape(200, 2, 10, 6, 10, 6).mean(axis=(3, 5)).reshape(200, 200)
    # R_mat[i, j] = dT at tile i per 1 W at tile j
    return R_bin.T


def g_superharmonic_envelope(R_mat: np.ndarray, q_k: float) -> np.ndarray:
    """Construct minimal G-superharmonic majorant dT_sup = R @ dp (dp >= 0) with dT_sup >= q_k * 1.

    Using dp_i = max(0, (G @ (q_k * 1))_i) guarantees G @ dT_sup = dp >= 0 everywhere while dominating q_k * 1
    (by inverse-isotonicity of the M-matrix G: G @ dT_sup = max(0, G @ (q*1)) >= G @ (q*1) => dT_sup >= q*1).
    """
    G = np.linalg.inv(R_mat)
    g_ones = G @ np.ones(R_mat.shape[0], dtype=float)
    dp_pos = np.maximum(0.0, g_ones) * q_k
    dT_sup = R_mat @ dp_pos
    return dT_sup, dp_pos, G


def shield_max_freq(G: np.ndarray, T_hat: np.ndarray, dT_env: np.ndarray, P_dyn: np.ndarray, lk_fn, t_amb: float) -> float:
    """Largest DVFS frequency scale f in [0, 1] certified safe by Tarski outflow test on U = T_hat + dT_env."""
    U = T_hat + dT_env
    if float(np.max(U)) > dp.T_CAP:
        return 0.0
    outflow = G @ (U - t_amb)
    leak = lk_fn(1.0).tiles(U)
    slack = outflow - leak
    # Require f * P_dyn_i <= slack_i for all i; if any slack_i < 0 when P_dyn_i == 0, infeasible (f = 0)
    if float(np.min(slack)) < -1e-12:
        return 0.0
    pos = P_dyn > 1e-15
    if not np.any(pos):
        return 1.0
    f_max = float(np.min(np.maximum(0.0, slack[pos]) / P_dyn[pos]))
    return float(np.clip(f_max, 0.0, 1.0))


def main(out_path: str):
    t0 = time.perf_counter()
    _, curve, curve_sha = load_leak_curve(G92E)
    f46_doc = json.loads(F46_RES.read_text(encoding="utf-8"))
    q_pooled = float(f46_doc["scores"]["g71_workload"]["arms"]["pooled"]["half_width_K"])
    q_dwr = float(f46_doc["scores"]["g71_workload"]["arms"]["dwr_pool"]["half_width_K"])

    z = np.load(F46_NPZ, allow_pickle=True)
    R_mat = build_g71_tile_operator(z)
    G = np.linalg.inv(R_mat)
    n = R_mat.shape[0]
    P_all = np.asarray(z["P"], dtype=float).reshape(-1, n)  # (100, 200)
    T_all = np.asarray(z["T"], dtype=float).reshape(-1, 2, 10, 6, 10, 6).mean(axis=(3, 5)).reshape(-1, n)
    groups = [str(g) for g in z["group"]]
    sensors = np.asarray(z["sensors"], dtype=int)
    readings = np.asarray(z["readings"], dtype=float)

    # Check exact design/operator match: R_mat @ P_all[0] vs T_all[0] (T_all is already dT rise above ambient)
    dT_check = R_mat @ P_all[0]
    op_mean_err = float(np.mean(np.abs(dT_check - T_all[0])))
    op_rel_err = float(op_mean_err / max(float(np.mean(T_all[0])), 1e-9))

    # Calibrate 25C leakage anchor so TT sits in s* in [1.5, 2.5] (operating regime) and FF (4.5x) pushes s* < 1.0
    p_med = np.median(P_all, axis=0)
    an_tt = 0.0025 * np.maximum(p_med, float(np.mean(p_med)) * 0.1)
    r_op = runaway.operator(R_mat)

    def eval_s_star(P_vec, an_vec):
        mk = lambda s: et.LeakModel(g4.TEMPS_C, an_vec[:, None] * curve[None, :], np.arange(n), n, s)
        b = g4._certified_bracket(r_op, P_vec, mk, T_AMB_K, lo=1e-3, hi=1e4, rtol=1e-3, max_it=800, t_cap=dp.T_CAP)
        return float(b["s_star"]), bool(dp.certified(b))

    s_tt, c_tt = eval_s_star(P_all[0], an_tt)
    s_ff, c_ff = eval_s_star(P_all[0], an_tt * 4.5)

    # Fit simple ridge estimator from the 16 surface sensors (like F46) on first 60 windows, test on 1 program (cubic)
    X_s = np.column_stack([readings, np.ones(len(readings))])
    W_ridge = np.linalg.lstsq(X_s[:60], T_all[:60], rcond=1e-3)[0]
    T_hat_all = X_s @ W_ridge  # predicted rise above ambient

    dT_unif = np.full(n, q_pooled, dtype=float)
    dT_sup, _dp, _ = g_superharmonic_envelope(R_mat, q_pooled)

    # Replay cubic windows (20 windows) under TT: compare uniform +q vs G-superharmonic vs oracle
    cubic_idx = [i for i, g in enumerate(groups) if g == "cubic"]
    lat_ms = []
    f_unif_tt, f_sup_tt, f_ora_tt = [], [], []
    mk_tt = lambda s: et.LeakModel(g4.TEMPS_C, an_tt[:, None] * curve[None, :], np.arange(n), n, s)
    for i in cubic_idx:
        nom = runaway.classify(r_op, P_all[i], mk_tt(1.0), T_AMB_K, max_it=800, T_cap=dp.T_CAP)
        T_eq = nom.T
        err = T_hat_all[i] - T_all[i]
        T_est = T_eq + err
        ts = time.perf_counter()
        fu = shield_max_freq(G, T_est, dT_unif, P_all[i], mk_tt, T_AMB_K)
        fs = shield_max_freq(G, T_est, dT_sup, P_all[i], mk_tt, T_AMB_K)
        lat_ms.append((time.perf_counter() - ts) * 500.0)
        fo = shield_max_freq(G, T_eq, np.zeros(n), P_all[i], mk_tt, T_AMB_K)
        f_unif_tt.append(fu); f_sup_tt.append(fs); f_ora_tt.append(fo)

    # Transient escape time under FF (s_ff < 1) on window 0 (real g71 Si tile thermal mass: cell_um from npz)
    cell_m = float(z["cell_um"]) * 1e-6 * 6.0  # 6 fine cells per tile
    c_tile = np.full(n, (cell_m ** 2) * 50e-6 * 1.635e6)  # 50 um Si thickness * rho*cp
    mk_ff = et.LeakModel(g4.TEMPS_C, (an_tt * 4.5)[:, None] * curve[None, :], np.arange(n), n, 1.0)
    T0 = np.full(n, T_AMB_K)
    hit = lambda _t, T: dp.T_CAP - float(np.max(T))
    hit.terminal = True; hit.direction = -1
    ivp = solve_ivp(lambda _t, T: (P_all[0] + mk_ff.tiles(np.minimum(T, dp.T_CAP + 50.0)) - G @ (T - T_AMB_K)) / c_tile,
                    (0.0, 1.0), T0, method="Radau", events=hit, rtol=1e-4, atol=1e-4)
    t_esc_ms = None if len(ivp.t_events[0]) == 0 else round(float(ivp.t_events[0][0]) * 1e3, 3)

    doc = {
        "f46_npz_sha256": json.loads((OTS / "gates/f46/cases/v1/g71_workload.json").read_text(encoding="utf-8"))["sha256"],
        "f46_programs": sorted(set(groups)),
        "n_windows": len(groups),
        "n_sensors": len(sensors),
        "operator_design_match_rel_err": round(op_rel_err, 4),
        "f46_quantiles_K": {"pooled": round(q_pooled, 4), "dwr_pool": round(q_dwr, 4)},
        "regime_window0": {"s_star_TT": round(s_tt, 4), "cert_TT": c_tt, "s_star_FF_4p5x": round(s_ff, 4), "cert_FF": c_ff},
        "g_superharmonic_envelope": {
            "q_K": round(q_pooled, 4),
            "min_dT_sup_K": round(float(np.min(dT_sup)), 4),
            "max_dT_sup_K": round(float(np.max(dT_sup)), 4),
            "min_G_dT_sup_W": round(float(np.min(G @ dT_sup)), 8),
        },
        "cubic_replay_TT": {
            "mean_f_uniform": round(float(np.mean(f_unif_tt)), 4),
            "mean_f_g_superharmonic": round(float(np.mean(f_sup_tt)), 4),
            "mean_f_oracle": round(float(np.mean(f_ora_tt)), 4),
            "median_decision_ms": round(float(np.median(lat_ms)), 4),
        },
        "ff_escape_time_ms": t_esc_ms,
        "leak_curve_sha256": curve_sha,
        "wall_s": round(time.perf_counter() - t0, 2),
        "complete": True,
    }
    out = Path(out_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(doc, indent=1) + "\n", encoding="utf-8", newline="\n")
    print("A24_DRY:", json.dumps({k: doc[k] for k in ("operator_design_match_rel_err", "regime_window0", "cubic_replay_TT", "ff_escape_time_ms")}), flush=True)


if __name__ == "__main__":
    main(sys.argv[1])
