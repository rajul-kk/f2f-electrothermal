"""Registered gate a28_cert_core: 16-stack unseen Theorem 8 k(T) benchmark and solver-failure catch.

Usage: python -B gates/a28_cert_core/cert_core_gate.py <out.json>
"""
from __future__ import annotations

import concurrent.futures
import json
import math
import os
import sys
import time
from pathlib import Path

import numpy as np
import scipy.sparse as sp
from f2fet import _g4 as g4
from f2fet import geom, kt
from f2fet import network as fnet
from f2fet import theory_laws as tlaw
from f2fet.margin import load_leak_curve
from opentsense.thermal import electrothermal as et

from o3dt.pathfind import (
    BASE_M,
    BOND_M,
    DIE_M,
    K_BOND,
    K_SI,
    TIER_M,
    StackCoupled,
    ThermalOperator,
    bracket,
    load_config,
    power_maps,
)

ALPHA_SI = 1.3
T_REF = 300.0
RTOL = 1e-3
S_LO_INIT, S_HI_INIT = 1e-3, 1e3
IBEX_MAP = "gates/m3d/runs/dry_v2/power/default"
TPU_MAP = "gates/rq1/runs/tpu_prog_v2/power/W1"

CASES = (
    # Cases 1-8: Geometry x Cooling (3T & 4T, T_amb = 358.15 K)
    ("c01_3t_rect_fs", {"tiers": 3, "shape": "rect", "spacer_k": 130.0, "htc_top": 12000.0, "htc_bot": 0.0}),
    ("c02_3t_rect_bs", {"tiers": 3, "shape": "rect", "spacer_k": 130.0, "htc_top": 0.0, "htc_bot": 12000.0}),
    ("c03_3t_lshape_fs", {"tiers": 3, "shape": "l_shaped", "spacer_k": 130.0, "htc_top": 12000.0, "htc_bot": 0.0}),
    ("c04_3t_lshape_bs", {"tiers": 3, "shape": "l_shaped", "spacer_k": 130.0, "htc_top": 0.0, "htc_bot": 12000.0}),
    ("c05_4t_vcache_fs", {"tiers": 4, "shape": "stepped_vcache", "spacer_k": 1.4, "htc_top": 12000.0, "htc_bot": 0.0}),
    ("c06_4t_vcache_bs", {"tiers": 4, "shape": "stepped_vcache", "spacer_k": 1.4, "htc_top": 0.0, "htc_bot": 12000.0}),
    ("c07_4t_emib_fs", {"tiers": 4, "shape": "emib_bridge", "spacer_k": 1.4, "htc_top": 12000.0, "htc_bot": 0.0}),
    ("c08_4t_emib_bs", {"tiers": 4, "shape": "emib_bridge", "spacer_k": 1.4, "htc_top": 0.0, "htc_bot": 12000.0}),
    # Cases 9-12: Tier scaling (rect, 2T & 5T, T_amb = 358.15 K)
    ("c09_2t_rect_fs", {"tiers": 2, "shape": "rect", "spacer_k": 130.0, "htc_top": 12000.0, "htc_bot": 0.0}),
    ("c10_2t_rect_bs", {"tiers": 2, "shape": "rect", "spacer_k": 130.0, "htc_top": 0.0, "htc_bot": 12000.0}),
    ("c11_5t_rect_fs", {"tiers": 5, "shape": "rect", "spacer_k": 130.0, "htc_top": 12000.0, "htc_bot": 0.0}),
    ("c12_5t_rect_bs", {"tiers": 5, "shape": "rect", "spacer_k": 130.0, "htc_top": 0.0, "htc_bot": 12000.0}),
    # Cases 13-14: Ambient sweep (4T rect backside)
    ("c13_4t_rect_bs_25C", {"tiers": 4, "shape": "rect", "spacer_k": 130.0, "htc_top": 0.0, "htc_bot": 12000.0, "t_amb_K": 298.15}),
    ("c14_4t_rect_bs_45C", {"tiers": 4, "shape": "rect", "spacer_k": 130.0, "htc_top": 0.0, "htc_bot": 12000.0, "t_amb_K": 318.15}),
    # Cases 15-16: Real routed maps on 2T stack (backside, 358.15 K)
    ("c15_ibex_2t_bs", {"tiers": 2, "shape": "rect", "htc_top": 0.0, "htc_bot": 12000.0, "power_map": IBEX_MAP}),
    ("c16_tpu_2t_bs", {"tiers": 2, "shape": "rect", "htc_top": 0.0, "htc_bot": 12000.0, "power_map": TPU_MAP}),
)


