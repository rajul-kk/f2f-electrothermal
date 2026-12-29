"""Dry run for the tier-wall law: measured ASAP7 corner leakage on routed cells, pvt_wall parity, a lumped wall law.

Usage: python -B gates/a25_node_wall/node_wall_dry.py <ASAP7 lib dir> <work dir> <out.json>
"""
import gzip
import json
import re
import sys
import time
from pathlib import Path

import numpy as np
from scipy.optimize import least_squares

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "gates/m3d_part"), str(ROOT / "gates/rq9"), str(ROOT / "dry/c7")]
import hvt_study as hs
import ntier
import split
import tier_wall_pvt as twp
from f2fet import _g4 as g4
from f2fet import _g4b as dp
from f2fet import default_opentsense_root
from f2fet.margin import load_leak_curve, load_power_verified
from f2fet.stack_power import build_m3d_stack
from opentsense.stack import model
from opentsense.thermal import runaway

from o3dt.eco import parse_liberty_leakage

PVT_WALL = ROOT / "gates/rq9/record/2026-12-21_pvt_wall/result.json"
VTS = {"RVT": "R", "LVT": "L", "SRAM": "SRAM"}
CORNERS = ("TT", "FF", "SS")
# g92e kit and its pinned result hash per Vt; shortcut: g92e has no SRAM-Vt curve, RVT's stands in
KITS = {"RVT": ("asap7", g4.G92E_ASAP7_RESULT_SHA), "SRAM": ("asap7", g4.G92E_ASAP7_RESULT_SHA),
        "LVT": ("asap7_lvt", "b8efa14a6b47a9dbebdc8d1669e1bea18053e91443997c6a27a0db69552a95a8")}
DESIGNS = {"ibex": ("gates/m3d_part/runs/power_v0/default/sta.log", False, float(hs.g3.dry_stack.PAD_UM)),
           "tpu": ("gates/rq1/runs/tpu_prog_v2/power/W1/sta.log", True, 64.8)}
TRAIN, HELD_OUT = (2, 3, 4), (5, 6)
REGIME = (0.5, 2.0)


def curve_of(kit, sha):
    """(curve over g4.TEMPS_C, sha256) of a hash-checked g92e kit."""
    _, curve, sha = load_leak_curve(default_opentsense_root() / f"gates/g92e/record/{kit}/result.json", expected_sha=sha)
    return curve, sha


def log_phi(t_c, curve):
    """log of the leakage curve at t_c (C), log-linear between table points and along the end segments outside."""
    x, y = np.asarray(g4.TEMPS_C), np.log(curve)
    t = np.asarray(t_c, dtype=float)
    lo, hi = (y[1] - y[0]) / (x[1] - x[0]), (y[-1] - y[-2]) / (x[-1] - x[-2])
    return np.where(t < x[0], y[0] + (t - x[0]) * lo, np.where(t > x[-1], y[-1] + (t - x[-1]) * hi, np.interp(t, x, y)))


def read_corner(lib_dir, vt, corner):
    """(nominal C, nominal V, {cell: leakage pW}) of one Vt and corner: every family file, the oldest dated one each."""
    files = {}
    for p in sorted(Path(lib_dir).glob(f"asap7sc7p5t_*_{vt}_{corner}_nldm_2*.lib*")):
        files.setdefault(p.name.split(f"_{vt}_")[0], p)
    if not files:
        raise FileNotFoundError(f"no {vt} {corner} Liberty files in {lib_dir}")
    cond, leak = set(), {}
    for p in files.values():
        raw = p.read_bytes()
        txt = (gzip.decompress(raw) if p.suffix == ".gz" else raw).decode()
        cond.add(tuple(float(re.search(rf"nom_{k}\s*:\s*([-\d.]+)", txt).group(1)) for k in ("temperature", "voltage")))
        leak |= parse_liberty_leakage(txt)
    if len(cond) != 1:
        raise ValueError(f"{vt} {corner} files disagree on nominal conditions: {cond}")
    return (*cond.pop(), leak)


