"""Registered gate a29_25d_contracts v2: 12 routed 16x16 packages, worst-neighbor baselines,
independent ngspice & CalculiX 2.21 3D FEM validation, and exact nonlinear k(T) 2.5D contracts.

Usage: python -B gates/a29_25d_contracts/contracts_validate_v2.py <out.json>
"""
from __future__ import annotations

import json
import math
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import numpy as np
import scipy.sparse as sp
from f2fet import _g4 as g4
from f2fet import geom, kt
from f2fet.margin import load_leak_curve
from opentsense.thermal import electrothermal as et

from gates.a29_25d_contracts import contracts_gate as g29

CCX_IMAGE = "o3dt-ccx:24.04"
ALPHA_SI = 1.3
T_REF = 300.0


def _win_to_wsl(p: Path) -> str:
    s = str(p.resolve()).replace("\\", "/")
    return f"/mnt/{s[0].lower()}{s[2:]}"


def build_25d_network(grid_xy: tuple[int, int], tile_m: float, chiplet_boxes: list[tuple[int, int, int, int]],
                      lid_mm: float, htc_top: float, htc_bot: float = 200.0, k_si: float = 130.0):
    """Single-material-per-edge 2.5D FVM network (for kt.Conduction & ngspice export), exact match to build_25d_package."""
    nx, ny = grid_xy
    area = tile_m * tile_m
    ths = [100e-6, 100e-6, 50e-6, lid_mm * 1e-3]
    m0 = np.full((ny, nx), "silicon", dtype=object)
    m1 = np.full((ny, nx), "mold", dtype=object)
    for r0, r1, c0, c1 in chiplet_boxes:
        m1[r0:r1, c0:c1] = "silicon"
    mats = [m0, m1, np.full((ny, nx), "tim", dtype=object), np.full((ny, nx), "cu", dtype=object)]
    k_map = {"silicon": k_si, "mold": 3.0, "tim": 5.0, "cu": 400.0}

    idx = np.arange(4 * ny * nx).reshape(4, ny, nx)
    n_nodes = int(idx.size)
    a, b, g, m = [], [], [], []

    def add(i_arr, j_arr, g_val, m_arr):
        a.append(i_arr)
        b.append(j_arr)
        g.append(np.broadcast_to(g_val, i_arr.shape).astype(float))
        m.append(m_arr)

    def pair(i_arr, j_arr, gi, gj, mi, mj):
        nonlocal n_nodes
        i_arr, j_arr, mi, mj = i_arr.ravel(), j_arr.ravel(), mi.ravel(), mj.ravel()
        same = mi == mj
        if same.any():
            add(i_arr[same], j_arr[same], 1.0 / (1.0 / gi + 1.0 / gj), mi[same])
        if (~same).any():
            k = np.arange(n_nodes, n_nodes + int((~same).sum()))
            n_nodes += k.size
            add(i_arr[~same], k, gi, mi[~same])
            add(k, j_arr[~same], gj, mj[~same])

    for p in range(4):
        M, th = mats[p], ths[p]
        pair(idx[p, :, :-1], idx[p, :, 1:], 2.0 * th, 2.0 * th, M[:, :-1], M[:, 1:])
        pair(idx[p, :-1, :], idx[p, 1:, :], 2.0 * th, 2.0 * th, M[:-1, :], M[1:, :])
        if p + 1 < 4:
            pair(idx[p], idx[p + 1], area / (0.5 * th), area / (0.5 * ths[p + 1]), M, mats[p + 1])

    sink_nodes, sink_g = [], []
    for p, htc in ((0, htc_bot), (3, htc_top)):
        surf = np.arange(n_nodes, n_nodes + ny * nx)
        n_nodes += ny * nx
        add(idx[p].ravel(), surf, area / (0.5 * ths[p]), mats[p].ravel())
        sink_nodes.append(surf)
        sink_g.append(np.full(ny * nx, area * htc, dtype=float))

    class Net25D:
        def matrix(self, G=None):
            G = self.k0 * self.g if G is None else G
            L = sp.coo_matrix((np.r_[-G, -G], (np.r_[self.i, self.j], np.r_[self.j, self.i])), shape=(self.n, self.n))
            d = np.bincount(self.i, G, self.n) + np.bincount(self.j, G, self.n)
            d[self.sink_nodes] += self.g_sink
            return (L + sp.diags(d)).tocsc()

    net = Net25D()
    net.n = n_nodes
    net.i = np.concatenate(a)
    net.j = np.concatenate(b)
    net.g = np.concatenate(g)
    net.mat = np.concatenate(m)
    net.k0 = np.array([k_map[x] for x in net.mat], dtype=float)
    net.sink_nodes = np.concatenate(sink_nodes)
    net.g_sink = np.concatenate(sink_g)
    ch_tiles, all_act = [], []
    for r0, r1, c0, c1 in chiplet_boxes:
        nodes = idx[1, r0:r1, c0:c1].ravel()
        ch_tiles.append(np.arange(len(all_act), len(all_act) + len(nodes)))
        all_act.extend(nodes.tolist())
    net.act = np.array(all_act, dtype=int)
    net.ch_tiles = ch_tiles
    return net


