"""G4c pure models and the coupled (P, T, V) outer loop.

No tool calls and no files here: OpenROAD states come in through an ``evaluate_state`` callable and the thermal
solve through ``ThermalCase``, so every rule below is unit-tested with fakes (A6/A8).

Conventions: tiles are ordered bottom then upper (G4's n16 mesh, 2 x 256); temperatures in K unless named ``_c``;
``v`` is a tier supply in V. Tier means drive ``df``/``wf`` (owner decision 3); peaks are reported as a bound.
"""
import json
import math
from dataclasses import dataclass

import numpy as np

V_NOM = 0.70
T_REF_C = 25.0
# Bulk-Cu linear TCR, as goal 14 (stretch_tir/README.md); thin-film size effects would lower it (caveat in draft).
TCR_PER_K = 0.0039
TIERS = ("bot", "up")
# Owner decision 5 (24 Nov): outer-loop tolerances and iteration cap.
TOL_T_K = 1e-4
TOL_V = 1e-5
K_MAX = 10
# L53: divergence guards checked every iteration, before a value reaches another tool.
V_FLOOR = 0.5
T_CAP_K = 1000.0
DERATE_CELLS = ("INVx1", "NAND2x1")


def wf(t_c, tcr=TCR_PER_K):
    """Metal resistance factor at t_c (deg C), 1 at 25 C."""
    return 1.0 + tcr * (float(t_c) - T_REF_C)


@dataclass(frozen=True)
class DerateGrid:
    temps_c: tuple
    vdds: tuple
    ratio: np.ndarray  # (len(vdds), len(temps_c)), normalised to (25 C, V_NOM)


def derate_grid_from_json(doc):
    """Mean of the INVx1 and NAND2x1 delay ratios on the (V, T) grid of derate_probe.py --vdd."""
    if doc.get("corner") != "TT" or float(doc.get("vdd_nominal", -1)) != V_NOM:
        raise ValueError("derate grid must be TT, normalised at the nominal 0.7 V")
    vdds = tuple(float(v) for v in doc["vdds"])
    temps = tuple(float(t) for t in doc["temps_c"])
    ratio = np.zeros((len(vdds), len(temps)))
    for cell in DERATE_CELLS:
        by_v = doc["cells"][cell]
        for i, v in enumerate(vdds):
            by_t = by_v[_key(v, by_v)]
            for j, t in enumerate(temps):
                ratio[i, j] += by_t[_key(t, by_t)]["ratio"] / len(DERATE_CELLS)
    if not np.all(np.isfinite(ratio)) or len(vdds) < 2 or len(temps) < 2:
        raise ValueError("derate grid needs finite ratios on at least 2 supplies x 2 temperatures")
    if np.any(np.diff(vdds) <= 0) or np.any(np.diff(temps) <= 0):
        raise ValueError("derate grid axes must be strictly increasing")
    i_nom, i_ref = vdds.index(V_NOM), temps.index(T_REF_C)
    if abs(ratio[i_nom, i_ref] - 1.0) > 1e-12:
        raise ValueError(f"derate grid not normalised at (25 C, {V_NOM} V): {ratio[i_nom, i_ref]!r}")
    return DerateGrid(temps, vdds, ratio)


def _key(x, mapping):
    """JSON keys are str(float) or str(int) as derate_probe.py wrote them; find the one equal to x."""
    hits = [k for k in mapping if float(k) == float(x)]
    if len(hits) != 1:
        raise ValueError(f"derate grid: no unique key for {x!r}")
    return hits[0]


def _segment(axis, x):
    """Index k and weight w of x on the segment [axis[k], axis[k+1]]; edge segments extend linearly."""
    k = int(np.clip(np.searchsorted(axis, x) - 1, 0, len(axis) - 2))
    return k, (x - axis[k]) / (axis[k + 1] - axis[k])


def df(grid, t_c, v):
    """Bilinear cell-delay factor at (t_c, v); returns (factor, out_of_grid)."""
    out = not (grid.temps_c[0] <= t_c <= grid.temps_c[-1] and grid.vdds[0] <= v <= grid.vdds[-1])
    kt, wt = _segment(np.asarray(grid.temps_c), float(t_c))
    kv, wv = _segment(np.asarray(grid.vdds), float(v))
    r = grid.ratio
    lo = r[kv, kt] + wt * (r[kv, kt + 1] - r[kv, kt])
    hi = r[kv + 1, kt] + wt * (r[kv + 1, kt + 1] - r[kv + 1, kt])
    return float(lo + wv * (hi - lo)), bool(out)


def tier_stats(t_k):
    """Bottom/upper mean and peak (K) of a bottom-then-upper tile vector."""
    t_k = np.asarray(t_k, dtype=float)
    half = len(t_k) // 2
    bot, up = t_k[:half], t_k[half:]
    return {"bot_mean_K": float(bot.mean()), "up_mean_K": float(up.mean()),
            "bot_peak_K": float(bot.max()), "up_peak_K": float(up.max())}


def state_for(stats, v, grid):
    """OpenROAD inputs for one state from tier means: per-tier df(T, V), wf(T), and wf_hb at the mean of the two."""
    t_bot_c, t_up_c = stats["bot_mean_K"] - 273.15, stats["up_mean_K"] - 273.15
    df_bot, oob_bot = df(grid, t_bot_c, v["bot"])
    df_up, oob_up = df(grid, t_up_c, v["up"])
    return {"df_bot": df_bot, "df_up": df_up, "wf_bot": wf(t_bot_c), "wf_up": wf(t_up_c),
            "wf_hb": wf(0.5 * (t_bot_c + t_up_c)), "out_of_grid": oob_bot or oob_up}


