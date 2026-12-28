"""Spec-driven 3D stack pathfinder: certified runaway margin, tier orientation, supply coupling, HTML summary.

Usage: result = pathfind({"tiers": 3, "grid_n": 32}); export_html(result, "stack.html")
"""
import itertools
import json
import math
import time
from pathlib import Path

import numpy as np
import scipy.sparse as sp
import scipy.sparse.linalg as spla
from f2fet import _g4 as g4
from f2fet import _g4b as dp
from f2fet import geom, pdn
from f2fet.margin import load_leak_curve, load_power_verified
from opentsense.thermal import electrothermal as et

DEFAULTS = {
    "tiers": 2, "shape": "rect", "spacer_k": 130.0, "htc_top": 12000.0, "htc_bot": 0.0, "t_amb_K": 358.15,
    "power_W": 8.0, "leak_fraction": 0.002, "pdn_enabled": False, "vdd_v": 0.7, "grid_n": 16, "sram_macros": 4,
    "pdn_sheet_ohm": 0.05, "power_map": None,
}
ORIENTATIONS = ("logic_on_memory", "memory_on_logic")
DIE_M = 4e-3
BASE_M, BOND_M, TIER_M, K_SI, K_BOND = 50e-6, 2e-6, 20e-6, 130.0, 1.4      # f2fet.geom's layers
CORES, LOGIC_SHARE, BLOCK_SHARE = 4, 0.8, 0.8      # assumed: logic's part of dynamic power, blocks' part of a tier
FEEDS, BUMP_OHM, VIA_OHM_M2 = 4, 0.01, 1e-9        # assumed: feeds per die side, ohm per feed, tier-to-tier via
KAPPA = 0.4                                        # decades of leakage per volt, gates/cert/README.md
RTOL, S_MIN, S_MAX, MAX_IT = 1e-3, 1e-3, 1e3, 200_000
FP_TOL = 1e-6      # K and mV; the box test proves the safe end, so the iterate needs no finer convergence
PDN_MAX_TILES = 4096


def load_config(config):
    """Defaults merged with a dict or a JSON file, with every field checked."""
    given = config if isinstance(config, dict) else json.loads(Path(config).read_text(encoding="utf-8"))
    if unknown := set(given) - set(DEFAULTS):
        raise ValueError(f"unknown config keys: {sorted(unknown)}")
    c = {**DEFAULTS, **given}
    if c["shape"] not in geom.SHAPES:
        raise ValueError(f"shape must be one of {geom.SHAPES}, got {c['shape']!r}")
    if not isinstance(c["pdn_enabled"], bool):
        raise TypeError("pdn_enabled must be true or false")
    for key, lo, hi in (("tiers", 2, 8), ("grid_n", 8, 64), ("sram_macros", 1, 16)):
        if type(c[key]) is not int or not lo <= c[key] <= hi:
            raise ValueError(f"{key} must be an integer in [{lo}, {hi}], got {c[key]!r}")
    for key in ("spacer_k", "htc_top", "htc_bot", "t_amb_K", "power_W", "leak_fraction", "vdd_v", "pdn_sheet_ohm"):
        v = c[key]
        if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) or v < 0:
            raise ValueError(f"{key} must be a finite number >= 0, got {v!r}")
        if v == 0 and key not in ("htc_top", "htc_bot"):
            raise ValueError(f"{key} must be > 0")
    if c["power_map"] is not None and not isinstance(c["power_map"], str):
        raise TypeError("power_map must be a path string or null")
    if c["power_map"] is not None and (c["tiers"], c["shape"]) != (2, "rect"):
        raise ValueError("power_map needs a 2-tier rect stack, as routed")
    if c["leak_fraction"] >= 1 or c["htc_top"] + c["htc_bot"] == 0:
        raise ValueError("need leak_fraction < 1 and a cooled side (htc_top or htc_bot > 0)")
    return c