class StackNet:
    """Single-material-per-edge thermal network matching pathfind.ThermalOperator exactly at k = k0."""

    def __init__(self, c: dict):
        nx, n_lay = c["grid_n"], 2 * c["tiers"] - 1
        area = (DIE_M / nx) ** 2
        mask = geom.make_mask(c["shape"], nx)
        base_m = np.full((nx, nx), "silicon", dtype=object)
        if c["shape"] == "emib_bridge":
            base_m[:] = "substrate"
            base_m[round(5 * nx / 16):round(11 * nx / 16), round(4 * nx / 16):round(12 * nx / 16)] = "silicon"
        upper_m = np.where(mask, "silicon", "spacer")
        mats = [base_m] + [np.full((nx, nx), "bond", dtype=object) if p % 2 else upper_m for p in range(1, n_lay)]
        ths = [BASE_M] + [BOND_M if p % 2 else TIER_M for p in range(1, n_lay)]
        k_map = {"silicon": K_SI, "bond": K_BOND, "spacer": float(c["spacer_k"]), "substrate": 1.5}

        idx = np.arange(n_lay * nx * nx).reshape(n_lay, nx, nx)
        self.n = int(idx.size)
        a, b, g, m = [], [], [], []

        def add(i_arr, j_arr, g_val, m_arr):
            a.append(i_arr)
            b.append(j_arr)
            g.append(np.broadcast_to(g_val, i_arr.shape).astype(float))
            m.append(m_arr)

        def pair(i_arr, j_arr, gi, gj, mi, mj):
            i_arr, j_arr, mi, mj = i_arr.ravel(), j_arr.ravel(), mi.ravel(), mj.ravel()
            same = mi == mj
            if same.any():
                add(i_arr[same], j_arr[same], 1.0 / (1.0 / gi + 1.0 / gj), mi[same])
            if (~same).any():
                k = np.arange(self.n, self.n + int((~same).sum()))
                self.n += k.size
                add(i_arr[~same], k, gi, mi[~same])
                add(k, j_arr[~same], gj, mj[~same])

        for p in range(n_lay):
            M, th = mats[p], ths[p]
            pair(idx[p, :, :-1], idx[p, :, 1:], 2.0 * th, 2.0 * th, M[:, :-1], M[:, 1:])
            pair(idx[p, :-1, :], idx[p, 1:, :], 2.0 * th, 2.0 * th, M[:-1, :], M[1:, :])
            if p + 1 < n_lay:
                pair(idx[p], idx[p + 1], area / (0.5 * th), area / (0.5 * ths[p + 1]), M, mats[p + 1])

        sink_nodes, sink_g = [], []
        for p, htc in ((0, c["htc_bot"]), (n_lay - 1, c["htc_top"])):
            if htc > 0:
                surf = np.arange(self.n, self.n + nx * nx)
                self.n += nx * nx
                add(idx[p].ravel(), surf, area / (0.5 * ths[p]), mats[p].ravel())
                sink_nodes.append(surf)
                sink_g.append(np.full(nx * nx, area * htc, dtype=float))

        self.i = np.concatenate(a)
        self.j = np.concatenate(b)
        self.g = np.concatenate(g)
        self.mat = np.concatenate(m)
        self.k0 = np.array([k_map[x] for x in self.mat], dtype=float)
        self.sink_nodes = np.concatenate(sink_nodes)
        self.g_sink = np.concatenate(sink_g)
        self.masks = [np.ones((nx, nx), bool)] + [mask] * (c["tiers"] - 1)
        self.act = np.concatenate([idx[2 * t][mk] for t, mk in enumerate(self.masks)])

    def matrix(self, G=None):
        """Sparse conductance matrix (edge Laplacian plus sink conductance), CSC."""
        G = self.k0 * self.g if G is None else G
        L = sp.coo_matrix((np.r_[-G, -G], (np.r_[self.i, self.j], np.r_[self.j, self.i])), shape=(self.n, self.n))
        d = np.bincount(self.i, G, self.n) + np.bincount(self.j, G, self.n)
        d[self.sink_nodes] += self.g_sink
        return (L + sp.diags(d)).tocsc()