class ThermalCase:
    """G4's two-tier fixed point for one unit and ambient, with tier supplies scaling power.

    Dynamic power scales as (V/V_nom)^2 and leakage to first order as V/V_nom (a stated model choice).
    """

    def __init__(self, r_op, dyn, leak_anchor, rel_curve, temps_c, t_amb, classify, leak_model):
        self.r_op, self.t_amb = r_op, float(t_amb)
        self.dyn = np.asarray(dyn, dtype=float)
        self.leak_w = np.asarray(leak_anchor, dtype=float)[:, None] * np.asarray(rel_curve, dtype=float)[None, :]
        self.temps_c = np.asarray(temps_c, dtype=float)
        self.n = len(self.dyn)
        self.tile = np.arange(self.n)
        self._classify, self._leak_model = classify, leak_model
        self.p0 = {"bot": float(self.dyn[: self.n // 2].sum() + self.leak_w[: self.n // 2, 0].sum()),
                   "up": float(self.dyn[self.n // 2:].sum() + self.leak_w[self.n // 2:, 0].sum())}
        if self.temps_c[0] != T_REF_C:
            raise ValueError("leakage anchor must be the first table temperature (25 C)")

    def _vscale(self, v):
        half = self.n // 2
        return np.concatenate([np.full(half, v["bot"] / V_NOM), np.full(self.n - half, v["up"] / V_NOM)])

    def _leak(self, v):
        return self._leak_model(self.temps_c, self.leak_w * self._vscale(v)[:, None], self.tile, self.n, 1.0)

    def solve(self, v):
        """Fixed point at tier supplies v; returns (T tiles in K, status)."""
        res = self._classify(self.r_op, self.dyn * self._vscale(v) ** 2, self._leak(v), self.t_amb,
                             max_it=400, T_cap=T_CAP_K)
        return np.asarray(res.T, dtype=float), res.status

    def tier_power(self, t_k, v):
        """Per-tier total power (W) at tile temperatures t_k and tier supplies v."""
        s = self._vscale(v)
        p = self.dyn * s ** 2 + self._leak(v).tiles(np.asarray(t_k, dtype=float))
        return {"bot": float(p[: self.n // 2].sum()), "up": float(p[self.n // 2:].sum())}


def current_scale(case, t_k, v):
    """s_tier = (P_tier(T, V) / V_tier) / (P0_tier / V_nom).

    PDNSim draws current P0/V_nom from OpenSTA's 25 C nominal power; the grid is linear, so IR scales with the
    tier's current, and current at supply V is P/V (dynamic current goes as V, first-order leakage current stays).
    """
    p = case.tier_power(t_k, v)
    return {tier: (p[tier] / v[tier]) / (case.p0[tier] / V_NOM) for tier in TIERS}


def tier_ir(raw, scale, arm):
    """Scaled IR per tier: (mean VDD drop + mean VSS bounce) for supply; worst VDD drop and worst VSS bounce (each
    its own node, so max_V, their sum, is a bound, not one node's supply loss)."""
    return {tier: {"avg_V": (raw[tier]["vdd_avg"] + raw[tier]["vss_avg"]) * scale[tier] * arm,
                   "max_V": (raw[tier]["vdd_max"] + raw[tier]["vss_max"]) * scale[tier] * arm,
                   "vdd_max_V": raw[tier]["vdd_max"] * scale[tier] * arm,
                   "vss_max_V": raw[tier]["vss_max"] * scale[tier] * arm} for tier in TIERS}


def coupled_loop(case, evaluate_state, grid, *, arm=1.0, tol_t=TOL_T_K, tol_v=TOL_V, k_max=K_MAX):
    """Outer (P, T, V) fixed point.

    evaluate_state(state) -> {"ir_raw": {tier: {vdd_avg, vss_avg, vdd_max, vss_max}}, "timing": {...}} runs one
    OpenROAD state. Iteration k: solve T at V_k, evaluate at (T_k, V_k), set V_{k+1} = V_nom - IR_avg. Stops when
    both max|dT| <= tol_t and max|dV| <= tol_v between successive iterations. Returns a record whose
    ``iterations[0]`` is the single pass (STA/IR at the uncoupled T*), kept apart from the converged state (A1).
    """
    v = {tier: V_NOM for tier in TIERS}
    t_prev, iters, status = None, [], "not_converged"
    # k = 0 is the uncoupled start; k_max further iterations may follow it.
    for k in range(k_max + 1):
        t_k, th_status = case.solve(v)
        if th_status != "converged" or not np.all(np.isfinite(t_k)):
            status = f"thermal_{th_status}"
            break
        stats = tier_stats(t_k)
        state = state_for(stats, v, grid)
        out = evaluate_state(state)
        scale = current_scale(case, t_k, v)
        ir = tier_ir(out["ir_raw"], scale, arm)
        v_next = {tier: V_NOM - ir[tier]["avg_V"] for tier in TIERS}
        d_t = None if t_prev is None else float(np.abs(t_k - t_prev).max())
        iters.append({"k": k, "V": dict(v), "T": stats, "state": state, "current_scale": scale, "ir": ir,
                      "timing": out["timing"], "V_next": v_next, "max_dT_K": d_t,
                      "max_dV": max(abs(v_next[t] - v[t]) for t in TIERS)})
        if min(v_next.values()) < V_FLOOR or not all(math.isfinite(x) for x in v_next.values()):
            status = "diverged_v"
            break
        if d_t is not None and d_t <= tol_t and iters[-1]["max_dV"] <= tol_v:
            status = "converged"
            break
        t_prev, v = t_k, v_next
    return {"arm": arm, "status": status, "iterations": iters,
            "single_pass": iters[0] if iters else None, "final": iters[-1] if iters else None}


def load_json(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)