def worst_neighbor_baseline(R: np.ndarray, ch_tiles: list[np.ndarray], dyn: np.ndarray, anchor: np.ndarray,
                            curve: np.ndarray, t_nb_fixed_K: float, s_hi_hint: float) -> float:
    """Static worst-case-neighbor baseline: each vendor assumes all neighbors dissipate power at fixed t_nb_fixed_K."""
    V = len(ch_tiles)

    def safe_at(s: float) -> bool:
        lk = et.LeakModel(g4.TEMPS_C, anchor[:, None] * curve, np.arange(len(dyn)), len(dyn), s)
        P_worst = dyn + lk.tiles(np.full(len(dyn), t_nb_fixed_K))
        if not np.isfinite(P_worst).all():
            return False
        for v in range(V):
            tv = ch_tiles[v]
            dT_nb = np.zeros(len(tv))
            for u in range(V):
                if u != v:
                    dT_nb += R[np.ix_(tv, ch_tiles[u])] @ P_worst[ch_tiles[u]]
            ok_v, _, _ = g29.vendor_local_solve(R[np.ix_(tv, tv)], dyn[tv], anchor[tv], curve, dT_nb, s)
            if not ok_v:
                return False
        return True

    lo, hi = 1e-3, max(s_hi_hint * 1.05, 1e-2)
    if not safe_at(lo):
        return 0.0
    while hi / lo - 1 > g29.RTOL:
        mid = math.sqrt(lo * hi)
        if safe_at(mid):
            lo = mid
        else:
            hi = mid
    return lo


def solve_py_eq(R: np.ndarray, dyn: np.ndarray, anchor: np.ndarray, curve: np.ndarray, s: float) -> np.ndarray:
    """Converged full-package equilibrium temperature vector at scale s."""
    n = len(dyn)
    lk = et.LeakModel(g4.TEMPS_C, anchor[:, None] * curve, np.arange(n), n, s)
    T = np.full(n, g29.T_AMB_K)
    for _ in range(400):
        Tn = g29.T_AMB_K + R @ (dyn + lk.tiles(T))
        if float(np.max(np.abs(Tn - T))) < 1e-10:
            return Tn
        T = Tn
    return T