class ThermalOperator:
    """Active-tile rise per watt, R @ p, through one sparse factorisation of the finite-volume stack."""

    def __init__(self, c):
        nx, n_lay = c["grid_n"], 2 * c["tiers"] - 1
        area = (DIE_M / nx) ** 2
        mask = geom.make_mask(c["shape"], nx)
        base = np.full((nx, nx), K_SI)
        if c["shape"] == "emib_bridge":            # geom's organic substrate with an embedded silicon bridge
            base[:] = 1.5
            base[round(5 * nx / 16):round(11 * nx / 16), round(4 * nx / 16):round(12 * nx / 16)] = K_SI
        upper = np.where(mask, K_SI, float(c["spacer_k"]))
        k = [base] + [np.full((nx, nx), K_BOND) if p % 2 else upper for p in range(1, n_lay)]
        th = [BASE_M] + [BOND_M if p % 2 else TIER_M for p in range(1, n_lay)]
        idx = np.arange(n_lay * nx * nx).reshape(n_lay, nx, nx)
        edges = []
        for p in range(n_lay):
            for a, b in ((np.s_[:, :-1], np.s_[:, 1:]), (np.s_[:-1, :], np.s_[1:, :])):
                edges.append((idx[p][a], idx[p][b], 2 * th[p] * k[p][a] * k[p][b] / (k[p][a] + k[p][b])))
            if p + 1 < n_lay:
                edges.append((idx[p], idx[p + 1], area / (0.5 * th[p] / k[p] + 0.5 * th[p + 1] / k[p + 1])))
        i, j, g = (np.concatenate([e[m].ravel() for e in edges]) for m in range(3))
        sink = np.zeros(idx.size)
        for p, htc in ((0, c["htc_bot"]), (n_lay - 1, c["htc_top"])):
            if htc > 0:
                sink[idx[p]] += area / (0.5 * th[p] / k[p] + 1 / htc)
        w = sp.coo_matrix((np.concatenate([g, g]), (np.concatenate([i, j]), np.concatenate([j, i]))),
                          shape=(idx.size, idx.size)).tocsc()
        self.A = (sp.diags(np.asarray(w.sum(axis=1)).ravel() + sink) - w).tocsc()
        self.lu = spla.splu(self.A, permc_spec="MMD_AT_PLUS_A")
        self.masks = [np.ones((nx, nx), bool)] + [mask] * (c["tiers"] - 1)
        self.act = np.concatenate([idx[2 * t][m] for t, m in enumerate(self.masks)])

    def __len__(self):
        return len(self.act)

    def __matmul__(self, p):
        rhs = np.zeros(self.A.shape[0])
        rhs[self.act] = p
        return self.lu.solve(rhs)[self.act]


class StackCoupled(pdn.Coupled):
    """pdn.Coupled for any tier count, with every supply resistance taken at the stack's hottest tile."""

    def _w(self, T):
        return 1.0 + pdn.TCR_PER_K * (T.max() - pdn.T_REF_K)


def supply_operator(c, masks):
    """VDD plus VSS tile transfer resistance (ohm), scaled so pdn's 0.70 V equations hold at vdd_v."""
    nx, n = c["grid_n"], sum(int(m.sum()) for m in masks)
    if n > PDN_MAX_TILES:      # shortcut: dense n x n transfer matrix, make it sparse to go past this
        raise ValueError(f"pdn_enabled supports up to {PDN_MAX_TILES} active tiles, got {n}")
    ids, start = [], 0
    for m in masks:
        t = np.full((nx, nx), -1)
        t[m] = np.arange(start, start + m.sum())
        ids.append(t)
        start += int(m.sum())
    edges = []
    for t in ids:
        edges += [(t[:, :-1], t[:, 1:], 1 / c["pdn_sheet_ohm"]), (t[:-1], t[1:], 1 / c["pdn_sheet_ohm"])]
    edges += [(a, b, (DIE_M / nx) ** 2 / VIA_OHM_M2) for a, b in itertools.pairwise(ids)]
    # Each feed is a pad half a feed pitch wide, its bump conductance spread over the pad's tiles, so the
    # spreading resistance stays fixed as tiles shrink (a one-tile feed grows like log of the grid size)
    centre = (np.arange(nx) + 0.5) * FEEDS / nx
    feed = np.where(np.abs(centre - np.floor(centre) - 0.5) <= 0.25 + 1e-9, np.floor(centre).astype(int), -1)
    pad = (feed[:, None] >= 0) & (feed[None, :] >= 0)
    per_pad = int(pad.sum()) // FEEDS ** 2
    edges.append((ids[0][pad], n + (feed[:, None] * FEEDS + feed[None, :])[pad], 1 / (BUMP_OHM * per_pad)))
    i, j = (np.concatenate([np.ravel(e[m]) for e in edges]) for m in (0, 1))
    g = np.concatenate([np.full(np.size(e[0]), e[2]) for e in edges])
    real = (i >= 0) & (j >= 0)
    tile = np.arange(n)
    A, _ = pdn.transfer(n + FEEDS ** 2, (i[real], j[real], g[real]), range(n, n + FEEDS ** 2), tile, tile,
                        np.ones(n), n)
    return 2 * A * (pdn.V_NOM / c["vdd_v"]) ** 2


