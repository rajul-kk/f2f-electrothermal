"""Registered gate a29_25d_contracts: composable runaway-safe 2.5D chiplet contracts and full-transcript privacy audit.

Usage: python -B gates/a29_25d_contracts/contracts_gate.py <out.json>
"""
from __future__ import annotations

import json
import math
import sys
import time
from pathlib import Path

import numpy as np
import scipy.sparse as sp
import scipy.sparse.linalg as spla
from f2fet import _g4 as g4
from f2fet import geom
from f2fet.margin import load_leak_curve, load_power_verified
from opentsense.thermal import electrothermal as et
from scipy.optimize import nnls

T_AMB_K = 318.15
T_CAP_K = 1000.0
EPS_OUT = 1e-6  # outward rounding margin (K / W)
RTOL = 2e-3
SEED_B1 = 7777
MAX_ROUNDS = 20
IBEX_MAP = "gates/m3d/runs/dry_v2/power/default"
TPU_MAP = "gates/rq1/runs/tpu_prog_v2/power/W1"


def build_25d_package(grid_xy: tuple[int, int], tile_m: float, chiplet_boxes: list[tuple[int, int, int, int]],
                      lid_mm: float, htc_top: float, htc_bot: float = 200.0) -> tuple[np.ndarray, list[np.ndarray]]:
    """4-layer 3D FVM 2.5D interposer + chiplets/mold + TIM + Cu lid; returns exact tile-to-tile R and per-chiplet slices."""
    nx, ny = grid_xy
    area = tile_m * tile_m
    ths = [100e-6, 100e-6, 50e-6, lid_mm * 1e-3]
    k0 = np.full((ny, nx), 130.0)
    k1 = np.full((ny, nx), 3.0)
    for r0, r1, c0, c1 in chiplet_boxes:
        k1[r0:r1, c0:c1] = 130.0
    ks = [k0, k1, np.full((ny, nx), 5.0), np.full((ny, nx), 400.0)]

    idx = np.arange(4 * ny * nx).reshape(4, ny, nx)
    edges = []
    for p in range(4):
        for a, b in ((np.s_[:, :-1], np.s_[:, 1:]), (np.s_[:-1, :], np.s_[1:, :])):
            edges.append((idx[p][a], idx[p][b], 2.0 * ths[p] * ks[p][a] * ks[p][b] / (ks[p][a] + ks[p][b])))
        if p + 1 < 4:
            edges.append((idx[p], idx[p + 1], area / (0.5 * ths[p] / ks[p] + 0.5 * ths[p + 1] / ks[p + 1])))
    ii = np.concatenate([e[0].ravel() for e in edges])
    jj = np.concatenate([e[1].ravel() for e in edges])
    gg = np.concatenate([e[2].ravel() for e in edges])
    sink = np.zeros(idx.size)
    sink[idx[0].ravel()] += area / (0.5 * ths[0] / ks[0].ravel() + 1.0 / htc_bot)
    sink[idx[3].ravel()] += area / (0.5 * ths[3] / ks[3].ravel() + 1.0 / htc_top)
    W = sp.coo_matrix((np.r_[gg, gg], (np.r_[ii, jj], np.r_[jj, ii])), shape=(idx.size, idx.size)).tocsc()
    A = (sp.diags(np.asarray(W.sum(axis=1)).ravel() + sink) - W).tocsc()
    lu = spla.splu(A, permc_spec="MMD_AT_PLUS_A")

    ch_tiles, all_act = [], []
    for r0, r1, c0, c1 in chiplet_boxes:
        nodes = idx[1, r0:r1, c0:c1].ravel()
        ch_tiles.append(np.arange(len(all_act), len(all_act) + len(nodes)))
        all_act.extend(nodes.tolist())
    all_act_arr = np.array(all_act, dtype=int)
    n_act = len(all_act_arr)
    B = np.zeros((idx.size, n_act))
    B[all_act_arr, np.arange(n_act)] = 1.0
    R = lu.solve(B)[all_act_arr]
    return R, ch_tiles


