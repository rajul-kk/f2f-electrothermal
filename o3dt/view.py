"""Self-contained interactive 3D HTML viewer for `o3dt pathfind` results.

Usage: o3dt view <out.html> <pathfind_result.json>  (or `o3dt view <out.html> --demo`)
"""
from __future__ import annotations

import base64
import json
import math
from pathlib import Path

import numpy as np
import scipy.sparse as sp

from o3dt import pathfind as pf

SWEEP = 8              # solved leakage scales from 0 to s_lo
RUNAWAY_OVER = 1.02    # the runaway replay iterates at this multiple of s_hi
RUNAWAY_FRAMES = 10
AIR_K = 0.026          # W/mK, for the spacer comparison


def _pack(T: np.ndarray) -> str:
    """Temperatures as base64 little-endian uint16 in 0.02 K steps above 273.15 K."""
    return base64.b64encode(np.rint((T - 273.15) * 50).astype("<u2").tobytes()).decode()


def _air_margin(c: dict, make) -> float | None:
    """s* of the same stack and tier order with air in the cutout; None without a cutout or a boundary."""
    if c["spacer_k"] <= AIR_K or pf.geom.make_mask(c["shape"], c["grid_n"]).all():
        return None
    R = pf.ThermalOperator({**c, "spacer_k": AIR_K})
    try:
        return round(pf.bracket(lambda s: make(s, R))[0]["s_star"], 4)
    except ValueError:
        return None


def _dynamics(result: dict) -> dict:
    """Solved temperatures from zero leakage to s_lo, the diverging iterates past s_hi, and the heat flux at s_lo."""
    c = pf.load_config(result["config"])
    try:
        _, curve, _ = pf.load_leak_curve(pf.geom.G92E)
        R = pf.ThermalOperator(c)
        dyn, anchor = pf.power_maps(c, R.masks, result["orientation"])
    except (OSError, ValueError) as e:             # a routed power map or leakage curve that is not on this machine
        return {"missing": f"The inputs of this result are not available here ({type(e).__name__})."}
    n, nx = len(R), c["grid_n"]
    A = pf.supply_operator(c, R.masks) if c["pdn_enabled"] else sp.csr_matrix((n, n))

    def make(s, R=R):
        leak = pf.et.LeakModel(pf.g4.TEMPS_C, anchor[:, None] * curve, np.arange(n), n, s)
        return pf.StackCoupled(R, A, dyn, leak, c["t_amb_K"])

    scales = [float(result["s_lo"]) * (1 - (1 - k / (SWEEP - 1)) ** 2) for k in range(SWEEP)]     # dense near the fold
    temps, leak_W = [], []
    for s in scales:
        status, (T, d) = pf.pdn.iterate(make(s), lambda x: x, pf.dp.T_CAP, tol=1e-6)
        if status != "converged":
            return {"missing": "The installed model finds no operating point inside this result's safe range."}
        temps.append(T)
        leak_W.append(round(float(make(s).leak.tiles(T).sum()), 4))
    stored = np.array([v for t in result["tiers"] for row in t["T_at_s_lo_K"] for v in row if v is not None])
    if stored.shape != T.shape or np.abs(T - stored).max() > 0.1:
        return {"missing": "The installed model does not reproduce this result's temperatures."}

    model = make(s)
    watts = pf.pdn.V_NOM * model.current(T, d, d)
    rhs = np.zeros(R.A.shape[0])
    rhs[R.act] = watts
    rise = R.lu.solve(rhs)
    up = -R.A.diagonal(nx * nx) * (rise[:-nx * nx] - rise[nx * nx:])       # heat from each voxel to the one above it
    out = (R.A @ np.ones(len(rise))) * rise                                # row sums of A are the sink conductances
    flux = [up[2 * t * nx * nx:][:nx * nx] for t in range(c["tiers"] - 1)] + [out[-nx * nx:]]
    drop = np.full((c["tiers"], nx, nx), np.nan)
    drop[np.array(R.masks)] = 1e3 * d * c["vdd_v"] / pf.pdn.V_NOM

    over, x, chain = make(RUNAWAY_OVER * result["s_hi"]), (np.full(n, float(c["t_amb_K"])), np.zeros(n)), []
    while pf.pdn._admissible(x, pf.dp.T_CAP) and len(chain) < 1000:
        chain.append(x[0])
        x = over.step(x, x)
    last = len(chain) - 1
    keep = sorted({round(last * (1 - (1 - k / (RUNAWAY_FRAMES - 1)) ** 2)) for k in range(RUNAWAY_FRAMES)})
    return {
        "s": scales, "T": [_pack(T) for T in temps], "leak_W": leak_W, "power_W": round(float(watts.sum()), 4),
        "flux_mW": [[[float(f"{1e3 * v:.4g}") for v in row] for row in f.reshape(nx, nx)] for f in flux],
        "bottom_W": round(float(out[:nx * nx].sum()), 4),
        "drop_mV": [[[None if math.isnan(v) else round(v, 2) for v in row] for row in t] for t in drop.tolist()]
        if c["pdn_enabled"] else None,
        "runaway": {"s": RUNAWAY_OVER * float(result["s_hi"]), "iter": keep, "T": [_pack(chain[k]) for k in keep],
                    "limit": pf._first_limit(x)},
        "air_s_star": _air_margin(c, make),
    }


def _tier_payload(result: dict) -> dict:
    """Extract the JSON-safe geometry, temperature and sensitivity grids the browser viewer draws."""
    c, other = result["config"], result.get("other_orientation") or {}
    z = result["z"]
    n_active = sum(v is not None for t in result["tiers"] for row in t["T_at_s_lo_K"] for v in row)
    if len(z) != n_active:
        raise ValueError(f"result has {len(z)} z values for {n_active} active tiles")
    z_iter = iter(z)
    tiers = [{
        "tier": int(t["tier"]),
        "role": str(t["role"]),
        "z_share": float(t["z_share"]),
        "peak_T_K": round(float(t["peak_T_at_s_lo_K"]), 2),
        "T": t["T_at_s_lo_K"],
        "z": [[None if v is None else float(f"{next(z_iter):.5g}") for v in row] for row in t["T_at_s_lo_K"]],
    } for t in result["tiers"]]
    nx, pdn = int(c["grid_n"]), result.get("pdn")
    # pathfind.ThermalOperator's base for this shape: organic, with silicon only in rows and columns [lo, hi)
    bridge = [round(k * nx / 16) for k in (5, 11, 4, 12)] if c["shape"] == "emib_bridge" else None
    return {
        "meta": {
            "tiers": int(c["tiers"]),
            "shape": str(c["shape"]),
            "grid_n": nx,
            "orientation": str(result["orientation"]),
            "orientation_gain": result.get("orientation_gain"),
            "other_orientation": other.get("orientation"),
            "s_lo": round(float(result["s_lo"]), 4),
            "s_star": round(float(result["s_star"]), 4),
            "s_hi": round(float(result["s_hi"]), 4),
            "certified": bool(result.get("certified", False)),
            "nominal_peak_T_K": (result.get("nominal") or {}).get("peak_T_K"),
            "pdn": pdn and {k: pdn[k] for k in ("s_star_shift", "max_drop_at_s_lo_mV")},
            "ideal_s_star": pdn and round(float(pdn["no_pdn"]["s_star"]), 4),
            "t_amb_K": float(c["t_amb_K"]), "htc_top": float(c["htc_top"]), "htc_bot": float(c["htc_bot"]),
        },
        "geom": {
            "die_um": pf.DIE_M * 1e6, "base_um": pf.BASE_M * 1e6, "bond_um": pf.BOND_M * 1e6,
            "tier_um": pf.TIER_M * 1e6, "feeds": pf.FEEDS, "bridge": bridge, "spacer_k": float(c["spacer_k"]),
            "bond_k": pf.K_BOND,
        },
        "tiers": tiers,
        "dynamics": _dynamics(result),
    }