def routed_cells(sta_log, is_vcd, side_um):
    """[(RVT base name, tile, TT leakage W)] per placed instance of a routed design."""
    log = (ROOT / sta_log).read_text(encoding="utf-8")
    joined, _ = hs.g3.join_power_to_tiers(hs.g3.parse_power_report(log, is_vcd=is_vcd)[0], hs.rect_rows(log))
    masters = dict(re.findall(r"^RECT (\S+) (\S+) ", log, re.MULTILINE))
    return [(hs.base_of(masters[r["name"]]), hs.cell_tile(r, side_um), r["power_W"]["leakage"]) for r in joined]


def corner_ratios(cells, libs, curves):
    """Per Vt and corner: the design's leakage-weighted corner / TT ratio, raw and with both libraries taken to 25 C."""
    out = {}
    for vt, sfx in VTS.items():
        t_tt, _, tt = libs[vt]["TT"]
        out[vt] = {}
        for corner in CORNERS[1:]:
            t_c, v_c, lc = libs[vt][corner]
            shift = np.exp(log_phi(t_tt, curves[vt]) - log_phi(t_c, curves[vt]))
            w = np.array([p for _, _, p in cells])
            names = [f"{b}_{sfx}" for b, _, _ in cells]
            ok = np.array([n in tt and n in lc and tt[n] > 0 for n in names])
            r = np.array([lc[n] / tt[n] if k else 0.0 for n, k in zip(names, ok)])
            tiles = np.array([t for _, t, _ in cells])
            num, den = np.bincount(tiles, w * r * ok), np.bincount(tiles, w * ok)
            per_tile = num[den > 0] / den[den > 0] * shift
            out[vt][corner] = {
                "nom_C": t_c, "nom_V": v_c, "coverage_instances": float(ok.mean()),
                "coverage_leakage": float(w[ok].sum() / w.sum()),
                "ratio_raw": float((w * r)[ok].sum() / w[ok].sum()), "ratio_25C": float((w * r)[ok].sum() / w[ok].sum() * shift),
                "ratio_25C_tile_min": float(per_tile.min()), "ratio_25C_tile_max": float(per_tile.max()),
            }
    return out


def parity(work, curve):
    """Rebuild the 2-tier frontside rows of pvt_wall and compare their TT brackets bit for bit."""
    rec = {(r["design"], r["cooling"], r["tiers"]): r for r in json.loads(PVT_WALL.read_text(encoding="utf-8"))["rows"]}
    out = {}
    for design, (base_um, units) in twp.DESIGNS.items():
        side, lid = twp.fold_geometry(base_um, 2)
        folder = Path(work) / f"{design}_n2"
        build_m3d_stack(folder, n=16, die_side_um=side, lid_widths=lid)
        r_op = runaway.operator(twp.operator(ntier.ntier(model.load(str(folder / "stack.yaml")), 2), ntier.dies(2)))
        want = rec[design, "frontside", 2]["margins"]
        for u, p in units.items():
            dyn2, an2, _, _ = load_power_verified(ROOT / p)
            for t_amb in ntier.T_AMBS:
                got = twp.margins(r_op, split.folded(dyn2, 2), split.folded(an2, 2), curve, t_amb)["corners"]["TT"]
                ref = want[f"{u}@{t_amb:g}K"]["corners"]["TT"]
                out[f"{design}/{u}@{t_amb:g}K"] = max(abs(got[k] / ref[k] - 1) for k in ("s_lo", "s_hi"))
    return out


def lumped_s_star(r_kw, p_w, l0_w, t_amb, curve):
    """Largest leakage scale with an operating point of T = t_amb + R (P + s L0 phi(T)): max over T of s(T)."""
    t = np.linspace(t_amb, dp.T_CAP, 20001)
    return float(np.max((t - t_amb - r_kw * p_w) / (r_kw * l0_w * np.exp(log_phi(t - 273.15, curve)))))