def run_case(args: tuple[str, dict, np.ndarray]) -> dict:
    """Run linear certified, Theorem 8 one-solve prediction, and exact nonlinear kt.py on one stack."""
    name, cfg_in, curve = args
    c = load_config(cfg_in)
    R_op = ThermalOperator(c)
    net = StackNet(c)
    dyn, anchor = power_maps(c, net.masks, "logic_on_memory")
    n = len(net.act)
    lu_lin = fnet.factor(net.matrix())

    # Verify linear operator parity against o3dt.pathfind.ThermalOperator on a random unit load
    rng = np.random.default_rng(abs(hash(name)) % (2**32))
    p_test = rng.random(n)
    rhs_t = np.zeros(net.n)
    rhs_t[net.act] = p_test
    lin_parity_K = float(np.max(np.abs(lu_lin.solve(rhs_t)[net.act] - (R_op @ p_test))))

    # 1. Exact linear certified bracket via sparse pathfind operator
    t0 = time.perf_counter()
    none = sp.csr_matrix((n, n))
    make_lin = lambda s: StackCoupled(
        R_op, none, dyn, et.LeakModel(g4.TEMPS_C, anchor[:, None] * curve, np.arange(n), n, s), c["t_amb_K"], 0.0
    )
    lin_res, state = bracket(make_lin)
    if state is None or not lin_res["certified"]:
        raise RuntimeError(f"{name}: linear bracket failed")
    T_act, _ = state
    lin_wall_s = time.perf_counter() - t0
    lin_res["bracket_rel_width"] = lin_res["s_hi"] / lin_res["s_lo"] - 1.0

    # Perron temperature eigenmode w_act (R @ D @ w = rho * w) and power sensitivity z_act = D @ w
    leak_lo = make_lin(lin_res["s_lo"]).leak
    slope = sp.diags(leak_lo.tiles(T_act + 0.5) - leak_lo.tiles(T_act - 0.5))

    class PowerGrowth:
        def __len__(self):
            return n

        def __matmul__(self, v):
            return R_op @ (slope @ v)

    got = et.perron(PowerGrowth(), close=1e-9)
    if got is None:
        raise RuntimeError(f"{name}: Perron bracket did not close")
    w_act = got[2]
    z_act = slope @ w_act

    # 2. Theorem 8 (one-solve Tellegen-Kirchhoff perturbation from linear state)
    t0 = time.perf_counter()
    L_star_act = leak_lo.tiles(T_act)
    rhs_T = np.zeros(net.n)
    rhs_T[net.act] = dyn + L_star_act
    T_lin_full = c["t_amb_K"] + lu_lin.solve(rhs_T)
    rhs_w = np.zeros(net.n)
    rhs_w[net.act] = z_act
    w_full = lu_lin.solve(rhs_w)
    si_mask = net.mat == "silicon"
    delta_ln_s = tlaw.tellegen_kt_shift(
        net.i[si_mask],
        net.j[si_mask],
        (net.k0 * net.g)[si_mask],
        T_lin_full,
        w_full,
        w_full[net.act],
        L_star_act,
        alpha=ALPHA_SI,
        t_ref=T_REF,
    )
    pred_s_kt = lin_res["s_star"] * math.exp(delta_ln_s)
    t8_wall_s = time.perf_counter() - t0

    # 3. Exact nonlinear k(T) certified bracket via kt.py (monotonicity guarantees s_kt <= s_lin for T >= 300 K)
    t0 = time.perf_counter()
    cond_kt = kt.Conduction(net, {"silicon": ALPHA_SI}, c["t_amb_K"], net.act)
    make_kt = lambda s: et.LeakModel(g4.TEMPS_C, anchor[:, None] * curve, np.arange(n), n, s)
    lo_guess = max(S_LO_INIT, 0.25 * lin_res["s_lo"])
    hi_guess = min(S_HI_INIT, 1.05 * lin_res["s_hi"])
    try:
        kt_res = kt.critical_scale(cond_kt, dyn, make_kt, lo=lo_guess, hi=hi_guess, rtol=RTOL)
    except RuntimeError:
        kt_res = kt.critical_scale(cond_kt, dyn, make_kt, lo=S_LO_INIT, hi=S_HI_INIT, rtol=RTOL)
    kt_wall_s = time.perf_counter() - t0

    exact_shift = kt_res["s_star"] / lin_res["s_star"] - 1.0
    pred_shift = pred_s_kt / lin_res["s_star"] - 1.0
    s_kt_rel_err = abs(pred_s_kt / kt_res["s_star"] - 1.0)
    shift_rel_err = abs(pred_shift - exact_shift) / max(abs(exact_shift), 1e-12)

    row = {
        "name": name,
        "config": c,
        "n_nodes": int(net.n),
        "n_act": int(n),
        "lin_parity_K": lin_parity_K,
        "s_lin": lin_res,
        "s_kt": kt_res,
        "theorem8": {
            "delta_ln_s": delta_ln_s,
            "pred_s_kt": pred_s_kt,
            "exact_shift": exact_shift,
            "pred_shift": pred_shift,
            "s_kt_rel_err": s_kt_rel_err,
            "shift_abs_err_pp": abs(pred_shift - exact_shift),
            "shift_rel_err": shift_rel_err,
            "t8_wall_s": t8_wall_s,
            "kt_wall_s": kt_wall_s,
            "lin_wall_s": lin_wall_s,
            "speedup_vs_kt": kt_wall_s / max(t8_wall_s, 1e-9),
        },
        "certified_both": bool(lin_res["bracket_rel_width"] <= 2e-3 and kt_res["bracket_rel_width"] <= 2e-3),
    }
    print(
        f"{name:20s} s_lin={lin_res['s_star']:.4f} s_kt={kt_res['s_star']:.4f} "
        f"shift={exact_shift:+.2%} pred={pred_shift:+.2%} err={s_kt_rel_err:.3%} "
        f"speedup={row['theorem8']['speedup_vs_kt']:.0f}x (kt={kt_wall_s:.1f}s)",
        flush=True,
    )
    return row