_PAGE = r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>o3dt view: 3D electrothermal stack</title>
<style>
  :root { color-scheme:dark; --bg:#0b0c0e; --deck:#121316; --line:#2b2c31; --fg:#efece6; --muted:#a8a298; --cu:#e3a36c;
          --ok:#8fd6a4; --hot:#ff6a45; }
  * { box-sizing:border-box; }
  body { margin:0; background:var(--bg); color:var(--fg);
         font:12.5px/1.4 Bahnschrift,"DIN Alternate","Roboto Condensed","Segoe UI",system-ui,sans-serif;
           font-variant-numeric:tabular-nums; }
  #app { height:884px; overflow:hidden; display:grid; grid-template:560px 38px 96px 190px / minmax(0,1fr); background:var(--bg); }
  #stage { position:relative; overflow:hidden; }
  canvas { display:block; } #cv, #ink { position:absolute; inset:0; width:100%; height:100%; }
  #cv { cursor:grab; touch-action:none; } #cv.drag { cursor:grabbing; }
  #ink { pointer-events:none; background:linear-gradient(#0b0c0ed9,#0b0c0e00 27%,#0b0c0e00 78%,#0b0c0ed9); }
  .hud { position:absolute; pointer-events:none; text-shadow:0 0 2px #000,0 1px 5px #000,0 0 14px #000; }
  #margin { left:18px; top:14px; width:236px; }
  h1 { font-size:13px; font-weight:600; margin:0 0 4px; color:var(--muted); }
  #star { font-size:38px; line-height:1; font-weight:600; letter-spacing:-.01em; }
  #star small { display:block; font-size:12.5px; font-weight:400; letter-spacing:0; color:var(--muted); margin:3px 0 5px; }
  #cert { color:var(--ok); } #cert.warn { color:#f2b950; }
  #state { margin-top:3px; } #state.edge { color:#f2b950; } #state.gone { color:var(--hot); font-weight:600; }
  dl { right:18px; top:16px; margin:0; display:grid; grid-template-columns:auto auto; gap:1px 12px; }
  dt { color:var(--muted); } dd { margin:0; text-align:right; }
  #card { left:18px; bottom:12px; width:min(400px,calc(100% - 36px)); padding-left:11px; border-left:2px solid var(--cu); }
  #card b { display:block; font-size:14px; font-weight:600; } #card span { color:#d3cec5;
    } #card.pop { animation:pop .34s cubic-bezier(.2,.9,.3,1); }
  #card.gone { border-color:var(--hot); }
  @keyframes pop { from { opacity:0; transform:translateY(9px); } }
  #probe { position:absolute; width:222px; padding:9px 11px 8px; background:#131417ee; border:1px solid #45454c; border-radius:7px;
    pointer-events:none;
           box-shadow:0 10px 30px #000a; } #probe[hidden] { display:none; }
  #probe b { font-weight:600; font-size:13px; } #probe div { display:flex; justify-content:space-between; gap:8px; }
  #probe div span:first-child { color:var(--muted); } #probe canvas { width:100%; height:34px; margin-top:5px; }
  button { font:inherit; color:var(--fg); background:none; border:0; padding:0 4px; cursor:pointer; }
  button:hover { background:#1f2025; } :focus-visible { outline:2px solid var(--cu); outline-offset:-2px; }
  #bar { display:flex; align-items:stretch; background:var(--deck); border-top:1px solid var(--line); border-bottom:1px solid var(--line); }
  #bar button { flex:1; border-right:1px solid var(--line); white-space:nowrap; } #bar button:last-child { border:0; }
  #bar .main { flex:1.25; color:var(--cu); font-weight:600; } #bar button[aria-pressed=true] { box-shadow:inset 0 -2px var(--cu);
    color:#fff; }
  #rail { position:relative; background:var(--bg); } #curve { width:100%; height:100%; }
  #stress { position:absolute; inset:0; width:100%; height:100%; margin:0; opacity:0; cursor:ew-resize; }
  #stress:focus-visible + i { position:absolute; inset:2px; outline:2px solid var(--cu); pointer-events:none; }
  #deck { display:grid; grid-template-columns:1fr 1.02fr 1fr; gap:22px; padding:12px 18px 0; background:var(--deck);
    border-top:1px solid var(--line); }
  .seg { display:grid; grid-template-columns:1fr 1fr; border:1px solid var(--line); border-radius:6px; overflow:hidden; gap:1px;
    background:var(--line); }
  .seg button { padding:4px; background:var(--deck); } .seg button:hover { background:#1f2025; }
  .seg button[aria-pressed=true] { background:var(--cu); color:#1b1108; font-weight:600; }
  .seg button:disabled { color:#77736c; cursor:default; }
  #legend { height:9px; border-radius:2px; margin:10px 0 3px; } .ends { display:flex; justify-content:space-between; }
  .note { color:var(--muted); font-size:11px; line-height:1.34; margin:7px 0 0; }
  .slide { display:grid; grid-template-columns:48px 1fr 36px; align-items:center; gap:8px; height:22px; color:var(--muted); }
  .slide output { text-align:right; color:var(--fg); }
  input { accent-color:var(--cu); margin:0; } .slide input { width:100%; }
  .checks { display:grid; grid-template-columns:1fr 1fr; gap:3px 8px; margin-top:7px; }
  .checks label { display:flex; gap:6px; align-items:center; cursor:pointer; }
  table { width:100%; border-collapse:collapse; } th { color:var(--muted); font-weight:400; text-align:right; padding:0 0 2px; }
  td { text-align:right; padding:0; border-top:1px solid var(--line); height:18px; line-height:17px; }
  th:first-child, td:first-child { text-align:left; } tr.off { opacity:.42; }
  td button { width:100%; text-align:left; padding:0 4px 0 0; line-height:17px; }
  td button::before { content:""; display:inline-block; width:7px; height:7px; margin-right:7px; border-radius:1px; background:var(--cu); }
  tr.off button::before { background:none; box-shadow:inset 0 0 0 1px var(--muted); }
  @media (min-width:1100px) {
    #app { grid-template:660px 40px 110px / minmax(0,1fr) 330px; height:810px; }
    #stage, #bar, #rail { grid-column:1; }
    #deck { grid-area:1 / 2 / 4 / 3; display:flex; flex-direction:column; gap:24px; border:0; border-left:1px solid var(--line);
      padding:22px; } }
  @media (max-width:640px) {
    #app { height:auto; grid-template-rows:480px auto 96px auto; } #deck { grid-template-columns:1fr; padding-bottom:18px; }
    #bar { flex-wrap:wrap; } #bar button { flex:1 0 30%; padding:7px 4px; } dl { display:none; } }
  @media (prefers-reduced-motion:reduce) { #card.pop { animation:none; } }
</style>
</head>
<body>
<div id="app">
<div id="stage">
  <canvas id="cv" aria-label="3D stack: drag to orbit, shift-drag to pan, scroll to zoom, click a tile to pin it"></canvas>
  <canvas id="ink" aria-hidden="true"></canvas>
  <div id="margin" class="hud"><h1>o3dt stack explorer</h1><div id="star"></div><div id="cert"></div><div id="state"></div></div>
  <dl id="meta" class="hud"></dl>
  <div id="card" class="hud" aria-live="polite"></div>
  <div id="probe" hidden></div>
</div>
<div id="bar" role="group" aria-label="Views and playback">
  <button id="fold" class="main" data-tip="fold">Assemble</button><button data-cam="hero">Hero</button><button data-cam="section">Cross-section</button>
  <button data-cam="top">Top-down</button><button data-cam="under">Under-die supply</button><button id="tour" class="main" data-tip="tour">Play tour</button>
</div>
<div id="rail"><canvas id="curve" aria-hidden="true"></canvas>
  <input id="stress" type="range" min="0" max="1000" step="1" data-tip="stress" aria-label="Leakage scale s"><i></i></div>
<div id="deck">
  <div>
    <div class="seg" role="group" aria-label="Overlay">
      <button data-mode="T">Temperature</button><button data-mode="z">Blame z</button>
      <button data-mode="top">Top 10% z</button><button data-mode="drop">IR drop</button>
    </div>
    <div id="legend"></div><div class="ends"><span id="lo"></span><span id="mid"></span><span id="hi"></span></div>
    <p class="note" id="note"></p>
  </div>
  <div>
    <label class="slide">Explode<input id="gap" type="range" min="0" max="100"><output></output></label>
    <label class="slide">Zoom<input id="zoom" type="range" min="50" max="500"><output></output></label>
    <label class="slide">Yaw<input id="yaw" type="range" min="-180" max="180"><output></output></label>
    <label class="slide">Tilt<input id="tilt" type="range" min="8" max="90"><output></output></label>
    <div class="checks">
      <label><input type="checkbox" id="lid">Lid and TIM</label><label><input type="checkbox" id="via" checked>Bumps, TSVs</label>
      <label><input type="checkbox" id="spacer" checked>Spacers</label><label><input type="checkbox" id="sub" checked>Substrate</label>
      <label><input type="checkbox" id="pdn" checked>Supply feeds</label><label><input type="checkbox" id="flow" checked>Heat flow</label>
    </div>
  </div>
  <div>
    <table><thead><tr><th>Show up to</th><th>Peak K</th><th>z share</th></tr></thead><tbody id="tiers"></tbody></table>
  </div>
</div>
</div>
<script>
const DATA = __DATA__;
const $ = id => document.getElementById(id), M = DATA.meta, G = DATA.geom, N = M.grid_n, TIERS = DATA.tiers;
const cv = $('cv'), ink = $('ink'), pen = ink.getContext('2d');
const clamp = (v, a, b) => Math.max(a, Math.min(b, v)), mix = (a, b, t) => a + (b - a) * t, on = k => $(k).checked,
  sum = l => l.reduce((x, v) => x + v, 0);
let MODE = 'T';

// ---------- colour ----------
const lut = s => s.match(/.{6}/g).map(h => [0, 2, 4].map(i => parseInt(h.substr(i, 2), 16)));
const MAPS = { T: lut('__INFERNO__'), z: lut('__VIRIDIS__'), drop: lut('0d101a1d2c5a35619b6fb3c9d9eed0fff6c8') };
function sample(map, x) {
  const p = clamp(x, 0, 1) * (map.length - 1), i = Math.min(map.length - 2, p | 0);
  return map[i].map((v, k) => v + (map[i + 1][k] - v) * (p - i));
}
const flat = f => TIERS.flatMap(t => t[f].flat()).filter(v => v !== null);
const range = a => a.reduce((r, v) => [Math.min(r[0], v), Math.max(r[1], v)], [Infinity, -Infinity]);
const zs = flat('z').sort((a, b) => b - a), cut = zs[Math.ceil(zs.length / 10) - 1], topZ = zs.filter(v => v >= cut);

// ---------- temperature field: solved at a few leakage scales up to s_lo, and the solver's own iterates past s_hi ----------
const DY = DATA.dynamics, solved = !DY.missing;
const unpack = b64 => { const b = atob(b64); return Float64Array.from({ length: b.length / 2 }, (_,
  i) => (b.charCodeAt(2 * i) | b.charCodeAt(2 * i + 1) << 8) / 50 + 273.15); };
const SAFE = Float64Array.from(flat('T')), SOLVES = solved ? DY.T.map(unpack) : [], RUNS = solved ? DY.runaway.T.map(unpack) : [];
let tiles = 0;
for (const t of TIERS) t.ix = t.T.map(row => row.map(v => v === null ? -1 : tiles++));
const blend = (a, b, f) => a.map((v, i) => v + (b[i] - v) * f), peak = a => a.reduce((m, v) => Math.max(m, v), 0);
/** Position of leakage scale s between the solves, which are evenly spaced in sqrt(1 - s / s_lo). */
const knot = s => (1 - Math.sqrt(Math.max(0, 1 - s / M.s_lo))) * (SOLVES.length - 1);
const between = (list, p) => { const i = clamp(Math.floor(p), 0, list.length - 2); return [list[i], list[i + 1], p - i]; };
function fieldAt(s) { return !solved || s >= M.s_lo - 1e-6 ? SAFE : blend(...between(SOLVES, knot(s))); }
const leakAt = s => { const [a, b, f] = between(DY.leak_W, clamp(knot(s), 0, SOLVES.length - 1)); return mix(a, b, f); };
let T = SAFE, run = null;                                               // run: the runaway replay, while it plays
const span = Math.max(M.s_hi * 1.13, (M.ideal_s_star || 0) * 1.07);     // the leakage axis of the curve and of the floor dial

const RANGE = { T: range([...SAFE, ...(SOLVES[0] || [])]), z: range(zs),
  drop: DY.drop_mV && range(DY.drop_mV.flat(2).filter(v => v !== null)) };
/** Map colour of a tile; the fourth value is above 128 where the tile should also glow. */
function colour(t, r, c) {
  if (MODE === 'top') return t.z[r][c] >= cut ? [255, 116, 24, 152] : [66, 74, 92, 128];
  const v = MODE === 'T' ? T[t.ix[r][c]] : MODE === 'z' ? t.z[r][c] : DY.drop_mV[t.tier][r][c], [a, b] = RANGE[MODE];
  return [...sample(MAPS[MODE], (v - a) / Math.max(b - a, 1e-12)), MODE === 'T' ? 128 + 127 * clamp((v - b) / 90, 0, 1) : 128];
}

// ---------- geometry: the die is D wide, x along columns, y along rows, z up ----------
const D = 10, ZX = 8, FILM = 20, UM = D / G.die_um, PKG = 7, SUB = 0.7, BALL = 0.36, FLOOR = -0.66;
const MAT = { floor: 0, solder: 1, copper: 2, gold: 3, board: 4, die: 5, block: 6, glass: 7, film: 8, tim: 9, lid: 10, ceramic: 11,
  section: 12 };
const active = (t, r, c) => t.T[r][c] !== null;

// A vertex is (P, N, B) and lands at centre + P * half - B * bevel, so one shader draws every chamfered solid.
const quad = (out, a, b, c, d) => out.push(...a, ...b, ...c, ...a, ...c, ...d);
function boxMesh() {
  const out = [], S2 = [-1, 1];
  const v = (P, a) => [...P, ...P.map((p, i) => i === a ? p : 0), ...P.map((p, i) => i === a ? 0 : p)];
  for (let a = 0; a < 3; a++) {
    const b = (a + 1) % 3, c = (a + 2) % 3, at = (x, y, z) => { const P = []; P[a] = x; P[b] = y; P[c] = z; return P; };
    for (const s of S2) {
      quad(out, v(at(s, -1, -1), a), v(at(s, 1, -1), a), v(at(s, 1, 1), a), v(at(s, -1, 1), a));
      for (const q of S2) quad(out, v(at(s, q, -1), a), v(at(s, q, 1), a), v(at(s, q, 1), b), v(at(s, q, -1), b));
    }
  }
  for (const x of S2) for (const y of S2) for (const z of S2) out.push(...v([x, y, z], 0), ...v([x, y, z], 1), ...v([x, y, z], 2));
  return out;
}
function roundMesh(n, rings) {                                          // rings: [radius, z, normal r, normal z, bevel r, bevel z]
  const out = [], v = (i, [r, z, nr, nz, br, bz]) => {
    const a = i / n * 2 * Math.PI, x = Math.cos(a), y = Math.sin(a);
    return [r * x, r * y, z, nr * x, nr * y, nz, br * x, br * y, bz];
  };
  for (let k = 0; k + 1 < rings.length; k++) for (let i = 0; i < n; i++)
    quad(out, v(i, rings[k]), v(i + 1, rings[k]), v(i + 1, rings[k + 1]), v(i, rings[k + 1]));
  return out;
}
const SPHERE = Array.from({ length: 13 }, (_, i) => { const a = i / 12 * Math.PI, s = Math.sin(a), c = -Math.cos(a);
  return [s, c, s, c, 0, 0]; });
const DRUM = [[0, -1, 0, -1, 0, 0], [1, -1, 0, -1, 1, 0], [1, -1, 1, 0, 0, -1], [1, 1, 1, 0, 0, 1], [1, 1, 0, 1, 1, 0], [0, 1, 0, 1, 0, 0]];

/** Chamfered solid over the cells of an n x n grid (size wide) where inside(r, c) holds. */
function prismMesh(n, size, inside) {
  const out = [], at = i => (i / n - 0.5) * size, has = (r, c) => r >= 0 && c >= 0 && r < n && c < n && inside(r, c);
  const edges = [], pull = {}, id = (x, y) => y * (n + 1) + x;
  for (let r = 0; r < n; r++) for (let c = 0; c < n; c++) if (has(r, c)) {
    for (const [nx, ny, p, q] of [[1, 0, [c + 1, r], [c + 1, r + 1]], [-1, 0, [c, r], [c, r + 1]],
                                  [0, 1, [c, r + 1], [c + 1, r + 1]], [0, -1, [c, r], [c + 1, r]]]) {
      if (has(r + ny, c + nx)) continue;
      edges.push([nx, ny, p, q]);
      for (const [x, y] of [p, q]) { const o = pull[id(x, y)] ??= [0, 0]; o[0] = clamp(o[0] + nx, -1, 1); o[1] = clamp(o[1] + ny, -1, 1); }
    }
  }
  const cap = ([x, y], s) => [at(x), at(y), s, 0, 0, s, ...(pull[id(x, y)] || [0, 0]), 0];
  for (const [nx, ny, p, q] of edges) {
    const side = ([x, y], s) => [at(x), at(y), s, nx, ny, 0, 0, 0, s];
    quad(out, side(p, -1), side(q, -1), side(q, 1), side(p, 1));
    for (const s of [-1, 1]) quad(out, side(p, s), side(q, s), cap(q, s), cap(p, s));
  }
  for (let r = 0; r < n; r++) for (let c = 0; c < n; c++) if (has(r, c))
    for (const s of [-1, 1]) quad(out, cap([c, r], s), cap([c + 1, r], s), cap([c + 1, r + 1], s), cap([c, r + 1], s));
  return out;
}

// ---------- motion: every quantity the scene depends on is a spring that chases its target ----------
let seed = 7;
const rnd = () => (seed = seed * 16807 % 2147483647) / 2147483647;     // fixed seed: the same page every time
const START = { gap: 52, zoom: 100, yaw: 38, tilt: 37 }, view = { ...START };
const PARTS = ['lid', 'via', 'spacer', 'sub', 'pdn', 'flow'], TOP = TIERS.length, live = {};
let shown = TOP, open = true, lively = false, clock = 0, dirty = true;   // lively: the renderer is fast enough to animate
const at = k => live[k].x;
const spring = (k, x, stiff, damp) => { live[k] = { x, v: 0, to: x, next: x, wait: 0, stiff, damp }; };
for (let i = 0; i <= TOP + 1; i++) spring('g' + i, START.gap * .045, 62, 9.6);      // gap below tier i, then below the TIM and the lid
for (let i = 0; i < TOP; i++) spring('t' + i, 1, 60, 15);
for (const k of PARTS) spring(k, +on(k), 60, 15);
for (const [k, x] of Object.entries({ zoom: START.zoom, yaw: START.yaw, tilt: START.tilt, px: 0, py: 0, low: 0, cut: PKG + 1, lift: 1,
  s: M.s_lo })) spring(k, x, 34, 11.4);
function aim(k, to, wait = 0) {
  const L = live[k]; L.next = to; L.wait = wait; dirty = true;
  if (!wait || !lively) L.to = to;
  if (!lively) { L.x = to; L.wait = L.v = 0; }
}
function snap(k, x) { Object.assign(live[k], { x, v: 0, to: x, next: x, wait: 0 }); dirty = true; }
/** Advance every spring by dt seconds; true while anything still moves. */
function tick(dt) {
  let moving = false;
  for (const k in live) {
    const L = live[k];
    if (L.wait > 0) { moving = true; if ((L.wait -= dt) <= 0) L.to = L.next; }
    if (L.x === L.to && !L.v) continue;
    for (let i = 0; i < 4; i++) { L.v += ((L.to - L.x) * L.stiff - L.v * L.damp) * dt / 4; L.x += L.v * dt / 4; }
    const tol = Math.max(1, Math.abs(L.to)) * 6e-4;
    if (Math.abs(L.to - L.x) < tol && Math.abs(L.v) < tol * 6) { L.x = L.to; L.v = 0; dirty = true; } else moving = true;
  }
  return moving;
}
/** Send the layers to the open or closed state one after the other: top first when opening, bottom first when closing. */
function spread(step) {
  const g = open ? view.gap * .045 : 0;
  for (let i = 0; i <= TOP + 1; i++) aim('g' + i, g, step * (open ? TOP + 1 - i : i));
}

/** Every solid in the scene for the present state of the springs. */
function layout() {
  const L = { tiers: [], prisms: [], box: [], ball: [], drum: [], slabs: [] }, gap = i => Math.max(0, at('g' + i));
  const lattice = (n, half, f) => { for (let i = 0; i < n; i++) for (let j = 0; j < n;
    j++) f(((i + .5) / n * 2 - 1) * half, ((j + .5) / n * 2 - 1) * half, i, j); };
  const cell = v => Math.floor((v / D + 0.5) * N), id = (i, p) => i + clamp(1 - p, 0, .99);          // a part's fraction dissolves it
  const sub = at('sub'), via = at('via'), feed = M.pdn ? at('pdn') : 0, lid = at('lid'), spacer = at('spacer');
  let z = SUB + 0.3 + gap(0) * .55 * at('lift'), low = z;
  if (sub > .01) {
    const f = id(0, sub);
    L.box.push([0, 0, SUB / 2, PKG, PKG, SUB / 2, 0.05, MAT.board, f]);
    if (sub > .5) L.slabs.push({ k: MAT.board, half: PKG, z0: 0, z1: SUB });
    lattice(14, PKG, (x, y) => L.ball.push([x, y, -0.31, BALL, BALL, 0.35, 0, MAT.solder, f]));
    for (const sx of [-1, 1]) for (const sy of [-1, 1]) for (const x of [5.55, 6.02, 6.49]) for (const y of [5.6,
      6.34]) {   // decoupling capacitors
      L.box.push([sx * x, sy * y, SUB + .12, .13, .17, .11, .02, MAT.ceramic, f]);
      for (const e of [-1, 1]) L.box.push([sx * x, sy * y + e * .21, SUB + .125, .14, .06, .125, .025, MAT.solder, f]);
    }
    const p = D / G.feeds, tall = z - SUB - .08;                        // pathfind: supply pads are half a feed pitch wide
    if (feed > .01) lattice(G.feeds, D / 2, (x, y) => L.box.push([x, y, SUB + .04, p / 4, p / 4, .04, .02, MAT.gold, id(0, feed * sub)]));
    lattice(16, D / 2, (x, y, i, j) => {
      const fed = feed > .01 && [i, j].every(k => Math.abs((k + .5) * G.feeds / 16 % 1 - .5) < .25);
      if (fed) L.drum.push([x, y, SUB + .08 + tall * feed / 2, .1, .1, tall * feed / 2, .02, MAT.gold, id(0, feed * sub)]);
      else if (via > .01) L.ball.push([x, y, SUB + .15, .19, .19, .16, 0, MAT.solder, id(0, via * sub)]);
    });
  }
  L.lo = mix(low, FLOOR, clamp(sub, 0, 1)); L.hi = z;
  TIERS.forEach((t, i) => {
    const here = at('t' + i); if (here < .01) return;
    const film = i ? G.bond_um * UM * FILM : 0, h = (i ? G.tier_um : G.base_um) * UM * ZX, under = z, g = i ? gap(i) : 0;
    if (i) {
      z += g + (1 - here) * 7;                                          // a lifted tier leaves upwards while it dissolves
      if (via > .01 && g > 0.02) {                                      // pathfind joins tiers only where both are active
        const both = (x, y) => active(TIERS[i - 1], cell(y), cell(x)) && active(t, cell(y), cell(x)), hb = Math.min(.2, g) / 2 * via,
          f = id(0, via * here);
        lattice(16, D / 2, (x, y) => { if (both(x, y)) L.drum.push([x, y, under + hb, .085, .085, hb, .025, MAT.copper, f]); });
        lattice(6, D / 2, (x, y) => { if (both(x, y)) L.drum.push([x, y, under + g * via / 2, .042, .042, g * via / 2, 0, MAT.copper,
          f]); });
      }
      L.box.push([0, 0, z + film / 2, D / 2 + .05, D / 2 + .05, film / 2, 0, MAT.film, id(i, here)]);
    }
    const z0 = z + film, z1 = z0 + h, b = Math.min(.05, h / 5);
    L.prisms.push([t.mesh, (z0 + z1) / 2, h / 2, b, MAT.die, id(i, here)]);
    if (t.gapMesh && spacer > .01) L.prisms.push([t.gapMesh, (z0 + z1) / 2 + (1 - spacer) * 1.6, h / 2, b,
      G.spacer_k >= 20 ? MAT.block : MAT.glass, id(i, here * spacer)]);
    if (here > .5) { L.tiers.push({ t, under, z0, z1 }); L.slabs.push({ k: MAT.die, t, half: D / 2, z0, z1 }); }
    L.hi = mix(L.hi, z1, clamp(here, 0, 1)); z = here > .5 ? z1 : under;
  });
  if (lid > .01) {                                                      // a quarter is cut away so the top die stays in sight
    const away = (1 - lid) * 8, a = z + gap(TOP) * .8 + away * .6, b = a + .2 + gap(TOP + 1) * .8 + away * .4;
    L.prisms.push([lidMesh[0], a + .1, .1, .04, MAT.tim, id(0, lid)], [lidMesh[1], b + .4, .4, .09, MAT.lid, id(0, lid)],
      [lidMesh[2], b + 1.02, .3, .13, MAT.lid, id(1, lid)]);
    if (lid > .5) L.slabs.push({ k: MAT.tim, half: 4.85, z0: a, z1: a + .2 }, { k: MAT.lid, half: 6.7, z0: b, z1: b + .8 },
      { k: MAT.lid, half: 5.4, z0: b + .72, z1: b + 1.32 });
    L.hi = mix(L.hi, b + 1.32, clamp(lid, 0, 1));
  }
  return L;
}

// ---------- shaders ----------
const fl = v => v.toFixed(4);                                          // a GLSL float literal
const VERT = `#version 300 es
layout(location=0) in vec3 aP; layout(location=1) in vec3 aN; layout(location=2) in vec3 aB;
layout(location=3) in vec3 iC; layout(location=4) in vec3 iH; layout(location=5) in vec3 iM;
uniform mat4 uVP; out vec3 vP, vN, vL; flat out vec3 vM; flat out vec3 vH;
void main() { vL = aP * iH - aB * iM.x; vP = iC + vL; vN = aN; vM = iM; vH = iH; gl_Position = uVP * vec4(vP, 1.); }`;
const NOISE = `
float ign(vec2 p, float f) { return fract(52.9829189 * fract(dot(p, vec2(.06711056, .00583715))) + f * .61803399); }`;
const SHADOW = `#version 300 es
precision highp float; flat in vec3 vM; in vec3 vP; uniform float uF, uCut; ${NOISE}
void main() { if (vP.y > uCut) discard; float a = vM.y > 6.5 && vM.y < 7.5 ? .2 : vM.y > 7.5 && vM.y < 8.5 ? .22 : 1.;
  a *= 1. - fract(vM.z + 1e-3); if (ign(gl_FragCoord.yx, uF) > a) discard; }`;
const FRAG = `#version 300 es
precision highp float; precision highp int; precision highp sampler2DShadow;
in vec3 vP, vN, vL; flat in vec3 vM; flat in vec3 vH; out vec4 o;
uniform vec3 uEye, uKey, uDome; uniform vec4 uAz, uXi, uBridge; uniform vec2 uRes; uniform float uF, uCut, uFilm; uniform vec4 uDial;
uniform mat4 uKeyM, uDomeM; uniform sampler2DShadow uKeyS, uDomeS; uniform sampler2D uHeat, uBoard, uEtch, uPlate;
uniform int uNB, uSolid, uBalls; uniform vec4 uLo[12], uHi[12];
const float D = ${fl(D)}, N = ${fl(N)}, PI = 3.14159265; ${NOISE}
float h21(vec2 p) { vec3 q = fract(vec3(p.xyx) * .1031); q += dot(q, q.yzx + 33.33); return fract((q.x + q.y) * q.z); }
float vn(vec2 p) { vec2 i = floor(p), f = fract(p); f *= f * (3. - 2. * f);
  return mix(mix(h21(i), h21(i + vec2(1, 0)), f.x), mix(h21(i + vec2(0, 1)), h21(i + 1.), f.x), f.y); }
vec3 lin(vec3 c) { return pow(c, vec3(2.2)); }
vec4 tile(int t, vec2 p) { ivec2 q = ivec2(clamp(floor((p / D + .5) * N), 0., N - 1.));
  vec4 h = texelFetch(uHeat, ivec2(q.x, q.y + t * int(N)), 0);
  return vec4(lin(h.rgb), h.a); }
float panel(vec2 p, vec2 c, vec2 h) { vec2 d = abs(p - c) - h; return smoothstep(.12, -.12, max(d.x, d.y)); }
vec3 toAz(vec3 d) { return vec3(dot(d.xy, uAz.xy), dot(d.xy, uAz.zw), d.z); }                 // lights stand still, the package turns
vec3 studio(vec3 w, float boxes) {
  vec3 d = toAz(w), c = mix(vec3(.05, .052, .058), vec3(.2, .21, .235), smoothstep(-.15, .9, d.z));
  if (d.z > .02) c += boxes * 8. * vec3(1., .96, .9) * panel(d.xy / d.z, vec2(-.5, -.55), vec2(.7, .42));
  if (d.x < 0.) c += boxes * 5. * vec3(1., .82, .62) * panel(d.yz / -d.x, vec2(.25, .55), vec2(.28, .5));
  if (d.x > 0.) c += boxes * 5. * vec3(.62, .8, 1.) * panel(d.yz / d.x, vec2(-.7, .6), vec2(.4, .45));
  return c + boxes * 1.4 * step(0., d.y) * panel(d.xz / max(d.y, .01), vec2(.1, .5), vec2(.7, .16)); }
const vec3 CU = vec3(.92, .47, .27), AU = vec3(1., .74, .34), SN = vec3(.8, .8, .82);
/** The margin dial on the floor: lit up to the present leakage scale, red where no operating point exists. */
vec3 dial(vec2 w) {
  vec2 p = vec2(dot(w, uAz.xy), dot(w, uAz.zw)); float r = length(p); if (r < 10.6 || r > 11.75) return vec3(0);
  float f = (mod(atan(-p.x, p.y), 2. * PI) - .7854) / 4.7124; if (f < 0. || f > 1.) return vec3(0);
  float band = smoothstep(10.68, 10.74, r) * smoothstep(11.2, 11.14, r), at = 11. * 4.7124;
  vec3 c = mix(vec3(.05, .5, .2), vec3(1., .5, .06), smoothstep(.55, .97, f / uDial.y)); if (f > uDial.y) c = vec3(1., .09, .03);
  float seg = smoothstep(.05, .09, abs(fract(f * 96.) - .5)); vec3 o = band * seg * c * (f < uDial.x ? 1.25 : f > uDial.z ? .16 : .035);
  float tick = max(smoothstep(.07, .03, abs(f - uDial.y) * at), smoothstep(.07, .03, abs(f - uDial.w) * at));
  return o + tick * smoothstep(11.7, 11.65, r) * vec3(.8) + band * smoothstep(.16, .06, abs(f - uDial.x) * at) * c * 2.; }
/** What a ray sees: the scene's slabs with rough shading, the floor, or the studio. */
vec3 look(vec3 ro, vec3 rd, float boxes) {
  float best = 1e9; vec3 col = vec3(0), inv = 1. / (rd + vec3(1e-6)); bool hit = false;
  for (int i = 0; i < uNB; i++) {
    vec3 a = (uLo[i].xyz - ro) * inv, b = (vec3(uHi[i].x, min(uHi[i].y, uCut), uHi[i].z) - ro) * inv, lo = min(a, b), hi = max(a, b);
    float t = max(lo.x, max(lo.y, lo.z)); if (t < 1e-3 || t > min(hi.x, min(hi.y, hi.z)) || t > best) continue;
    vec3 p = ro + rd * t; int k = int(uLo[i].w); bool flatHit = lo.z >= t; vec3 c;
    if (k == ${MAT.die}) { vec4 h = tile(int(uHi[i].w), p.xy); if (h.a < .1) { if (uSolid == 0) continue; h.rgb = vec3(.16); }
      c = flatHit ? (rd.z < 0. ? h.rgb * .85 : vec3(.045, .05, .058)) : vec3(.05) + h.rgb * .22; }
    else if (k == ${MAT.board}) c = flatHit && rd.z < 0. ? vec3(.012, .04, .032) : vec3(.05, .05, .035);
    else { if (p.x > 0. && p.y > 0.) continue; c = k == ${MAT.lid} ? CU * (flatHit ? .3 : .22) : vec3(.3); }
    best = t; col = c; hit = true; }
  if (hit) return col;
  if (rd.z < 0.) { vec2 q = ro.xy + rd.xy * ((${fl(FLOOR)} - ro.z) / rd.z), g = abs(q);
    return vec3(.15, .15, .16) * smoothstep(${fl(PKG - 1.2)}, ${fl(PKG + 1)}, max(g.x, g.y)) + .012 + dial(q) * .7; }
  return studio(rd, boxes); }
/** Solder balls seen in the polished floor: the ray crosses at most a few cells of the ball grid. */
bool balls(vec3 ro, vec3 rd, out vec3 n) {
  float pitch = ${fl(PKG * 2)} / 14.;
  for (int i = 0; i < 6; i++) { vec2 p = ro.xy + rd.xy * (float(i) * .12 / max(rd.z, .12)), c = (floor(p / pitch) + .5) * pitch;
    if (max(abs(c.x), abs(c.y)) > ${fl(PKG)}) continue;
    vec3 q = ro - vec3(c, -.31); float b = dot(q, rd), e = b * b - dot(q, q) + ${fl(BALL * BALL)};
      if (e > 0. && -b - sqrt(e) > 0.) { n = normalize(q + rd * (-b - sqrt(e))); return true; } }
  return false; }
float lit(sampler2DShadow s, mat4 m, vec3 p) { vec3 q = (m * vec4(p, 1.)).xyz * .5 + .5;
  return any(greaterThan(abs(q.xy - .5), vec2(.5))) ? 1. : texture(s, vec3(q.xy, q.z)); }
vec3 backdrop() { vec2 p = gl_FragCoord.xy / uRes - vec2(.5, .56);
  return mix(vec3(.05, .051, .056), vec3(.006, .0062, .0075), smoothstep(.0, .72, length(p * vec2(1., .95)))); }

void main() {
  int m = int(vM.y + .5); if (m != ${MAT.floor} && m != ${MAT.section} && vP.y > uCut) discard; float warm = 0.;
    vec3 n = normalize(vN), v = normalize(uEye - vP), T = vec3(1, 0, 0);
  vec3 alb = vec3(.2), f0 = vec3(.04), glow = vec3(0); float a = 1.; vec2 rough = vec2(.3); bool up = n.z > .7;
  if (m == ${MAT.floor}) {
    if (length(vP.xy) > 27.) { o = vec4(backdrop(), 0.); return; }
    alb = vec3(.03, .031, .034); f0 = vec3(.04); rough = vec2(.13);
    float e = texture(uPlate, vP.xy / 44. + .5).r; alb += .1 * e; f0 *= 1. - .6 * e;
  } else if (m == ${MAT.solder}) { alb = vec3(0); f0 = SN; rough = vec2(.2 + .14 * vn(vP.xy * 9. + vP.z * 7.));
  } else if (m == ${MAT.copper}) { alb = vec3(0); f0 = CU; rough = vec2(.26);
  } else if (m == ${MAT.gold}) { alb = vec3(0); f0 = AU; rough = vec2(.24 + .1 * vn(vP.xy * 14.)); glow = AU * .07;
  } else if (m == ${MAT.ceramic}) { alb = vec3(.3, .19, .11); rough = vec2(.42);
  } else if (m == ${MAT.board}) {
    if (up) {
      vec2 uv = vP.xy / ${fl(2 * PKG)} + .5, e = vec2(1. / 2048., 0); vec3 t = texture(uBoard, uv).rgb;
      vec2 slope = vec2(texture(uBoard, uv + e).r - texture(uBoard, uv - e).r, texture(uBoard, uv + e.yx).r - texture(uBoard, uv - e.yx).r);
      n = normalize(n - vec3(slope * .55, 0) + (vec3(vn(vP.xy * 40.), vn(vP.yx * 40. + 9.), .5) - .5) * .03 * smoothstep(.05, .01,
        fwidth(vP.x)));
      alb = mix(vec3(.007, .03, .024), vec3(.03, .115, .078), t.r); rough = vec2(.3);
      alb = mix(alb, vec3(0), t.g); f0 = mix(vec3(.045), AU, t.g); alb = mix(alb, vec3(.7), t.b); }
    else { float y = (vP.z / ${fl(SUB)}); float cu = 0.;
      for (int i = 1; i < 6; i++) cu = max(cu, smoothstep(.022, .008, abs(y - float(i) / 6.)));
      float weave = vn(vec2((vP.x + vP.y) * 16., y * 26.)); alb = mix(vec3(.07, .062, .036) * (.6 + .6 * weave), vec3(.008, .032,
        .026), step(.44, abs(y - .5)));
      alb = mix(alb, CU * .25, cu); f0 = mix(f0, CU * .7, cu); rough = vec2(.45); }
  } else if (m == ${MAT.die}) {
    int t = int(vM.z + 1e-3); vec4 h = tile(t, vP.xy - n.xy * .03); vec2 q = (vP.xy / D + .5) * N, w = fwidth(q); float aa = max(w.x, w.y);
    bool organic = t == 0 && uBridge.y > 0. && (q.y < uBridge.x || q.y > uBridge.y || q.x < uBridge.z || q.x > uBridge.w);
    if (up) {
      vec2 f = abs(fract(q) - .5); float seam = smoothstep(.5 - .02 - aa, .5 - .02, max(f.x, f.y));
      float fine = 1. - smoothstep(.02, .1, aa), cell = h21(floor(q * vec2(4., 5.)) + float(t) * 71.), row = h21(floor(q * vec2(2.,
        22.)) + 5.);
      float strap = pow(.5 + .5 * cos(q.x * 6.2831853 * 4.), 10.);
      float ink = 1. - .42 * seam + fine * ((cell - .5) * .13 + (row - .5) * .09 + strap * .1);
      alb = h.rgb * .19 * ink; glow = h.rgb * ink * (.5 + max(h.a - .51, 0.) * 3.6); f0 = vec3(.05) + fine * strap * .05;
        rough = vec2(.17); warm = dot(h.rgb, vec3(.3, .6, .1));
      n = normalize(n + vec3((step(.0, fract(q) - .5) * 2. - 1.) * smoothstep(.42, .5, f) * .1, 0));
      if (t == 0 && uBridge.y > 0.) { vec2 lo = q - uBridge.zx, hi = uBridge.wy - q; float d = min(min(lo.x, lo.y), min(hi.x, hi.y));
        float dash = step(.45, fract((abs(lo.x) < .08 || abs(hi.x) < .08 ? q.y : q.x) * 1.6));
          if (abs(d) < .055) { glow = mix(glow, vec3(.9), dash); alb = vec3(0); } }
    } else {
      float y = vL.z / vH.z * .5 + .5, saw = vn(vec2((vP.x + vP.y) * 3., vP.z * 60.)); float beol = smoothstep(.72, .76, y);
      alb = organic ? vec3(.03, .06, .04) : vec3(.05, .057, .07) * (.75 + .5 * saw); f0 = organic ? vec3(.04) : vec3(.2, .215, .24);
        rough = vec2(.22 + .16 * saw);
      float lay = step(.5, fract(y * 18.)); alb = mix(alb, mix(vec3(.05), CU * .3, lay), beol); glow = h.rgb * (beol * .5 + .1 * y * y); }
  } else if (m == ${MAT.block}) {
    float mill = vn(vec2((vP.x + vP.y) * 1.3, (vP.x - vP.y) * 34.)); alb = vec3(.2, .21, .225) * (.86 + .2 * mill);
      f0 = vec3(.2, .21, .225); T = normalize(vec3(1, 1, 0)); rough = vec2(.34, .55);
    if (!up) { rough = vec2(.32); alb *= .55; }
  } else if (m == ${MAT.glass} || m == ${MAT.film}) {
    float fr = pow(1. - abs(dot(n, v)), 4.); bool gl = m == ${MAT.glass};
    alb = gl ? vec3(.26, .33, .37) : vec3(.16, .42, .5); a = gl ? (up ? .24 : .4) + .5 * fr : (up ? .16 : .62); f0 = vec3(.06);
      rough = vec2(gl ? .3 + .15 * vn(vP.xy * 30.) : .08); glow = gl ? vec3(0) : vec3(.02, .07, .085) * (up ? .3 : 1.);
  } else if (m == ${MAT.tim}) { alb = vec3(.3, .31, .33); f0 = vec3(.3); rough = vec2(.5);
    n = normalize(n + (vec3(vn(vP.xy * 5.), vn(vP.yx * 5. + 3.), .5) - .5) * .12);
  } else if (m == ${MAT.section}) {                                   // the flat face of a cut: which solid holds this point?
    int k = -1, t = 0; float y = 0., rim = 0., px = fwidth(vP.z) + 1e-4;
    for (int i = 0; i < uNB; i++) { vec3 lo = uLo[i].xyz, hi = uHi[i].xyz; int kk = int(uLo[i].w);
      if (abs(vP.x) < hi.x && vP.z > lo.z && vP.z < hi.z) { k = kk; t = int(uHi[i].w); y = (vP.z - lo.z) / (hi.z - lo.z);
        rim = max(rim, smoothstep(2.2, .6, min(min(vP.z - lo.z, hi.z - vP.z), hi.x - abs(vP.x)) / px)); }
      else if (kk == ${MAT.die} && int(uHi[i].w) > 0 && abs(vP.x) < hi.x + .05 && vP.z <= lo.z && vP.z > lo.z - uFilm) k = ${MAT.film}; }
    if (k < 0) discard;
    if (k == ${MAT.die}) { vec4 h = tile(t, vec2(vP.x, uCut - .02)); float q = (vP.x / D + .5) * N;
      if (h.a < .1) { if (uSolid == 0) discard; alb = vec3(.3, .31, .33); }
      else { alb = h.rgb * .2; glow = h.rgb * (.62 + max(h.a - .51, 0.) * 3.6) * (1. - .3 * smoothstep(.47, .5, abs(fract(q) - .5)));
        warm = dot(h.rgb, vec3(.3, .6, .1));
        if (y > .8) glow *= .45 + .75 * step(.5, fract(y * 20.)); } }
    else if (k == ${MAT.board}) { float cu = 0.; for (int i = 1; i < 6; i++) cu = max(cu, smoothstep(.03, .012, abs(y - float(i) / 6.)));
      cu = max(cu, smoothstep(.06, .04, abs(fract(vP.x * .8) - .5)) * step(.17, y) * step(y, .83));
        alb = mix(vec3(.12, .105, .06), CU * .4, cu); f0 = mix(f0, CU, cu); glow = CU * .06 * cu; }
    else if (k == ${MAT.film}) { alb = vec3(.1, .3, .36); glow = vec3(.02, .09, .11); }
    else if (k == ${MAT.tim}) alb = vec3(.35); else { alb = CU * .3; f0 = CU; rough = vec2(.35); glow = CU * .05; }
    glow *= 1. - .7 * rim; alb *= 1. - .7 * rim;
  } else {
    float fade = smoothstep(.055, .012, fwidth(vP.y) + fwidth(vP.z)), br = mix(vn(vec2(vP.x * .5, vP.y * 9. + vP.z * 7.)),
      vn(vec2(vP.x * .7, vP.y * 60. + vP.z * 40.)) * .6 + vn(vec2(vP.x * 2., vP.y * 170.)) * .4, fade); alb = vec3(0);
      f0 = CU * (.8 + .25 * br); rough = vec2(.1, .3);
    n = normalize(n + vec3(0, (br - .5) * mix(.012, .07, fade), 0));
    if (vM.z >= 1. && up) { float e = texture(uEtch, vP.xy / 10.8 + .5).r; f0 *= 1. - .82 * e; alb = vec3(.03, .02, .016) * e; }
  }
  if (m != ${MAT.floor}) a *= 1. - fract(vM.z + 1e-3);
  if (a < .998 && ign(gl_FragCoord.xy + (m == ${MAT.film} ? 37.5 + floor(vM.z) * 11. : floor(vM.z) * 17.), uF) > a) discard;
  if (dot(n, v) < 0.) n = normalize(n - 1.05 * dot(n, v) * v);

  vec3 at = vP + normalize(vN) * .035;
  vec3 light = 2.5 * vec3(1., .965, .91) * max(dot(n, uKey), 0.) * lit(uKeyS, uKeyM, at)
    + 2. * studio(uDome, .3) * 1.5 * max(dot(n, uDome), 0.) * lit(uDomeS, uDomeM, at);
  float bz = uXi.x * 2. - 1.; vec3 ball = vec3(sqrt(max(0., 1. - bz * bz)) * vec2(cos(uXi.y * 6.2831853), sin(uXi.y * 6.2831853)), bz);
  vec3 bd = normalize(n * 1.001 + ball); if (m != ${MAT.floor}) light += .9 * look(at, bd, 0.) * (bd.z > 0. ? .8 : 1.);

  T = normalize(T - n * dot(T, n) + vec3(0, 1e-4, 0)); vec3 B = cross(n, T);
  vec2 r2 = rough * rough; float rr = sqrt(uXi.z / (1.0001 - uXi.z)), ph = uXi.w * 6.2831853;
  vec3 h = normalize(n + T * r2.x * min(rr, 4.) * cos(ph) + B * r2.y * min(rr, 4.) * sin(ph)), l = reflect(-v, h);
  if (dot(l, n) < 0.) l = reflect(l, n);
  vec3 F = f0 + (1. - f0) * pow(1. - clamp(dot(v, h), 0., 1.), 5.) * (1. - .7 * max(rough.x, rough.y)), spec, bn;
  if (m == ${MAT.floor} && uBalls == 1 && balls(at, l, bn)) { vec3 r = reflect(l, bn);
    spec = SN * (r.z < 0. ? vec3(.1) : studio(r, .3)); } else spec = look(at, l, m == ${MAT.floor} ? .3 : 1.);
  if (m == ${MAT.solder} || m == ${MAT.copper} || m == ${MAT.gold}) spec += (m == ${MAT.gold} ? .3 : .16) * light;
    // stands in for the bounces between crowded bumps
  vec3 c = alb * light * (1. - F) + min(spec, vec3(9.)) * F + glow;
  if (m == ${MAT.floor}) { float r = length(vP.xy); c = mix(c * smoothstep(34., 6., r) + backdrop() * .4, backdrop(), smoothstep(9.,
    27., r)) + dial(vP.xy); }
  o = vec4(c, warm);
}`;
const FULL = `#version 300 es
out vec2 uv; void main() { uv = vec2(gl_VertexID & 1, gl_VertexID >> 1) * 2.; gl_Position = vec4(uv * 2. - 1., 0, 1); }`;
const MEAN = `#version 300 es
precision highp float; in vec2 uv; out vec4 o; uniform sampler2D uA, uB; uniform float uK;
void main() { o = mix(texelFetch(uA, ivec2(gl_FragCoord.xy), 0), min(texelFetch(uB, ivec2(gl_FragCoord.xy), 0), 12.), uK); }`;
const BRIGHT = `#version 300 es
precision highp float; in vec2 uv; out vec4 o; uniform sampler2D uA;
void main() { vec4 c = vec4(0); ivec2 p = ivec2(gl_FragCoord.xy) * 2, m = textureSize(uA, 0) - 1; for (int i = 0; i < 4;
  i++) c += texelFetch(uA, min(p + ivec2(i & 1, i >> 1), m), 0) * .25;
  o = vec4(max(c.rgb - .75, 0.), c.a); }`;
const POST = `#version 300 es
precision highp float; in vec2 uv; out vec4 o; uniform sampler2D uA, uB; uniform vec2 uRes; uniform float uT, uWarm, uAir, uAlarm; ${NOISE}
vec3 neutral(vec3 c) { float x = min(c.r, min(c.g, c.b)), f = x < .08 ? x - 6.25 * x * x : .04; c -= f;
  float p = max(c.r, max(c.g, c.b)); if (p < .76) return c;
  float d = .24, q = 1. - d * d / (p + d - .76); c *= q / p; return mix(c, vec3(q), 1. - 1. / (.15 * (p - q) + 1.));
    }        // Khronos PBR Neutral: keeps map colours true
void main() {
  float own = texelFetch(uA, ivec2(gl_FragCoord.xy), 0).a;
  float air = uAir * textureLod(uB, uv - vec2(0., .04), 5.).a * (own > .01 ? .2 : 1.);
    // hot air bends the background, hardly the maps
  float x = gl_FragCoord.x + air * 1.5 * (sin(uv.y * 96. + uT * 7.) + sin(uv.y * 61. - uT * 5.1 + uv.x * 30.)), x0 = floor(x - .5);
    ivec2 last = ivec2(uRes) - 1;
  vec4 s = mix(texelFetch(uA, clamp(ivec2(x0, gl_FragCoord.y), ivec2(0), last), 0), texelFetch(uA, clamp(ivec2(x0 + 1.,
    gl_FragCoord.y), ivec2(0), last), 0), x - .5 - x0);
  vec3 c = s.rgb * (1. + uWarm * .22 * s.a * sin(uT * 2.4 - length(uv - .5) * 14.)), b = vec3(0);
  for (int l = 1; l < 6; l++) { vec2 e = exp2(float(l)) * 1.2 / uRes; for (int i = 0; i < 4;
    i++) b += textureLod(uB, uv + e * (vec2(i & 1, i >> 1) * 2. - 1.), float(l)).rgb * .25; }
  c = neutral((c + b * .055) * 1.12 + vec3(.5, .03, 0.) * uAlarm * smoothstep(.35, .95, length(uv - .5) * 1.3));
    c *= 1. - .3 * smoothstep(.45, .95, length(uv - .5) * 1.25);
  o = vec4(mix(c * 12.92, 1.055 * pow(max(c, 1e-5), vec3(1. / 2.4)) - .055, step(.0031308, c)) + (ign(gl_FragCoord.xy,
    3.) - .5) / 255., 1); }`;

const FLOW = `#version 300 es
layout(location=0) in vec4 iA; uniform mat4 uVP; uniform vec3 uSide; uniform vec2 uZ[10]; uniform float uT, uCut, uGain[10];
  out vec2 q; flat out vec4 col;
void main() { int k = int(iA.z); vec2 c = vec2(gl_VertexID & 1, gl_VertexID >> 1); q = c * 2. - 1.;
  float z0 = uZ[k].x, z1 = uZ[k].y, len = min(.62, (z1 - z0) * .45);
  float ph = fract(iA.w * 7.31 + uT * (.32 + .2 * iA.w)), z = mix(z0, z1 - len, ph);
    vec3 p = vec3(iA.xy, z + len * c.y) + uSide * q.x * .055;
  float a = sin(3.1416 * ph) * uGain[k] * smoothstep(.04, .5, z1 - z0) * (iA.y > uCut ? 0. : 1.);
  col = vec4(k == 0 ? vec3(.45, .75, 1.) : vec3(1., .62, .26), a); gl_Position = a < .003 ? vec4(2., 2., 2., 1.) : uVP * vec4(p, 1.); }`;
const GLOW = `#version 300 es
precision highp float; in vec2 q; flat in vec4 col; out vec4 o; uniform highp sampler2D uDepth;
void main() { if (gl_FragCoord.z > texelFetch(uDepth, ivec2(gl_FragCoord.xy), 0).r + 1e-5) discard;
  float a = col.a * exp(-q.x * q.x * 5.) * (.5 + .5 * q.y) * smoothstep(1., .8, q.y);
    o = vec4(mix(col.rgb, vec3(1), smoothstep(.55, 1., a)) * a, 1.); }`;

// ---------- renderer: one jittered light, lens and reflection sample per pass, averaged while the view rests ----------
const gl = cv.getContext('webgl2', { antialias: false, alpha: false, powerPreference: 'high-performance' });
const ready = !!(gl && gl.getExtension('EXT_color_buffer_float'));
const info = ready && gl.getExtension('WEBGL_debug_renderer_info');
const soft = !!info && /swiftshader|llvmpipe|software|basic render/i.test(gl.getParameter(info.UNMASKED_RENDERER_WEBGL));
const PASSES = soft ? 16 : 320, SM = 2048;
let P, inst, heat, board, etch, plate, streaks, shadows, target, lidMesh, floorMesh, W = 0, H = 0, dpr = 1, scene, count = 0,
  index = 0, queued = 0, cost = 1e3;

function program(vs, fs) {
  const p = gl.createProgram();
  for (const [type, src] of [[gl.VERTEX_SHADER, vs], [gl.FRAGMENT_SHADER, fs]]) { const s = gl.createShader(type);
    gl.shaderSource(s, src); gl.compileShader(s); gl.attachShader(p, s);
    if (!gl.getShaderParameter(s, gl.COMPILE_STATUS) && !gl.isContextLost()) throw new Error(gl.getShaderInfoLog(s)); }
  gl.linkProgram(p);
  if (!gl.getProgramParameter(p, gl.LINK_STATUS) && !gl.isContextLost()) throw new Error(gl.getProgramInfoLog(p));
  const u = {};
  for (let i = gl.getProgramParameter(p, gl.ACTIVE_UNIFORMS); i--;) { const n = gl.getActiveUniform(p, i).name;
    u[n.replace('[0]', '')] = gl.getUniformLocation(p, n); }
  return { p, u };
}
function mesh(data, instanced) {
  const vao = gl.createVertexArray(); gl.bindVertexArray(vao);
  gl.bindBuffer(gl.ARRAY_BUFFER, gl.createBuffer()); gl.bufferData(gl.ARRAY_BUFFER, new Float32Array(data), gl.STATIC_DRAW);
  for (let i = 0; i < 3; i++) { gl.enableVertexAttribArray(i); gl.vertexAttribPointer(i, 3, gl.FLOAT, false, 36, i * 12); }
  const m = { vao, n: data.length / 9 };
  if (instanced) {
    m.buf = gl.createBuffer(); gl.bindBuffer(gl.ARRAY_BUFFER, m.buf);
    for (let i = 3; i < 6; i++) { gl.enableVertexAttribArray(i); gl.vertexAttribPointer(i, 3, gl.FLOAT, false, 36, (i - 3) * 12);
      gl.vertexAttribDivisor(i, 1); }
  }
  return m;
}
function texture(internal, w, h, format, type, filter, data = null) {
  const t = gl.createTexture(); gl.bindTexture(gl.TEXTURE_2D, t);
  gl.texImage2D(gl.TEXTURE_2D, 0, internal, w, h, 0, format, type, data);
  for (const k of [gl.TEXTURE_MIN_FILTER, gl.TEXTURE_MAG_FILTER]) gl.texParameteri(gl.TEXTURE_2D, k, filter);
  for (const k of [gl.TEXTURE_WRAP_S, gl.TEXTURE_WRAP_T]) gl.texParameteri(gl.TEXTURE_2D, k, gl.CLAMP_TO_EDGE);
  return t;
}
function painted(size, span, paint) {                                   // canvas drawn in scene units, origin at the package centre
  const c = document.createElement('canvas'), g = c.getContext('2d'); c.width = c.height = size;
  g.fillStyle = '#000'; g.fillRect(0, 0, size, size); g.setTransform(size / span, 0, 0, size / span, size / 2, size / 2); paint(g);
  const t = gl.createTexture(), x = gl.getExtension('EXT_texture_filter_anisotropic'); gl.bindTexture(gl.TEXTURE_2D, t);
  gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA8, gl.RGBA, gl.UNSIGNED_BYTE, c); gl.generateMipmap(gl.TEXTURE_2D);
  gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR_MIPMAP_LINEAR);
    if (x) gl.texParameteri(gl.TEXTURE_2D, x.TEXTURE_MAX_ANISOTROPY_EXT, 8);
  return t;
}
/** Board artwork: red is copper under the solder mask, green is bare gold, blue is silkscreen. */
function paintBoard(g) {
  const dot = (x, y, r, s) => { g.fillStyle = s; g.beginPath(); g.arc(x, y, r, 0, 7); g.fill(); };
  g.lineJoin = 'round'; g.lineCap = 'round';
  for (let side = 0; side < 4; side++) {
    g.save(); g.rotate(side * Math.PI / 2);
    for (let i = -26; i <= 26; i++) {
      const x = i * .165, far = Math.abs(i) % 3, x2 = i * .186, y2 = 6.76 - far * .2, y = 5.62 + (26 - Math.abs(i)) * .012;
      g.strokeStyle = '#f00'; g.lineWidth = .045; g.beginPath(); g.moveTo(x, 5.3); g.lineTo(x, y); g.lineTo(x2, y + Math.abs(x2 - x));
        g.lineTo(x2, y2); g.stroke();
      g.fillStyle = '#0f0'; g.fillRect(x - .042, 5.17, .084, .27);
      dot(x2, y2, .07, '#0f0'); dot(x2, y2, .03, '#000');
    }
    g.strokeStyle = '#f00'; g.lineWidth = .03;
    for (let i = 0; i < 16; i++) { g.beginPath(); g.moveTo(i * .31 - 4.7, 0); g.lineTo(i * .31 - 4.7, 4.9); g.stroke(); }
    for (const x of [5.55, 6.02, 6.49]) for (const y of [5.6, 6.34]) for (const e of [-.21, .21]) {
      g.fillStyle = '#0f0'; if (side % 2) g.fillRect(y + e - .09, x - .17, .18, .34); else g.fillRect(x - .17, y + e - .09, .34, .18);
    }
    g.restore();
  }
  for (let i = 0; i < 16; i++) for (let j = 0; j < 16; j++) dot((i + .5) / 1.6 - 5, (j + .5) / 1.6 - 5, .235, '#0f0');
  g.strokeStyle = '#00f'; g.lineWidth = .035;
  for (const [a, b] of [[-1, -1], [1, -1], [-1, 1], [1, 1]]) { g.beginPath(); g.moveTo(a * 5.06, b * 4.5);
    g.lineTo(a * 5.06, b * 5.06); g.lineTo(a * 4.5, b * 5.06); g.stroke(); }
  g.fillStyle = '#00f'; g.beginPath(); g.moveTo(-6.85, -6.85); g.lineTo(-6.45, -6.85); g.lineTo(-6.85, -6.45); g.fill();
}
function paintEtch(g) {
  g.fillStyle = '#f00'; g.textAlign = 'center';
  const face = 'Bahnschrift,"DIN Alternate","Segoe UI",sans-serif', line = (s, y, size,
    w = 600) => { g.font = `${w} ${size}px ${face}`; g.fillText(s, 0, y); };
  g.translate(-.6, -2.3); line('O3DT', 0, 1.7); line(`${M.tiers}-tier ${M.shape.replaceAll('_', ' ')}`, .95, .74, 400);
    line(`s* ${M.s_star}`, 1.8, .74, 400);
}

/** Engraving of the turntable plate: degree ring, centre lines and a millimetre scale. */
function paintPlate(g) {
  g.strokeStyle = '#f00'; g.fillStyle = '#f00'; g.textAlign = 'center'; g.textBaseline = 'middle';
  const ring = (r, w) => { g.lineWidth = w; g.beginPath(); g.arc(0, 0, r, 0, 7); g.stroke(); };
  ring(10.55, .03); ring(11.85, .03); ring(13.6, .05); ring(18.5, .03);
  for (let a = 0; a < 360; a += 2) {
    g.save(); g.rotate(a * rad); g.lineWidth = a % 10 ? .025 : .05; g.beginPath(); g.moveTo(0, 13.6);
      g.lineTo(0, a % 10 ? 13.85 : 14.1); g.stroke();
    if (a % 30 === 0) { g.font = '500 .62px Bahnschrift,"DIN Alternate","Segoe UI",sans-serif'; g.fillText(a + '°', 0, 14.65); }
    g.restore();
  }
  g.lineWidth = .025; for (const [x, y] of [[1, 0], [0, 1]]) { g.beginPath(); g.moveTo(-20 * x, -20 * y); g.lineTo(20 * x, 20 * y);
    g.stroke(); }
  const mm = D / (G.die_um / 1000);
  for (const side of [1, -1]) for (let i = -2; i <= 2; i++) { g.lineWidth = .05; g.beginPath(); g.moveTo(i * mm, side * 7.9);
    g.lineTo(i * mm, side * 8.3); g.stroke(); }
  for (const side of [1, -1]) { g.beginPath(); g.moveTo(-2 * mm, side * 8.1); g.lineTo(2 * mm, side * 8.1); g.stroke(); }
  g.font = '600 .8px Bahnschrift,"DIN Alternate","Segoe UI",sans-serif'; g.fillText(`${G.die_um / 1000} mm`, 0, 8.95);
}
/** Streak positions: tiles drawn in proportion to the solved heat crossing them, and the supply pads. */
function flowPoints() {
  const pts = [], total = solved ? sum(DY.flux_mW.at(-1).flat()) : 1;
  if (solved) DY.flux_mW.forEach((grid, i) => {
    const f = grid.flat().map(v => Math.max(0, v)), all = sum(f), want = Math.round(300 * all / total); let acc = 0, k = 0;
    f.forEach((v, j) => { for (acc += v / all * want; k + rnd() < acc;
      k++) pts.push((j % N + rnd()) / N * D - D / 2, ((j / N | 0) + rnd()) / N * D - D / 2, i + 1, rnd()); });
  });
  if (M.pdn) for (let r = 0; r < G.feeds; r++) for (let c = 0; c < G.feeds; c++) for (let i = 0; i < 12; i++)
    pts.push(((c + .27 + .46 * rnd()) / G.feeds - .5) * D, ((r + .27 + .46 * rnd()) / G.feeds - .5) * D, 0, rnd());
  const vao = gl.createVertexArray(); gl.bindVertexArray(vao); gl.bindBuffer(gl.ARRAY_BUFFER, gl.createBuffer());
  gl.bufferData(gl.ARRAY_BUFFER, new Float32Array(pts), gl.STATIC_DRAW); gl.enableVertexAttribArray(0);
    gl.vertexAttribPointer(0, 4, gl.FLOAT, false, 0, 0); gl.vertexAttribDivisor(0, 1);
  return { vao, n: pts.length / 4 };
}

function build() {
  gl.enable(gl.DEPTH_TEST);
  P = { scene: program(VERT, FRAG), shadow: program(VERT, SHADOW), mean: program(FULL, MEAN), bright: program(FULL, BRIGHT),
    post: program(FULL, POST), flow: program(FLOW, GLOW) };
  inst = { box: mesh(boxMesh(), 1), ball: mesh(roundMesh(24, SPHERE), 1), drum: mesh(roundMesh(18, DRUM), 1) };
  for (const t of TIERS) {
    t.mesh = mesh(prismMesh(N, D, (r, c) => active(t, r, c)));
    t.gapMesh = t.T.flat().includes(null) && mesh(prismMesh(N, D, (r, c) => !active(t, r, c)));
  }
  const notch = (r, c) => !(r && c);
  lidMesh = [9.7, 13.4, 10.8].map(s => mesh(prismMesh(2, s, notch)));
  floorMesh = mesh(boxMesh());
  heat = texture(gl.RGBA8, N, N * TIERS.length, gl.RGBA, gl.UNSIGNED_BYTE, gl.NEAREST);
  board = painted(2048, 2 * PKG, paintBoard); etch = painted(1024, 10.8, paintEtch); plate = painted(3072, 44, paintPlate);
    streaks = flowPoints();
  shadows = [0, 1].map(() => {
    const tex = texture(gl.DEPTH_COMPONENT24, SM, SM, gl.DEPTH_COMPONENT, gl.UNSIGNED_INT, gl.LINEAR), fb = gl.createFramebuffer();
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_COMPARE_MODE, gl.COMPARE_REF_TO_TEXTURE);
    gl.bindFramebuffer(gl.FRAMEBUFFER, fb); gl.framebufferTexture2D(gl.FRAMEBUFFER, gl.DEPTH_ATTACHMENT, gl.TEXTURE_2D, tex, 0);
    return { tex, fb };
  });
}
function resize() {
  const w = cv.clientWidth, h = cv.clientHeight, d = Math.min(2, window.devicePixelRatio || 1);
  if (w === W && h === H && d === dpr && target) return false;
  W = w; H = h; dpr = d;
  for (const c of [cv, ink]) { c.width = Math.round(W * dpr); c.height = Math.round(H * dpr); }
  if (!ready) return true;
  if (target) for (const t of target.all) { gl.deleteTexture(t.tex); gl.deleteFramebuffer(t.fb); }
  const make = (internal, type, cw, ch, filter) => {
    const tex = texture(internal, cw, ch, gl.RGBA, type, filter), fb = gl.createFramebuffer();
    gl.bindFramebuffer(gl.FRAMEBUFFER, fb); gl.framebufferTexture2D(gl.FRAMEBUFFER, gl.COLOR_ATTACHMENT0, gl.TEXTURE_2D, tex, 0);
    return { tex, fb };
  };
  const cw = cv.width, ch = cv.height, one = make(gl.RGBA16F, gl.HALF_FLOAT, cw, ch, gl.NEAREST);
  if (target) gl.deleteTexture(target.depth);
  const depth = texture(gl.DEPTH_COMPONENT24, cw, ch, gl.DEPTH_COMPONENT, gl.UNSIGNED_INT, gl.NEAREST);
  gl.framebufferTexture2D(gl.FRAMEBUFFER, gl.DEPTH_ATTACHMENT, gl.TEXTURE_2D, depth, 0);
  const mean = [0, 1].map(() => make(gl.RGBA32F, gl.FLOAT, cw, ch, gl.NEAREST)), glow = make(gl.RGBA16F, gl.HALF_FLOAT, cw >> 1,
    ch >> 1, gl.LINEAR);
  gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR_MIPMAP_LINEAR);
  target = { one, mean, glow, depth, all: [one, ...mean, glow] }; count = 0;
  return true;
}
function paintHeat() {
  const px = new Uint8Array(N * N * TIERS.length * 4);
  TIERS.forEach((t, k) => t.T.forEach((row, r) => row.forEach((v, c) => {
    if (v !== null) px.set(colour(t, r, c), ((k * N + r) * N + c) * 4);
  })));
  gl.bindTexture(gl.TEXTURE_2D, heat); gl.texSubImage2D(gl.TEXTURE_2D, 0, 0, 0, N, N * TIERS.length, gl.RGBA, gl.UNSIGNED_BYTE, px);
}

const dot = (a, b) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2], rad = Math.PI / 180;
function camera(L) {
  const tilt = at('tilt') * rad, cam = yaw => { const s = Math.sin(yaw), c = Math.cos(yaw), p = Math.sin(tilt), q = Math.cos(tilt);
    return { R: [c, -s, 0], U: [-s * p, -c * p, q], F: [s * q, c * q, p] }; };
  const C = cam(at('yaw') * rad), fit = cam(45 * rad), wide = mix(D / 2, PKG, clamp(Math.max(at('sub'), at('lid')), 0, 1)),
    mid = (L.lo + L.hi) / 2;
  const ty = Math.tan(11 * rad), tx = ty * W / H, lid = clamp(at('lid'), 0, 1); let dist = 0;
  for (const x of [-wide, wide]) for (const y of [-wide, wide]) for (const z of [L.lo - mid,
    L.hi - mid]) {   // the fit ignores yaw, so orbiting never pumps the zoom
    const p = [x, y, z]; dist = Math.max(dist, dot(p, fit.F) + Math.max(Math.abs(dot(p, fit.R)) / (tx * .86), Math.abs(dot(p,
      fit.U)) / (ty * mix(.9, .82, lid))));
  }
  const k = at('zoom') / 100, z = mix(mid, SUB + 1.2, at('low')),
    shake = run ? Math.sin(clock * 71) * .0035 * clamp((peak(T) - RANGE.T[1]) / 60, 0, 1) : 0;
  return { ...C, dist, eye: [C.F[0] * dist, C.F[1] * dist, z + C.F[2] * dist], fx: k / tx, fy: k / ty, ox: at('px') + shake,
    oy: at('py') - .02 - .1 * lid };
}
function matrix(C, jx, jy) {                                            // column-major; near 1, far 400
  const m = new Float32Array(16), n = 1, f = 400;
  for (let i = 0; i < 3; i++) { const w = -C.F[i]; m[i * 4] = C.fx * C.R[i] + (C.ox + jx) * w;
    m[i * 4 + 1] = C.fy * C.U[i] + (C.oy + jy) * w; m[i * 4 + 2] = (f + n) / (f - n) * w; m[i * 4 + 3] = w; }
  for (let i = 0; i < 4; i++) m[12 + i] = -(m[i] * C.eye[0] + m[4 + i] * C.eye[1] + m[8 + i] * C.eye[2]);
  m[14] -= 2 * f * n / (f - n);
  return m;
}
const project = p => { const C = scene.C, q = p.map((v, i) => v - C.eye[i]), w = -dot(C.F, q);
  return [(dot(C.R, q) * C.fx / w + C.ox + 1) * W / 2, (1 - dot(C.U, q) * C.fy / w - C.oy) * H / 2]; };
