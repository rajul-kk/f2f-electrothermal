"""Extended certified electrothermal margins: reliability vs runaway, local hotspots, coupled Vdd, correlated PVT, 3D transient bursts.

Reuses the exact monotone Tarski bracket (`_g4._certified_bracket`), left-Perron boundary (`_g4b.boundary`), and full
3D finite-volume RC network (`f2fet.network.Network` + `stack.materials[*].cv`).
Usage: import f2fet.margins_ext as mext
"""
from __future__ import annotations

import math

import numpy as np
import scipy.sparse as sp
from opentsense.thermal import electrothermal as et
from opentsense.thermal import runaway

from . import _g4 as g4
from . import _g4b as dp
from . import network as nw

T_SPEC_105 = 378.15
T_SPEC_125 = 398.15
T_CAP_RUN = dp.T_CAP
V_MIN_ASAP7 = 0.63  # lowest characterized ASAP7 Liberty voltage (SS corner)
V_MAX_ASAP7 = 0.77  # highest characterized ASAP7 Liberty voltage (FF corner)


def _mk_leak(anchor: np.ndarray, curve: np.ndarray):
    n = len(anchor)
    tile = np.arange(n)
    base = anchor[:, None] * curve[None, :]
    return lambda s, mult=None: et.LeakModel(g4.TEMPS_C, base if mult is None else base * mult[:, None], tile, n, s)


def _bracket_tcap(r_op, dyn, mk, t_amb: float, t_cap: float, lo: float = 1e-3, hi: float = 1e6, rtol: float = 1e-3):
    """Certified monotone Tarski bracket for max_i T_eq,i(s) <= t_cap (spec crossing when t_cap < T_CAP_RUN)."""
    t_dyn = t_amb + r_op @ dyn
    if float(np.max(t_dyn)) > t_cap:
        return {"s_lo": 0.0, "s_hi": 0.0, "s_star": 0.0, "certified": True, "violated_by_dyn": True}
    o_lo = runaway.classify(r_op, dyn, mk(lo), t_amb, max_it=4000, T_cap=t_cap)
    if o_lo.status != "converged" or float(np.max(o_lo.T)) > t_cap:
        lo = 1e-6
        o_lo = runaway.classify(r_op, dyn, mk(lo), t_amb, max_it=4000, T_cap=t_cap)
        if o_lo.status != "converged" or float(np.max(o_lo.T)) > t_cap:
            cert_fail = bool(o_lo.status == "runaway" and o_lo.picard_it > 0)
            return {"s_lo": 0.0, "s_hi": lo, "s_star": 0.0, "certified": cert_fail, "violated_by_dyn": False}
    try:
        b = g4._certified_bracket(r_op, dyn, mk, t_amb, lo=lo, hi=hi, rtol=rtol, max_it=4000, t_cap=t_cap)
    except RuntimeError:
        b = g4._certified_bracket(r_op, dyn, mk, t_amb, lo=lo, hi=hi * 1.13, rtol=rtol, max_it=4000, t_cap=t_cap)
    return {
        "s_lo": float(b["s_lo"]),
        "s_hi": float(b["s_hi"]),
        "s_star": float(math.sqrt(b["s_lo"] * b["s_hi"])),
        "certified": bool(dp.certified(b)),
        "violated_by_dyn": False,
    }