def run_ngspice_validation(net, dyn: np.ndarray, anchor: np.ndarray, curve: np.ndarray,
                           s_val: float, T_py_eq: np.ndarray, U_contract: np.ndarray) -> dict:
    """Export standalone nonlinear .cir SPICE netlist and solve .op in WSL ngspice."""
    temps_K = [t + 273.15 for t in g4.TEMPS_C]  # 5 points -> 4 piecewise-log-linear segments
    ln_c = [math.log(float(v)) for v in curve]
    slopes = [(ln_c[k + 1] - ln_c[k]) / (temps_K[k + 1] - temps_K[k]) for k in range(len(temps_K) - 1)]

    def leak_expr(node_name: str, scale_a: float) -> str:
        # Exact piecewise-log-linear interpolation matching opentsense.thermal.electrothermal.segment
        v = f"v({node_name})"
        e3 = f"({ln_c[3]:.12g}+{slopes[3]:.12g}*({v}-{temps_K[3]:.6g}))"
        e2 = f"({ln_c[2]:.12g}+{slopes[2]:.12g}*({v}-{temps_K[2]:.6g}))"
        e1 = f"({ln_c[1]:.12g}+{slopes[1]:.12g}*({v}-{temps_K[1]:.6g}))"
        e0 = f"({ln_c[0]:.12g}+{slopes[0]:.12g}*({v}-{temps_K[0]:.6g}))"
        ln_expr = f"({v}<{temps_K[1]:.6g}?{e0}:({v}<{temps_K[2]:.6g}?{e1}:({v}<{temps_K[3]:.6g}?{e2}:{e3})))"
        return f"{scale_a:.12g}*exp({ln_expr})"

    lines = ["* a29_25d_contracts independent ngspice nonlinear validation",
             f"Vamb n_amb 0 DC {g29.T_AMB_K:.6f}"]
    G0 = net.k0 * net.g
    for idx_e, (u, v, g_val) in enumerate(zip(net.i, net.j, G0)):
        lines.append(f"R{idx_e} n{int(u)} n{int(v)} {1.0 / float(g_val):.12g}")
    for idx_s, (sn, gs) in enumerate(zip(net.sink_nodes, net.g_sink)):
        lines.append(f"Rs{idx_s} n{int(sn)} n_amb {1.0 / float(gs):.12g}")
    for k, nd in enumerate(net.act):
        nm = f"n{int(nd)}"
        lines.append(f"B{k} 0 {nm} I = {float(dyn[k]):.12g} + {leak_expr(nm, float(s_val * anchor[k]))}")
    lines.append(".options reltol=1e-7 abstol=1e-12 vntol=1e-7 gmin=0")
    lines.append(".control")
    lines.append("op")
    # Print active tile node voltages cleanly to a file
    with tempfile.TemporaryDirectory() as td:
        td_p = Path(td)
        cir = td_p / "pkg.cir"
        out_txt = td_p / "out.txt"
        wsl_out = _win_to_wsl(out_txt)
        lines.append("set wr_vecnames")
        lines.append(f"wrdata {wsl_out} " + " ".join(f"v(n{int(nd)})" for nd in net.act))
        lines.append("quit")
        lines.append(".endc")
        lines.append(".end")
        cir.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
        t0 = time.perf_counter()
        proc = subprocess.run(["wsl", "ngspice", "-b", _win_to_wsl(cir)], capture_output=True, text=True, check=False, timeout=180)
        dt = time.perf_counter() - t0
        if proc.returncode != 0 or not out_txt.is_file():
            return {"converged": False, "rc": proc.returncode, "stderr": proc.stderr[-300:]}
        data_lines = [ln.strip() for ln in out_txt.read_text(encoding="utf-8").splitlines() if ln.strip()]
        # wrdata with 1 operating point writes header + 1 data line with pairs (scale, val)
        vals = [float(x) for x in data_lines[-1].split()]
        T_sp = np.array(vals[1::2], dtype=float)
        if len(T_sp) != len(net.act):
            return {"converged": False, "err": f"expected {len(net.act)} voltages, got {len(T_sp)}"}
        max_diff = float(np.max(np.abs(T_sp - T_py_eq)))
        n_viol = int(np.sum(T_sp > U_contract + 1e-6))
        min_headroom = float(np.min(U_contract - T_sp))
        return {
            "converged": True,
            "wall_s": round(dt, 2),
            "peak_T_ngspice_K": float(T_sp.max()),
            "peak_T_py_eq_K": float(T_py_eq.max()),
            "max_abs_diff_vs_py_K": max_diff,
            "tile_violations_vs_U_contract": n_viol,
            "min_contract_headroom_K": min_headroom,
        }