def run_solver_failure_demo(curve: np.ndarray) -> dict:
    """B3: Demonstrate standard Picard false convergence past s* and Picard/Newton false divergence below s*."""
    c = load_config({"tiers": 4, "shape": "rect", "spacer_k": 130.0, "htc_top": 0.0, "htc_bot": 12000.0, "t_amb_K": 318.15})
    R_op = ThermalOperator(c)
    net = StackNet(c)
    dyn, anchor = power_maps(c, net.masks, "logic_on_memory")
    n = len(net.act)
    lu_lin = fnet.factor(net.matrix())
    cond_lin = kt.Conduction(net, {}, c["t_amb_K"], net.act)
    none = sp.csr_matrix((n, n))
    make_lin = lambda s: StackCoupled(
        R_op, none, dyn, et.LeakModel(g4.TEMPS_C, anchor[:, None] * curve, np.arange(n), n, s), c["t_amb_K"], 0.0
    )
    make_kt = lambda s: et.LeakModel(g4.TEMPS_C, anchor[:, None] * curve, np.arange(n), n, s)
    res, _ = bracket(make_lin)

    def R_mul(p):
        rhs = np.zeros(net.n)
        rhs[net.act] = p
        return lu_lin.solve(rhs)[net.act]

    # Mode A: False convergence (standard Picard with tol=1e-2 K, 1e-3 K, 1e-4 K strictly past s_hi)
    false_conv_cases = []
    for eps in (0.0002, 0.0005, 0.001, 0.002):
        s_probe = res["s_hi"] * (1.0 + eps)
        cert_st, _, cert_it = kt.classify(cond_lin, dyn, make_kt(s_probe))
        lk = make_kt(s_probe)
        T = np.full(n, c["t_amb_K"])
        min_step = float("inf")
        stopped = {}
        for it in range(1, 5000):
            Tn = c["t_amb_K"] + R_mul(dyn + lk.tiles(T))
            step = float(np.max(np.abs(Tn - T)))
            min_step = min(min_step, step)
            for tol_name, tol_val in (("tol_1e-2K", 1e-2), ("tol_1e-3K", 1e-3), ("tol_1e-4K", 1e-4)):
                if tol_name not in stopped and step < tol_val:
                    stopped[tol_name] = {"iter": it, "reported_peak_T_K": float(Tn.max()), "step_K": step}
            T = Tn
            if float(T.max()) > 1000.0:
                blowup_it = it
                break
        else:
            blowup_it = None
        false_conv_cases.append({
            "eps_above_s_hi": eps,
            "s_probe": s_probe,
            "tarski_cert": cert_st,
            "tarski_links": int(cert_it),
            "picard_min_bottleneck_step_K": min_step,
            "picard_blowup_iter": blowup_it,
            "picard_false_stops": stopped,
        })

    # Mode B: False divergence (standard Picard max_it=50 and undamped Newton from hot start strictly below s_lo)
    false_div_cases = []
    for eps in (0.001, 0.002, 0.005):
        s_probe = res["s_lo"] * (1.0 - eps)
        cert_st, U_cert, _ = kt.classify(cond_lin, dyn, make_kt(s_probe))
        lk = make_kt(s_probe)
        # 1. Fixed-budget Picard (max_it=50, tol=1e-4 K)
        T = np.full(n, c["t_amb_K"])
        picard_50_ok = False
        picard_50_step = float("inf")
        for _ in range(50):
            Tn = c["t_amb_K"] + R_mul(dyn + lk.tiles(T))
            picard_50_step = float(np.max(np.abs(Tn - T)))
            T = Tn
            if picard_50_step < 1e-4:
                picard_50_ok = True
                break
        # 2. Undamped Newton from warm/hot start (T0 = T_amb + 150 K)
        T0_hot = np.full(net.n, c["t_amb_K"] + 150.0)
        cond_lin._lu = None

        def F_lin(T_vec, lk_=lk):
            b = np.zeros(net.n)
            b[net.act] = dyn + lk_.tiles(T_vec[net.act])
            return b - cond_lin.outflow(T_vec)[0]

        def dP_lin(T_vec, lk_=lk):
            Tt = T_vec[net.act]
            return (lk_.tiles(Tt + 1e-3) - lk_.tiles(Tt - 1e-3)) / 2e-3

        with np.errstate(over="ignore", invalid="ignore"):
            T_newt, newt_ok = cond_lin.newton(F_lin, T0_hot, 1e-6, dP=dP_lin, max_it=30)
            newt_phys = bool(
                newt_ok and np.isfinite(T_newt).all() and T_newt.min() >= c["t_amb_K"] - 1.0 and T_newt.max() <= 1000.0
            )
        false_div_cases.append({
            "eps_below_s_lo": eps,
            "s_probe": s_probe,
            "tarski_cert": cert_st,
            "tarski_cert_peak_T_K": float(U_cert[net.act].max()),
            "picard_max50_converged": picard_50_ok,
            "picard_max50_final_step_K": picard_50_step,
            "undamped_newton_hotstart_converged": newt_phys,
        })

    fc_caught = any(
        x["tarski_cert"] == "runaway" and ("tol_1e-3K" in x["picard_false_stops"] or "tol_1e-4K" in x["picard_false_stops"])
        for x in false_conv_cases
    )
    fd_caught = any(
        (x["tarski_cert"] in ("safe", "converged"))
        and (not x["picard_max50_converged"] or not x["undamped_newton_hotstart_converged"])
        for x in false_div_cases
    )
    return {
        "stack": "c14_4t_rect_bs_45C",
        "s_bracket": res,
        "false_convergence": false_conv_cases,
        "false_divergence": false_div_cases,
        "b3_false_convergence_caught": fc_caught,
        "b3_false_divergence_caught": fd_caught,
    }


