"""Self-contained interactive 3D HTML viewer for `o3dt pathfind` results.

Usage: o3dt view <out.html> <pathfind_result.json>  (or `o3dt view <out.html> --demo`)
"""
from __future__ import annotations

import json
from pathlib import Path

from o3dt import pathfind as pf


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
        },
        "geom": {
            "die_um": pf.DIE_M * 1e6, "base_um": pf.BASE_M * 1e6, "bond_um": pf.BOND_M * 1e6,
            "tier_um": pf.TIER_M * 1e6, "feeds": pf.FEEDS, "bridge": bridge, "spacer_k": float(c["spacer_k"]),
        },
        "tiers": tiers,
    }


_PAGE = r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>o3dt view: 3D electrothermal stack</title>
<style>
  :root { color-scheme:dark; --bg:#0b0c0e; --deck:#131417; --line:#2b2c31; --fg:#efece6; --muted:#a29d94; --cu:#e3a36c; --ok:#8fd6a4; }
  * { box-sizing:border-box; }
  body { margin:0; background:var(--bg); color:var(--fg);
         font:12.5px/1.4 Bahnschrift,"DIN Alternate","Roboto Condensed","Segoe UI",system-ui,sans-serif;
           font-variant-numeric:tabular-nums; }
  #app { height:776px; overflow:hidden; display:grid; grid-template-rows:572px 204px; background:var(--bg); }
  #stage { position:relative; overflow:hidden; }
  canvas { position:absolute; inset:0; width:100%; height:100%; display:block; }
  #cv { cursor:grab; touch-action:none; } #cv.drag { cursor:grabbing; } #ink { pointer-events:none;
    background:linear-gradient(#0b0c0ed9,#0b0c0e00 27%,#0b0c0e00 84%,#0b0c0ed9); }
  .hud { position:absolute; pointer-events:none; text-shadow:0 1px 3px #000; }
  #margin { left:18px; top:14px; width:206px; }
  h1 { font-size:13px; font-weight:600; margin:0 0 4px; color:var(--muted); }
  #star { font-size:38px; line-height:1; font-weight:600; letter-spacing:-.01em; }
  #star small { display:block; font-size:12.5px; font-weight:400; letter-spacing:0; color:var(--muted); margin-top:3px; }
  #gauge { position:relative; height:5px; margin:9px 0 6px; border-radius:3px; }
  #gauge i { position:absolute; top:-3px; width:2px; height:11px; background:var(--fg); }
  #cert { color:var(--ok); } #cert.warn { color:#f2b950; }
  dl { right:18px; top:16px; margin:0; display:grid; grid-template-columns:auto auto; gap:1px 12px; }
  dt { color:var(--muted); } dd { margin:0; text-align:right; }
  #tip { left:18px; right:18px; bottom:12px; min-height:36px; } #tip b { display:block; font-size:14px; font-weight:600; }
  #tip span { color:#cfcac1; }
  #deck { display:grid; grid-template-columns:1.12fr 1fr 1fr; gap:24px; padding:14px 18px 0; background:var(--deck);
    border-top:1px solid var(--line); }
  .seg { display:flex; border:1px solid var(--line); border-radius:6px; overflow:hidden; }
  button { font:inherit; color:var(--fg); background:none; border:0; padding:6px 4px; cursor:pointer; }
  .seg button { flex:1; } .seg button + button { border-left:1px solid var(--line); }
  button:hover { background:#1f2025; } .seg button[aria-pressed=true] { background:var(--cu); color:#1b1108; font-weight:600; }
  :focus-visible { outline:2px solid var(--cu); outline-offset:-2px; }
  #bar { height:10px; border-radius:2px; margin:12px 0 4px; }
  .ends { display:flex; justify-content:space-between; }
  .note { color:var(--muted); font-size:11px; line-height:1.35; margin:9px 0 0; }
  .slide { display:grid; grid-template-columns:48px 1fr 36px; align-items:center; gap:8px; height:23px; color:var(--muted); }
  .slide output { text-align:right; color:var(--fg); }
  input { accent-color:var(--cu); margin:0; } input[type=range] { width:100%; }
  .checks { display:grid; grid-template-columns:1fr 1fr; gap:5px 8px; margin-top:10px; }
  .checks label { display:flex; gap:6px; align-items:center; cursor:pointer; }
  #reset { border:1px solid var(--line); border-radius:6px; padding:3px 10px; margin-top:9px; }
  table { width:100%; border-collapse:collapse; } th { color:var(--muted); font-weight:400; text-align:right; padding:0 0 3px; }
  td { text-align:right; padding:0; border-top:1px solid var(--line); height:19px; } th:first-child, td:first-child { text-align:left; }
  td button { width:100%; text-align:left; padding:0 4px 0 0; line-height:19px; } tr.off { opacity:.42; }
  td button::before { content:""; display:inline-block; width:7px; height:7px; margin-right:7px; border-radius:1px; background:var(--cu); }
  tr.off button::before { background:none; box-shadow:inset 0 0 0 1px var(--muted); }
  @media (min-width:1100px) {
    #app { grid-template:760px / 1fr 330px; height:760px; }
    #deck { display:flex; flex-direction:column; gap:26px; border:0; border-left:1px solid var(--line); padding:22px; } }
  @media (max-width:640px) {
    #app { height:auto; grid-template-rows:480px auto; } #deck { grid-template-columns:1fr; padding-bottom:18px; }
    dl { display:none; } }
</style>
</head>
<body>
<div id="app">
<div id="stage">
  <canvas id="cv" aria-label="3D stack: drag to orbit, shift-drag to pan, scroll to zoom, click a tile to pin it"></canvas>
  <canvas id="ink" aria-hidden="true"></canvas>
  <div id="margin" class="hud"><h1>o3dt stack explorer</h1><div id="star"></div><div id="gauge"><i></i></div><div id="cert"></div></div>
  <dl id="meta" class="hud"></dl>
  <div id="tip" class="hud" aria-live="polite"></div>
</div>
<div id="deck">
  <div>
    <div class="seg" role="group" aria-label="Overlay">
      <button data-mode="T">Temperature</button><button data-mode="z">Blame z</button><button data-mode="top">Top 10% z</button>
    </div>
    <div id="bar"></div><div class="ends"><span id="lo"></span><span id="mid"></span><span id="hi"></span></div>
    <p class="note" id="note"></p>
  </div>
  <div>
    <label class="slide">Explode<input id="gap" type="range" min="0" max="100"><output></output></label>
    <label class="slide">Zoom<input id="zoom" type="range" min="50" max="500"><output></output></label>
    <label class="slide">Yaw<input id="yaw" type="range" min="-180" max="180"><output></output></label>
    <label class="slide">Tilt<input id="tilt" type="range" min="8" max="90"><output></output></label>
    <div class="checks">
      <label><input type="checkbox" id="lid">Lid and TIM</label><label><input type="checkbox" id="via" checked>Interconnect</label>
      <label><input type="checkbox" id="spacer" checked>Spacers</label><label><input type="checkbox" id="sub" checked>Substrate</label>
    </div>
    <button id="reset">Reset view</button>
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
const clamp = (v, a, b) => Math.max(a, Math.min(b, v)), on = k => $(k).checked;
let MODE = 'T';

// ---------- colour ----------
const lut = s => s.match(/.{6}/g).map(h => [0, 2, 4].map(i => parseInt(h.substr(i, 2), 16)));
const MAPS = { T: lut('__INFERNO__'), z: lut('__VIRIDIS__') };
function sample(map, x) {
  const p = clamp(x, 0, 1) * (map.length - 1), i = Math.min(map.length - 2, p | 0);
  return map[i].map((v, k) => v + (map[i + 1][k] - v) * (p - i));
}
const flat = f => TIERS.flatMap(t => t[f].flat()).filter(v => v !== null);
const range = a => a.reduce((r, v) => [Math.min(r[0], v), Math.max(r[1], v)], [Infinity, -Infinity]);
const zs = flat('z').sort((a, b) => b - a), cut = zs[Math.ceil(zs.length / 10) - 1], topZ = zs.filter(v => v >= cut);
const RANGE = { T: range(flat('T')), z: range(zs) };
function colour(t, r, c) {
  if (MODE === 'top') return t.z[r][c] >= cut ? [255, 116, 24] : [66, 74, 92];
  const [a, b] = RANGE[MODE];
  return sample(MAPS[MODE], (t[MODE][r][c] - a) / Math.max(b - a, 1e-12));
}

// ---------- geometry: the die is D wide, x along columns, y along rows, z up ----------
const D = 10, ZX = 8, FILM = 20, UM = D / G.die_um, PKG = 7, SUB = 0.7, BALL = 0.36, FLOOR = -0.66;
const MAT = { floor: 0, solder: 1, copper: 2, gold: 3, board: 4, die: 5, block: 6, glass: 7, film: 8, tim: 9, lid: 10, ceramic: 11 };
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

const START = { gap: 52, zoom: 100, yaw: 38, tilt: 37 }, view = { ...START }, pan = [0, 0];
let shown = TIERS.length;                                               // tiers drawn, counted from the bottom

/** Every solid in the scene for the current sliders and toggles. */
function layout() {
  const g = view.gap * 0.045, L = { tiers: [], prisms: [], box: [], ball: [], drum: [], slabs: [] };
  const lattice = (n, half, f) => { for (let i = 0; i < n; i++) for (let j = 0; j < n;
    j++) f(((i + .5) / n * 2 - 1) * half, ((j + .5) / n * 2 - 1) * half, i, j); };
  const cell = v => Math.floor((v / D + 0.5) * N);
  let z = SUB + 0.3 + g * 0.55;
  if (on('sub')) {
    L.box.push([0, 0, SUB / 2, PKG, PKG, SUB / 2, 0.05, MAT.board, 0]);
    L.slabs.push({ k: MAT.board, half: PKG, z0: 0, z1: SUB });
    lattice(14, PKG, (x, y) => L.ball.push([x, y, -0.31, BALL, BALL, 0.35, 0, MAT.solder, 0]));
    for (const sx of [-1, 1]) for (const sy of [-1, 1]) for (const x of [5.55, 6.02, 6.49]) for (const y of [5.6,
      6.34]) {   // decoupling capacitors
      L.box.push([sx * x, sy * y, SUB + .12, .13, .17, .11, .02, MAT.ceramic, 0]);
      for (const e of [-1, 1]) L.box.push([sx * x, sy * y + e * .21, SUB + .125, .14, .06, .125, .025, MAT.solder, 0]);
    }
    if (on('via')) {
      const p = D / G.feeds;                                            // pathfind: supply pads are half a feed pitch wide
      if (M.pdn) lattice(G.feeds, D / 2, (x, y) => L.box.push([x, y, SUB + .04, p / 4, p / 4, .04, .02, MAT.gold, 0]));
      lattice(16, D / 2, (x, y, i, j) => {
        const feed = M.pdn && [i, j].every(k => Math.abs((k + .5) * G.feeds / 16 % 1 - .5) < .25);
        if (feed) L.drum.push([x, y, (SUB + .08 + z) / 2, .1, .1, (z - SUB - .08) / 2, .02, MAT.gold, 0]);
        else L.ball.push([x, y, SUB + .15, .19, .19, .16, 0, MAT.solder, 0]);
      });
    }
  }
  L.lo = on('sub') ? FLOOR : z;
  TIERS.slice(0, shown).forEach((t, i) => {
    const film = i ? G.bond_um * UM * FILM : 0, h = (i ? G.tier_um : G.base_um) * UM * ZX, under = z;
    if (i) {
      z += g;
      if (on('via') && g > 0.02) {                                      // pathfind joins tiers only where both are active
        const both = (x, y) => active(TIERS[i - 1], cell(y), cell(x)) && active(t, cell(y), cell(x)), hb = Math.min(.2, g) / 2;
        lattice(16, D / 2, (x, y) => { if (both(x, y)) L.drum.push([x, y, under + hb, .085, .085, hb, .025, MAT.copper, 0]); });
        lattice(6, D / 2, (x, y) => { if (both(x, y)) L.drum.push([x, y, under + g / 2, .042, .042, g / 2, 0, MAT.copper, 0]); });
      }
      L.box.push([0, 0, z + film / 2, D / 2 + .05, D / 2 + .05, film / 2, 0, MAT.film, i]);
    }
    const z0 = z + film, z1 = z0 + h, mid = [(z0 + z1) / 2, h / 2, Math.min(.05, h / 5)];
    L.prisms.push([t.mesh, ...mid, MAT.die, i]);
    if (t.gapMesh && on('spacer')) L.prisms.push([t.gapMesh, ...mid, G.spacer_k >= 20 ? MAT.block : MAT.glass, i]);
    L.tiers.push({ t, under, z0, z1 });
    L.slabs.push({ k: MAT.die, t, half: D / 2, z0, z1 });
    z = z1;
  });
  L.hi = z;
  if (on('lid')) {                                                      // a quarter is cut away so the top die stays in sight
    const a = z + g * .8, b = a + .2 + g * .8;
    L.prisms.push([lidMesh[0], a + .1, .1, .04, MAT.tim, 0], [lidMesh[1], b + .4, .4, .09, MAT.lid, 0], [lidMesh[2], b + 1.02, .3, .13,
      MAT.lid, 1]);
    L.slabs.push({ k: MAT.tim, half: 4.85, z0: a, z1: a + .2 }, { k: MAT.lid, half: 6.7, z0: b, z1: b + .8 }, { k: MAT.lid, half: 5.4,
      z0: b + .72, z1: b + 1.32 });
    L.hi = b + 1.32;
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
precision highp float; flat in vec3 vM; uniform float uF; ${NOISE}
void main() { float a = vM.y > 6.5 && vM.y < 7.5 ? .2 : vM.y > 7.5 && vM.y < 8.5 ? .22 : 1.; if (ign(gl_FragCoord.yx, uF) > a) discard; }`;
const FRAG = `#version 300 es
precision highp float; precision highp int; precision highp sampler2DShadow;
in vec3 vP, vN, vL; flat in vec3 vM; flat in vec3 vH; out vec4 o;
uniform vec3 uEye, uKey, uDome; uniform vec4 uAz, uXi, uBridge; uniform vec2 uRes; uniform float uF;
uniform mat4 uKeyM, uDomeM; uniform sampler2DShadow uKeyS, uDomeS; uniform sampler2D uHeat, uBoard, uEtch;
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
/** What a ray sees: the scene's slabs with rough shading, the floor, or the studio. */
vec3 look(vec3 ro, vec3 rd, float boxes) {
  float best = 1e9; vec3 col = vec3(0), inv = 1. / (rd + vec3(1e-6)); bool hit = false;
  for (int i = 0; i < uNB; i++) {
    vec3 a = (uLo[i].xyz - ro) * inv, b = (uHi[i].xyz - ro) * inv, lo = min(a, b), hi = max(a, b);
    float t = max(lo.x, max(lo.y, lo.z)); if (t < 1e-3 || t > min(hi.x, min(hi.y, hi.z)) || t > best) continue;
    vec3 p = ro + rd * t; int k = int(uLo[i].w); bool flatHit = lo.z >= t; vec3 c;
    if (k == ${MAT.die}) { vec4 h = tile(int(uHi[i].w), p.xy); if (h.a < .1) { if (uSolid == 0) continue; h.rgb = vec3(.16); }
      c = flatHit ? (rd.z < 0. ? h.rgb * .85 : vec3(.045, .05, .058)) : vec3(.05) + h.rgb * .22; }
    else if (k == ${MAT.board}) c = flatHit && rd.z < 0. ? vec3(.012, .04, .032) : vec3(.05, .05, .035);
    else { if (p.x > 0. && p.y > 0.) continue; c = k == ${MAT.lid} ? CU * (flatHit ? .3 : .22) : vec3(.3); }
    best = t; col = c; hit = true; }
  if (hit) return col;
  if (rd.z < 0.) { vec2 g = abs(ro.xy + rd.xy * ((${fl(FLOOR)} - ro.z) / rd.z));
    return vec3(.15, .15, .16) * smoothstep(${fl(PKG - 1.2)}, ${fl(PKG + 1)}, max(g.x, g.y)) + .012; }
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
  int m = int(vM.y + .5); vec3 n = normalize(vN), v = normalize(uEye - vP), T = vec3(1, 0, 0);
  vec3 alb = vec3(.2), f0 = vec3(.04), glow = vec3(0); float a = 1.; vec2 rough = vec2(.3); bool up = n.z > .7;
  if (m == ${MAT.floor}) {
    alb = vec3(.03, .031, .034); f0 = vec3(.04); rough = vec2(.13);
    vec2 g = abs(fract(vP.xy / 2. + .5) - .5) * 2. / max(fwidth(vP.xy), 1e-4);
      alb += .02 * max(smoothstep(1.1, .2, g.x), smoothstep(1.1, .2, g.y));
  } else if (m == ${MAT.solder}) { alb = vec3(0); f0 = SN; rough = vec2(.2 + .14 * vn(vP.xy * 9. + vP.z * 7.));
  } else if (m == ${MAT.copper}) { alb = vec3(0); f0 = CU; rough = vec2(.26);
  } else if (m == ${MAT.gold}) { alb = vec3(0); f0 = AU; rough = vec2(.24 + .1 * vn(vP.xy * 14.)); glow = AU * .07;
  } else if (m == ${MAT.ceramic}) { alb = vec3(.3, .19, .11); rough = vec2(.42);
  } else if (m == ${MAT.board}) {
    if (up) {
      vec2 uv = vP.xy / ${fl(2 * PKG)} + .5, e = vec2(1. / 2048., 0); vec3 t = texture(uBoard, uv).rgb;
      vec2 slope = vec2(texture(uBoard, uv + e).r - texture(uBoard, uv - e).r, texture(uBoard, uv + e.yx).r - texture(uBoard, uv - e.yx).r);
      n = normalize(n - vec3(slope * .55, 0) + (vec3(vn(vP.xy * 40.), vn(vP.yx * 40. + 9.), .5) - .5) * .03);
      alb = mix(vec3(.007, .03, .024), vec3(.03, .115, .078), t.r); rough = vec2(.3);
      alb = mix(alb, vec3(0), t.g); f0 = mix(vec3(.045), AU, t.g); alb = mix(alb, vec3(.7), t.b); }
    else { float y = (vP.z / ${fl(SUB)}); float cu = 0.;
      for (int i = 1; i < 6; i++) cu = max(cu, smoothstep(.022, .008, abs(y - float(i) / 6.)));
      float weave = vn(vec2((vP.x + vP.y) * 16., y * 26.)); alb = mix(vec3(.07, .062, .036) * (.6 + .6 * weave), vec3(.008, .032,
        .026), step(.44, abs(y - .5)));
      alb = mix(alb, CU * .25, cu); f0 = mix(f0, CU * .7, cu); rough = vec2(.45); }
  } else if (m == ${MAT.die}) {
    int t = int(vM.z + .5); vec4 h = tile(t, vP.xy - n.xy * .03); vec2 q = (vP.xy / D + .5) * N, w = fwidth(q); float aa = max(w.x, w.y);
    bool organic = t == 0 && uBridge.y > 0. && (q.y < uBridge.x || q.y > uBridge.y || q.x < uBridge.z || q.x > uBridge.w);
    if (up) {
      vec2 f = abs(fract(q) - .5); float seam = smoothstep(.5 - .02 - aa, .5 - .02, max(f.x, f.y));
      float fine = 1. - smoothstep(.02, .1, aa), cell = h21(floor(q * vec2(4., 5.)) + float(t) * 71.), row = h21(floor(q * vec2(2.,
        22.)) + 5.);
      float strap = pow(.5 + .5 * cos(q.x * 6.2831853 * 4.), 10.);
      float ink = 1. - .42 * seam + fine * ((cell - .5) * .13 + (row - .5) * .09 + strap * .1);
      alb = h.rgb * .19 * ink; glow = h.rgb * ink * (h.a > .9 ? .8 : .5); f0 = vec3(.05) + fine * strap * .05; rough = vec2(.17);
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
  } else {
    float br = vn(vec2(vP.x * .7, vP.y * 60. + vP.z * 40.)) * .6 + vn(vec2(vP.x * 2., vP.y * 170.)) * .4; alb = vec3(0);
      f0 = CU * (.8 + .25 * br); rough = vec2(.1, .3);
    n = normalize(n + vec3(0, (br - .5) * .07, 0));
    if (vM.z > .5 && up) { float e = texture(uEtch, vP.xy / 10.8 + .5).r; f0 *= 1. - .82 * e; alb = vec3(.03, .02, .016) * e; }
  }
  if (a < 1. && ign(gl_FragCoord.xy + (m == ${MAT.film} ? 37.5 + vM.z * 11. : vM.z * 17.), uF) > a) discard;
  if (dot(n, v) < 0.) n = normalize(n - 1.05 * dot(n, v) * v);

  vec3 at = vP + normalize(vN) * .035;
  vec3 light = 2.5 * vec3(1., .965, .91) * max(dot(n, uKey), 0.) * lit(uKeyS, uKeyM, at)
    + 2. * studio(uDome, .3) * 1.5 * max(dot(n, uDome), 0.) * lit(uDomeS, uDomeM, at);
  float bz = uXi.x * 2. - 1.; vec3 ball = vec3(sqrt(max(0., 1. - bz * bz)) * vec2(cos(uXi.y * 6.2831853), sin(uXi.y * 6.2831853)), bz);
  vec3 bd = normalize(n * 1.001 + ball); light += .9 * look(at, bd, 0.) * (bd.z > 0. ? .8 : 1.);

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
    27., r)); }
  o = vec4(c, 1.);
}`;
const FULL = `#version 300 es
out vec2 uv; void main() { uv = vec2(gl_VertexID & 1, gl_VertexID >> 1) * 2.; gl_Position = vec4(uv * 2. - 1., 0, 1); }`;
const MEAN = `#version 300 es
precision highp float; in vec2 uv; out vec4 o; uniform sampler2D uA, uB; uniform float uK;
void main() { o = mix(texelFetch(uA, ivec2(gl_FragCoord.xy), 0), min(texelFetch(uB, ivec2(gl_FragCoord.xy), 0), 12.), uK); }`;
const BRIGHT = `#version 300 es
precision highp float; in vec2 uv; out vec4 o; uniform sampler2D uA;
void main() { vec3 c = vec3(0); ivec2 p = ivec2(gl_FragCoord.xy) * 2, m = textureSize(uA, 0) - 1; for (int i = 0; i < 4;
  i++) c += texelFetch(uA, min(p + ivec2(i & 1, i >> 1), m), 0).rgb * .25;
  o = vec4(max(c - .75, 0.), 1); }`;
const POST = `#version 300 es
precision highp float; in vec2 uv; out vec4 o; uniform sampler2D uA, uB; uniform vec2 uRes; ${NOISE}
vec3 neutral(vec3 c) { float x = min(c.r, min(c.g, c.b)), f = x < .08 ? x - 6.25 * x * x : .04; c -= f;
  float p = max(c.r, max(c.g, c.b)); if (p < .76) return c;
  float d = .24, q = 1. - d * d / (p + d - .76); c *= q / p; return mix(c, vec3(q), 1. - 1. / (.15 * (p - q) + 1.));
    }        // Khronos PBR Neutral: keeps map colours true
void main() { vec3 c = texelFetch(uA, ivec2(gl_FragCoord.xy), 0).rgb, b = vec3(0);
  for (int l = 1; l < 6; l++) { vec2 e = exp2(float(l)) * 1.2 / uRes; for (int i = 0; i < 4;
    i++) b += textureLod(uB, uv + e * (vec2(i & 1, i >> 1) * 2. - 1.), float(l)).rgb * .25; }
  c = neutral((c + b * .055) * 1.12); c *= 1. - .3 * smoothstep(.45, .95, length(uv - .5) * 1.25);
  o = vec4(mix(c * 12.92, 1.055 * pow(max(c, 1e-5), vec3(1. / 2.4)) - .055, step(.0031308, c)) + (ign(gl_FragCoord.xy,
    3.) - .5) / 255., 1); }`;

// ---------- renderer: one jittered light, lens and reflection sample per pass, averaged while the view rests ----------
const gl = cv.getContext('webgl2', { antialias: false, alpha: false, powerPreference: 'high-performance' });
const ready = !!(gl && gl.getExtension('EXT_color_buffer_float'));
const PASSES = 320, SM = 2048;
let P, meshes, inst, heat, board, etch, shadows, target, lidMesh, floorMesh, W = 0, H = 0, dpr = 1, scene, count = 0, queued = 0,
  cost = 1e3, touched = 0;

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

function build() {
  gl.enable(gl.DEPTH_TEST);
  P = { scene: program(VERT, FRAG), shadow: program(VERT, SHADOW), mean: program(FULL, MEAN), bright: program(FULL, BRIGHT),
    post: program(FULL, POST) };
  inst = { box: mesh(boxMesh(), 1), ball: mesh(roundMesh(24, SPHERE), 1), drum: mesh(roundMesh(18, DRUM), 1) };
  for (const t of TIERS) {
    t.mesh = mesh(prismMesh(N, D, (r, c) => active(t, r, c)));
    t.gapMesh = t.T.flat().includes(null) && mesh(prismMesh(N, D, (r, c) => !active(t, r, c)));
  }
  const notch = (r, c) => !(r && c);
  lidMesh = [9.7, 13.4, 10.8].map(s => mesh(prismMesh(2, s, notch)));
  floorMesh = mesh(boxMesh());
  heat = texture(gl.RGBA8, N, N * TIERS.length, gl.RGBA, gl.UNSIGNED_BYTE, gl.NEAREST);
  board = painted(2048, 2 * PKG, paintBoard); etch = painted(1024, 10.8, paintEtch);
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
  if (target) gl.deleteRenderbuffer(target.depth);
  const depth = gl.createRenderbuffer(); gl.bindRenderbuffer(gl.RENDERBUFFER, depth);
    gl.renderbufferStorage(gl.RENDERBUFFER, gl.DEPTH_COMPONENT24, cw, ch);
  gl.framebufferRenderbuffer(gl.FRAMEBUFFER, gl.DEPTH_ATTACHMENT, gl.RENDERBUFFER, depth);
  const mean = [0, 1].map(() => make(gl.RGBA32F, gl.FLOAT, cw, ch, gl.NEAREST)), glow = make(gl.RGBA16F, gl.HALF_FLOAT, cw >> 1,
    ch >> 1, gl.LINEAR);
  gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR_MIPMAP_LINEAR);
  target = { one, mean, glow, depth, all: [one, ...mean, glow] };
  return true;
}
function paintHeat() {
  const px = new Uint8Array(N * N * TIERS.length * 4);
  TIERS.forEach((t, k) => t.T.forEach((row, r) => row.forEach((v, c) => {
    if (v !== null) px.set([...colour(t, r, c), MODE === 'top' && t.z[r][c] >= cut ? 255 : 128], ((k * N + r) * N + c) * 4);
  })));
  gl.bindTexture(gl.TEXTURE_2D, heat); gl.texSubImage2D(gl.TEXTURE_2D, 0, 0, 0, N, N * TIERS.length, gl.RGBA, gl.UNSIGNED_BYTE, px);
}

const dot = (a, b) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2], rad = Math.PI / 180;
function camera(L) {
  const cam = yaw => { const s = Math.sin(yaw), c = Math.cos(yaw), p = Math.sin(view.tilt * rad), q = Math.cos(view.tilt * rad);
    return { R: [c, -s, 0], U: [-s * p, -c * p, q], F: [s * q, c * q, p] }; };
  const C = cam(view.yaw * rad), fit = cam(45 * rad), wide = on('sub') || on('lid') ? PKG : D / 2, mid = (L.lo + L.hi) / 2;
  const ty = Math.tan(11 * rad), tx = ty * W / H; let dist = 0;
  for (const x of [-wide, wide]) for (const y of [-wide, wide]) for (const z of [L.lo - mid,
    L.hi - mid]) {   // the fit ignores yaw, so orbiting never pumps the zoom
    const p = [x, y, z]; dist = Math.max(dist, dot(p, fit.F) + Math.max(Math.abs(dot(p, fit.R)) / (tx * .86), Math.abs(dot(p,
      fit.U)) / (ty * (on('lid') ? .84 : .93))));
  }
  const k = view.zoom / 100;
  return { ...C, eye: [C.F[0] * dist, C.F[1] * dist, mid + C.F[2] * dist], fx: k / tx, fy: k / ty, ox: pan[0],
    oy: pan[1] - (on('lid') ? .12 : .02) };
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
  for (const k in inst) if (scene.L[k].length) { gl.bindVertexArray(inst[k].vao);
    gl.drawArraysInstanced(gl.TRIANGLES, 0, inst[k].n, scene.L[k].length); }
  for (const [m, z, h, b, mat, i] of scene.L.prisms) {
    gl.bindVertexArray(m.vao); gl.vertexAttrib3f(3, 0, 0, z); gl.vertexAttrib3f(4, 1, 1, h); gl.vertexAttrib3f(5, b, mat, i);
      gl.drawArrays(gl.TRIANGLES, 0, m.n);
  }
}
const bind = (u, unit, tex) => { gl.activeTexture(gl.TEXTURE0 + unit); gl.bindTexture(gl.TEXTURE_2D, tex); gl.uniform1i(u, unit); };
let phi = 1.1; for (let i = 0; i < 40; i++) phi = Math.pow(1 + phi, 1 / 11);
const ALPHA = Array.from({ length: 10 }, (_, i) => Math.pow(1 / phi, i + 1));   // low-discrepancy steps, one per sample dimension
const unit = v => { const l = Math.hypot(...v); return v.map(x => x / l); };

function pass() {
  const { L, C } = scene, u = ALPHA.map(a => (.5 + a * count) % 1), sc = P.scene.u;
  const world = ([x, y, z]) => [C.R[0] * x - C.R[1] * y, C.R[1] * x + C.R[0] * y, z];
         // studio frame (x right, y to the viewer) to scene
  const key = unit(world([-.62 + (u[0] - .5) * .42, -.42 + (u[1] - .5) * .42, 1])), hz = Math.max(.06, u[2]),
    hr = Math.sqrt(1 - hz * hz), ha = u[3] * 2 * Math.PI;
  const dome = [hr * Math.cos(ha), hr * Math.sin(ha), hz], suns = [key, dome].map(d => sunMatrix(d, L));
  gl.enable(gl.DEPTH_TEST); gl.useProgram(P.shadow.p); gl.uniform1f(P.shadow.u.uF, count); gl.viewport(0, 0, SM, SM);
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
  gl.uniform4fv(sc.uBridge, G.bridge || [0, 0, 0, 0]); gl.uniform1i(sc.uSolid, +on('spacer')); gl.uniform1i(sc.uBalls, +on('sub'));
  gl.uniform1i(sc.uNB, L.slabs.length); gl.uniform4fv(sc.uLo, scene.lo); gl.uniform4fv(sc.uHi, scene.hi);
  [[sc.uKeyS, shadows[0].tex], [sc.uDomeS, shadows[1].tex], [sc.uHeat, heat], [sc.uBoard, board], [sc.uEtch, etch]].forEach(([l, t],
    i) => bind(l, i, t));
  solids();
  gl.bindVertexArray(floorMesh.vao); gl.vertexAttrib3f(3, 0, 0, FLOOR - .5); gl.vertexAttrib3f(4, 70, 70, .5);
    gl.vertexAttrib3f(5, 0, MAT.floor, 0); gl.drawArrays(gl.TRIANGLES, 0, floorMesh.n);

  const [prev, next] = target.mean;
  gl.disable(gl.DEPTH_TEST); gl.bindVertexArray(null); gl.useProgram(P.mean.p); gl.bindFramebuffer(gl.FRAMEBUFFER, next.fb);
  bind(P.mean.u.uA, 0, prev.tex); bind(P.mean.u.uB, 1, target.one.tex); gl.uniform1f(P.mean.u.uK, 1 / (count + 1));
    gl.drawArrays(gl.TRIANGLES, 0, 3);
  target.mean = [next, prev]; count++;
}
function present() {
  gl.disable(gl.DEPTH_TEST); gl.bindVertexArray(null);
  gl.useProgram(P.bright.p); gl.bindFramebuffer(gl.FRAMEBUFFER, target.glow.fb); gl.viewport(0, 0, cv.width >> 1, cv.height >> 1);
  bind(P.bright.u.uA, 0, target.mean[0].tex); gl.drawArrays(gl.TRIANGLES, 0, 3);
  gl.useProgram(P.post.p); gl.bindFramebuffer(gl.FRAMEBUFFER, null); gl.viewport(0, 0, cv.width, cv.height);
  bind(P.post.u.uB, 1, target.glow.tex); gl.generateMipmap(gl.TEXTURE_2D); bind(P.post.u.uA, 0, target.mean[0].tex);
  gl.uniform2f(P.post.u.uRes, cv.width, cv.height); gl.drawArrays(gl.TRIANGLES, 0, 3);
}
const enough = () => cost > 150 ? 40 : PASSES;                          // a software renderer stops early instead of burning the CPU
/** Add passes until the time budget (ms) is spent; at least one, so the picture always advances. */
function refine(budget, limit = enough()) {
  const t0 = performance.now(), n0 = count;
  do {
    for (let i = clamp(Math.floor(budget / cost / 2), 1, 8); i-- && count < limit;) pass();
    gl.bindFramebuffer(gl.FRAMEBUFFER, target.one.fb);                  // gl.finish does not wait in Chrome; reading one pixel does
    gl.readPixels(0, 0, 1, 1, gl.RGBA, gl.HALF_FLOAT, new Uint16Array(4));
    cost = (performance.now() - t0) / Math.max(1, count - n0);
  } while (count < limit && performance.now() - t0 + cost < budget);
  present();
}
function frame() {
  queued = 0;
  if (!ready || gl.isContextLost()) return;
  refine(performance.now() - touched < 160 ? 22 : 40);
  if (count < enough()) queued = requestAnimationFrame(frame);
}
/** Rebuild the scene after any change and start averaging again. */
function redraw() {
  const L = layout();
  scene = { L, C: camera(L), lo: new Float32Array(48), hi: new Float32Array(48) };
  L.slabs.forEach((s, i) => { scene.lo.set([-s.half, -s.half, s.z0, s.k], i * 4);
    scene.hi.set([s.half, s.half, s.z1, s.t ? s.t.tier : 0], i * 4); });
  touched = performance.now(); count = 0; annotate();
  if (!ready) return;
  for (const k in inst) { gl.bindBuffer(gl.ARRAY_BUFFER, inst[k].buf);
    gl.bufferData(gl.ARRAY_BUFFER, new Float32Array(L[k].flat()), gl.DYNAMIC_DRAW); }
  if (!queued) queued = requestAnimationFrame(frame);
}

// ---------- callouts and markers, on a crisp 2D layer ----------
let hover = null, pin = null;
const title = s => s[0].toUpperCase() + s.slice(1);
function annotate() {
  const { L } = scene, corners = h => [[-h, -h], [h, -h], [-h, h], [h, h]];
  pen.setTransform(dpr, 0, 0, dpr, 0, 0); pen.clearRect(0, 0, W, H);
  const extreme = (half, z, s) => corners(half).map(([x, y]) => project([x, y, z])).reduce((a, b) => s * b[0] > s * a[0] ? b : a);
  const right = L.tiers.map(({ t, z0, z1 }) => ({ at: extreme(D / 2, (z0 + z1) / 2, 1), a: `T${t.tier} ${title(t.role)}`,
    b: `${t.peak_T_K.toFixed(1)} K peak` })), left = [];
  if (on('lid')) { const [tim, , plate] = L.slabs.slice(-3); right.push({ at: extreme(4.85, tim.z1, 1), a: 'TIM' });
    left.push({ at: extreme(5.4, plate.z1, -1), a: 'Copper lid', b: 'quarter cut away' }); }
  const top = L.tiers.at(-1), vias = view.gap > 4 ? L.drum.filter(d => d[7] === MAT.copper && d[2] > top.under).map(d => project(d.slice(0, 3))) : [];
  if (vias.length) left.push({ at: vias.reduce((a, b) => b[0] < a[0] ? b : a), a: 'Bumps and TSVs', b: 'copper' });
  if (on('sub')) {
    if (M.pdn && on('via')) left.push({ at: extreme(D / 2 - .6, SUB + .12, -1), a: 'Supply feeds',
      b: `${G.feeds} × ${G.feeds} gold pads` });
    left.push({ at: extreme(PKG, -.3, -1), a: 'BGA solder' }); right.push({ at: extreme(PKG, SUB / 2, 1), a: 'Substrate' });
  }
  const font = (w, s) => { pen.font = `${w} ${s}px Bahnschrift,"DIN Alternate","Roboto Condensed","Segoe UI",sans-serif`; };
  pen.textBaseline = 'middle'; pen.lineJoin = 'round';
  const write = (s, x, y, c) => { pen.strokeStyle = 'rgba(9,10,12,.8)'; pen.lineWidth = 3; pen.strokeText(s, x, y); pen.fillStyle = c;
    pen.fillText(s, x, y); };
  if (W > 560) for (const [list, side] of [[left, -1], [right, 1]]) {
    const x = side > 0 ? W - 88 : 108; let y = side > 0 ? 146 : 158;       // below the head-up text
    list.sort((a, b) => a.at[1] - b.at[1]);
    for (const l of list) {                                             // from the top down, pushed apart so none overlap
      if (y > H - 74 || side * (l.at[0] - x) > -4 || l.at[1] < 0 || l.at[1] > H) continue;
      y = Math.max(y, l.at[1]);
      const tx = x + side * 5;
      pen.strokeStyle = 'rgba(236,228,216,.5)'; pen.lineWidth = 1; pen.beginPath(); pen.moveTo(...l.at);
        pen.lineTo(x - side * Math.min(14, Math.abs(l.at[0] - x) / 2), y); pen.lineTo(x, y); pen.stroke();
      pen.fillStyle = '#efece6'; pen.beginPath(); pen.arc(...l.at, 2, 0, 7); pen.fill();
      pen.textAlign = side > 0 ? 'left' : 'right';
      font(600, 12.5); write(l.a, tx, y, '#efece6'); font(400, 11); if (l.b) write(l.b, tx, y + 13, '#b3ada3');
      y += l.b ? 32 : 20;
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
}

/** Nearest solid under a stage pixel: a tier tile, or a named part. */
function pick(mx, my) {
  const { L, C } = scene, u = (mx / W * 2 - 1 - C.ox) / C.fx, v = (1 - my / H * 2 - C.oy) / C.fy, d = C.F.map((f,
    i) => C.R[i] * u + C.U[i] * v - f);
  const NAMES = { [MAT.lid]: 'Copper heat-spreader lid (illustrative)', [MAT.tim]: 'Thermal interface material (illustrative)',
    [MAT.board]: 'Organic package substrate (illustrative)' };
  let best = Infinity, got = null;
  for (const s of L.slabs) {
    let a = 0, b = Infinity;
    [[-s.half, s.half], [-s.half, s.half], [s.z0, s.z1]].forEach((r, i) => { const t = r.map(e => (e - C.eye[i]) / (d[i] || 1e-9));
      a = Math.max(a, Math.min(...t)); b = Math.min(b, Math.max(...t)); });
    if (a >= b) continue;
    for (let k = 0; k <= 64; k++) {                                     // walk through the slab: a cutout lets the ray pass
      const t = a + (b - a) * k / 64, x = C.eye[0] + d[0] * t, y = C.eye[1] + d[1] * t;
      if (t >= best) break;
      let hit = { part: NAMES[s.k] };
      if (s.t) {
        const r = clamp(Math.floor((y / D + .5) * N), 0, N - 1), c = clamp(Math.floor((x / D + .5) * N), 0, N - 1);
        hit = active(s.t, r, c) ? { t: s.t, r, c } : on('spacer') && { part: `Tier ${s.t.tier} spacer, k = ${G.spacer_k} W/mK (no active devices)` };
      } else if (s.k !== MAT.board && x > 0 && y > 0) hit = null;
      if (hit) { best = t; got = hit; break; }
    }
  }
  return got;
}
function describe() {
  const s = hover || pin, el = $('tip'); el.replaceChildren();
  const line = (tag, text) => { const e = document.createElement(tag); e.textContent = text; el.append(e); };
  if (!s) { line('b', 'Hover a tile to read it'); line('span', 'Click pins it. Drag orbits, shift-drag pans, scroll zooms.'); return; }
  if (s.part) { line('b', s.part); return; }
  const T = s.t.T[s.r][s.c], z = s.t.z[s.r][s.c];
  line('b', `Tier ${s.t.tier} (${s.t.role}), row ${s.r}, col ${s.c}${s === pin ? ', pinned' : ''}`);
  line('span', `${T.toFixed(2)} K (${(T - 273.15).toFixed(2)} °C), z share ${(z * 100).toPrecision(4)}%${z >= cut ? ', in the top 10%' : ''}`);
}

// ---------- controls ----------
function setMode(m) {
  MODE = m;
  document.querySelectorAll('[data-mode]').forEach(b => b.setAttribute('aria-pressed', b.dataset.mode === m));
  const stops = m === 'top' ? '#424a5c 90%,#ff7418 90%' : MAPS[m].map(c => `rgb(${c})`).join(',');
  $('bar').style.background = `linear-gradient(90deg,${stops})`;
  const pc = v => (v * 100).toPrecision(3) + '%', [a, b] = RANGE[m === 'top' ? 'z' : m], sum = l => l.reduce((x, v) => x + v, 0);
  const text = m === 'T' ? [a.toFixed(1) + ' K', ((a + b) / 2).toFixed(1), b.toFixed(1) + ' K']
    : m === 'z' ? [pc(a), 'per tile', pc(b)] : [`${topZ.length} of ${zs.length} tiles carry ${(sum(topZ) / sum(zs) * 100).toFixed(1)}% of z`, '', ''];
  ['lo', 'mid', 'hi'].forEach((id, i) => { $(id).textContent = text[i]; });
  if (ready) paintHeat();
  redraw();
}
function sync() {
  for (const k in view) { $(k).value = view[k]; $(k).nextElementSibling.textContent = Math.round(view[k]) + { gap: '', zoom: '%',
    yaw: '°', tilt: '°' }[k]; }
  redraw();
}
function peel(n) {
  shown = n; if (pin && pin.t.tier >= n) { pin = null; describe(); }
  for (const tr of $('tiers').rows) { const off = +tr.dataset.tier >= n; tr.classList.toggle('off', off);
    tr.querySelector('button').setAttribute('aria-pressed', !off); }
  redraw();
}
for (const k in view) $(k).addEventListener('input', e => { view[k] = +e.target.value; sync(); });
for (const k of ['lid', 'via', 'spacer', 'sub']) $(k).addEventListener('change', redraw);
document.querySelectorAll('[data-mode]').forEach(b => b.addEventListener('click', () => setMode(b.dataset.mode)));
$('reset').addEventListener('click', () => { Object.assign(view, START); pan.fill(0); pin = null; describe(); peel(TIERS.length);
  sync(); });

let grab = null;
const same = (a, b) => a === b || (a && b && a.t === b.t && a.r === b.r && a.c === b.c && a.part === b.part);
cv.addEventListener('pointerdown', e => { grab = { x: e.clientX, y: e.clientY, moved: 0 }; cv.setPointerCapture(e.pointerId);
  cv.classList.add('drag'); });
cv.addEventListener('pointermove', e => {
  if (!grab) { const s = pick(e.offsetX, e.offsetY); if (!same(s, hover)) { hover = s; describe(); annotate(); } return; }
  const dx = e.clientX - grab.x, dy = e.clientY - grab.y;
  grab.moved += Math.abs(dx) + Math.abs(dy); grab.x = e.clientX; grab.y = e.clientY;
  if (grab.moved < 4) return;
  if (e.shiftKey) { pan[0] += 2 * dx / W; pan[1] -= 2 * dy / H; }
  else { view.yaw = ((view.yaw - dx * 0.4 + 180) % 360 + 360) % 360 - 180; view.tilt = clamp(view.tilt + dy * 0.3, 8, 90); }
  hover = null; sync();
});
cv.addEventListener('pointerup', e => {
  if (grab && grab.moved < 4) { const s = pick(e.offsetX, e.offsetY); pin = s && s.t && !same(s, pin) ? s : null; describe(); annotate(); }
});
cv.addEventListener('lostpointercapture', () => { grab = null; cv.classList.remove('drag'); });
cv.addEventListener('pointerleave', () => { hover = null; describe(); annotate(); });
cv.addEventListener('wheel', e => { e.preventDefault(); view.zoom = clamp(view.zoom * Math.exp(-e.deltaY * 0.0012), 50, 500); sync();
  }, { passive: false });

// ---------- text ----------
const signed = v => (v >= 0 ? '+' : '') + (v * 100).toFixed(1) + '%', el = (tag, text, to) => { const e = document.createElement(tag);
  e.textContent = text; to.append(e); return e; };
$('star').textContent = M.s_star + '×'; el('small', 'nominal leakage at runaway, s*', $('star'));
const span = Math.max(M.s_hi, 1) * 1.18, pct = v => (v / span * 100).toFixed(2) + '%';
$('gauge').style.background = `linear-gradient(90deg,#4f9a68 ${pct(M.s_lo)},#c2452f ${pct(M.s_hi)})`;
$('gauge').firstElementChild.style.left = pct(1); $('gauge').title = 'Mark: nominal leakage, 1×';
$('cert').textContent = `[${M.s_lo}, ${M.s_hi}] ${M.certified ? 'Tarski certified' : 'not certified'}`;
if (!M.certified) $('cert').classList.add('warn');
const rows = [['Stack', `${M.tiers} tiers, ${M.shape}, ${N}×${N}`], ['Order', M.orientation],
  ['Against other order', M.orientation_gain === null ? 'other infeasible' : signed(M.orientation_gain)]];
if (M.nominal_peak_T_K) rows.push(['Nominal peak', `${M.nominal_peak_T_K.toFixed(1)} K`]);
if (M.pdn) rows.push(['PDN margin shift', signed(M.pdn.s_star_shift)], ['Max IR drop at s_lo',
  `${M.pdn.max_drop_at_s_lo_mV.toFixed(1)} mV`]);
for (const [k, v] of rows) { el('dt', k, $('meta')); el('dd', v, $('meta')); }
for (const t of [...TIERS].reverse()) {
  const tr = $('tiers').insertRow(), b = el('button', `T${t.tier} ${t.role}`, tr.insertCell()); tr.dataset.tier = t.tier;
    b.title = 'Lift off every tier above this one';
  b.addEventListener('click', () => peel(t.tier + 1));
  for (const v of [t.peak_T_K.toFixed(1), (t.z_share * 100).toFixed(1) + '%']) tr.insertCell().textContent = v;
}
$('note').textContent = `Maps${M.pdn ? ' and IR drop' : ''} are at the certified safe leakage scale s_lo, not nominal. Die thickness is drawn ${ZX}×, bond film ${FILM}×. `
  + `Package parts and bump counts are illustrative.${G.bridge ? ' T0 is organic with a silicon bridge (dashed).' : ''}`;

if (ready) build();
resize(); describe(); peel(TIERS.length); setMode('T'); sync();
const warn = text => { $('tip').replaceChildren(); el('b', text, $('tip')); };
cv.addEventListener('webglcontextlost', () => warn('The graphics context was lost. Reload the page to draw the stack again.'));
if (ready) refine(2500, 48);                                            // the first paint is already smooth, also on a software renderer
else warn('This browser has no WebGL2, so the 3D maps cannot be drawn.');
new ResizeObserver(() => { if (resize()) redraw(); }).observe(cv);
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