function sunMatrix(d, L) {                                              // orthographic, wide enough for every caster
  const h = Math.hypot(d[0], d[1]) || 1e-6, a = h < 1e-5 ? [1, 0, 0] : [d[1] / h, -d[0] / h, 0];
  const b = [d[1] * a[2] - d[2] * a[1], d[2] * a[0] - d[0] * a[2], d[0] * a[1] - d[1] * a[0]], m = new Float32Array(16);
  const mid = (L.lo + L.hi) / 2, R = Math.hypot(PKG * Math.SQRT2, (L.hi - L.lo) / 2) + .2;
  for (let i = 0; i < 3; i++) { m[i * 4] = a[i] / R; m[i * 4 + 1] = b[i] / R; m[i * 4 + 2] = -d[i] / (4 * R); }
  for (let i = 0; i < 3; i++) m[12 + i] = -m[8 + i] * mid;
  m[15] = 1;
  return m;
}
function solids() {
  for (const [m, z, h, b, mat, i] of [...scene.L.prisms].reverse()) {     // top first: the depth test then skips most of what lies below
    gl.bindVertexArray(m.vao); gl.vertexAttrib3f(3, 0, 0, z); gl.vertexAttrib3f(4, 1, 1, h); gl.vertexAttrib3f(5, b, mat, i);
      gl.drawArrays(gl.TRIANGLES, 0, m.n);
  }
  for (const k in inst) if (scene.L[k].length) { gl.bindVertexArray(inst[k].vao);
    gl.drawArraysInstanced(gl.TRIANGLES, 0, inst[k].n, scene.L[k].length); }
}
const bind = (u, unit, tex) => { gl.activeTexture(gl.TEXTURE0 + unit); gl.bindTexture(gl.TEXTURE_2D, tex); gl.uniform1i(u, unit); };
let phi = 1.1; for (let i = 0; i < 40; i++) phi = Math.pow(1 + phi, 1 / 11);
const ALPHA = Array.from({ length: 10 }, (_, i) => Math.pow(1 / phi, i + 1));   // low-discrepancy steps, one per sample dimension
const FIRST = [.853, .434, .928, .998, .5, .5, .425, .811, .508, .226];
  // the single sample that looks most like the average: moving frames use it