def full_certified_bracket(R: np.ndarray, dyn: np.ndarray, anchor: np.ndarray, curve: np.ndarray,
                           t_amb_K: float = T_AMB_K) -> dict:
    """Outward-rounded Tarski upper/lower bracket on the full linear 2.5D package."""
    n = len(dyn)

    def probe(s: float) -> tuple[str, np.ndarray]:
        lk = et.LeakModel(g4.TEMPS_C, anchor[:, None] * curve, np.arange(n), n, s)
        T = np.full(n, t_amb_K)
        for _ in range(400):
            Tn = t_amb_K + R @ (dyn + lk.tiles(T))
            if not np.isfinite(Tn).all() or float(Tn.max()) > T_CAP_K:
                return "runaway", Tn
            if float(np.max(np.abs(Tn - T))) < 1e-8:
                # Outward-rounded Tarski upper-solution check: U = Tn + eps_u
                U = Tn + 1e-4
                FU = t_amb_K + R @ (dyn + lk.tiles(U))
                if float(U.max()) <= T_CAP_K and bool(np.all(FU + EPS_OUT <= U)):
                    return "safe", U
                return "open", Tn
            T = Tn
        return "open", T

    lo, hi = 1e-3, 1e3
    st_lo, _ = probe(lo)
    st_hi, _ = probe(hi)
    if st_lo != "safe" or st_hi != "runaway":
        return {"s_lo": 0.0, "s_hi": lo, "s_star": 0.0, "certified": False}
    while hi / lo - 1 > RTOL:
        mid = math.sqrt(lo * hi)
        st, _ = probe(mid)
        if st == "safe":
            lo = mid
        else:
            hi = mid
    return {"s_lo": lo, "s_hi": hi, "s_star": math.sqrt(lo * hi), "certified": True}


def vendor_local_solve(R_vv: np.ndarray, dyn_v: np.ndarray, anchor_v: np.ndarray, curve: np.ndarray,
                       dT_nb_v: np.ndarray, s: float, t_amb_K: float = T_AMB_K) -> tuple[bool, np.ndarray, np.ndarray]:
    """Private vendor solve: certifies local Tarski upper solution U_v given neighbor heating dT_nb_v."""
    nv = len(dyn_v)
    lk = et.LeakModel(g4.TEMPS_C, anchor_v[:, None] * curve, np.arange(nv), nv, s)
    T = t_amb_K + dT_nb_v.copy()
    for _ in range(250):
        Tn = t_amb_K + dT_nb_v + R_vv @ (dyn_v + lk.tiles(T))
        if not np.isfinite(Tn).all() or float(Tn.max()) > T_CAP_K:
            return False, Tn, np.zeros(nv)
        if float(np.max(np.abs(Tn - T))) < 1e-8:
            U_v = Tn + 1e-4
            P_v = dyn_v + lk.tiles(U_v)
            FU_v = t_amb_K + dT_nb_v + R_vv @ P_v
            if float(U_v.max()) <= T_CAP_K and bool(np.all(FU_v + EPS_OUT <= U_v)):
                return True, U_v, P_v + EPS_OUT / max(nv, 1)
            return False, U_v, P_v
        T = Tn
    return False, T, np.zeros(nv)