def _blocks(nx, count):
    """Boolean map of `count` equal blocks on the smallest square floorplan that holds them."""
    side = math.ceil(math.sqrt(count))
    pos = (np.arange(nx) + 0.5) * side / nx
    cell = pos.astype(int)
    inside = np.abs(pos - cell - 0.5) < 0.375
    return inside[:, None] & inside[None, :] & (cell[:, None] * side + cell[None, :] < count)


def routed_maps(c, orientation):
    """(dynamic, leakage) of a routed 2-tier power map scaled to the config: its higher-power tier is the logic tier."""
    dyn, leak, n, _ = load_power_verified(Path(c["power_map"]))
    if c["grid_n"] % n:
        raise ValueError(f"grid_n {c['grid_n']} is not a multiple of the power map's {n}")
    k = c["grid_n"] // n
    tiers = [np.kron(x.reshape(n, n), np.ones((k, k))).ravel() / k ** 2 for x in (dyn[:n * n], dyn[n * n:])]
    leaks = [np.kron(x.reshape(n, n), np.ones((k, k))).ravel() / k ** 2 for x in (leak[:n * n], leak[n * n:])]
    hot_first = tiers[0].sum() > tiers[1].sum()
    if hot_first == (orientation == "logic_on_memory"):    # logic_on_memory puts the logic tier next to the sink
        tiers, leaks = tiers[::-1], leaks[::-1]
    dyn, leak = np.concatenate(tiers), np.concatenate(leaks)
    return c["power_W"] * (1 - c["leak_fraction"]) * dyn / dyn.sum(), c["power_W"] * c["leak_fraction"] * leak / leak.sum()


def power_maps(c, masks, orientation):
    """(dynamic W, 25 C leakage W) per active tile for one logic tier and tiers - 1 SRAM tiers, or a routed map."""
    if c["power_map"] is not None:
        return routed_maps(c, orientation)
    logic = c["tiers"] - 1 if orientation == "logic_on_memory" else 0
    dyn, leak = [], []
    for t, m in enumerate(masks):
        blocks = _blocks(c["grid_n"], CORES if t == logic else c["sram_macros"])[m].astype(float)
        if not blocks.any():
            raise ValueError("no block lands on an active tile; change sram_macros or grid_n")
        share = BLOCK_SHARE * blocks / blocks.sum() + (1 - BLOCK_SHARE) / len(blocks)
        dyn.append(share * (LOGIC_SHARE if t == logic else (1 - LOGIC_SHARE) / (c["tiers"] - 1)))
        leak.append(share * len(blocks))           # leakage follows active silicon area
    dyn, leak = np.concatenate(dyn), np.concatenate(leak)
    return c["power_W"] * (1 - c["leak_fraction"]) * dyn, c["power_W"] * c["leak_fraction"] * leak / leak.sum()


def _pack(x):
    return np.concatenate([x[0], 1e3 * x[1]])      # K and mV, so both halves have like size


def _unpack(v):
    n = len(v) // 2
    return v[:n], v[n:] / 1e3


def probe(c, below=None):
    """("safe" | "runaway" | "open", state): pdn.safe's invariant-box certificate with a matrix-free growth solve.

    `below` is a state under every operating point, such as the fixed point at a smaller leakage scale (kappa 0)."""
    n = len(c.dyn)
    cold = (np.full(n, float(c.t_amb)), np.zeros(n))
    floor = _pack(cold)
    hi = lo = cold if below is None else below
    with np.errstate(over="ignore", invalid="ignore", divide="ignore"):
        for _ in range(MAX_IT):
            hi_n = c.step(hi, lo)
            lo_n = c.step(lo, hi) if c.kappa else hi_n
            if not pdn._admissible(hi_n, dp.T_CAP):
                if c.kappa:
                    return ("runaway" if pdn.runaway(c, dp.T_CAP)[0] else "open"), hi_n
                return "runaway", hi_n             # at kappa 0 this chain is a lower bound on any operating point
            done = max(np.abs(_pack(hi_n) - _pack(hi)).max(), np.abs(_pack(lo_n) - _pack(lo)).max()) < FP_TOL
            hi, lo = hi_n, lo_n
            if done:
                break
        else:
            return "open", hi
        x, low = _pack(hi), _pack(lo)

        def shrink(v):
            h = 1e-3 / max(np.abs(v).max(), 1e-300)
            p = _unpack(x + h * v)
            return v - (_pack(c.step(p, hi)) - _pack(c.step(hi, p))) / h

        u, info = spla.gmres(spla.LinearOperator((2 * n, 2 * n), matvec=shrink, dtype=float), np.ones(2 * n),
                             rtol=1e-6, restart=100, maxiter=5)
        if info or not np.all(u > 0):
            return "open", hi
        for delta in (1e-6, 1e-5, 1e-4, 1e-3, 1e-2, 1e-1):
            up, dn = x + delta * u, np.maximum(low - delta * u, floor)
            if not pdn._admissible(_unpack(up), dp.T_CAP):
                return "open", hi
            fu, fl = _pack(c.step(_unpack(up), _unpack(dn))), _pack(c.step(_unpack(dn), _unpack(up)))
            slack = 1e-9 * (np.abs(fu) + 1)        # far above the factorisation's round-off
            if np.all(fu + slack <= up) and np.all((fl - slack >= dn) | (dn <= floor)):
                return "safe", hi
    return "open", hi