const unit = v => { const l = Math.hypot(...v); return v.map(x => x / l); };

function pass() {
  const { L, C } = scene, u = ALPHA.map((a, i) => (FIRST[i] + a * index) % 1), sc = P.scene.u;
  const world = ([x, y, z]) => [C.R[0] * x - C.R[1] * y, C.R[1] * x + C.R[0] * y, z];
    // studio frame (x right, y to the viewer) to scene
  const key = unit(world([-.62 + (u[0] - .5) * .42, -.42 + (u[1] - .5) * .42, 1])), hz = Math.max(.06, u[2]),
    hr = Math.sqrt(1 - hz * hz), ha = u[3] * 2 * Math.PI;
  const dome = [hr * Math.cos(ha), hr * Math.sin(ha), hz], suns = [key, dome].map(d => sunMatrix(d, L));
  gl.enable(gl.DEPTH_TEST); gl.useProgram(P.shadow.p); gl.uniform1f(P.shadow.u.uF, count); gl.uniform1f(P.shadow.u.uCut, at('cut'));
    gl.viewport(0, 0, SM, SM);
  gl.enable(gl.POLYGON_OFFSET_FILL); gl.polygonOffset(1.5, 2);
  suns.forEach((m, i) => { gl.bindFramebuffer(gl.FRAMEBUFFER, shadows[i].fb); gl.clear(gl.DEPTH_BUFFER_BIT);
    gl.uniformMatrix4fv(P.shadow.u.uVP, false, m); solids(); });
  gl.disable(gl.POLYGON_OFFSET_FILL);

  gl.bindFramebuffer(gl.FRAMEBUFFER, target.one.fb); gl.viewport(0, 0, cv.width, cv.height); gl.clearColor(.01, .01, .012, 1);
    gl.clear(gl.COLOR_BUFFER_BIT | gl.DEPTH_BUFFER_BIT);
  gl.useProgram(P.scene.p);
  gl.uniformMatrix4fv(sc.uVP, false, matrix(C, (u[4] - .5) * 2.6 / cv.width, (u[5] - .5) * 2.6 / cv.height));
  gl.uniformMatrix4fv(sc.uKeyM, false, suns[0]); gl.uniformMatrix4fv(sc.uDomeM, false, suns[1]);
  gl.uniform3fv(sc.uEye, C.eye); gl.uniform3fv(sc.uKey, key); gl.uniform3fv(sc.uDome, dome); gl.uniform1f(sc.uF, count);
  gl.uniform4f(sc.uAz, C.R[0], C.R[1], -C.R[1], C.R[0]); gl.uniform4f(sc.uXi, u[6], u[7], u[8], u[9]);
    gl.uniform2f(sc.uRes, cv.width, cv.height);
  gl.uniform4fv(sc.uBridge, G.bridge || [0, 0, 0, 0]); gl.uniform1i(sc.uSolid, +(at('spacer') > .5));
    gl.uniform1i(sc.uBalls, +(at('sub') > .5));
  gl.uniform1f(sc.uCut, at('cut')); gl.uniform1f(sc.uFilm, G.bond_um * UM * FILM);
  gl.uniform4f(sc.uDial, (run ? DY.runaway.s : at('s')) / span, M.s_lo / span, M.s_hi / span, 1 / span);
  gl.uniform1i(sc.uNB, L.slabs.length); gl.uniform4fv(sc.uLo, scene.lo); gl.uniform4fv(sc.uHi, scene.hi);
  [[sc.uKeyS, shadows[0].tex], [sc.uDomeS, shadows[1].tex], [sc.uHeat, heat], [sc.uBoard, board], [sc.uEtch, etch], [sc.uPlate,
    plate]].forEach(([l, t], i) => bind(l, i, t));
  solids();
  gl.bindVertexArray(floorMesh.vao); gl.vertexAttrib3f(3, 0, 0, FLOOR - .5); gl.vertexAttrib3f(4, 70, 70, .5);
    gl.vertexAttrib3f(5, 0, MAT.floor, 0); gl.drawArrays(gl.TRIANGLES, 0, floorMesh.n);
  if (at('cut') < PKG) {
    gl.vertexAttrib3f(3, 0, at('cut') - .002, (L.hi + 9) / 2); gl.vertexAttrib3f(4, PKG + .1, .001, (L.hi + 9) / 2);
      gl.vertexAttrib3f(5, 0, MAT.section, 0);
    gl.drawArrays(gl.TRIANGLES, 0, floorMesh.n);
  }

  const [prev, next] = target.mean;
  gl.disable(gl.DEPTH_TEST); gl.bindVertexArray(null); gl.useProgram(P.mean.p); gl.bindFramebuffer(gl.FRAMEBUFFER, next.fb);
  bind(P.mean.u.uA, 0, prev.tex); bind(P.mean.u.uB, 1, target.one.tex); gl.uniform1f(P.mean.u.uK, 1 / (count + 1));
    gl.drawArrays(gl.TRIANGLES, 0, 3);
  target.mean = [next, prev]; count++; index++;
}
function present() {
  gl.disable(gl.DEPTH_TEST); gl.bindVertexArray(null);
  gl.useProgram(P.bright.p); gl.bindFramebuffer(gl.FRAMEBUFFER, target.glow.fb); gl.viewport(0, 0, cv.width >> 1, cv.height >> 1);
  bind(P.bright.u.uA, 0, target.mean[0].tex); gl.drawArrays(gl.TRIANGLES, 0, 3);
  const u = P.post.u, stress = run ? 1.1 : Math.pow(clamp(at('s') / M.s_lo, 0, 1), 4);
  gl.useProgram(P.post.p); gl.bindFramebuffer(gl.FRAMEBUFFER, null); gl.viewport(0, 0, cv.width, cv.height);
  bind(u.uB, 1, target.glow.tex); gl.generateMipmap(gl.TEXTURE_2D); bind(u.uA, 0, target.mean[0].tex);
  gl.uniform2f(u.uRes, cv.width, cv.height); gl.uniform1f(u.uT, clock % 600); gl.uniform1f(u.uWarm, lively && MODE === 'T' ? stress : 0);
  gl.uniform1f(u.uAir, lively && MODE === 'T' ? stress * Math.cos(at('tilt') * rad) : 0);
  gl.uniform1f(u.uAlarm, run ? .5 + .5 * Math.sin(clock * 9) : 0); gl.drawArrays(gl.TRIANGLES, 0, 3);
  if (at('flow') < .01 && !(M.pdn && at('pdn') > .01)) return;
  const z = new Float32Array(20), gain = new Float32Array(10), T = scene.L.tiers, f = P.flow.u, s = run ? 1.6 : .35 + .65 * stress;
  T.forEach(({ z1 }, i) => { z.set([z1, i + 1 < T.length ? T[i + 1].z0 : z1 + 2.2], (i + 1) * 2); gain[i + 1] = at('flow') * s; });
  if (M.pdn && at('sub') > .5) { z.set([SUB + .08, T[0].z0], 0); gain[0] = at('pdn') * mix(.55, 1, at('low')); }
  gl.enable(gl.BLEND); gl.blendFunc(gl.ONE, gl.ONE); gl.useProgram(P.flow.p); gl.bindVertexArray(streaks.vao);
    bind(f.uDepth, 0, target.depth);
  gl.uniformMatrix4fv(f.uVP, false, matrix(scene.C, 0, 0)); gl.uniform3fv(f.uSide, scene.C.R); gl.uniform1f(f.uT, clock % 600);
    gl.uniform1f(f.uCut, at('cut'));
  gl.uniform2fv(f.uZ, z); gl.uniform1fv(f.uGain, gain); gl.drawArraysInstanced(gl.TRIANGLE_STRIP, 0, 4, streaks.n); gl.disable(gl.BLEND);
}
/** Add passes until the time budget (ms) is spent, then show the average. */
function refine(budget, limit = PASSES) {
  const t0 = performance.now(), n0 = count;
  while (count < limit) {
    for (let i = clamp(Math.floor(budget / cost / 2), 1, 8); i-- && count < limit;) pass();
    gl.bindFramebuffer(gl.FRAMEBUFFER, target.one.fb);                  // gl.finish does not wait in Chrome; reading one pixel does
    gl.readPixels(0, 0, 1, 1, gl.RGBA, gl.HALF_FLOAT, new Uint16Array(4));
    cost = (performance.now() - t0) / (count - n0);
    if (performance.now() - t0 + cost > budget) break;
  }
  present();
}
let last = 0, inView = true;
const queue = () => { if (!queued && inView) queued = requestAnimationFrame(frame); };
function frame(t) {
  queued = 0;
  const dt = Math.min(.05, Math.max(0, t - last) / 1000); last = t; clock += dt;
  const moving = tick(dt) | replay(dt);
  if (moving || dirty) rebuild();
  if (!ready || gl.isContextLost()) return;
  refine(moving ? 18 : 30);
  if (moving || count < PASSES || lively) queue();
}
/** Lay the scene out again and start averaging from zero. */
function rebuild() {
  const L = layout(); dirty = false;
  scene = { L, C: camera(L), lo: new Float32Array(48), hi: new Float32Array(48) };
  L.slabs.forEach((s, i) => { scene.lo.set([-s.half, -s.half, s.z0, s.k], i * 4);
    scene.hi.set([s.half, s.half, s.z1, s.t ? s.t.tier : 0], i * 4); });
  count = lively ? Math.min(count, run ? 5 : 1) : 0; if (!run) index = 0;
    // the old picture fades out over a few frames, which reads as motion blur
  warm(); annotate();
  if (ready) for (const k in inst) { gl.bindBuffer(gl.ARRAY_BUFFER, inst[k].buf);
    gl.bufferData(gl.ARRAY_BUFFER, new Float32Array(L[k].flat()), gl.DYNAMIC_DRAW); }
}
function redraw() { dirty = true; if (!lively) rebuild(); queue(); }