def run_calculix_3d_fem_validation(grid_xy: tuple[int, int], tile_m: float, chiplet_boxes: list[tuple[int, int, int, int]],
                                   lid_mm: float, htc_top: float, P_tot: np.ndarray,
                                   T_py_eq: np.ndarray, U_contract: np.ndarray) -> dict:
    """Export 4-layer 3D DC3D8 hex mesh to CalculiX 2.21 *HEAT TRANSFER, STEADY STATE and compare against FVM."""
    nx, ny = grid_xy
    z_coords = [0.0, 100e-6, 200e-6, 250e-6, 250e-6 + lid_mm * 1e-3]
    chip_mask = np.zeros((ny, nx), dtype=bool)
    tile_power_grid = np.zeros((ny, nx), dtype=float)
    pos = 0
    for r0, r1, c0, c1 in chiplet_boxes:
        chip_mask[r0:r1, c0:c1] = True
        cnt = (r1 - r0) * (c1 - c0)
        tile_power_grid[r0:r1, c0:c1] = P_tot[pos:pos + cnt].reshape(r1 - r0, c1 - c0)
        pos += cnt

    def nid(i, j, k):
        return k * (ny + 1) * (nx + 1) + j * (nx + 1) + i + 1

    lines = ["*HEADING", "a29_25d_contracts CalculiX 2.21 DC3D8 3D heat transfer validation", "*NODE, NSET=NALL"]
    for k, z in enumerate(z_coords):
        for j in range(ny + 1):
            for i in range(nx + 1):
                lines.append(f"{nid(i, j, k)}, {i * tile_m:.6e}, {j * tile_m:.6e}, {z:.6e}")

    el_sets = {"ESI": [], "EMOLD": [], "ETIM": [], "ECU": []}
    bot_els, top_els, chip_els = [], [], []
    lines.append("*ELEMENT, TYPE=DC3D8, ELSET=EALL")
    eid = 0
    for k in range(4):
        for j in range(ny):
            for i in range(nx):
                eid += 1
                n1, n2, n3, n4 = nid(i, j, k), nid(i + 1, j, k), nid(i + 1, j + 1, k), nid(i, j + 1, k)
                n5, n6, n7, n8 = nid(i, j, k + 1), nid(i + 1, j, k + 1), nid(i + 1, j + 1, k + 1), nid(i, j + 1, k + 1)
                lines.append(f"{eid}, {n1}, {n2}, {n3}, {n4}, {n5}, {n6}, {n7}, {n8}")
                if k == 0:
                    el_sets["ESI"].append(eid)
                    bot_els.append(eid)
                elif k == 1:
                    if chip_mask[j, i]:
                        el_sets["ESI"].append(eid)
                        chip_els.append((eid, j, i, (n1, n2, n3, n4, n5, n6, n7, n8)))
                    else:
                        el_sets["EMOLD"].append(eid)
                elif k == 2:
                    el_sets["ETIM"].append(eid)
                else:
                    el_sets["ECU"].append(eid)
                    top_els.append(eid)

    for sname, eids in el_sets.items():
        lines.append(f"*ELSET, ELSET={sname}")
        for s in range(0, len(eids), 16):
            lines.append(", ".join(str(x) for x in eids[s:s + 16]))

    for mname, kval in (("MSI", 130.0), ("MMOLD", 3.0), ("MTIM", 5.0), ("MCU", 400.0)):
        lines.append(f"*MATERIAL, NAME={mname}")
        lines.append("*CONDUCTIVITY")
        lines.append(f"{kval:.6g}")
    for sname, mname in (("ESI", "MSI"), ("EMOLD", "MMOLD"), ("ETIM", "MTIM"), ("ECU", "MCU")):
        lines.append(f"*SOLID SECTION, ELSET={sname}, MATERIAL={mname}")

    lines.append("*STEP")
    lines.append("*HEAT TRANSFER, STEADY STATE")
    lines.append("*DFLUX")
    vol_chip = tile_m * tile_m * 100e-6
    for eid_c, j, i, _ in chip_els:
        q_vol = tile_power_grid[j, i] / vol_chip
        lines.append(f"{eid_c}, BF, {q_vol:.8e}")
    lines.append("*FILM")
    for e_b in bot_els:
        lines.append(f"{e_b}, F1, {g29.T_AMB_K:.4f}, 200.0")
    for e_t in top_els:
        lines.append(f"{e_t}, F2, {g29.T_AMB_K:.4f}, {htc_top:.4f}")
    lines.append("*NODE FILE")
    lines.append("NT")
    lines.append("*END STEP")

    with tempfile.TemporaryDirectory() as td:
        td_p = Path(td)
        (td_p / "pkg.inp").write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
        t0 = time.perf_counter()
        proc = subprocess.run(
            ["docker", "run", "--rm", "-v", f"{td_p.resolve().as_posix()}:/work", "-w", "/work", CCX_IMAGE, "ccx", "-i", "pkg"],
            capture_output=True, text=True, check=False, timeout=180,
        )
        dt = time.perf_counter() - t0
        frd = td_p / "pkg.frd"
        if proc.returncode != 0 or not frd.is_file():
            return {"solved": False, "rc": proc.returncode, "stderr": proc.stderr[-300:]}
        nt = {}
        in_temp = False
        for ln in frd.read_text(encoding="utf-8", errors="ignore").splitlines():
            if ln.startswith(" -4  NDTEMP"):
                in_temp = True
                continue
            if ln.startswith(" -3"):
                in_temp = False
                continue
            if in_temp and ln.startswith(" -1"):
                nd = int(ln[3:13])
                val = float(ln[13:25])
                nt[nd] = val
        # Map tile temperatures in exact chiplet_boxes order
        el_map = {(j, i): nodes8 for _, j, i, nodes8 in chip_els}
        t_ccx = []
        for r0, r1, c0, c1 in chiplet_boxes:
            for r in range(r0, r1):
                for c in range(c0, c1):
                    t_ccx.append(float(np.mean([nt[nd] for nd in el_map[(r, c)]])))
        t_ccx_arr = np.array(t_ccx, dtype=float)
        rise_ccx = float(t_ccx_arr.max() - g29.T_AMB_K)
        rise_fvm = float(T_py_eq.max() - g29.T_AMB_K)
        peak_rise_rel_diff = abs(rise_ccx - rise_fvm) / max(rise_fvm, 1e-12)
        return {
            "solved": True,
            "wall_s": round(dt, 2),
            "n_elements": eid,
            "peak_T_ccx_K": float(t_ccx_arr.max()),
            "peak_T_fvm_K": float(T_py_eq.max()),
            "peak_rise_rel_diff": peak_rise_rel_diff,
            "max_ccx_minus_U_contract_K": float(np.max(t_ccx_arr - U_contract)),
            "ccx_below_U_contract_all_tiles": bool(np.all(t_ccx_arr <= U_contract)),
        }