def evaluate(rows: list[dict], demo: dict) -> dict:
    """Evaluate pre-registered bars B1, B2, B3."""
    errs = [r["theorem8"]["s_kt_rel_err"] for r in rows]
    speedups = [r["theorem8"]["speedup_vs_kt"] for r in rows]
    shift_rel = [r["theorem8"]["shift_rel_err"] for r in rows]
    b1 = all(r["certified_both"] for r in rows) and len(rows) == 16
    med_err = float(np.median(errs))
    max_err = float(np.max(errs))
    med_speedup = float(np.median(speedups))
    b2 = (med_err <= 0.01) and (max_err <= 0.03) and (med_speedup >= 10.0)
    b3 = bool(demo["b3_false_convergence_caught"] and demo["b3_false_divergence_caught"])
    return {
        "n_cases": len(rows),
        "n_certified_both": sum(int(r["certified_both"]) for r in rows),
        "median_s_kt_rel_err": med_err,
        "max_s_kt_rel_err": max_err,
        "worst_case_name": rows[int(np.argmax(errs))]["name"],
        "median_shift_rel_err": float(np.median(shift_rel)),
        "max_shift_rel_err": float(np.max(shift_rel)),
        "median_speedup_vs_kt": med_speedup,
        "min_speedup_vs_kt": float(np.min(speedups)),
        "max_lin_parity_K": float(max(r["lin_parity_K"] for r in rows)),
        "bars": {"b1": b1, "b2": b2, "b3": b3},
        "verdict": "PASS" if (b1 and b2 and b3) else "FAIL",
    }