// ---------- leakage: the temperature field, the runaway replay and the response curve ----------
let field = '';                                                         // what the heat texture shows now
/** Bring tile temperatures, map colours and read-outs to the present leakage scale. */
function warm() {
  const s = at('s'), key = run ? 'run' + run.at : MODE + s;
  if (key === field) return;
  field = key; T = run ? blend(...between(RUNS, run.at)) : fieldAt(s);
  if (ready) paintHeat();
  const el = $('state'), edge = s >= M.s_lo - 1e-6;
  el.className = run ? 'gone' : edge ? 'edge' : '';
  el.textContent = run ? `s = ${DY.runaway.s.toFixed(3)}: no operating point` : `Now s = ${s.toFixed(3)}: ${peak(T).toFixed(1)} K${solved ? `, ${leakAt(s).toFixed(2)} W leakage` : ''}`;
  $('stress').value = Math.round((run ? DY.runaway.s : s) / span * 1000); drawCurve(); legend(); describe();
}
/** Play the solver's iterates beyond s_hi; each leaks more, heats more and never settles. */
function startRunaway() {
  if (run || !solved) return;
  if (MODE !== 'T') setMode('T');
  run = { at: lively ? 0 : RUNS.length - 1, hold: 0 }; card('runaway', 0); redraw();
  if (!lively) setTimeout(endRunaway, 4000);
}
function endRunaway() { if (!run) return; run = null; snap('s', M.s_lo); card('recovered'); redraw(); }
function replay(dt) {
  if (!run || !lively) return false;
  const end = RUNS.length - 1, it = DY.runaway.iter, i = Math.min(end - 1, Math.floor(run.at));
  if (run.at < end) run.at = Math.min(end, run.at + dt * 8 / (it[i + 1] - it[i]));                    // eight solver passes a second
  else if ((run.hold += dt) > 2.6) endRunaway();
  if (run) { if (Math.floor(run.at) !== run.told) { run.told = Math.floor(run.at); card('runaway', 0); } }
  return true;
}
function setStress(s) {
  if (s > M.s_hi) { startRunaway(); return; }
  if (run) { run = null; snap('s', M.s_lo); }
  if (MODE !== 'T') setMode('T');
  const near = v => Math.abs(s - v) < span * .012;
  aim('s', s >= M.s_lo || near(M.s_lo) ? M.s_lo : near(1) && M.s_lo > 1 ? 1 : s); card('stress'); redraw();
}
const curvePeaks = solved && Array.from({ length: 90 }, (_, i) => { const s = M.s_lo * (1 - (1 - i / 89) ** 2);
  return [s, peak(fieldAt(s))]; });
