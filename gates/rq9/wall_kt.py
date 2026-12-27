"""Run silicon k(T) (a=1.3) certified brackets on the RQ9 tier-wall boundary cases at 358.15 K.

Reuses split.py and cooling_bs.py on the folded Ibex default power map. Atomically writes the JSON after each case.
Usage: python -B gates/rq9/wall_kt.py <dry_v2 run dir> <work dir> <out.json> [tier:variant[@scale] ...]
       variants: fs, bs50_71 (default: 4:fs 5:fs 6:fs 4:bs50_71 5:bs50_71)
       @scale: only classify the stack at that leakage scale ('converged' = safe, 'runaway'), no bracket
"""
import json
import sys
import time
from pathlib import Path

import cooling_bs
import ntier
import numpy as np
import split
from f2fet import _g4 as g4
from f2fet import _g4b as dp
from f2fet import kt
from f2fet import network as nw
from f2fet.margin import load_leak_curve, load_power_verified
from f2fet.stack_power import build_m3d_stack
from opentsense.stack import model
from opentsense.thermal import electrothermal as et
from opentsense.thermal import runaway

T_AMB = 358.15
UNIT = "default"
DEFAULT_CASES = ("4:fs", "5:fs", "6:fs", "4:bs50_71", "5:bs50_71")


def build_case_stack(work, n, variant):
    """Build folded n-tier stack for variant ('fs' or 'bs50_71') and return (stack, die_side_um, stack_sha256)."""
    side = split.side_um(n)
    meta = build_m3d_stack(Path(work) / f"stack_n{n}", n=16, die_side_um=side, lid_widths=split.lid_widths(side))
    fs = ntier.ntier(model.load(str(Path(work) / f"stack_n{n}" / "stack.yaml")), n)
    if variant == "fs":
        return fs, side, meta["stack_sha256"]
    if variant == "bs50_71":
        return cooling_bs.backside(fs, 50, 71), side, meta["stack_sha256"]
    raise ValueError(f"unknown variant: {variant}")


def parse_cases(specs):
    """Parse ['4:fs', '5:bs50_71@1'] into [(4, 'fs', None), (5, 'bs50_71', 1.0)]."""
    out = []
    for s in specs:
        n_s, var = s.split(":", 1)
        var, _, scale = var.partition("@")
        out.append((int(n_s), var, float(scale) if scale else None))
    return out


def _replace(out, doc):
    tmp = Path(out).with_suffix(".tmp")
    split._write(tmp, doc)
    tmp.replace(out)


def _save(out, doc, key, row):
    doc["cases"][key] = row
    print(key, json.dumps(row), flush=True)
    _replace(out, doc)


def main(argv):
    run, work, out = argv[:3]
    specs = argv[3:] or list(DEFAULT_CASES)
    cases = parse_cases(specs)
    _, curve, curve_sha = load_leak_curve(ntier.G92E)
    dyn2, an2, _, p_meta = load_power_verified(f"{run}/power/{UNIT}")
    doc = {
        "t_amb_K": T_AMB,
        "unit": UNIT,
        "rtol": ntier.RTOL,
        "kt_exp": split.KT_EXP,
        "leak_curve_sha256": curve_sha,
        "power_sha256": p_meta["power_sha256"],
        "cases": {},
    }
    for key, (n, var, scale) in zip(specs, cases):
        st, side, stack_sha = build_case_stack(work, n, var)
        t0 = time.monotonic()
        net = nw.Network(st)
        dyn, an = split.folded(dyn2, n), split.folded(an2, n)
        mk = lambda s, a=an: et.LeakModel(g4.TEMPS_C, a[:, None] * curve[None, :], np.arange(len(a)), len(a), s)
        cond = kt.Conduction(net, dict.fromkeys(("silicon", "silicon_film"), split.KT_EXP), T_AMB, split.tiles(net, ntier.dies(n)))
        if scale is not None:
            status, _, links = kt.classify(cond, dyn, mk(scale))
            row = {"tiers": n, "variant": var, "stack_sha256": stack_sha, "nodes": net.n, "scale": scale,
                   "status": status, "links": links, "wall_s": round(time.monotonic() - t0, 1)}
            _save(out, doc, key, row)
            continue
        r_op = runaway.operator(ntier.tile_operator(net, ntier.dies(n)))
        build_s = round(time.monotonic() - t0, 1)
        b = g4._certified_bracket(r_op, dyn, mk, T_AMB, lo=1e-3, hi=1e6, rtol=ntier.RTOL, max_it=dp.MAX_IT, t_cap=dp.T_CAP)
        row = {
            "tiers": n,
            "variant": var,
            "die_side_um": side,
            "stack_sha256": stack_sha,
            "nodes": net.n,
            "operator_build_s": build_s,
            "fixed": {"s_star": b["s_star"], "s_lo": b["s_lo"], "s_hi": b["s_hi"], "certified": dp.certified(b)},
        }
        t1 = time.monotonic()
        try:
            k = split.bracket_kt(cond, dyn, mk, b["s_star"])
            row["kt"] = {"s_lo": k["s_lo"], "s_hi": k["s_hi"], "s_star": 0.5 * (k["s_lo"] + k["s_hi"]), "certified": True}
        except RuntimeError as e:
            row["kt"] = {"error": str(e), "certified": False}
        row["kt"]["wall_s"] = round(time.monotonic() - t1, 1)
        _save(out, doc, key, row)
    doc["complete"] = True
    _replace(out, doc)


if __name__ == "__main__":
    main(sys.argv[1:])