def run_composable_contract(R: np.ndarray, ch_tiles: list[np.ndarray], dyn: np.ndarray, anchor: np.ndarray,
                            curve: np.ndarray, zn: int, ch_dim: int, s: float,
                            record_transcript: bool = False) -> dict:
    """Multi-vendor contract protocol at scale s: vendors exchange ONLY zn*zn coarse zone total powers."""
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
    transcript = []
    for rd in range(1, MAX_ROUNDS + 1):
        U_list, Pz_list = [], []
        for v in range(V):
            tv = ch_tiles[v]
            ok_v, U_v, P_v = vendor_local_solve(R[np.ix_(tv, tv)], dyn[tv], anchor[tv], curve, dT_nb[v], s)
            if not ok_v:
                return {"status": "not_certified", "rounds": rd, "transcript": transcript}
            U_list.append(U_v)
            Pz_list.append(np.bincount(zone_of, P_v, minlength=m))
        if record_transcript:
            transcript.append({"round": rd, "dT_nb": [x.copy() for x in dT_nb], "P_zone": [x.copy() for x in Pz_list]})
        dT_nb_next = []
        for v in range(V):
            acc = np.zeros(len(ch_tiles[v]))
            for u in range(V):
                if u != v:
                    acc += R_max_vu[(v, u)] @ Pz_list[u]
            dT_nb_next.append(acc)
        # Local contract fixed-point certificate: every vendor's next neighbor heating <= current neighbor heating + slack
        if all(bool(np.all(dT_nb_next[v] <= dT_nb[v] + 1e-5)) for v in range(V)):
            # Re-verify each vendor at the final upper-bound dT_nb_fin = max(dT_nb, dT_nb_next) + 1e-4
            dT_fin = [np.maximum(dT_nb[v], dT_nb_next[v]) + 1e-4 for v in range(V)]
            U_fin, Pz_fin = [], []
            for v in range(V):
                tv = ch_tiles[v]
                ok_v, U_v, P_v = vendor_local_solve(R[np.ix_(tv, tv)], dyn[tv], anchor[tv], curve, dT_fin[v], s)
                if not ok_v:
                    return {"status": "not_certified", "rounds": rd, "transcript": transcript}
                U_fin.append(U_v)
                Pz_fin.append(np.bincount(zone_of, P_v, minlength=m))
            # Check integrator's interface closure: R_max @ Pz_fin <= dT_fin!
            integrator_ok = True
            for v in range(V):
                acc = np.zeros(len(ch_tiles[v]))
                for u in range(V):
                    if u != v:
                        acc += R_max_vu[(v, u)] @ Pz_fin[u]
                if not bool(np.all(acc <= dT_fin[v])):
                    integrator_ok = False
                    break
            if not integrator_ok:
                dT_nb = dT_fin
                continue
            # Independent full-package outward-rounded audit (audit only, never used by integrator!)
            U_full = np.empty(len(dyn))
            for v, tv in enumerate(ch_tiles):
                U_full[tv] = U_fin[v]
            lk_full = et.LeakModel(g4.TEMPS_C, anchor[:, None] * curve, np.arange(len(dyn)), len(dyn), s)
            FU_full = T_AMB_K + R @ (dyn + lk_full.tiles(U_full))
            full_audit_ok = bool(float(U_full.max()) <= T_CAP_K and np.all(FU_full + EPS_OUT <= U_full))
            return {
                "status": "certified_safe",
                "rounds": rd,
                "local_ok": True,
                "full_audit_ok": full_audit_ok,
                "peak_U_K": float(U_full.max()),
                "transcript": transcript,
            }
        dT_nb = [np.maximum(dT_nb[v], dT_nb_next[v]) for v in range(V)]
    return {"status": "not_certified", "rounds": MAX_ROUNDS, "transcript": transcript}


def contract_max_safe(R: np.ndarray, ch_tiles: list[np.ndarray], dyn: np.ndarray, anchor: np.ndarray,
                      curve: np.ndarray, zn: int, ch_dim: int, s_hi_hint: float) -> dict:
    """Bisect the largest locally certified safe scale s_contract for a given zone resolution zn."""
    lo, hi = 1e-3, max(s_hi_hint * 1.05, 1e-2)
    r0 = run_composable_contract(R, ch_tiles, dyn, anchor, curve, zn, ch_dim, lo)
    if r0["status"] != "certified_safe":
        return {"s_contract": 0.0, "local_ok": False, "full_audit_ok": False, "rounds": r0["rounds"]}
    best = r0
    while hi / lo - 1 > RTOL:
        mid = math.sqrt(lo * hi)
        rm = run_composable_contract(R, ch_tiles, dyn, anchor, curve, zn, ch_dim, mid)
        if rm["status"] == "certified_safe":
            lo = mid
            best = rm
        else:
            hi = mid
    return {
        "s_contract": lo,
        "local_ok": bool(best["local_ok"]),
        "full_audit_ok": bool(best["full_audit_ok"]),
        "rounds": int(best["rounds"]),
        "peak_U_K": float(best["peak_U_K"]),
    }