const FACE = 'Bahnschrift,"DIN Alternate","Roboto Condensed","Segoe UI",sans-serif';
function sized(c) {                                                     // a 2D context in CSS pixels
  const w = c.clientWidth, h = c.clientHeight, g = c.getContext('2d'); c.width = Math.round(w * dpr); c.height = Math.round(h * dpr);
    g.setTransform(dpr, 0, 0, dpr, 0, 0);
  return [g, w, h];
}
function drawCurve() {
  const [g, w, h] = sized($('curve')), X = s => 18 + s / span * (w - 36), base = h - 21, wall = X(M.s_hi);
  const lo = curvePeaks ? curvePeaks[0][1] - 4 : 0, hi = RANGE.T[1] + 9, Y = t => base - clamp((t - lo) / (hi - lo), 0, 1.02) * (base - 14);
  const say = (s, x, y, c, align = 'left', f = '400 11px ') => { g.font = f + FACE; g.textAlign = align; g.fillStyle = c;
    g.fillText(s, x, y); };
  g.fillStyle = run ? '#4a150c' : '#23110d'; g.fillRect(wall, 0, w - wall, base);
  g.save(); g.beginPath(); g.rect(wall, 0, w - wall, base); g.clip(); g.strokeStyle = run ? '#ff6a4588' : '#ff6a4533'; g.lineWidth = 1;
    g.beginPath();
  for (let x = wall - h; x < w; x += 9) { g.moveTo(x, base); g.lineTo(x + base, 0); } g.stroke(); g.restore();
  g.strokeStyle = '#3a3b41'; g.beginPath(); g.moveTo(18, base + .5); g.lineTo(w - 18, base + .5); g.stroke();
  const mark = (s, text, align, c = '#a8a298') => { const x = X(s); g.strokeStyle = c; g.beginPath(); g.moveTo(x, base - 4);
    g.lineTo(x, base + 5); g.stroke(); say(text, x, base + 16, c, align); };
  mark(0, 'dynamic power only', 'left'); if (Math.abs(1 - M.s_lo) > .12 * span && 1 < span) mark(1, 'nominal, s = 1', 'center');
  g.strokeStyle = '#ff6a45'; g.lineWidth = 1.5; g.beginPath(); g.moveTo(wall, 0); g.lineTo(wall, base + 5); g.stroke();
  say(`s* ${M.s_star}`, wall, base + 16, '#ff8a68', 'center', '600 11px ');
  if (M.ideal_s_star && on('pdn')) {
    const x = X(M.ideal_s_star); g.setLineDash([3, 3]); g.strokeStyle = '#8fc7ff'; g.beginPath(); g.moveTo(x, 0);
      g.lineTo(x, base + 5); g.stroke(); g.setLineDash([]);
    if (x - wall > 60) say(`ideal supply ${M.ideal_s_star}`, Math.min(x, w - 52), base + 16, '#8fc7ff', 'center');
  }
  if (!curvePeaks) { say(DY.missing, 18, 34, '#a8a298'); return; }
  const s = run ? DY.runaway.s : at('s'), x = X(s), grad = g.createLinearGradient(18, 0, wall, 0);
  grad.addColorStop(0, '#5fbf85'); grad.addColorStop(.62, '#e8b04a'); grad.addColorStop(1, '#ff6a45');
  const path = upTo => { g.beginPath(); for (const [a, t] of curvePeaks) if (a <= upTo + 1e-9) g.lineTo(X(a), Y(t));
    if (upTo < M.s_lo) g.lineTo(X(upTo), Y(peak(T))); };
  if (!run) { path(s); g.lineTo(x, base); g.lineTo(18, base); g.globalAlpha = .16; g.fillStyle = grad; g.fill(); g.globalAlpha = 1; }
  path(M.s_lo); g.strokeStyle = '#55565d'; g.lineWidth = 2; g.stroke(); path(s); g.strokeStyle = grad; g.lineWidth = 2.6; g.stroke();
  const y = run ? Math.max(9, Y(peak(T))) : Y(peak(T));
  g.strokeStyle = '#efece6'; g.lineWidth = 1; g.beginPath(); g.moveTo(x, y); g.lineTo(x, base); g.stroke();
  g.fillStyle = run ? '#ff6a45' : '#efece6'; g.beginPath(); g.arc(x, y, 6, 0, 7); g.fill(); g.fillStyle = '#0b0c0e'; g.beginPath();
    g.arc(x, y, 2.4, 0, 7); g.fill();
  say(w > 480 ? 'Leakage stress: drag along the curve, or push past the wall' : 'Leakage stress: drag the curve', 18, 15, '#efece6',
    'left', '600 12px ');
  say(`${peak(T).toFixed(1)} K`, Math.min(x - 11, wall - 11), Math.max(30, y - 8), run ? '#ff8a68' : '#efece6', 'right', '600 13px ');
}

