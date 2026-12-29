"""Full tier-wall law gate on measured ASAP7 corners: FV stage, exact-k(T) queue, and evaluation (registration.md).

Usage: python -B gates/a25_node_wall/node_wall_gate.py fv <ASAP7 lib dir> <work dir> <out.json>
       python -B gates/a25_node_wall/node_wall_gate.py kt <work dir> <out.json> <kt.json>
       python -B gates/a25_node_wall/node_wall_gate.py evaluate <out.json> [<kt.json>]
"""
import dataclasses
import json
import sys
import time
from pathlib import Path

import numpy as np
from scipy.optimize import least_squares

sys.path.insert(0, str(Path(__file__).resolve().parent))
import node_wall_dry as nw  # noqa: I001 (puts gates/rq9 on sys.path)
import cooling_bs
import ntier
import split
import tier_wall_pvt as twp
from f2fet import _g4 as g4
from f2fet import _g4b as dp
from f2fet import kt
from f2fet import network as netw
from f2fet.margin import load_power_verified
from f2fet.stack_power import build_m3d_stack
from opentsense.stack import model
from opentsense.thermal import electrothermal as et
from opentsense.thermal import runaway

MDI_UM = 0.03                                   # imec sequential CFET: MDI of at most 30 nm
MDI = {"oxide": model.Material(1.4, 1.6e6), "sin": model.Material(3.0, 2.0e6)}
# stack: (MDI material or None, backside build, bottom sink share)
STACKS = {"frontside": (None, False, 0.0), "backside_power": (None, True, 0.0), "dual_10pct": (None, False, 0.1),
          "dual_full": (None, False, 1.0), "cfet_mdi_oxide_bspdn": ("oxide", True, 0.0),
          "cfet_mdi_sin_bspdn": ("sin", True, 0.0)}
SINGLE = ("frontside", "backside_power", "cfet_mdi_oxide_bspdn", "cfet_mdi_sin_bspdn")
N2_SCALE = 1.8 * 1.6 * 1.15 * 0.70 * 0.70 * 0.725   # published TSMC density x power steps, N7 -> N2
BAND, KT_BAND = (0.5, 2.0), (0.7, 1.5)
CURVE_OF = {"RVT": "RVT", "LVT": "LVT", "SRAM": "RVT"}


def cfet(stack, mdi):
    """The stack with every inter-tier ILD replaced by an MDI_UM film of the named MDI material."""
    def swap(layer):
        if not layer.name.startswith("ild"):
            return layer
        return dataclasses.replace(layer, thickness_um=MDI_UM,
                                   regions=[dataclasses.replace(r, material="mdi") for r in layer.regions])
    return dataclasses.replace(stack, name=f"{stack.name}_mdi_{mdi}", materials=stack.materials | {"mdi": MDI[mdi]},
                               layers=[swap(lay) for lay in stack.layers]).validate()


def build_stack(work, design, n, name):
    """(stack, bottom sink share, die side um) of one design, tier count and stack name."""
    side, lid = twp.fold_geometry(twp.DESIGNS[design][0], n)
    folder = Path(work) / f"{design}_n{n}"
    build_m3d_stack(folder, n=16, die_side_um=side, lid_widths=lid)
    front = ntier.ntier(model.load(str(folder / "stack.yaml")), n)
    mdi, backside, share = STACKS[name]
    st = cfet(front, mdi) if mdi else front
    return (cooling_bs.backside(st, 50, 71) if backside else st), share, side


def bracket(r_op, dyn, an, curve, t_amb):
    """Certified fixed-k TT bracket on the anchor map an."""
    n = len(dyn)
    b = g4._certified_bracket(r_op, dyn, lambda s: et.LeakModel(g4.TEMPS_C, an[:, None] * curve[None, :], np.arange(n), n, s),
                              t_amb, lo=1e-3, hi=1e6, rtol=ntier.RTOL, max_it=dp.MAX_IT, t_cap=dp.T_CAP)
    return {"s_lo": b["s_lo"], "s_hi": b["s_hi"], "certified": bool(dp.certified(b))}