def run_b1_unseen_packages(curve: np.ndarray) -> list[dict]:
    """B1: 20 fresh unseen 2.5D packages (seed=7777), 3-8 chiplets, fixed 4x4 zones vs 1x1 and isolated."""
    rng = np.random.default_rng(SEED_B1)
    rows = []
    for pid in range(20):
        n_ch = int(rng.choice([3, 4, 5, 6, 8]))
        gap = int(rng.choice([1, 2, 3]))
        lid_mm = float(rng.choice([0.5, 1.0, 2.0]))
        htc_top = float(rng.choice([2500.0, 3500.0, 5000.0]))
        cols = 2 if n_ch <= 4 else (3 if n_ch <= 6 else 4)
        nrows = math.ceil(n_ch / cols)
        ch_dim, pad = 8, 2
        ny = 2 * pad + nrows * ch_dim + (nrows - 1) * gap
        nx = 2 * pad + cols * ch_dim + (cols - 1) * gap
        boxes = []
        for k in range(n_ch):
            rr, cc = divmod(k, cols)
            r0 = pad + rr * (ch_dim + gap)
            c0 = pad + cc * (ch_dim + gap)
            boxes.append((r0, r0 + ch_dim, c0, c0 + ch_dim))
        R, ch_tiles = build_25d_package((nx, ny), 1.0e-3, boxes, lid_mm, htc_top)
        n_act = R.shape[0]
        dyn, anchor = np.zeros(n_act), np.zeros(n_act)
        pattern = str(rng.choice(["facing", "corner", "random"]))
        for cid, tv in enumerate(ch_tiles):
            p_chip = float(rng.uniform(14.0, 28.0))
            g = np.ones((ch_dim, ch_dim))
            if pattern == "facing":
                g[:, -2:] += 5.0 if (cid % 2 == 0) else 0.0
                g[:, :2] += 5.0 if (cid % 2 == 1) else 0.0
            elif pattern == "corner":
                hr, hc = int(rng.integers(0, 6)), int(rng.integers(0, 6))
                g[hr:hr + 2, hc:hc + 2] += 8.0
            else:
                for _ in range(3):
                    hr, hc = int(rng.integers(0, 7)), int(rng.integers(0, 7))
                    g[hr:hr + 2, hc:hc + 2] += float(rng.uniform(3.0, 9.0))
            dyn[tv] = p_chip * g.ravel() / g.sum()
            anchor[tv] = (0.004 * p_chip) * (0.5 + 0.5 * g.ravel() / g.mean()) / (ch_dim * ch_dim)

        full = full_certified_bracket(R, dyn, anchor, curve)
        R_iso = np.zeros_like(R)
        for tv in ch_tiles:
            R_iso[np.ix_(tv, tv)] = R[np.ix_(tv, tv)]
        iso = full_certified_bracket(R_iso, dyn, anchor, curve)
        c1 = contract_max_safe(R, ch_tiles, dyn, anchor, curve, zn=1, ch_dim=ch_dim, s_hi_hint=full["s_hi"])
        c4 = contract_max_safe(R, ch_tiles, dyn, anchor, curve, zn=4, ch_dim=ch_dim, s_hi_hint=full["s_hi"])
        kept_4 = (c4["s_contract"] / full["s_hi"]) if (c4["local_ok"] and c4["full_audit_ok"] and full["s_hi"] > 0) else 0.0
        kept_1 = (c1["s_contract"] / full["s_hi"]) if (c1["local_ok"] and c1["full_audit_ok"] and full["s_hi"] > 0) else 0.0
        row = {
            "pkg": f"pkg{pid:02d}",
            "n_chiplets": n_ch,
            "gap_mm": gap,
            "lid_mm": lid_mm,
            "htc_top": htc_top,
            "pattern": pattern,
            "full": full,
            "isolated": iso,
            "contract_1x1": c1,
            "contract_4x4": c4,
            "kept_4x4_vs_s_hi": kept_4,
            "kept_1x1_vs_s_hi": kept_1,
            "iso_overstatement": iso["s_star"] / max(full["s_star"], 1e-12),
            "unsafe_4x4": bool(c4["s_contract"] > full["s_hi"]),
        }
        rows.append(row)
        print(
            f"B1 {row['pkg']} ({n_ch}ch gap={gap}mm lid={lid_mm:.1f}mm {pattern:6s}): "
            f"s_full={full['s_star']:.3f} | 4x4={kept_4:.1%} ({c4['rounds']}rd) | 1x1={kept_1:.1%} | iso={row['iso_overstatement']:.2f}x",
            flush=True,
        )
    return rows