def _first_limit(state):
    return "temperature" if state[0].max() > dp.T_CAP else "supply_voltage"


def bracket(make):
    """Certified bracket on the leakage scale: s_lo is proven safe, s_hi proven to have no operating point.

    s_lo is 0 when dynamic power alone already has none."""
    lo, top = S_MIN, S_MAX
    status, state = probe(make(lo))
    end, out = probe(make(top))
    if status == "runaway":
        return {"s_lo": 0.0, "s_hi": lo, "s_star": 0.0, "certified": True, "first_limit": _first_limit(state)}, None
    if (status, end) != ("safe", "runaway"):
        raise ValueError(f"no runaway boundary between leakage scales {lo:g} and {top:g} for this config")
    s_hi = top
    while top / lo - 1 > RTOL:
        mid = math.sqrt(lo * top)
        c = make(mid)
        status, x = probe(c, None if c.kappa else state)
        if status == "safe":
            lo, state = mid, x
        else:
            top = mid
            if status == "runaway":
                s_hi, out = mid, x
    return {"s_lo": lo, "s_hi": s_hi, "s_star": math.sqrt(lo * s_hi), "certified": s_hi / lo - 1 <= RTOL,
            "first_limit": _first_limit(out)}, state


def _evaluate(c, R, A, curve, orientation):
    """Margins, nominal state and power sensitivity of one tier order."""
    n = len(R)
    dyn, anchor = power_maps(c, R.masks, orientation)
    none = sp.csr_matrix((n, n))

    def maker(A_, kappa=0.0):
        return lambda s: StackCoupled(R, A_, dyn, et.LeakModel(g4.TEMPS_C, anchor[:, None] * curve, np.arange(n), n, s),
                                      c["t_amb_K"], kappa * c["vdd_v"] / pdn.V_NOM)

    def nominal(make):
        m = make(1.0)
        status, (T, d) = pdn.iterate(m, lambda x: x, dp.T_CAP)
        if status != "converged":
            return {"status": status}
        leak = m.leak.tiles(T) * 10.0 ** (-m.kappa * d)
        return {"status": status, "peak_T_K": float(T.max()), "leak_W": float(leak.sum()),
                "max_drop_mV": float(1e3 * d.max() * c["vdd_v"] / pdn.V_NOM)}

    make = maker(none if A is None else A)
    out, state = bracket(make)
    if state is None:
        return out
    T, d = state
    out["nominal"] = nominal(make)
    if A is not None:
        base, _ = bracket(maker(none))
        dibl, _ = bracket(maker(A, KAPPA))
        out["pdn"] = {
            "no_pdn": {**base, "nominal": nominal(maker(none))},
            "s_star_shift": out["s_star"] / base["s_star"] - 1,
            "max_drop_at_s_lo_mV": float(1e3 * d.max() * c["vdd_v"] / pdn.V_NOM),
            "droop_lowers_leakage": {"kappa_dec_per_V": KAPPA, "s_lo": dibl["s_lo"], "s_hi": dibl["s_hi"],
                                     "s_lo_shift": dibl["s_lo"] / base["s_lo"] - 1,
                                     "nominal": nominal(maker(A, KAPPA))},
        }
    leak = make(out["s_lo"]).leak
    slope = sp.diags(leak.tiles(T + 0.5) - leak.tiles(T - 0.5))

    class PowerGrowth:
        """R^T diag(dP/dT): its Perron vector is the margin's sensitivity per watt (R is symmetric)."""

        def __len__(self):
            return n

        def __matmul__(self, v):
            return R @ (slope @ v)

    got = et.perron(PowerGrowth(), close=1e-9)
    if got is None:
        raise RuntimeError("Perron bracket did not close")
    z = got[2] / got[2].sum()
    out["rho_at_s_lo"] = got[1]
    logic = c["tiers"] - 1 if orientation == "logic_on_memory" else 0
    tiers, start = [], 0
    for t, m in enumerate(R.masks):
        part = slice(start, start + int(m.sum()))
        start = part.stop
        grid = np.full(m.shape, np.nan)
        grid[m] = T[part]
        tiers.append({"tier": t, "role": "logic" if t == logic else "memory", "active_tiles": int(m.sum()),
                      "z_share": float(z[part].sum()), "peak_T_at_s_lo_K": float(T[part].max()),
                      "T_at_s_lo_K": [[None if np.isnan(v) else round(float(v), 2) for v in row] for row in grid]})
    out["z"], out["tiers"] = z.tolist(), tiers
    return out