def wall_law(curve):
    """Fit R_n = a + b (n - 2) per design and cooling on 2-4 tiers of pvt_wall (TT), predict 5 and 6 tiers."""
    rows = json.loads(PVT_WALL.read_text(encoding="utf-8"))["rows"]
    cells = {}
    for r in rows:
        for key, m in r["margins"].items():
            unit, amb = key.split("@")
            tt = m["corners"]["TT"]
            p = r["power"][unit]
            cells.setdefault((r["design"], r["cooling"]), []).append(
                (r["tiers"], p["dyn_W"], p["leak_25C_W"], float(amb[:-1]), float(np.sqrt(tt["s_lo"] * tt["s_hi"]))))
    fits, errs = {}, []
    for (design, cooling), pts in cells.items():
        train = [c for c in pts if c[0] in TRAIN]
        test = [c for c in pts if c[0] in HELD_OUT]

        def resid(x, pts=train):
            return [np.log(lumped_s_star(np.exp(x[0]) + x[1] * (n - 2), p, l0, ta, curve) / s) for n, p, l0, ta, s in pts]

        x = least_squares(resid, [np.log(1e4), 1e4], bounds=([0, -np.inf], [np.inf, np.inf])).x
        pred = [(n, ta, s, lumped_s_star(np.exp(x[0]) + x[1] * (n - 2), p, l0, ta, curve)) for n, p, l0, ta, s in test]
        errs += [(n, q / s - 1) for n, _, s, q in pred]
        fits[f"{design}/{cooling}"] = {
            "R2_K_per_W": float(np.exp(x[0])), "dR_per_tier_K_per_W": float(x[1]),
            "train_max_abs_err": float(np.max(np.abs(np.expm1(resid(x))))),
            "held_out": [{"tiers": n, "t_amb_K": ta, "s_star_fv": s, "s_star_law": q, "err": q / s - 1} for n, ta, s, q in pred]}
    summary = {}
    for t in HELD_OUT:
        e = np.abs([x for n, x in errs if n == t])
        summary[f"{t}T"] = {"cells": len(e), "median_abs_err": float(np.median(e)), "max_abs_err": float(e.max())}
    return fits, summary


def regime(ratios):
    """Share of pvt_wall cells (tier, design, cooling, unit, ambient, measured corner) with s* in REGIME."""
    rows = json.loads(PVT_WALL.read_text(encoding="utf-8"))["rows"]
    s = []
    for r in rows:
        m_c = {"TT": 1.0, **{c: ratios[r["design"]]["RVT"][c]["ratio_25C"] for c in CORNERS[1:]}}
        for m in r["margins"].values():
            tt = m["corners"]["TT"]
            s += [np.sqrt(tt["s_lo"] * tt["s_hi"]) / k for k in m_c.values()]
    s = np.array(s)
    inside = (s >= REGIME[0]) & (s <= REGIME[1])
    return {"cells": len(s), "share_in_regime": float(inside.mean()), "min_s": float(s.min()), "max_s": float(s.max())}


def main(lib_dir, work, out):
    t0 = time.perf_counter()
    curves, shas = {}, {}
    for vt, (kit, sha) in KITS.items():
        curves[vt], shas[kit] = curve_of(kit, sha)
    libs = {vt: {c: read_corner(lib_dir, vt, c) for c in CORNERS} for vt in VTS}
    ratios = {d: corner_ratios(routed_cells(*cfg), libs, curves) for d, cfg in DESIGNS.items()}
    fits, law = wall_law(curves["RVT"])
    doc = {"leak_curve_sha256": shas, "assumed_before": twp.CORNERS, "corner_ratios": ratios,
           "pvt_wall_parity_max_rel": parity(work, curves["RVT"]), "wall_law": law, "wall_law_fits": fits,
           "regime_with_measured_corners": regime(ratios), "wall_s": round(time.perf_counter() - t0, 1), "complete": True}
    Path(out).parent.mkdir(parents=True, exist_ok=True)
    Path(out).write_text(json.dumps(doc, indent=1, allow_nan=False) + "\n", encoding="utf-8", newline="\n")
    print(json.dumps({k: doc[k] for k in ("corner_ratios", "pvt_wall_parity_max_rel", "wall_law", "regime_with_measured_corners")},
                     indent=1), flush=True)


if __name__ == "__main__":
    main(*sys.argv[1:4])