def multipliers(lib_dir):
    """Per design: {vt: {k_vt, corner m_c}}, plus coverage and conditions, from the routed cells and the libraries."""
    curves = {vt: nw.curve_of(*nw.KITS[vt])[0] for vt in nw.VTS}
    libs = {vt: {c: nw.read_corner(lib_dir, vt, c) for c in nw.CORNERS} for vt in nw.VTS}
    out = {}
    for design, cfg in nw.DESIGNS.items():
        cells = nw.routed_cells(*cfg)
        ratios = nw.corner_ratios(cells, libs, curves)
        w = np.array([p for _, _, p in cells])
        rvt = libs["RVT"]["TT"][2]
        out[design] = {}
        for vt, sfx in nw.VTS.items():
            tt = libs[vt]["TT"][2]
            ok = np.array([f"{b}_{sfx}" in tt and f"{b}_R" in rvt for b, _, _ in cells])
            k = np.array([tt[f"{b}_{sfx}"] / rvt[f"{b}_R"] if o else 0.0 for (b, _, _), o in zip(cells, ok)])
            out[design][vt] = {"k_vt": float((w * k)[ok].sum() / w[ok].sum()), "TT": {"m": 1.0},
                               **{c: {"m": r["ratio_25C"], **r} for c, r in ratios[vt].items()}}
    return out


def fv(lib_dir, work, out):
    """FV stage: every design, stack and tier; RVT, LVT and 2 nm brackets per unit and ambient; resumes from out."""
    t0 = time.perf_counter()
    curves, shas = {}, {}
    for vt in ("RVT", "LVT"):
        curves[vt], shas[vt] = nw.curve_of(*nw.KITS[vt])
    doc = json.loads(Path(out).read_text(encoding="utf-8")) if Path(out).exists() else {
        "leak_curve_sha256": shas, "n2_scale": N2_SCALE, "mdi_um": MDI_UM,
        "mdi_k": {k: m.k for k, m in MDI.items()}, "multipliers": multipliers(lib_dir), "rows": []}
    done = {(r["tiers"], r["design"], r["stack"]) for r in doc["rows"]}
    pvt = {(r["design"], r["cooling"], r["tiers"]): r for r in json.loads(nw.PVT_WALL.read_text(encoding="utf-8"))["rows"]}
    for n in twp.TIERS:
        for design, (_, units) in twp.DESIGNS.items():
            powers = {u: load_power_verified(nw.ROOT / p) for u, p in units.items()}
            for name in STACKS:
                if (n, design, name) in done:
                    continue
                t1 = time.perf_counter()
                st, share, side = build_stack(work, design, n, name)
                r_op = runaway.operator(twp.operator(st, ntier.dies(n), share))
                row = {"tiers": n, "design": design, "stack": name, "die_side_um": side, "cells": {}, "power": {}}
                for u, (dyn2, an2, _, meta) in powers.items():
                    dyn, an = split.folded(dyn2, n), split.folded(an2, n)
                    row["power"][u] = {"dyn_W": float(dyn.sum()), "leak_25C_W": float(an.sum()), "sha256": meta["power_sha256"]}
                    for t_amb in ntier.T_AMBS:
                        key = f"{u}@{t_amb:g}K"
                        row["cells"][key] = {vt: bracket(r_op, dyn, an, curves[vt], t_amb) for vt in curves}
                        row["cells"][key]["N2"] = bracket(r_op, dyn * N2_SCALE, an * N2_SCALE, curves["RVT"], t_amb)
                        ref = pvt.get((design, name, n))
                        if ref:
                            want = ref["margins"][key]["corners"]["TT"]
                            row["cells"][key]["pvt_parity"] = max(abs(row["cells"][key]["RVT"][k] / want[k] - 1)
                                                                  for k in ("s_lo", "s_hi"))
                row["wall_s"] = round(time.perf_counter() - t1, 1)
                doc["rows"].append(row)
                print(n, design, name, {k: round(c["RVT"]["s_lo"], 4) for k, c in row["cells"].items()}, row["wall_s"], flush=True)
                split._write(out, doc)
    doc["fv_wall_s"] = round(doc.get("fv_wall_s", 0) + time.perf_counter() - t0, 1)
    doc["fv_complete"] = True
    split._write(out, doc)


def cells(doc):
    """Every scored cell: (design, stack, tiers, unit key, Vt, corner, FV s*, power row, t_amb)."""
    out = []
    for r in doc["rows"]:
        for key, c in r["cells"].items():
            for vt in nw.VTS:
                b = c[CURVE_OF[vt]]
                for corner in nw.CORNERS:
                    mult = doc["multipliers"][r["design"]][vt]
                    scale = mult["k_vt"] * mult[corner]["m"]
                    out.append({"design": r["design"], "stack": r["stack"], "tiers": r["tiers"], "key": key, "vt": vt,
                                "corner": corner, "scale": scale, "s_fv": float(np.sqrt(b["s_lo"] * b["s_hi"])) / scale,
                                "certified": b["certified"], "power": r["power"][key.split("@")[0]],
                                "t_amb": float(key.split("@")[1][:-1])})
    return out