def reliability_vs_runaway(
    r_op,
    dyn: np.ndarray,
    anchor: np.ndarray,
    curve: np.ndarray,
    t_amb: float,
    t_specs: tuple[float, ...] = (T_SPEC_105, T_SPEC_125),
    rtol: float = 1e-3,
) -> dict:
    """Compare certified spec-crossing margin s*_rel(T_spec) against bifurcation runaway margin s*_run."""
    mk = _mk_leak(anchor, curve)
    nom = runaway.classify(r_op, dyn, mk(1.0), t_amb, max_it=4000, T_cap=T_CAP_RUN)
    nom_ok = bool(nom.status == "converged")
    t_nom_max = float(np.max(nom.T)) if nom_ok else None
    run = _bracket_tcap(r_op, dyn, mk, t_amb, T_CAP_RUN, rtol=rtol)
    specs = {}
    for ts in t_specs:
        rel = _bracket_tcap(r_op, dyn, mk, t_amb, ts, rtol=rtol)
        ratio = round(float(run["s_star"] / rel["s_star"]), 4) if rel["s_star"] > 0 else None
        specs[f"{ts - 273.15:g}C"] = {**rel, "run_over_rel": ratio}
    return {
        "t_amb_K": float(t_amb),
        "t_nom_max_K": None if t_nom_max is None else round(t_nom_max, 3),
        "nom_converged": nom_ok,
        "runaway": run,
        "reliability": specs,
    }