def run_b1_b2_b3(curve: np.ndarray) -> tuple[list[dict], list[dict], list[dict]]:
    """B1: 12 routed 16x16 packages + baselines; B2: ngspice (4 pkgs); B3: CalculiX 2.21 3D FEM (2 pkgs)."""
    d_tpu, a_tpu = g29._load_routed_tile_map(g29.TPU_MAP, 18.0)
    d_ibx, a_ibx = g29._load_routed_tile_map(g29.IBEX_MAP, 14.0)
    b1_rows, b2_rows, b3_rows = [], [], []
    layouts = (
        ("2x2_mix", "2x2", [d_tpu, d_ibx, d_ibx, d_tpu], [a_tpu, a_ibx, a_ibx, a_tpu]),
        ("2x2_tpu", "2x2", [d_tpu, d_tpu, d_tpu, d_tpu], [a_tpu, a_tpu, a_tpu, a_tpu]),
        ("1x4_mix", "1x4", [d_tpu, d_ibx, d_ibx, d_tpu], [a_tpu, a_ibx, a_ibx, a_tpu]),
    )
    for lname, shape, d_list, a_list in layouts:
        for gap_t in (2, 4):  # 1.0 mm, 2.0 mm
            for lid_mm in (0.5, 2.0):
                name = f"{lname}_g{gap_t // 2}_lid{int(lid_mm * 10):02d}"
                ch_dim, pad = 16, 4
                if shape == "2x2":
                    ny = nx = 2 * pad + 2 * ch_dim + gap_t
                    boxes = [
                        (pad, pad + ch_dim, pad, pad + ch_dim),
                        (pad, pad + ch_dim, pad + ch_dim + gap_t, pad + 2 * ch_dim + gap_t),
                        (pad + ch_dim + gap_t, pad + 2 * ch_dim + gap_t, pad, pad + ch_dim),
                        (pad + ch_dim + gap_t, pad + 2 * ch_dim + gap_t, pad + ch_dim + gap_t, pad + 2 * ch_dim + gap_t),
                    ]
                else:
                    ny = 2 * pad + ch_dim
                    nx = 2 * pad + 4 * ch_dim + 3 * gap_t
                    boxes = [(pad, pad + ch_dim, pad + k * (ch_dim + gap_t), pad + k * (ch_dim + gap_t) + ch_dim) for k in range(4)]

                R, ch_tiles = g29.build_25d_package((nx, ny), 0.5e-3, boxes, lid_mm, 3500.0)
                dyn, anchor = np.concatenate(d_list), np.concatenate(a_list)
                full = g29.full_certified_bracket(R, dyn, anchor, curve)
                c4 = g29.contract_max_safe(R, ch_tiles, dyn, anchor, curve, zn=4, ch_dim=16, s_hi_hint=full["s_hi"])
                c1 = g29.contract_max_safe(R, ch_tiles, dyn, anchor, curve, zn=1, ch_dim=16, s_hi_hint=full["s_hi"])
                w125 = worst_neighbor_baseline(R, ch_tiles, dyn, anchor, curve, 398.15, full["s_hi"])
                wcap = worst_neighbor_baseline(R, ch_tiles, dyn, anchor, curve, g29.T_CAP_K, full["s_hi"])
                kept_4 = (c4["s_contract"] / full["s_hi"]) if (c4["local_ok"] and c4["full_audit_ok"]) else 0.0
                row = {
                    "name": name, "kept_4x4": kept_4, "kept_1x1": c1["s_contract"] / full["s_hi"],
                    "kept_worst_nb_125C": w125 / full["s_hi"], "kept_worst_nb_Tcap": wcap / full["s_hi"],
                    "s_full_star": full["s_star"], "s_full_hi": full["s_hi"], "s_contract_4x4": c4["s_contract"],
                    "unsafe": bool(c4["s_contract"] > full["s_hi"] or not c4["full_audit_ok"]),
                }
                b1_rows.append(row)
                print(
                    f"B1 {name:20s}: 4x4={kept_4:.1%} | 1x1={row['kept_1x1']:.1%} | "
                    f"wnb125={row['kept_worst_nb_125C']:.1%} | wnbCap={row['kept_worst_nb_Tcap']:.1%}",
                    flush=True,
                )

                if lname == "2x2_mix":
                    # Recover U_contract at s_contract for B2 (ngspice) & B3 (CalculiX)
                    s_c = c4["s_contract"]
                    T_eq = solve_py_eq(R, dyn, anchor, curve, s_c)
                    # Re-run contract once to get exact U_full upper bound
                    res_c = g29.run_composable_contract(R, ch_tiles, dyn, anchor, curve, 4, 16, s_c)
                    # Reconstruct U_contract directly from last round dT_nb (or conservative upper bound)
                    # Actually compute exact U_contract via one pass of contract_U helper:
                    U_c = _get_contract_U(R, ch_tiles, dyn, anchor, curve, 4, 16, s_c)
                    net = build_25d_network((nx, ny), 0.5e-3, boxes, lid_mm, 3500.0)
                    ng = run_ngspice_validation(net, dyn, anchor, curve, s_c, T_eq, U_c)
                    b2_rows.append({"name": name, "s_contract": s_c, "contract_status": res_c["status"], **ng})
                    print(
                        f"B2 ngspice {name:16s}: conv={ng['converged']} diff={ng.get('max_abs_diff_vs_py_K', -1):.2e}K "
                        f"viol={ng.get('tile_violations_vs_U_contract', -1)} headroom={ng.get('min_contract_headroom_K', -1):.2f}K ({ng.get('wall_s', 0)}s)",
                        flush=True,
                    )
                    if name in ("2x2_mix_g1_lid05", "2x2_mix_g2_lid20"):
                        lk_eq = et.LeakModel(g4.TEMPS_C, anchor[:, None] * curve, np.arange(len(dyn)), len(dyn), s_c)
                        P_eq = dyn + lk_eq.tiles(T_eq)
                        ccx = run_calculix_3d_fem_validation((nx, ny), 0.5e-3, boxes, lid_mm, 3500.0, P_eq, T_eq, U_c)
                        b3_rows.append({"name": name, "s_contract": s_c, **ccx})
                        print(
                            f"B3 CalculiX {name:15s}: solved={ccx['solved']} rise_diff={ccx.get('peak_rise_rel_diff', -1):.2%} "
                            f"ccx<=U={ccx.get('ccx_below_U_contract_all_tiles')} ({ccx.get('wall_s', 0)}s)",
                            flush=True,
                        )
    return b1_rows, b2_rows, b3_rows