def fit_laws(doc, curves):
    """Per design and stack: R_2 and dR fitted on tiers 2-4, TT, RVT."""
    fits = {}
    for design in twp.DESIGNS:
        for name in STACKS:
            pts = [(c["tiers"], c["power"]["dyn_W"], c["power"]["leak_25C_W"], c["t_amb"], c["s_fv"] * c["scale"])
                   for c in cells({"rows": [r for r in doc["rows"] if r["design"] == design and r["stack"] == name],
                                   "multipliers": doc["multipliers"]})
                   if c["tiers"] in nw.TRAIN and c["vt"] == "RVT" and c["corner"] == "TT"]

            def resid(x, pts=pts):
                return [np.log(nw.lumped_s_star(np.exp(x[0]) + x[1] * (n - 2), p, l0, ta, curves["RVT"]) / s)
                        for n, p, l0, ta, s in pts]

            x = least_squares(resid, [np.log(1e4), 1e4], bounds=([0, -np.inf], [np.inf, np.inf])).x
            fits[f"{design}/{name}"] = {"R2": float(np.exp(x[0])), "dR": float(x[1]),
                                        "train_max_abs_err": float(np.max(np.abs(np.expm1(resid(x)))))}
    return fits


def law_s(cell, fit, curves):
    """The law's s* for a cell."""
    r = fit["R2"] + fit["dR"] * (cell["tiers"] - 2)
    p = cell["power"]
    return nw.lumped_s_star(r, p["dyn_W"], p["leak_25C_W"], cell["t_amb"], curves[CURVE_OF[cell["vt"]]]) / cell["scale"]


def crossing(by_tier):
    """Last tier with s* >= 1, or None."""
    return max((n for n, s in by_tier.items() if s >= 1), default=None)


def kt_queue(doc):
    """Single-sided cells with FV s* in KT_BAND, keyed for the exact-k(T) queue."""
    return sorted({(c["tiers"], c["design"], c["stack"], c["key"], c["vt"], c["corner"]) for c in cells(doc)
                   if c["stack"] in SINGLE and KT_BAND[0] <= c["s_fv"] <= KT_BAND[1]})


def kt_stage(work, out, kt_out):
    """Exact-k(T) classify of every queued cell at its nominal leakage; resumes from kt_out."""
    doc = json.loads(Path(out).read_text(encoding="utf-8"))
    curves = {vt: nw.curve_of(*nw.KITS[vt])[0] for vt in ("RVT", "LVT")}
    res = json.loads(Path(kt_out).read_text(encoding="utf-8")) if Path(kt_out).exists() else {"cells": {}}
    queue = kt_queue(doc)
    res["queued"] = len(queue)
    for n, design, name, key, vt, corner in queue:
        tag = f"{n}/{design}/{name}/{key}/{vt}/{corner}"
        if tag in res["cells"]:
            continue
        t0 = time.perf_counter()
        st, _, _ = build_stack(work, design, n, name)
        net = netw.Network(st)
        unit, amb = key.split("@")
        dyn2, an2, _, _ = load_power_verified(nw.ROOT / twp.DESIGNS[design][1][unit])
        dyn, an = split.folded(dyn2, n), split.folded(an2, n)
        mult = doc["multipliers"][design][vt]
        scale = mult["k_vt"] * mult[corner]["m"]
        curve = curves[CURVE_OF[vt]]
        leak = et.LeakModel(g4.TEMPS_C, an[:, None] * curve[None, :], np.arange(len(an)), len(an), scale)
        cond = kt.Conduction(net, dict.fromkeys(("silicon", "silicon_film"), split.KT_EXP), float(amb[:-1]),
                             split.tiles(net, ntier.dies(n)))
        status, _, links = kt.classify(cond, dyn, leak)
        res["cells"][tag] = {"status": status, "links": links, "scale": scale, "wall_s": round(time.perf_counter() - t0, 1)}
        print(tag, res["cells"][tag], flush=True)
        split._write(kt_out, res)
    res["complete"] = len(res["cells"]) >= len(queue)
    split._write(kt_out, res)