// ---------- callouts and markers, on a crisp 2D layer ----------
let hover = null, pin = null, focus = null;                             // focus: the scene point the open card talks about
const title = s => s[0].toUpperCase() + s.slice(1);
function annotate() {
  const { L } = scene, corners = h => [[-h, -h], [h, -h], [-h, h], [h, h]], cutY = at('cut');
  pen.setTransform(dpr, 0, 0, dpr, 0, 0); pen.clearRect(0, 0, W, H);
  const extreme = (half, z, s) => corners(half).map(([x, y]) => project([x, Math.min(y, cutY), z])).reduce((a,
    b) => s * b[0] > s * a[0] ? b : a);
  const right = L.tiers.map(({ t, z0, z1 }) => ({ at: extreme(D / 2, (z0 + z1) / 2, 1), a: `T${t.tier} ${title(t.role)}`,
    b: `${peak(T.subarray(t.first, t.end)).toFixed(1)} K peak` })), left = [];
  if (at('lid') > .6) { const [tim, , plate] = L.slabs.slice(-3); right.push({ at: extreme(4.85, tim.z1, 1), a: 'TIM' });
    left.push({ at: extreme(5.4, plate.z1, -1), a: 'Copper lid', b: 'quarter cut away' }); }
  const top = L.tiers.at(-1), vias = L.drum.filter(d => d[7] === MAT.copper && d[5] > .25 && d[2] > top.under
    && d[1] < cutY).map(d => project(d.slice(0, 3)));
  if (vias.length && at('via') > .6) left.push({ at: vias.reduce((a, b) => b[0] < a[0] ? b : a), a: 'Bumps and TSVs', b: 'copper' });
  if (at('sub') > .6) {
    if (M.pdn && at('pdn') > .6) left.push({ at: extreme(D / 2 - .6, SUB + .12, -1), a: 'Supply feeds',
      b: `${G.feeds} × ${G.feeds} gold pads` });
    left.push({ at: extreme(PKG, -.3, -1), a: 'BGA solder' }); right.push({ at: extreme(PKG, SUB / 2, 1), a: 'Substrate' });
  }
  const font = (w, s) => { pen.font = `${w} ${s}px ${FACE}`; };
  pen.textBaseline = 'middle'; pen.lineJoin = 'round';
  const write = (s, x, y, c) => { pen.strokeStyle = 'rgba(9,10,12,.8)'; pen.lineWidth = 3; pen.strokeText(s, x, y); pen.fillStyle = c;
    pen.fillText(s, x, y); };
  if (W > 560) for (const [list, side] of [[left, -1], [right, 1]]) {
    const x = side > 0 ? W - 88 : 108; let y = side > 0 ? 146 : 158;       // below the head-up text
    list.sort((a, b) => a.at[1] - b.at[1]);
    for (const l of list) {                                             // from the top down, pushed apart so none overlap
      if (y > H - (side > 0 ? 40 : 92) || side * (l.at[0] - x) > -4 || l.at[1] < 0 || l.at[1] > H) continue;
      y = Math.max(y, l.at[1]); if (side < 0 && y > H - 84) continue;
      const tx = x + side * 5;
      pen.strokeStyle = 'rgba(236,228,216,.5)'; pen.lineWidth = 1; pen.beginPath(); pen.moveTo(...l.at);
        pen.lineTo(x - side * Math.min(14, Math.abs(l.at[0] - x) / 2), y); pen.lineTo(x, y); pen.stroke();
      pen.fillStyle = '#efece6'; pen.beginPath(); pen.arc(...l.at, 2, 0, 7); pen.fill();
      pen.textAlign = side > 0 ? 'left' : 'right';
      font(600, 12.5); write(l.a, tx, y, '#efece6'); font(400, 11); if (l.b) write(l.b, tx, y + 13, '#b3ada3');
      y += l.b ? 32 : 20;
    }
  }
  if (focus) {
    const p = project(focus()), y0 = H - 16 - $('card').offsetHeight;
    if (p[0] > 0 && p[0] < W && p[1] > 0 && p[1] < y0) {
      pen.strokeStyle = '#e3a36c'; pen.lineWidth = 1.3; pen.beginPath(); pen.moveTo(19, y0);
        pen.lineTo(19, Math.max(p[1] + 40, y0 - 14)); pen.lineTo(p[0] - 7, p[1] + 3); pen.stroke();
      pen.beginPath(); pen.arc(...p, 7, 0, 7); pen.stroke(); pen.fillStyle = '#e3a36c'; pen.beginPath(); pen.arc(...p, 2.2, 0, 7);
        pen.fill();
    }
  }
  for (const [s, c] of [[pin, '#7fe0ff'], [hover, '#fff']]) {
    const slab = s && s.t && L.tiers.find(e => e.t === s.t); if (!slab) continue;
    const e = i => (i / N - .5) * D; pen.beginPath();
    for (const [x, y] of [[s.c, s.r], [s.c + 1, s.r], [s.c + 1, s.r + 1], [s.c, s.r + 1]]) pen.lineTo(...project([e(x), e(y),
      slab.z1 + .01]));
    pen.closePath(); pen.lineWidth = 4; pen.strokeStyle = 'rgba(0,0,0,.75)'; pen.stroke(); pen.lineWidth = 1.8; pen.strokeStyle = c;
      pen.stroke();
  }
  placeProbe();
}

/** Nearest solid under a stage pixel: a tier tile, or a named part. */
function pick(mx, my) {
  const { L, C } = scene, u = (mx / W * 2 - 1 - C.ox) / C.fx, v = (1 - my / H * 2 - C.oy) / C.fy, d = C.F.map((f,
    i) => C.R[i] * u + C.U[i] * v - f);
  let best = Infinity, got = null;
  for (const s of L.slabs) {
    let a = 0, b = Infinity;
    [[-s.half, s.half], [-s.half, Math.min(s.half, at('cut'))], [s.z0, s.z1]].forEach((r,
      i) => { const t = r.map(e => (e - C.eye[i]) / (d[i] || 1e-9)); a = Math.max(a, Math.min(...t)); b = Math.min(b, Math.max(...t)); });
    if (a >= b) continue;
    for (let k = 0; k <= 64; k++) {                                     // walk through the slab: a cutout lets the ray pass
      const t = a + (b - a) * k / 64, x = C.eye[0] + d[0] * t, y = C.eye[1] + d[1] * t;
      if (t >= best) break;
      let hit = { part: s.k === MAT.board ? 'sub' : 'lid' };
      if (s.t) {
        const r = clamp(Math.floor((y / D + .5) * N - 1e-6), 0, N - 1), c = clamp(Math.floor((x / D + .5) * N), 0, N - 1);
        hit = active(s.t, r, c) ? { t: s.t, r, c } : at('spacer') > .5 && { part: 'spacer' };
      } else if (s.k !== MAT.board && x > 0 && y > 0) hit = null;
      if (hit) { best = t; got = hit; break; }
    }
  }
  return got;
}

// ---------- popups: one card for controls and parts, one probe for tiles ----------
const kW = v => v >= 1 ? v.toFixed(2) + ' W' : (v * 1e3).toFixed(0) + ' mW', pc = v => (v * 100).toPrecision(3) + '%';
const FLUX = solved ? DY.flux_mW.map(g => sum(g.flat()) / 1e3) : [], holes = TIERS.some(t => t.T.flat().includes(null));
const bypass = i => sum(DY.flux_mW[i].flatMap((row, r) => row.filter((_, c) => !active(TIERS[i + 1], r, c)))) / 1e3 / FLUX[i];
const signed = v => (v >= 0 ? '+' : '−') + Math.abs(v * 100).toFixed(1) + '%';
const tierAt = i => () => { const e = scene.L.tiers.find(e => e.t.tier === i) || scene.L.tiers.at(-1);
  return [D / 2 - .4, Math.min(D / 2, at('cut')) - .4, e.z1]; };
const hottest = () => { const i = T.indexOf(peak(T)), t = TIERS.find(t => i < t.end),
  e = scene.L.tiers.find(e => e.t === t) || scene.L.tiers.at(-1); let p = [0, 0];
  t.ix.forEach((row, r) => row.forEach((v, c) => { if (v === i) p = [c, r]; }));
    return [((p[0] + .5) / N - .5) * D, ((p[1] + .5) / N - .5) * D, e.z1]; };
const TIPS = {
  gap: () => [open && view.gap ? `Exploded ${Math.round(view.gap)}%` : 'Stack closed',
    `Drawn apart for viewing only. In the solve each tier sits on one ${G.bond_um} µm bond film.`, tierAt(1)],
  zoom: () => { const mm = scene.C.fx * W / 2 / scene.C.dist * D / (G.die_um / 1000);
    return [`Zoom ${Math.round(view.zoom)}%`, `1 mm of die is about ${mm.toFixed(0)} px here, and one ${(G.die_um / N).toFixed(0)} µm tile about ${(mm * G.die_um / N / 1000).toFixed(0)} px.`]; },
  yaw: () => [`Turned to ${Math.round(view.yaw)}°`, 'The package turns with its degree plate. The lights and the glowing margin dial stay put.'],
  tilt: () => [`Looking down at ${Math.round(view.tilt)}°`, view.tilt > 75 ? 'Near plan view, so tiles keep their true shape and maps compare fairly.' : 'Low angles show the layers and columns; 90° gives a true plan view of the maps.'],
  lid: () => [on('lid') ? 'Lid and TIM on' : 'Lid and TIM off',
    `Cooling enters the solve as ${M.htc_top.toLocaleString('en')} W/m²K on the top face${solved ? `, which carries ${kW(FLUX.at(-1))}
    at s_lo` : ''}. The copper lid and TIM are drawn for context.`,
    () => [-3, -3, scene.L.hi]],
  via: () => [on('via') ? 'Bumps and TSVs shown' : 'Bumps and TSVs hidden',
    `They stand where both tiers are active. The thermal solve sends heat through the ${G.bond_k} W/mK bond film and does not model the copper separately.`, tierAt(1)],
  spacer: () => !holes ? ['No spacers in this shape', 'Every tier covers the full footprint, so there is no cutout to fill.'] : [`Spacers: k = ${G.spacer_k} W/mK`,
    (solved ? `They carry ${pc(bypass(0))} of the heat rising out of T0. ` : '') + (DY.air_s_star ? `With air in the cutout instead, this tier order falls from s* ${M.s_star} to ${DY.air_s_star}, so the fill is worth ${(M.s_star / DY.air_s_star).toFixed(1)}×.`
      : DY.air_s_star === 0 ? 'With air in the cutout instead, this tier order has no operating point at all.' : 'Hiding them changes the picture, not the solve.'),
    () => { const e = scene.L.tiers.at(-1), t = e.t; let p = [0, 0];
      t.T.forEach((row, r) => row.forEach((v, c) => { if (v === null) p = [c, r]; }));
      return [((p[0] - 1) / N - .5) * D, ((p[1] - 1) / N - .5) * D, e.z1]; }],
  sub: () => [on('sub') ? 'Substrate shown' : 'Substrate hidden',
    M.htc_bot ? `The underside is cooled at ${M.htc_bot} W/m²K in the solve.` : 'The solve lets no heat out through this side, so every watt has to climb through the tiers above.', () => [PKG - .6, PKG - .6, SUB]],
  pdn: () => M.pdn ? [`Supply feeds: ${signed(M.pdn.s_star_shift)} margin`,
    `Current enters through ${G.feeds} × ${G.feeds} pads. IR drop reaches ${M.pdn.max_drop_at_s_lo_mV.toFixed(1)} mV and pulls s* from ${M.ideal_s_star} (ideal supply, dashed on the curve) to ${M.s_star}.`,
    () => [D * 3 / 8, D * 3 / 8, SUB + .1]] : ['No supply network in this result',
      'Solve with pdn_enabled to see the feeds, the IR drop and what they cost in margin.'],
  flow: () => solved ? [on('flow') ? 'Heat flow on' : 'Heat flow off',
    `Streaks are placed by the solved flux at s_lo: ${kW(FLUX[0])} crosses from T0 to T1 and ${kW(FLUX.at(-1))} leaves the top. More streaks, more heat.`, hottest] : ['No heat flow for this result', DY.missing],
  'mode:T': () => ['Temperature', `Solved tile temperatures at the leakage scale on the curve. The hottest tile is now ${peak(T).toFixed(1)} K.`, hottest],
  'mode:z': () => ['Blame z', 'How much margin an extra watt costs at each tile: the Perron vector of the leakage-heat feedback at s_lo. All tiles sum to 100%.', tierAt(0)],
  'mode:top': () => ['Top 10% z', `${topZ.length} of ${zs.length} tiles carry ${(sum(topZ) / sum(zs) * 100).toFixed(1)}% of z. An even spread would give them ${(topZ.length / zs.length * 100).toFixed(1)}%.`, tierAt(0)],
  'mode:drop': () => DY.drop_mV ? ['IR drop', `VDD and VSS loss together, at s_lo. The worst tile loses ${RANGE.drop[1].toFixed(1)} mV; tiles above the pads lose least.`, tierAt(0)] : ['No IR drop map', solved ? 'This result was solved without a supply network.' : DY.missing],
  'cam:hero': () => ['Hero view', 'Camera, tiers and section are back where they started.'],
  'cam:section': () => ['Cut through the die centre', 'Each tier is one thermal layer, so a tile has a single temperature through its thickness. The bright strata on top are the metal layers.', () => [0, at('cut') - .02, scene.L.tiers[0].z1 - .4]],
  'cam:top': () => ['Plan view', `Tier ${shown - 1} seen from above. Use the tier table to lift it off and look at the one below.`],
  'cam:under': () => [M.pdn ? 'Under the die: the supply feeds' : 'Under the die: the C4 bumps',
    M.pdn ? `Blue pulses mark current climbing the gold pillars. The model gives each of the ${G.feeds ** 2} pads its own bump resistance, shared by the pad’s tiles.` : 'This result has no supply network, so all bumps are plain solder.',
    () => [D * 3 / 8, D * 3 / 8, SUB + .1]],
  fold: () => [open ? 'Taking the stack apart' : 'Assembling the stack',
    open ? 'Lid, then TIM, then each tier from the top.' : `Tiers close onto their bond films from the bottom, then TIM and lid. The real stack is ${((G.base_um + (TOP - 1) * (G.tier_um + G.bond_um)) / 1000).toFixed(3)} mm thick.`],
  tour: () => [touring.length ? 'Tour running' : 'Tour', 'Assembly, section, supply, then a leakage sweep into runaway. Any control stops it.'],
  stress: () => { if (!solved) return ['No leakage sweep for this result', DY.missing];
    const s = live.s.to, edge = s >= M.s_lo - 1e-6, f = fieldAt(s);
    return [edge ? 'At the edge: s_lo' : `s = ${s.toFixed(3)} × nominal leakage`,
      edge ? `The largest scale proven safe. Peak ${peak(f).toFixed(1)} K. A little further, past ${M.s_hi}, no steady temperature exists.`
      : `Peak ${peak(f).toFixed(1)} K with ${leakAt(s).toFixed(2)} W of leakage. ${((M.s_lo / Math.max(s, 1e-9) - 1) * 100) < 1e3 ? `Leakage can still grow ${((M.s_lo / s - 1) * 100).toFixed(0)}% before the proven-safe limit.` : 'Dynamic power alone sets this map.'}`, hottest]; },
  runaway: () => { const k = Math.min(RUNS.length - 1, Math.floor(run ? run.at : 0)), end = k === RUNS.length - 1;
    return [end ? 'Thermal runaway' : `Solver pass ${DY.runaway.iter[k]}: ${peak(RUNS[k]).toFixed(0)} K`,
      end ? `The next pass breaks the ${DY.runaway.limit === 'temperature' ? 'temperature' : 'supply voltage'} limit. At s = ${DY.runaway.s.toFixed(3)} leakage outruns cooling, so no steady state exists.`
      : 'Each pass turns the last map’s leakage into more heat. Below s* this settles; here it only pauses.', hottest]; },
  recovered: () => ['Back at s_lo', 'The largest leakage scale with a proven steady state.', hottest],
};
for (const { tier } of TIERS) TIPS['tier:' + tier] = () => { const t = TIERS[tier], n = t.end - t.first;
  return [`T${tier} ${t.role} ${tier === shown - 1 ? 'on top' : ''}`.trim(),
    `${n} active tiles, ${pc(t.z_share)} of the blame.` + (solved ? ` ${tier ? `${kW(FLUX[tier - 1])}
    arrives from below and ` : ''}${kW(FLUX[tier])} leaves upward at s_lo.` : ''), tierAt(tier)]; };
let cardKey = '', cardTimer = 0;
/** Show the popup for a control or part; after `hold` ms it gives way to the hint (0 keeps it). */
function card(key, hold = 7000) {
  const [head, body, point] = key ? TIPS[key]() : ['Hover a tile or any control',
    'Click pins a tile. Drag orbits, shift-drag pans, scroll zooms.'], box = $('card');
  if (key !== cardKey) { box.classList.remove('pop'); void box.offsetWidth; box.classList.add('pop'); }
  cardKey = key; box.classList.toggle('gone', key === 'runaway'); box.replaceChildren(el('b', head), el('span', body));
    focus = point || null;
  clearTimeout(cardTimer); if (key && hold) cardTimer = setTimeout(() => { card(''); annotate(); }, hold);
}
function el(tag, text, to) { const e = document.createElement(tag); e.textContent = text; if (to) to.append(e); return e; }