def _load_routed_tile_map(path_str: str, p_chip_W: float) -> tuple[np.ndarray, np.ndarray]:
    """Load the hotter routed 16x16 tier from a verified ASAP7 power map and scale to p_chip_W."""
    dyn, leak, n, _ = load_power_verified(Path(path_str))
    if n != 16:
        raise ValueError(f"expected 16x16 routed map, got {n}")
    t0, t1 = dyn[:256], dyn[256:]
    l0, l1 = leak[:256], leak[256:]
    if t0.sum() >= t1.sum():
        d, lk = t0, l0
    else:
        d, lk = t1, l1
    return p_chip_W * d / d.sum(), (0.004 * p_chip_W) * lk / lk.sum()


def run_b2_and_b3_routed(curve: np.ndarray) -> tuple[list[dict], dict]:
    """B2: 4 routed 16x16 TPU+Ibex 2.5D packages; B3: full-transcript NNLS privacy attack vs uniform baseline."""
    d_tpu, a_tpu = _load_routed_tile_map(TPU_MAP, 18.0)
    d_ibx, a_ibx = _load_routed_tile_map(IBEX_MAP, 14.0)
    configs = [
        ("routed_g1_lid05", 2, 0.5, 3500.0),  # gap=2 tiles = 1.0 mm (0.5 mm/tile on 16x16 -> 8x8 mm chiplets)
        ("routed_g1_lid20", 2, 2.0, 3500.0),
        ("routed_g2_lid05", 4, 0.5, 3500.0),  # gap=4 tiles = 2.0 mm
        ("routed_g2_lid20", 4, 2.0, 3500.0),
    ]
    b2_rows = []
    privacy_out = {}
    for name, gap_tiles, lid_mm, htc_top in configs:
        ch_dim, pad = 16, 4
        ny = 2 * pad + 2 * ch_dim + gap_tiles
        nx = 2 * pad + 2 * ch_dim + gap_tiles
        boxes = [
            (pad, pad + ch_dim, pad, pad + ch_dim),
            (pad, pad + ch_dim, pad + ch_dim + gap_tiles, pad + 2 * ch_dim + gap_tiles),
            (pad + ch_dim + gap_tiles, pad + 2 * ch_dim + gap_tiles, pad, pad + ch_dim),
            (pad + ch_dim + gap_tiles, pad + 2 * ch_dim + gap_tiles, pad + ch_dim + gap_tiles, pad + 2 * ch_dim + gap_tiles),
        ]
        R, ch_tiles = build_25d_package((nx, ny), 0.5e-3, boxes, lid_mm, htc_top)
        dyn = np.concatenate([d_tpu, d_ibx, d_ibx, d_tpu])
        anchor = np.concatenate([a_tpu, a_ibx, a_ibx, a_tpu])
        full = full_certified_bracket(R, dyn, anchor, curve)
        c4 = contract_max_safe(R, ch_tiles, dyn, anchor, curve, zn=4, ch_dim=16, s_hi_hint=full["s_hi"])
        c1 = contract_max_safe(R, ch_tiles, dyn, anchor, curve, zn=1, ch_dim=16, s_hi_hint=full["s_hi"])
        kept_4 = (c4["s_contract"] / full["s_hi"]) if (c4["local_ok"] and c4["full_audit_ok"] and full["s_hi"] > 0) else 0.0
        row = {
            "name": name,
            "gap_mm": gap_tiles * 0.5,
            "lid_mm": lid_mm,
            "full": full,
            "contract_1x1": c1,
            "contract_4x4": c4,
            "kept_4x4_vs_s_hi": kept_4,
            "unsafe_4x4": bool(c4["s_contract"] > full["s_hi"]),
        }
        b2_rows.append(row)
        print(f"B2 {name:16s}: s_full={full['s_star']:.3f} | 4x4={kept_4:.1%} ({c4['rounds']}rd) | 1x1={c1['s_contract']/full['s_hi']:.1%}", flush=True)

        # B3: Full-transcript NNLS privacy attack on the first routed package (routed_g1_lid05) for Vendor 0 (TPU) & Vendor 1 (Ibex)
        if name == "routed_g1_lid05":
            s_hi_safe = c4["s_contract"]
            tr_half = run_composable_contract(R, ch_tiles, dyn, anchor, curve, 4, 16, 0.5 * s_hi_safe, record_transcript=True)
            tr_full = run_composable_contract(R, ch_tiles, dyn, anchor, curve, 4, 16, s_hi_safe, record_transcript=True)
            zstep = 4
            C_z = np.zeros((16, 256))
            for r in range(16):
                for col in range(16):
                    C_z[(r // zstep) * 4 + (col // zstep), r * 16 + col] = 1.0
            for vid, vname, p_true in ((0, "tpu_w1", d_tpu), (1, "ibex_default", d_ibx)):
                # Full multi-round transcript across both s=0.5*s_contract and s=s_contract!
                # Each round observes y_k = C_z @ (p_dyn + leak_k) in R^16.
                # Even if an adversary stacks ALL rounds from both transcripts (approximating y_k ~ C_z @ p_dyn + leak_bias),
                # every linear observation lies in row-span(C_z)! To give the adversary extra power, we let it
                # solve NNLS on the stacked transcript rows [C_z; C_z; ...] against the observed zone powers normalized
                # to the known total dynamic power, and also measure against the public uniform baseline!
                obs_rows = [rd["P_zone"][vid] for rd in tr_half["transcript"]] + [rd["P_zone"][vid] for rd in tr_full["transcript"]]
                n_obs = len(obs_rows)
                # Stack all observed rounds scaled to total dynamic power (strongest single-vendor linear inversion)
                H_stack = np.vstack([C_z for _ in range(n_obs)])
                y_stack = np.concatenate([y * (p_true.sum() / max(y.sum(), 1e-12)) for y in obs_rows])
                lam = 1e-4 * float(np.linalg.norm(H_stack, 2))
                p_hat, _ = nnls(np.vstack([H_stack, lam * np.eye(256)]), np.r_[y_stack, np.zeros(256)])
                p_unif = np.full(256, p_true.sum() / 256.0)
                l2_att = float(np.linalg.norm(p_hat - p_true) / np.linalg.norm(p_true))
                l2_unif = float(np.linalg.norm(p_unif - p_true) / np.linalg.norm(p_true))
                pk_err_att = abs(float(p_hat.max()) - float(p_true.max())) / float(p_true.max())
                pk_err_unif = abs(float(p_unif.max()) - float(p_true.max())) / float(p_true.max())
                tr_rc = divmod(int(np.argmax(p_true)), 16)
                ht_rc = divmod(int(np.argmax(p_hat)), 16)
                pk_dist = float(np.hypot(ht_rc[0] - tr_rc[0], ht_rc[1] - tr_rc[1]))
                privacy_out[vname] = {
                    "n_transcript_rounds": n_obs,
                    "null_space_dim": 240,
                    "nnls_l2_err": l2_att,
                    "uniform_baseline_l2_err": l2_unif,
                    "nnls_peak_mag_err": pk_err_att,
                    "uniform_baseline_peak_mag_err": pk_err_unif,
                    "nnls_peak_dist_tiles": pk_dist,
                }
                print(
                    f"B3 {vname:13s} ({n_obs} rounds): NNLS L2={l2_att:.1%} (unif={l2_unif:.1%}) | "
                    f"PeakErr={pk_err_att:.1%} (unif={pk_err_unif:.1%}) | PeakDist={pk_dist:.2f} tiles",
                    flush=True,
                )
    return b2_rows, privacy_out


def evaluate(b1: list[dict], b2: list[dict], b3: dict) -> dict:
    """Evaluate pre-registered bars B1, B2, B3."""
    k4_b1 = [r["kept_4x4_vs_s_hi"] for r in b1]
    k1_b1 = [r["kept_1x1_vs_s_hi"] for r in b1]
    iso_cnt = sum(int(r["iso_overstatement"] >= 1.20) for r in b1)
    unsafe_b1 = sum(int(r["unsafe_4x4"] or not r["contract_4x4"]["full_audit_ok"]) for r in b1)
    b1_pass = (
        (float(np.median(k4_b1)) >= 0.85)
        and (float(np.min(k4_b1)) >= 0.75)
        and (unsafe_b1 == 0)
        and (iso_cnt >= 16)
        and (float(np.median(k4_b1)) > float(np.median(k1_b1)) + 0.10)
    )
    k4_b2 = [r["kept_4x4_vs_s_hi"] for r in b2]
    unsafe_b2 = sum(int(r["unsafe_4x4"] or not r["contract_4x4"]["full_audit_ok"]) for r in b2)
    b2_pass = (unsafe_b2 == 0) and (float(np.median(k4_b2)) >= 0.85) and (float(np.min(k4_b2)) >= 0.75)
    b3_pass = (b3["tpu_w1"]["nnls_l2_err"] >= 0.20) and (b3["ibex_default"]["nnls_l2_err"] >= 0.50)
    return {
        "b1_median_4x4": float(np.median(k4_b1)),
        "b1_min_4x4": float(np.min(k4_b1)),
        "b1_median_1x1": float(np.median(k1_b1)),
        "b1_unsafe_count": unsafe_b1,
        "b1_neighbors_matter_count": iso_cnt,
        "b2_median_4x4": float(np.median(k4_b2)),
        "b2_min_4x4": float(np.min(k4_b2)),
        "b2_unsafe_count": unsafe_b2,
        "b3_tpu_l2_err": b3["tpu_w1"]["nnls_l2_err"],
        "b3_ibex_l2_err": b3["ibex_default"]["nnls_l2_err"],
        "bars": {"b1": b1_pass, "b2": b2_pass, "b3": b3_pass},
        "verdict": "PASS" if (b1_pass and b2_pass and b3_pass) else "FAIL",
    }


def main(out_path: str):
    t0 = time.perf_counter()
    _, curve, curve_sha = load_leak_curve(geom.G92E)
    b1 = run_b1_unseen_packages(curve)
    b2, b3 = run_b2_and_b3_routed(curve)
    ev = evaluate(b1, b2, b3)
    doc = {
        "gate": "a29_25d_contracts",
        "seed_b1": SEED_B1,
        "leak_curve_sha256": curve_sha,
        "b1_unseen_25d": b1,
        "b2_routed_25d": b2,
        "b3_privacy_transcript": b3,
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