def _get_contract_U(R, ch_tiles, dyn, anchor, curve, zn, ch_dim, s):
    """Return the certified composed upper-solution vector U_full at scale s."""
    V = len(ch_tiles)
    zstep = ch_dim // zn
    m = zn * zn
    zone_of = np.array([(r // zstep) * zn + (c // zstep) for r in range(ch_dim) for c in range(ch_dim)], dtype=int)
    R_max_vu = {}
    for v in range(V):
        tv = ch_tiles[v]
        for u in range(V):
            if u == v:
                continue
            R_sub = R[np.ix_(tv, ch_tiles[u])]
            M = np.zeros((len(tv), m))
            for z in range(m):
                M[:, z] = R_sub[:, zone_of == z].max(axis=1)
            R_max_vu[(v, u)] = M
    dT_nb = [np.zeros(len(tv)) for tv in ch_tiles]
    for _ in range(g29.MAX_ROUNDS):
        Pz_list = []
        for v in range(V):
            tv = ch_tiles[v]
            _, _, P_v = g29.vendor_local_solve(R[np.ix_(tv, tv)], dyn[tv], anchor[tv], curve, dT_nb[v], s)
            Pz_list.append(np.bincount(zone_of, P_v, minlength=m))
        dT_next = []
        for v in range(V):
            acc = np.zeros(len(ch_tiles[v]))
            for u in range(V):
                if u != v:
                    acc += R_max_vu[(v, u)] @ Pz_list[u]
            dT_next.append(acc)
        if all(bool(np.all(dT_next[v] <= dT_nb[v] + 1e-5)) for v in range(V)):
            dT_fin = [np.maximum(dT_nb[v], dT_next[v]) + 1e-4 for v in range(V)]
            U_full = np.empty(len(dyn))
            for v, tv in enumerate(ch_tiles):
                _, U_v, _ = g29.vendor_local_solve(R[np.ix_(tv, tv)], dyn[tv], anchor[tv], curve, dT_fin[v], s)
                U_full[tv] = U_v
            return U_full
        dT_nb = [np.maximum(dT_nb[v], dT_next[v]) for v in range(V)]
    raise RuntimeError("failed to recover U_contract")


def run_b4_nonlinear_kt(curve: np.ndarray, seed: int = 2027) -> list[dict]:
    """B4: Exact nonlinear silicon k(T) (alpha=1.3) 2.5D composable contracts across 4 diverse packages."""
    rng = np.random.default_rng(seed)
    rows = []
    for gap_t, lid_mm in ((1, 0.5), (1, 2.0), (2, 0.5), (2, 2.0)):
        name = f"kt_2x2_g{gap_t}_lid{int(lid_mm * 10):02d}"
        ch_dim, pad = 8, 2
        ny = nx = 2 * pad + 2 * ch_dim + gap_t
        boxes = [
            (pad, pad + ch_dim, pad, pad + ch_dim),
            (pad, pad + ch_dim, pad + ch_dim + gap_t, pad + 2 * ch_dim + gap_t),
            (pad + ch_dim + gap_t, pad + 2 * ch_dim + gap_t, pad, pad + ch_dim),
            (pad + ch_dim + gap_t, pad + 2 * ch_dim + gap_t, pad + ch_dim + gap_t, pad + 2 * ch_dim + gap_t),
        ]
        net = build_25d_network((nx, ny), 1.0e-3, boxes, lid_mm, 3500.0)
        n_act = len(net.act)
        dyn, anchor = np.zeros(n_act), np.zeros(n_act)
        for cid, tv in enumerate(net.ch_tiles):
            p_chip = float(rng.uniform(16.0, 24.0))
            g = np.ones((ch_dim, ch_dim))
            hr, hc = int(rng.integers(0, 6)), int(rng.integers(0, 6))
            g[hr:hr + 2, hc:hc + 2] += 6.0
            dyn[tv] = p_chip * g.ravel() / g.sum()
            anchor[tv] = (0.004 * p_chip) * (0.5 + 0.5 * g.ravel() / g.mean()) / (ch_dim * ch_dim)

        make_kt = lambda s, a=anchor: et.LeakModel(g4.TEMPS_C, a[:, None] * curve, np.arange(len(a)), len(a), s)
        # 1. Exact full-package nonlinear k(T) margin via sparse kt.Conduction
        t0 = time.perf_counter()
        cond_kt = kt.Conduction(net, {"silicon": ALPHA_SI}, g29.T_AMB_K, net.act, sparse=True)
        for eta_try in (1e-5, 1e-6, 1e-7):
            try:
                r_kt = kt.critical_scale(cond_kt, dyn, make_kt, lo=0.05, hi=50.0, rtol=2e-3, eta_rel=eta_try)
                break
            except RuntimeError:
                if eta_try == 1e-7:
                    raise
        kt_s = time.perf_counter() - t0

        # 2. Composable 4x4 contract using worst-case frozen silicon conductivity k_min = k_Si(T_hi)
        #    Iterate T_hi until U_peak <= T_hi (2-3 outer iterations), then verify via exact kt.classify!
        T_hi = 435.0
        for _ in range(4):
            k_min = 130.0 * (T_hi / T_REF) ** (-ALPHA_SI)
            # Build linear package at k_si = k_min (exact worst-case silicon conductivity)
            net_min = build_25d_network((nx, ny), 1.0e-3, boxes, lid_mm, 3500.0, k_si=k_min)
            lu_min = kt.factor(net_min.matrix())
            B = np.zeros((net_min.n, n_act))
            B[net_min.act, np.arange(n_act)] = 1.0
            R_min = lu_min.solve(B)[net_min.act]
            c4_kt = g29.contract_max_safe(R_min, net_min.ch_tiles, dyn, anchor, curve, zn=4, ch_dim=8, s_hi_hint=r_kt["s_hi"])
            if c4_kt["peak_U_K"] <= T_hi:
                break
            T_hi = c4_kt["peak_U_K"] + 2.0

        # 3. Independent exact nonlinear k(T) Tarski verification at s_contract_kt
        st_kt, _, _ = kt.classify(cond_kt, dyn, make_kt(c4_kt["s_contract"]))
        kept = (c4_kt["s_contract"] / r_kt["s_hi"]) if (st_kt == "converged" and c4_kt["local_ok"]) else 0.0
        row = {
            "name": name, "s_kt_lo": r_kt["s_lo"], "s_kt_hi": r_kt["s_hi"], "s_kt_star": r_kt["s_star"],
            "s_contract_kt": c4_kt["s_contract"], "T_hi_frozen_K": T_hi, "k_min_W_mK": round(k_min, 2),
            "peak_U_contract_K": c4_kt["peak_U_K"], "kt_classify_status": st_kt,
            "kept_vs_s_kt_hi": kept, "unsafe": bool(st_kt != "converged" or c4_kt["s_contract"] > r_kt["s_hi"]),
            "kt_wall_s": round(kt_s, 2),
        }
        rows.append(row)
        print(
            f"B4 {name:18s}: s_kt={r_kt['s_star']:.3f} | s_c_kt={c4_kt['s_contract']:.3f} ({kept:.1%}) "
            f"| k_min={k_min:.1f} | kt_cert={st_kt} ({kt_s:.1f}s)",
            flush=True,
        )
    return rows


def evaluate(b1: list[dict], b2: list[dict], b3: list[dict], b4: list[dict]) -> dict:
    """Evaluate all four pre-registered v2 bars."""
    k4 = [r["kept_4x4"] for r in b1]
    k1 = [r["kept_1x1"] for r in b1]
    w125 = [r["kept_worst_nb_125C"] for r in b1]
    wcap = [r["kept_worst_nb_Tcap"] for r in b1]
    b1_ok = (
        all(not r["unsafe"] for r in b1)
        and float(np.median(k4)) >= 0.85
        and float(np.min(k4)) >= 0.75
        and float(np.median(k4)) > max(float(np.median(k1)), float(np.median(w125)), float(np.median(wcap)))
    )
    b2_ok = (
        len(b2) == 4
        and all(r["converged"] and r["max_abs_diff_vs_py_K"] <= 0.05 and r["tile_violations_vs_U_contract"] == 0 for r in b2)
    )
    b3_ok = len(b3) == 2 and all(r["solved"] and r["peak_rise_rel_diff"] <= 0.05 for r in b3)
    k4_kt = [r["kept_vs_s_kt_hi"] for r in b4]
    b4_ok = (
        len(b4) == 4
        and all(not r["unsafe"] for r in b4)
        and float(np.median(k4_kt)) >= 0.80
        and float(np.min(k4_kt)) >= 0.70
    )
    return {
        "b1_median_4x4": float(np.median(k4)), "b1_min_4x4": float(np.min(k4)),
        "b1_median_1x1": float(np.median(k1)), "b1_median_wnb_125C": float(np.median(w125)),
        "b1_median_wnb_Tcap": float(np.median(wcap)), "b1_unsafe": sum(int(r["unsafe"]) for r in b1),
        "b2_max_ngspice_diff_K": float(max(r.get("max_abs_diff_vs_py_K", 999.0) for r in b2)),
        "b2_total_tile_violations": sum(int(r.get("tile_violations_vs_U_contract", 999)) for r in b2),
        "b3_max_ccx_rise_diff": float(max(r.get("peak_rise_rel_diff", 999.0) for r in b3)),
        "b4_median_kt_kept": float(np.median(k4_kt)), "b4_min_kt_kept": float(np.min(k4_kt)),
        "b4_unsafe": sum(int(r["unsafe"]) for r in b4),
        "bars": {"b1": b1_ok, "b2": b2_ok, "b3": b3_ok, "b4": b4_ok},
        "verdict": "PASS" if (b1_ok and b2_ok and b3_ok and b4_ok) else "FAIL",
    }


def main(out_path: str):
    t0 = time.perf_counter()
    _, curve, curve_sha = load_leak_curve(geom.G92E)
    b1, b2, b3 = run_b1_b2_b3(curve)
    b4 = run_b4_nonlinear_kt(curve)
    ev = evaluate(b1, b2, b3, b4)
    doc = {
        "gate": "a29_25d_contracts_v2",
        "leak_curve_sha256": curve_sha,
        "b1_routed_12": b1,
        "b2_ngspice": b2,
        "b3_calculix_3d_fem": b3,
        "b4_nonlinear_kt": b4,
        "evaluation": ev,
        "wall_s": time.perf_counter() - t0,
        "complete": True,
    }
    out = Path(out_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_suffix(out.suffix + ".tmp")
    tmp.write_text(json.dumps(doc, indent=1, allow_nan=False) + "\n", encoding="utf-8", newline="\n")
    tmp.replace(out)
    print(json.dumps(ev, indent=2), flush=True)


if __name__ == "__main__":
    main(sys.argv[1])