def pathfind(config):
    """Evaluate both tier orders of a stack config; the order with the larger certified margin leads the result."""
    t0 = time.perf_counter()
    c = load_config(config)
    _, curve, curve_sha = load_leak_curve(geom.G92E)
    R = ThermalOperator(c)
    A = supply_operator(c, R.masks) if c["pdn_enabled"] else None
    cases = {o: _evaluate(c, R, A, curve, o) for o in ORIENTATIONS}
    best, other = sorted(ORIENTATIONS, key=lambda o: -cases[o]["s_lo"])
    if cases[best]["s_lo"] == 0:
        raise ValueError(f"neither tier order has an operating point; first limit: {cases[best]['first_limit']}")
    return {"config": c, "leak_curve_sha256": curve_sha, "orientation": best,
            "orientation_decided": cases[best]["s_lo"] > cases[other]["s_hi"],
            "orientation_gain": cases[best]["s_star"] / cases[other]["s_star"] - 1 if cases[other]["s_lo"] else None,
            **cases[best], "other_orientation": {"orientation": other, **cases[other]},
            "wall_s": time.perf_counter() - t0}


def export_html(result, out_path):
    """Write a self-contained page with the margins and one temperature map per tier, top tier first."""
    temps = [v for t in result["tiers"] for row in t["T_at_s_lo_K"] for v in row if v is not None]
    lo, span = min(temps), max(max(temps) - min(temps), 1e-9)
    figures = []
    for t in reversed(result["tiers"]):
        nx = len(t["T_at_s_lo_K"])
        cells = "".join(
            f'<rect x="{x}" y="{y}" width="1.02" height="1.02" fill="hsl(14 80% {92 - 62 * (v - lo) / span:.0f}%)"/>'
            for y, row in enumerate(t["T_at_s_lo_K"]) for x, v in enumerate(row) if v is not None)
        label = f'Tier {t["tier"]} ({t["role"]}): peak {t["peak_T_at_s_lo_K"]:.1f} K, sensitivity share {t["z_share"]:.1%}'
        figures.append(f'<figure><svg viewBox="0 0 {nx} {nx}" role="img" aria-label="{label}">{cells}</svg>'
                       f"<figcaption>{label}</figcaption></figure>")
    c, other = result["config"], result["other_orientation"]
    gain = result["orientation_gain"]
    versus = f'{other["orientation"]} has no operating point' if gain is None else f'{gain:+.1%} over {other["orientation"]}'
    flag = "" if result["certified"] else " (NOT certified)"
    rows = [("Stack", f'{c["tiers"]} tiers, {c["shape"]}, {c["grid_n"]}x{c["grid_n"]} tiles per tier'),
            ("Better order", f'{result["orientation"]} ({versus})'),
            ("Certified margin", f'{result["s_lo"]:.4g} to {result["s_hi"]:.4g} x leakage{flag}')]
    if "pdn" in result:
        p = result["pdn"]
        rows.append(("Supply drop", f'{p["s_star_shift"]:+.1%} margin, {p["max_drop_at_s_lo_mV"]:.1f} mV at the margin'))
    table = "".join(f'<tr><th scope="row">{a}</th><td>{b}</td></tr>' for a, b in rows)
    Path(out_path).write_text(
        '<!DOCTYPE html><html lang="en"><meta charset="utf-8"><title>3D stack summary</title><style>'
        "body{font:16px system-ui;margin:2rem;color:#222;background:#fff}th{text-align:left;padding-right:1rem}"
        "figure{margin:1rem 0}svg{width:260px;transform:skewX(-25deg) scaleY(.5);margin:-50px 70px;background:#eee}"
        f"</style><h1>3D stack summary</h1><table>{table}</table><p>Maps at the largest certified-safe leakage scale, "
        f"{lo:.1f} K (light) to {lo + span:.1f} K (dark); grey is spacer.</p>{''.join(figures)}</html>\n",
        encoding="utf-8", newline="\n")