def local_hotspot_margin(
    r_op,
    dyn: np.ndarray,
    anchor: np.ndarray,
    curve: np.ndarray,
    t_amb: float,
    n_tiers: int,
    grid_n: int = 16,
    patch_sizes: tuple[int, ...] = (1, 2, 4),
    rtol: float = 1e-3,
) -> dict:
    """Certified local patch leakage tolerance when only the hottest k x k patch scales (other tiles held at s=1)."""
    mk = _mk_leak(anchor, curve)
    glob = _bracket_tcap(r_op, dyn, mk, t_amb, T_CAP_RUN, rtol=rtol)
    nom = runaway.classify(r_op, dyn, mk(1.0), t_amb, max_it=4000, T_cap=T_CAP_RUN)
    if nom.status != "converged":
        return {"global": glob, "nom_safe": False, "patches": {}}
    hot_idx = int(np.argmax(nom.T))
    tier_sz = grid_n * grid_n
    t_hot = hot_idx // tier_sz
    rem = hot_idx % tier_sz
    r0, c0 = rem // grid_n, rem % grid_n

    n = len(dyn)
    patches = {}
    for k in patch_sizes:
        r_lo = max(0, min(grid_n - k, r0 - k // 2))
        c_lo = max(0, min(grid_n - k, c0 - k // 2))
        mask = np.zeros(n, dtype=bool)
        for dr in range(k):
            for dc in range(k):
                mask[t_hot * tier_sz + (r_lo + dr) * grid_n + (c_lo + dc)] = True

        def mk_loc(s, m=mask):
            return mk(1.0, mult=np.where(m, s, 1.0))

        b = _bracket_tcap(r_op, dyn, mk_loc, t_amb, T_CAP_RUN, lo=1.0, hi=1e6, rtol=rtol)
        patches[f"{k}x{k}"] = {
            **b,
            "patch_tiles": int(mask.sum()),
            "tier": int(t_hot),
            "loc_over_global": round(float(b["s_star"] / glob["s_star"]), 4) if glob["s_star"] > 0 else None,
        }
    return {"global": glob, "nom_safe": True, "hot_tile": hot_idx, "hot_tier": int(t_hot), "patches": patches}


def voltage_margin(
    r_op,
    dyn: np.ndarray,
    anchor: np.ndarray,
    curve: np.ndarray,
    t_amb: float,
    v_nom: float = 0.70,
    kappa: float = 0.4,
    p_exp: float = 2.0,
    t_spec: float = T_SPEC_105,
    v_min_V: float = V_MIN_ASAP7,
    rtol: float = 1e-3,
) -> dict:
    """Certified critical voltage scale v* = V / V_nom under P_dyn(v) = v^p_exp P_dyn and L(v) = 10^(kappa*V_nom*(v-1)) L.

    Only reports reliability_105C when v_crit >= v_min_V (0.63 V ASAP7 SS floor); below that returns None.
    """
    mk = _mk_leak(anchor, curve)
    v_lo_floor = v_min_V / v_nom

    def _bracket_v(t_cap: float, enforce_vmin: bool) -> dict:
        def _is_safe(v: float) -> tuple[bool, bool]:
            p_v = (v ** p_exp) * dyn
            l_scale = 10.0 ** (kappa * v_nom * (v - 1.0))
            lk = mk(l_scale)
            o = runaway.classify(r_op, p_v, lk, t_amb, max_it=4000, T_cap=t_cap)
            if o.status == "converged" and float(np.max(o.T)) <= t_cap:
                _, D = et.rho(r_op, lk, o.T)
                try:
                    d = np.linalg.solve(np.eye(len(dyn)) - r_op * D[None, :], np.ones(len(dyn)))
                    if np.all(d > 0):
                        d = d / float(np.max(d))
                        for delta in (1e-6, 1e-5, 1e-4, 1e-3, 1e-2):
                            u = o.T + delta * d
                            if float(np.max(u)) > t_cap:
                                continue
                            fu = t_amb + r_op @ (p_v + lk.tiles(u))
                            slack = 64.0 * np.finfo(float).eps * (np.abs(fu) + 1.0)
                            if np.all(fu + slack <= u):
                                return True, False
                except np.linalg.LinAlgError:
                    pass
            if o.status == "runaway" or (o.status == "converged" and float(np.max(o.T)) > t_cap):
                return False, True
            return False, False

        lo = v_lo_floor if enforce_vmin else 0.5
        hi = 4.0
        ok_lo, cert_lo_fail = _is_safe(lo)
        if not ok_lo:
            return {
                "v_lo": None, "v_hi": None, "v_star": None, "v_crit_V": None,
                "below_v_min": True, "above_v_max": False, "v_min_V": float(v_min_V),
                "certified": bool(cert_lo_fail),
            }
        while _is_safe(hi)[0] and hi < 20.0:
            hi *= 1.5
        if _is_safe(hi)[0]:
            return {
                "v_lo": hi, "v_hi": hi, "v_star": hi, "v_crit_V": v_nom * hi,
                "below_v_min": False, "above_v_max": bool(v_nom * hi > V_MAX_ASAP7), "certified": False,
            }
        while hi / lo - 1.0 > rtol:
            mid = math.sqrt(lo * hi)
            if _is_safe(mid)[0]:
                lo = mid
            else:
                hi = mid
        _, cert_hi = _is_safe(hi)
        v_star = float(math.sqrt(lo * hi))
        v_crit = float(v_nom * v_star)
        return {
            "v_lo": float(lo), "v_hi": float(hi), "v_star": v_star, "v_crit_V": v_crit,
            "below_v_min": False, "above_v_max": bool(v_crit > V_MAX_ASAP7),
            "certified": bool(_is_safe(lo)[0] and cert_hi),
        }

    return {
        "v_nom_V": float(v_nom),
        "p_exp": float(p_exp),
        "kappa_dec_per_V": float(kappa),
        "runaway": _bracket_v(T_CAP_RUN, enforce_vmin=False),
        "reliability_105C": _bracket_v(t_spec, enforce_vmin=True),
    }


def _tier_corr_cholesky(grid_n: int, corr_len_frac: float) -> np.ndarray | None:
    """Cholesky factor L of the (grid_n^2 x grid_n^2) exponential spatial correlation matrix on one tier."""
    m = grid_n * grid_n
    if corr_len_frac <= 0.0:
        return np.eye(m)
    if not math.isfinite(corr_len_frac):
        return None
    coords = np.stack(np.meshgrid(np.arange(grid_n), np.arange(grid_n), indexing="ij"), axis=-1).reshape(m, 2) / grid_n
    dist = np.linalg.norm(coords[:, None, :] - coords[None, :, :], axis=-1)
    cov = np.exp(-dist / corr_len_frac) + 1e-10 * np.eye(m)
    return np.linalg.cholesky(cov)


def correlated_pvt_variance(
    r_op,
    dyn: np.ndarray,
    anchor: np.ndarray,
    curve: np.ndarray,
    t_amb: float,
    n_tiers: int,
    grid_n: int = 16,
    sigma_ln: float = 0.35,
    corr_lens_frac: tuple[float, ...] = (0.0, 0.25, 1.0, float("inf")),
    cross_tier_rhos: tuple[float, ...] = (0.0, 0.5, 1.0),
    n_mc: int = 0,
    seed: int = 42,
    rtol: float = 5e-3,
) -> dict:
    """Closed-form Perron variance Var(ln s*) = w^T Sigma w across (lc, rho_tier), optionally validated by Tarski MC.

    For equicorrelated cross-tier correlation rho_tier in [0, 1] and within-tier Cholesky L_c:
      w^T Sigma w = sigma_ln^2 * [(1 - rho_tier) * sum_t ||L_c^T w_t||^2 + rho_tier * ||L_c^T sum_t w_t||^2].
    Deterministic eta_pred = pred_sigma_ln_s / sigma_ln is always reported (never noisy MC eta).
    """
    mk = _mk_leak(anchor, curve)
    b0, _, _, z, _, L0 = dp.boundary(r_op, dyn, mk, t_amb)
    s0 = float(math.sqrt(b0["s_lo"] * b0["s_hi"]))
    w_raw = z * L0
    w = w_raw / float(w_raw.sum())
    tier_sz = grid_n * grid_n
    w_tiers = [w[t * tier_sz:(t + 1) * tier_sz] for t in range(n_tiers)]
    w_sum_tiers = np.sum(w_tiers, axis=0)
    rng = np.random.default_rng(seed)

    regimes = {}
    for lc in corr_lens_frac:
        label = "uncorrelated" if lc == 0.0 else ("global" if not math.isfinite(lc) else f"lc_{lc:g}L")
        L_chol = _tier_corr_cholesky(grid_n, lc)

        if not math.isfinite(lc):
            # Within-tier correlation = 1; cross-tier correlation = rho_tier
            w_t_tot = np.array([float(wt.sum()) for wt in w_tiers])
            ind_var = float(np.sum(w_t_tot ** 2))
            full_var = float(np.sum(w_t_tot) ** 2)  # = 1.0
        else:
            ind_var = float(sum(float(np.dot(L_chol.T @ wt, L_chol.T @ wt)) for wt in w_tiers))
            v_all = L_chol.T @ w_sum_tiers
            full_var = float(np.dot(v_all, v_all))

        by_rho = {}
        for rho_t in cross_tier_rhos:
            pred_sigma = float(sigma_ln * math.sqrt((1.0 - rho_t) * ind_var + rho_t * full_var))
            by_rho[f"rho_{rho_t:g}"] = {
                "pred_sigma_ln_s": round(pred_sigma, 5),
                "eta_pred": round(pred_sigma / sigma_ln, 4),
            }

        entry = {
            "corr_len_frac": None if not math.isfinite(lc) else float(lc),
            "by_cross_tier_rho": by_rho,
            "pred_sigma_ln_s_rho0": by_rho["rho_0"]["pred_sigma_ln_s"],
            "eta_pred_rho0": by_rho["rho_0"]["eta_pred"],
        }

        # Optional certified Tarski Monte Carlo check at rho_tier = 0 (finite lc) or rho_tier = 1 (global exact check)
        if n_mc > 0 and math.isfinite(lc):
            s_draws = np.empty(n_mc)
            cert_all = True
            for k in range(n_mc):
                g = np.empty(len(dyn))
                for t in range(n_tiers):
                    g[t * tier_sz:(t + 1) * tier_sz] = sigma_ln * (L_chol @ rng.standard_normal(tier_sz))
                mult = np.exp(g)
                bk = _bracket_tcap(r_op, dyn, lambda s, m=mult: mk(s, mult=m), t_amb, T_CAP_RUN,
                                   lo=max(1e-4, s0 * 0.1), hi=max(10.0, s0 * 10.0), rtol=rtol)
                s_draws[k] = bk["s_star"]
                cert_all = cert_all and bk["certified"]
            emp_sigma = float(np.std(np.log(s_draws), ddof=1))
            pred0 = by_rho["rho_0"]["pred_sigma_ln_s"]
            entry["mc_rho0"] = {
                "n_mc": int(n_mc),
                "emp_sigma_ln_s": round(emp_sigma, 5),
                "rel_err_sigma": round(abs(emp_sigma - pred0) / max(pred0, 1e-12), 4),
                "s_p05": round(float(np.quantile(s_draws, 0.05)), 4),
                "s_median": round(float(np.median(s_draws)), 4),
                "s_p95": round(float(np.quantile(s_draws, 0.95)), 4),
                "p_runaway_nom": round(float(np.mean(s_draws < 1.0)), 4),
                "all_certified": bool(cert_all),
            }
        regimes[label] = entry

    return {
        "s0_nominal": round(s0, 5),
        "sigma_ln_L": float(sigma_ln),
        "n_mc": int(n_mc),
        "w_ipr_effective_tiles": round(float(1.0 / np.sum(w ** 2)), 2),
        "regimes": regimes,
    }


def full_node_transient_burst(
    stack,
    tile_indices: np.ndarray,
    dyn: np.ndarray,
    anchor: np.ndarray,
    curve: np.ndarray,
    t_amb: float,
    overload_factors: tuple[float, ...] = (1.5, 2.0, 3.0),
    t_spec: float = T_SPEC_105,
    t_cap: float = T_SPEC_125,
) -> dict:
    """Full-node 3D transient RC burst integration including Si, BEOL, bond, TIM, and Cu lid thermal capacitances.

    Eliminates zero-capacitance lateral interface nodes exactly, starts strictly from a converged steady-state
    below t_spec, and integrates C dT/dt + A (T - T_amb) = P_ov + L(T) with multi-decade Backward-Euler + predictor-corrector.
    """
    net = nw.Network(stack)
    ny, nx = net.ny, net.nx
    n_grid = int(net.sink_nodes[-1]) + 1
    A_full = net.matrix().tocsr()
    mid = A_full[n_grid:, n_grid:].diagonal()
    up = A_full[:n_grid, n_grid:]
    A = (A_full[:n_grid, :n_grid] - up @ sp.diags(1.0 / mid) @ up.T).tocsc()

    # Exact per-node volumetric heat capacity C_node = cv * cx * cy * th across all planes (Si, BEOL, bond, TIM, lid)
    cx, cy = (s * 1e-6 / n for s, n in zip(stack.size_um, stack.grid))
    planes = list(stack.sublayers())
    c_planes = []
    for layer, _, th_um in planes:
        m_map = stack.material_map(layer)
        cv_map = np.vectorize(lambda m: float(stack.materials[m].cv))(m_map)
        c_planes.append((cv_map * (cx * cy * th_um * 1e-6)).ravel())
    c_planes.append(np.full(ny * nx, 3450000.0 * cx * cy * nw.SINK_FILM_M))  # 1 nm sink film
    C_node = np.concatenate(c_planes)

    # A20: mirror symmetry block-diagonalizes both A and C_node into 4 exact 1/4th-size parity sectors
    idx = np.arange(n_grid).reshape(-1, ny, nx)
    quarter = idx[:, :ny // 2, :nx // 2]
    cols = np.arange(quarter.size)
    Ps, A_sec, C_sec = [], [], []
    for sy in (1, -1):
        for sx in (1, -1):
            images = ((idx, 1), (idx[:, ::-1, :], sy), (idx[:, :, ::-1], sx), (idx[:, ::-1, ::-1], sy * sx))
            P = sp.csr_matrix(
                (np.repeat([0.5 * s for _, s in images], quarter.size),
                 (np.concatenate([m[:, :ny // 2, :nx // 2].ravel() for m, _ in images]), np.tile(cols, 4))),
                shape=(n_grid, quarter.size),
            )
            Ps.append(P)
            A_sec.append((P.T @ A @ P).tocsc())
            C_sec.append((P.T @ sp.diags(C_node) @ P).diagonal())

    def _solve_sectors(lus, rhs_full):
        return sum(P @ lu.solve(P.T @ rhs_full) for P, lu in zip(Ps, lus))

    mk = _mk_leak(anchor, curve)
    # L88: use network.factor (MMD_AT_PLUS_A) for 2.4x less LU fill and 2.3x faster factorization
    lus_ss = [nw.factor(As) for As in A_sec]

    # Exact steady-state nominal fixed point on the full 3D network
    T_nom = np.full(n_grid, float(t_amb))
    for _ in range(200):
        rhs = np.zeros(n_grid)
        rhs[tile_indices] = dyn + mk(1.0).tiles(T_nom[tile_indices])
        T_next = t_amb + _solve_sectors(lus_ss, rhs)
        if float(np.max(np.abs(T_next - T_nom))) < 1e-7:
            T_nom = T_next
            break
        T_nom = T_next
    else:
        return {"nom_converged": False, "t_init_max_K": None, "bursts": {}}

    t_init_max = float(np.max(T_nom[tile_indices]))
    if t_init_max >= t_spec:
        return {"nom_converged": True, "already_above_spec": True, "t_init_max_K": round(t_init_max, 3), "bursts": {}}

    # Multi-decade Backward-Euler schedule spanning 10 us to 917 ms (5 exact 4-sector quarter LUs)
    schedule = [
        (1e-5, 15),     # 0 -> 0.15 ms
        (1e-4, 15),     # 0.15 -> 1.65 ms
        (1e-3, 15),     # 1.65 -> 16.65 ms
        (1e-2, 15),     # 16.65 -> 166.65 ms
        (5e-2, 15),     # 166.65 -> 916.65 ms
    ]
    factors = [
        (dt, n_steps, [nw.factor((sp.diags(Cs / dt) + As).tocsc()) for Cs, As in zip(C_sec, A_sec)])
        for dt, n_steps in schedule
    ]

    bursts = {}
    for ov in overload_factors:
        T = T_nom.copy()
        lk = mk(ov)
        p_ov = ov * dyn
        t_cur = 0.0
        t_hit_spec = None
        t_hit_cap = None
        prev_max = t_init_max

        for dt, n_steps, lus in factors:
            c_dt = C_node / dt
            for _ in range(n_steps):
                # 2-step predictor-corrector for nonlinear leakage at T_{k+1}
                T_pred = T
                for _it in range(2):
                    rhs = c_dt * (T - t_amb)
                    rhs[tile_indices] += p_ov + lk.tiles(np.minimum(T_pred[tile_indices], t_cap + 50.0))
                    T_pred = t_amb + _solve_sectors(lus, rhs)
                T = T_pred
                t_cur += dt
                cur_max = float(np.max(T[tile_indices]))
                if t_hit_spec is None and cur_max >= t_spec:
                    frac = (t_spec - prev_max) / max(cur_max - prev_max, 1e-12)
                    t_hit_spec = (t_cur - dt + frac * dt) * 1e3
                if t_hit_cap is None and cur_max >= t_cap:
                    frac = (t_cap - prev_max) / max(cur_max - prev_max, 1e-12)
                    t_hit_cap = (t_cur - dt + frac * dt) * 1e3
                prev_max = cur_max
                if t_hit_cap is not None:
                    break
            if t_hit_cap is not None:
                break

        bursts[f"{ov:g}x"] = {
            "t_to_105C_ms": None if t_hit_spec is None else round(t_hit_spec, 4),
            "t_to_125C_ms": None if t_hit_cap is None else round(t_hit_cap, 4),
            "t_end_max_K": round(float(np.max(T[tile_indices])), 3),
        }

    return {
        "nom_converged": True,
        "already_above_spec": False,
        "n_nodes": int(n_grid),
        "total_c_th_J_per_K": round(float(C_node.sum()), 8),
        "si_only_c_th_J_per_K": round(float(C_node[tile_indices].sum()), 8),
        "t_init_max_K": round(t_init_max, 3),
        "bursts": bursts,
    }