function describe() {
  const s = hover && hover.t ? hover : pin, box = $('probe'); box.hidden = !s;
  if (!s) return;
  const i = s.t.ix[s.r][s.c], z = s.t.z[s.r][s.c], cm2 = (G.die_um / N / 1e4) ** 2, rows = [['Temperature',
    `${T[i].toFixed(2)} K, ${(T[i] - 273.15).toFixed(1)} °C`], ['Above ambient', `${(T[i] - M.t_amb_K).toFixed(1)} K`],
    ['Blame z', `${pc(z)}, rank ${zs.filter(v => v > z).length + 1} of ${zs.length}`]];
  if (solved) { const q = DY.flux_mW[s.t.tier][s.r][s.c]; rows.push(['Heat up',
    `${q.toFixed(1)} mW, ${(q / 1e3 / cm2).toFixed(0)} W/cm²`]); }
  if (DY.drop_mV) rows.push(['IR drop', `${DY.drop_mV[s.t.tier][s.r][s.c].toFixed(1)} mV`]);
  box.replaceChildren(el('b', `T${s.t.tier} ${s.t.role}, row ${s.r}, col ${s.c}${s === pin ? ', pinned' : ''}`));
  for (const [k, v] of rows) { const d = el('div', '', box); el('span', k, d); el('span', v, d); }
  if (!solved) return;
  const [g, w, h] = sized(box.appendChild(document.createElement('canvas'))), v = SOLVES.map(f => f[i]),
    Y = t => h - 4 - clamp((t - v[0]) / (v.at(-1) - v[0]), 0, 1) * (h - 9), X = x => 3 + x * (w - 6);
  g.strokeStyle = '#e3a36c'; g.lineWidth = 1.6; g.beginPath(); for (let k = 0; k <= 40;
    k++) { const [a, b, f] = between(SOLVES, k / 40 * (SOLVES.length - 1)); g.lineTo(X(1 - (1 - k / 40) ** 2), Y(mix(a[i], b[i], f)));
    } g.stroke();
  g.fillStyle = '#efece6'; g.beginPath(); g.arc(X(run ? 1 : at('s') / M.s_lo), Y(T[i]), 3, 0, 7); g.fill();
    g.font = '400 10px ' + FACE; g.fillStyle = '#a8a298'; g.fillText('T against s. z, heat and drop: at s_lo', 3, 10);
}
/** Keep the probe beside its tile, inside the stage. */
function placeProbe() {
  const s = hover && hover.t ? hover : pin, box = $('probe'), slab = s && scene.L.tiers.find(e => e.t === s.t);
  if (!s || !slab) { box.hidden = true; return; }
  const [x, y] = project([((s.c + .5) / N - .5) * D, ((s.r + .5) / N - .5) * D, slab.z1]), w = box.offsetWidth, h = box.offsetHeight;
  box.style.left = clamp(x + 26 + w < W - 8 ? x + 26 : x - 26 - w, 8, W - w - 8) + 'px';
    box.style.top = clamp(y - h / 2, W > 560 ? 138 : 8, H - h - 8) + 'px';
}

// ---------- controls ----------
function legend() {
  const m = MODE, stops = m === 'top' ? '#424a5c 90%,#ff7418 90%' : MAPS[m].map(c => `rgb(${c})`).join(','), [a,
    b] = RANGE[m === 'top' ? 'z' : m];
  $('legend').style.background = `linear-gradient(90deg,${stops})`;
  const unit = m === 'T' ? v => v.toFixed(1) + ' K' : m === 'drop' ? v => v.toFixed(1) + ' mV' : pc;
  const text = m === 'top' ? [`${topZ.length} of ${zs.length} tiles, ${(sum(topZ) / sum(zs) * 100).toFixed(1)}% of z`, '',
    ''] : [unit(a), m === 'z' ? 'per tile' : '', unit(b)];
  ['lo', 'mid', 'hi'].forEach((id, i) => { $(id).textContent = text[i]; });
}
function setMode(m) {
  MODE = m; field = ''; document.querySelectorAll('[data-mode]').forEach(b => b.setAttribute('aria-pressed', b.dataset.mode === m));
  redraw();
}
function sync() {
  for (const k in view) { $(k).value = view[k]; $(k).nextElementSibling.textContent = Math.round(view[k]) + { gap: '%', zoom: '%',
    yaw: '°', tilt: '°' }[k]; }
  $('fold').textContent = open ? 'Assemble' : 'Explode'; redraw();
}
function peel(n) {
  shown = n; if (pin && pin.t.tier >= n) { pin = null; describe(); }
  for (const tr of $('tiers').rows) { const off = +tr.dataset.tier >= n; tr.classList.toggle('off', off);
    tr.querySelector('button').setAttribute('aria-pressed', !off); }
  TIERS.forEach((_, i) => aim('t' + i, +(i < n), i < n ? i * .07 : (TOP - 1 - i) * .09)); redraw();
}
function part(k, yes) { $(k).checked = yes; aim(k, +yes); }
const wrap = a => ((a + 180) % 360 + 360) % 360 - 180;
/** Fly the camera; yaw takes the short way round. */
function fly(to) {
  for (const k of ['zoom', 'yaw', 'tilt']) if (k in to) { view[k] = to[k];
    aim(k, k === 'yaw' ? at('yaw') + wrap(to.yaw - at('yaw')) : to[k]); }
  for (const [k, x] of Object.entries({ px: 0, py: 0, low: 0, lift: 1, cut: PKG + 1 })) aim(k, to[k] ?? x);
  if (!open || !view.gap) { open = true; view.gap ||= START.gap; if (on('lid')) part('lid', false); }
  spread(.05); sync();
}
const CAMS = {
  hero: () => { view.gap = START.gap; peel(TOP); fly(START); },
  section: () => fly({ yaw: 16, tilt: 17, zoom: 100, py: -.07, cut: 0 }),
  top: () => fly({ yaw: 0, tilt: 90, zoom: 104 }),
  under: () => { part('sub', true); if (M.pdn) part('pdn', true); fly({ yaw: 41, tilt: 13, zoom: 185, py: -.1, low: 1, lift: 2.3 }); },
};
function fold(to = !open) {
  open = to; part('lid', !open); live.lid.wait = 0;
  if (!open) { for (const [k, x] of [['lift', 1], ['low', 0], ['cut', PKG + 1]]) aim(k, x); live.lid.to = lively ? live.lid.x : 1;
    aim('lid', 1, .35); peel(TOP); }
  else if (!view.gap) view.gap = START.gap;
  spread(.13); sync();
}
let touring = [];
function endTour() { touring.forEach(clearTimeout); touring = []; $('tour').textContent = 'Play tour'; }
function startTour() {
  const say = (k, f) => () => { f(); card(k, 0); };
  touring = [[0, say('cam:hero', CAMS.hero)], [1800, say('fold', () => fold(false))], [5600, say('fold', () => fold(true))], [9200,
    say('cam:section', CAMS.section)], [14000, say('cam:under', CAMS.under)],
    [19000, () => { CAMS.hero(); setStress(Math.min(1, M.s_lo * .6));
      }], [22500, () => setStress(M.s_lo)], [26500, startRunaway], [35500, () => { endTour(); CAMS.hero(); card('cam:hero');
      }]].map(([t, f]) => setTimeout(f, t));
  $('tour').textContent = 'Stop tour';
}

const keyOf = e => e.dataset.tip || (e.dataset.mode && 'mode:' + e.dataset.mode) || (e.dataset.cam && 'cam:' + e.dataset.cam) || e.id;
/** Popup on hover and focus as well as on use, so a control explains itself before it is touched. */
function explain(node, key) {
  for (const type of ['pointerenter', 'focusin']) node.addEventListener(type, () => { if (!run && !touring.length) { card(key, 0);
    annotate(); } });
  for (const type of ['pointerleave', 'focusout']) node.addEventListener(type,
    () => { if (cardKey === key && !run && !touring.length) card(key, 1800); });
}
function bindControls() {
  for (const k in view) $(k).addEventListener('input', e => {
    endTour(); view[k] = +e.target.value;
    if (k === 'gap') { open = true; spread(.025); } else snap(k, view[k]);
    sync(); if (!scene || !lively) rebuild(); card(k);
  });
  for (const k of PARTS) $(k).addEventListener('change', () => { endTour(); part(k, on(k)); field = '';
    if (k === 'pdn') part('sub', true); else if ((k === 'via' || k === 'spacer') && shown === 1) peel(TOP);
      // bring back what the toggle acts on
    card(k); redraw();
  });
  document.querySelectorAll('[data-mode]').forEach(b => b.addEventListener('click', () => { endTour(); setMode(b.dataset.mode);
    card(keyOf(b)); }));
  document.querySelectorAll('[data-cam]').forEach(b => b.addEventListener('click', () => { endTour(); CAMS[b.dataset.cam]();
    card(keyOf(b)); }));
  $('fold').addEventListener('click', () => { endTour(); fold(); card('fold'); });
  $('tour').addEventListener('click', () => { if (touring.length) { endTour(); card(''); } else startTour(); });
  $('stress').addEventListener('input', e => { endTour(); setStress(e.target.value / 1000 * span); });
  $('stress').addEventListener('change', () => { if (!run) $('stress').value = Math.round(live.s.to / span * 1000); });
  for (const e of [...document.querySelectorAll('#bar button, .seg button'), $('stress')]) explain(e, keyOf(e));
  for (const e of document.querySelectorAll('#deck label')) explain(e, e.querySelector('input').id);
  if (!M.pdn) { $('pdn').checked = false; $('pdn').disabled = true; }
  if (!holes) $('spacer').disabled = true;
  if (!DY.drop_mV) document.querySelector('[data-mode=drop]').disabled = true;
  if (!solved) { $('stress').disabled = $('flow').disabled = true; $('flow').checked = false; }
}

let grab = null;
const same = (a, b) => a === b || (a && b && a.t === b.t && a.r === b.r && a.c === b.c && a.part === b.part);
cv.addEventListener('pointerdown', e => { endTour(); grab = { x: e.clientX, y: e.clientY, moved: 0, vx: 0, vy: 0, t: e.timeStamp };
  cv.setPointerCapture(e.pointerId); cv.classList.add('drag'); });
cv.addEventListener('pointermove', e => {
  if (!grab) {
    const s = pick(e.offsetX, e.offsetY); if (same(s, hover)) return;
    hover = s; if (s && s.part && !run && !touring.length) card(s.part, 2500); describe(); annotate(); return;
  }
  const dx = e.clientX - grab.x, dy = e.clientY - grab.y, dt = Math.max(1, e.timeStamp - grab.t);
  grab.moved += Math.abs(dx) + Math.abs(dy); Object.assign(grab, { x: e.clientX, y: e.clientY, t: e.timeStamp, vx: dx / dt, vy: dy / dt });
  if (grab.moved < 4) return;
  if (e.shiftKey) { snap('px', at('px') + 2 * dx / W); snap('py', at('py') - 2 * dy / H); }
  else { view.yaw = wrap(view.yaw - dx * 0.4); view.tilt = clamp(view.tilt + dy * 0.3, 8, 90); snap('yaw', view.yaw);
    snap('tilt', view.tilt); }
  hover = null; describe(); sync();
});
cv.addEventListener('pointerup', e => {
  if (!grab) return;
  if (grab.moved < 4) { const s = pick(e.offsetX, e.offsetY); pin = s && s.t && !same(s, pin) ? s : null; describe(); annotate(); }
  else if (lively && !e.shiftKey && e.timeStamp - grab.t < 120) {        // let go while moving and the plate coasts to a stop
    const y = at('yaw') - grab.vx * 70; aim('yaw', y); view.yaw = wrap(y); view.tilt = clamp(view.tilt + grab.vy * 40, 8, 90);
      aim('tilt', view.tilt); sync();
  }
});
cv.addEventListener('lostpointercapture', () => { grab = null; cv.classList.remove('drag'); });
cv.addEventListener('pointerleave', () => { hover = null; describe(); annotate(); });
cv.addEventListener('wheel', e => { e.preventDefault(); endTour();
  view.zoom = clamp(view.zoom * Math.exp(-e.deltaY * 0.0012), 50, 500); aim('zoom', view.zoom); sync(); card('zoom', 2500);
  }, { passive: false });

// ---------- text and start ----------
$('star').textContent = M.s_star + '×'; el('small', 'nominal leakage at runaway, s*', $('star'));
$('cert').textContent = `[${M.s_lo}, ${M.s_hi}] ${M.certified ? 'Tarski certified' : 'not certified'}`;
if (!M.certified) $('cert').classList.add('warn');
const rows = [['Stack', `${M.tiers} tiers, ${M.shape}, ${N}×${N}`], ['Order', M.orientation],
  ['Against other order', M.orientation_gain === null ? 'other infeasible' : signed(M.orientation_gain)]];
if (M.nominal_peak_T_K) rows.push(['Nominal peak', `${M.nominal_peak_T_K.toFixed(1)} K`]);
if (M.pdn) rows.push(['PDN margin shift', signed(M.pdn.s_star_shift)], ['Max IR drop at s_lo',
  `${M.pdn.max_drop_at_s_lo_mV.toFixed(1)} mV`]);
for (const [k, v] of rows) { el('dt', k, $('meta')); el('dd', v, $('meta')); }
for (const t of [...TIERS].reverse()) {
  const own = t.ix.flat().filter(i => i >= 0); t.first = own[0]; t.end = own.at(-1) + 1;
  const tr = $('tiers').insertRow(), b = el('button', `T${t.tier} ${t.role}`, tr.insertCell()); tr.dataset.tier = t.tier;
    b.dataset.tip = 'tier:' + t.tier;
  b.addEventListener('click', () => { endTour(); peel(t.tier + 1); card('tier:' + t.tier); }); explain(b, 'tier:' + t.tier);
  for (const v of [t.peak_T_K.toFixed(1), (t.z_share * 100).toFixed(1) + '%']) tr.insertCell().textContent = v;
}
$('note').textContent = `${solved ? `Solved at ${SOLVES.length}
  leakage scales, interpolated between. ` : ''}Table values are at s_lo. Dies are drawn ${ZX}× too thick, bond film ${FILM}×; package parts are illustrative.`
  + (G.bridge ? ' T0 is organic with a silicon bridge (dashed).' : '');

const warn = text => { $('card').replaceChildren(el('b', text)); };
cv.addEventListener('webglcontextlost', () => warn('The graphics context was lost. Reload the page to draw the stack again.'));
bindControls();
if (ready) build();
resize(); peel(TOP); setMode('T'); sync(); rebuild(); card('');
if (ready) {
  refine(1); if (!soft) refine(1);                                      // the first pass also compiles shaders, so time the second
  lively = !soft && cost < 90 && !matchMedia('(prefers-reduced-motion: reduce)').matches;
  if (lively) {                                                         // open with the closed package coming apart
    for (let i = 0; i <= TOP + 1; i++) snap('g' + i, 0);
    snap('lid', 1); aim('lid', 0, .5); for (let i = 0; i <= TOP + 1; i++) aim('g' + i, view.gap * .045, .5 + .13 * (TOP + 1 - i));
    snap('yaw', START.yaw - 34); aim('yaw', START.yaw); rebuild(); refine(1);
  } else refine(1500);                                                  // no animation: a still that keeps getting smoother
} else warn('This browser has no WebGL2, so the 3D maps cannot be drawn.');
queue();
new ResizeObserver(() => { if (resize()) { drawCurve(); redraw(); } }).observe(cv);
new IntersectionObserver(e => { inView = e.at(-1).isIntersecting; queue(); }).observe(cv);
</script>
</body>
</html>
"""
# matplotlib's inferno and viridis, every fifth of 256 entries
_INFERNO = (
    "00000402020c0504170a072210092d160b391e0c45260c512f0a5b380962400a67490b6a510e6c59106e61136e69166e71196e781c6d"
    "801f6c88226a902568982766a02a63a82e5fb0315bb73557bf3952c63d4dcc4248d34743d94d3ddf5337e45a31e9612bed6925f1711f"
    "f47918f78212f98b0bfa9407fb9d07fca60cfcb014fbba1ffac42af8cd37f6d746f4e156f2ea69f2f27df5f992fcffa4")
_VIRIDIS = (
    "44015446085c471063481769481d6f482475472a7a46307e453781433d844142873f48893d4e8a3a538b38598c355e8d33638d31688e"
    "2e6d8e2c718e2a768e297b8e27808e25848e23898e218e8d20928c1f978b1e9c891fa18821a58524aa8328ae802eb37c35b7793dbc74"
    "46c06f50c46a5ac86465cb5e70cf577cd25089d54895d840a2da37b0dd2fbddf26cae11fd8e219e5e419f1e51dfde725")


def render_html(result: dict) -> str:
    """Render the viewer page for one pathfind result; it loads nothing from the network."""
    payload = json.dumps(_tier_payload(result), allow_nan=False).replace("<", "\\u003c")
    return _PAGE.replace("__INFERNO__", _INFERNO).replace("__VIRIDIS__", _VIRIDIS).replace("__DATA__", payload)


def export_view(result: dict, out_path: str | Path) -> Path:
    """Write the viewer page to out_path and return its Path."""
    p = Path(out_path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(render_html(result), encoding="utf-8", newline="\n")
    return p