def evaluate(out, kt_out=None):
    """Apply the registered bars to the FV record (and the k(T) results) and write the verdict into out."""
    doc = json.loads(Path(out).read_text(encoding="utf-8"))
    curves = {vt: nw.curve_of(*nw.KITS[vt])[0] for vt in ("RVT", "LVT")}
    fits = fit_laws(doc, curves)
    cs = cells(doc)
    for c in cs:
        c["s_law"] = law_s(c, fits[f"{c['design']}/{c['stack']}"], curves)
        c["err"] = c["s_law"] / c["s_fv"] - 1
    stats = lambda e: {"cells": len(e), "median_abs_err": float(np.median(np.abs(e))), "max_abs_err": float(np.max(np.abs(e)))}
    held = lambda single: [c["err"] for c in cs if c["tiers"] in nw.HELD_OUT and (c["stack"] in SINGLE) == single]
    parity = [c["pvt_parity"] for r in doc["rows"] for c in r["cells"].values() if "pvt_parity" in c]
    b1 = {"single_sided": stats(held(True)), "dual_side_reported": stats(held(False)),
          "pvt_parity_max": max(parity), "pvt_parity_cells": len(parity),
          "all_certified": all(c["certified"] for c in cs)}
    b1["pass"] = bool(b1["single_sided"]["cells"] >= 24 and b1["single_sided"]["median_abs_err"] <= 0.10
                      and b1["single_sided"]["max_abs_err"] <= 0.20 and b1["pvt_parity_max"] <= 1e-9
                      and b1["pvt_parity_cells"] == 160 and b1["all_certified"])
    groups = {}
    for c in cs:
        if c["stack"] in SINGLE:
            g = groups.setdefault((c["design"], c["stack"], c["key"], c["vt"], c["corner"]), ({}, {}))
            g[0][c["tiers"]], g[1][c["tiers"]] = c["s_fv"], c["s_law"]
    exact = [crossing(fv_) == crossing(law) for fv_, law in groups.values()]
    queue = kt_queue(doc)
    ktr = json.loads(Path(kt_out).read_text(encoding="utf-8"))["cells"] if kt_out and Path(kt_out).exists() else {}
    tags = [f"{n}/{d}/{s}/{k}/{v}/{c}" for n, d, s, k, v, c in queue]
    statuses = [ktr[t]["status"] for t in tags if t in ktr]
    s_of = {(c["tiers"], c["design"], c["stack"], c["key"], c["vt"], c["corner"]): c["s_fv"] for c in cs}
    agree = [ktr[t]["status"] == ("converged" if s_of[q] >= 1 else "runaway") for t, q in zip(tags, queue) if t in ktr]
    b2 = {"groups": len(exact), "crossing_exact_share": float(np.mean(exact)), "kt_queued": len(queue),
          "kt_done": len(statuses), "kt_not_converged": statuses.count("not_converged"),
          "kt_agree_with_fixed_k": int(sum(agree))}
    b2["pass"] = None if len(statuses) < len(queue) else bool(b2["crossing_exact_share"] >= 0.9 and b2["kt_not_converged"] == 0)
    single = [c["s_fv"] for c in cs if c["stack"] in SINGLE]
    cov = [v[c][k] for d in doc["multipliers"].values() for v in d.values() for c in nw.CORNERS[1:]
           for k in ("coverage_instances", "coverage_leakage")]
    b3 = {"min_coverage": min(cov), "single_sided_cells": len(single),
          "share_in_band": float(np.mean([BAND[0] <= s <= BAND[1] for s in single]))}
    b3["pass"] = bool(b3["min_coverage"] >= 0.99 and b3["share_in_band"] >= 0.5)
    n2 = [float(np.sqrt(c["N2"]["s_lo"] * c["N2"]["s_hi"]) / np.sqrt(c["RVT"]["s_lo"] * c["RVT"]["s_hi"]))
          for r in doc["rows"] for c in r["cells"].values()]
    bars = [b1["pass"], b2["pass"], b3["pass"]]
    verdict = "FAIL" if False in bars else ("PENDING" if None in bars else "PASS")
    by_stack = {s: {f"{t}T": stats([c["err"] for c in cs if c["stack"] == s and c["tiers"] == t]) for t in nw.HELD_OUT}
                for s in STACKS}
    band_by_stack = {s: float(np.mean([BAND[0] <= c["s_fv"] <= BAND[1] for c in cs if c["stack"] == s])) for s in STACKS}
    doc["evaluation"] = {"fits": fits, "B1": b1, "B2": b2, "B3": b3, "verdict": verdict, "held_out_by_stack": by_stack,
                         "share_in_band_by_stack": band_by_stack,
                         "n2_scenario_s_ratio_vs_rvt": {"min": min(n2), "max": max(n2)}}
    split._write(out, doc)
    print(json.dumps({k: doc["evaluation"][k] for k in ("B1", "B2", "B3", "verdict")}, indent=1), flush=True)


if __name__ == "__main__":
    {"fv": fv, "kt": kt_stage, "evaluate": evaluate}[sys.argv[1]](*sys.argv[2:])