def main(out_path: str):
    t0 = time.perf_counter()
    _, curve, curve_sha = load_leak_curve(geom.G92E)
    out = Path(out_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    ckpt = out.with_suffix(".ckpt.json")
    done = {}
    if ckpt.is_file():
        for r in json.loads(ckpt.read_text(encoding="utf-8")):
            done[r["name"]] = r
    todo = [(name, cfg, curve) for name, cfg in CASES if name not in done]
    workers = min(4, max(1, (os.cpu_count() or 2) // 2))
    print(f"Running {len(todo)}/16 unseen stacks on {workers} workers ({len(done)} cached)...", flush=True)
    if todo:
        with concurrent.futures.ProcessPoolExecutor(max_workers=workers) as ex:
            for r in ex.map(run_case, todo):
                done[r["name"]] = r
                tmp_c = ckpt.with_suffix(".tmp")
                tmp_c.write_text(json.dumps(list(done.values()), allow_nan=False), encoding="utf-8", newline="\n")
                tmp_c.replace(ckpt)
    rows = [done[name] for name, _ in CASES]
    print("Running B3 killer solver-failure demonstration...", flush=True)
    demo = run_solver_failure_demo(curve)
    ev = evaluate(rows, demo)
    doc = {
        "gate": "a28_cert_core",
        "leak_curve_sha256": curve_sha,
        "alpha_si": ALPHA_SI,
        "t_ref_K": T_REF,
        "cases": rows,
        "solver_failure_demo": demo,
        "evaluation": ev,
        "wall_s": time.perf_counter() - t0,
        "complete": True,
    }
    tmp = out.with_suffix(out.suffix + ".tmp")
    tmp.write_text(json.dumps(doc, indent=1, allow_nan=False) + "\n", encoding="utf-8", newline="\n")
    tmp.replace(out)
    if ckpt.is_file():
        ckpt.unlink()
    print(json.dumps(ev, indent=2), flush=True)


if __name__ == "__main__":
    main(sys.argv[1])
