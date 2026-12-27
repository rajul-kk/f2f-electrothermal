"""rq9-split-power dry: certified s* when one design is folded into 2, 3 or 4 M3D tiers (no bar).

ntier.py copied the upper tier's power onto every added tier, so power grew with the tier count. Here the design is
the same: total power and per-tier power density are held, so the die side shrinks to 52.352 um x sqrt(2 / n) and each
tier carries (bottom + upper) / n of G3's maps per tile. The lid keeps its size to within 9% (f2fet takes it in whole
die widths: 3, 4, 4 for 2, 3, 4 tiers); the cooler keeps its resistance. Two
tiers at the full side is the control: its stack must equal dry_v2's m3d_f0 byte for byte. Fixed k for every case;
with --kt, silicon k(T) = k0 (T / 300)^-1.3 (kt.py) at the hot ambient too.
Usage: python -B gates/rq9/split.py <dry_v2 run dir> <work dir> <out.json> [--kt] [unit ...]
"""
import json
import math
import sys
import time
from pathlib import Path

import ntier
import numpy as np
from f2fet import _g4 as g4
from f2fet import _g4b as dp
from f2fet import kt
from f2fet import network as nw
from f2fet.margin import load_leak_curve, load_power_verified
from f2fet.stack_power import build_m3d_stack
from opentsense.stack import model
from opentsense.thermal import electrothermal as et
from opentsense.thermal import runaway

SIDE_UM, LID_WIDTHS, KT_EXP = 52.352, 3, 1.3


def side_um(n):
    """Die side for n tiers, its tile pitch rounded to 1 nm (f2fet's 3D-ICE grid check)."""
    return round(SIDE_UM * math.sqrt(2 / n) / 16, 3) * 16


def lid_widths(side):
    return round(LID_WIDTHS * SIDE_UM / side)


def folded(dyn2, n):
    """Per-tier map (bottom + upper) / n on every one of n tiers: total held, density held on the smaller die."""
    m = len(dyn2) // 2
    return np.tile((dyn2[:m] + dyn2[m:]) / n, n)


def tiles(net, names):
    """Flat node index of every die tile, die-major (names' order) then row-major, as ntier.tile_operator."""
    j0, j1, i0, i1 = net.stack.cells(next(lay for lay in net.stack.layers if lay.name == "bottom").regions[0].rect_um)
    r, c = np.meshgrid(np.arange(i0, i1), np.arange(j0, j1), indexing="ij")
    return np.concatenate([((net.src[d] * net.ny + r) * net.nx + c).ravel() for d in names])


def bracket_kt(cond, dyn, mk, guess):
    """kt.critical_scale around the fixed-k s*, widened up to three times (gates/cert/kt_dry.py's rule)."""
    lo, hi = guess / 2, guess * 1.2
    for _ in range(4):
        try:
            return kt.critical_scale(cond, dyn, mk, lo=lo, hi=hi, rtol=ntier.RTOL)
        except RuntimeError as e:
            if "does not contain" not in str(e):
                raise
            lo, hi = lo / 4, hi * 4
    raise RuntimeError(f"no bracket around {guess:g}")


def main(argv):
    run, work, out = argv[:3]
    with_kt = "--kt" in argv[3:]
    units = [a for a in argv[3:] if not a.startswith("--")] or ntier.UNITS
    _, curve, curve_sha = load_leak_curve(ntier.G92E)
    powers = {u: load_power_verified(f"{run}/power/{u}") for u in units}
    doc = {"t_ambs_K": ntier.T_AMBS, "rtol": ntier.RTOL, "kt_exp": KT_EXP if with_kt else None,
           "leak_curve_sha256": curve_sha, "tiers": {}}
    for n in ntier.TIERS:
        side = side_um(n)
        meta = build_m3d_stack(Path(work) / f"stack_n{n}", n=16, die_side_um=side, lid_widths=lid_widths(side))
        if n == 2 and meta["stack_sha256"] != g4.digest_file(f"{run}/stack_m3d_f0/stack.yaml"):
            raise SystemExit("control: the 2-tier stack differs from dry_v2's m3d_f0")
        t0 = time.monotonic()
        net = nw.Network(ntier.ntier(model.load(str(Path(work) / f"stack_n{n}" / "stack.yaml")), n))
        R = ntier.tile_operator(net, ntier.dies(n))
        r_op, build_s = runaway.operator(R), round(time.monotonic() - t0, 1)
        conds = {t: kt.Conduction(net, dict.fromkeys(("silicon", "silicon_film"), KT_EXP), t, tiles(net, ntier.dies(n)))
                 for t in ntier.T_AMBS} if with_kt else {}
        rows = {}
        for u, (dyn2, an2, _, p_meta) in powers.items():
            dyn, an = folded(dyn2, n), folded(an2, n)
            mk = lambda s, a=an: et.LeakModel(g4.TEMPS_C, a[:, None] * curve[None, :], np.arange(len(a)), len(a), s)
            for t_amb in ntier.T_AMBS:
                b = g4._certified_bracket(r_op, dyn, mk, t_amb, lo=1e-3, hi=1e6, rtol=ntier.RTOL, max_it=dp.MAX_IT,
                                          t_cap=dp.T_CAP)
                row = {"s_star": b["s_star"], "certified": dp.certified(b), "power_W": float(dyn.sum()),
                       "power_sha256": p_meta["power_sha256"]}
                if with_kt:
                    t1 = time.monotonic()
                    try:
                        k = bracket_kt(conds[t_amb], dyn, mk, b["s_star"])
                        row["kt"] = {"s_lo": k["s_lo"], "s_hi": k["s_hi"]}
                    except RuntimeError as e:
                        row["kt"] = {"error": str(e)}
                    row["kt"]["wall_s"] = round(time.monotonic() - t1, 1)
                rows[f"{u}@{t_amb:g}K"] = row
                print(n, u, t_amb, json.dumps(row), flush=True)
        doc["tiers"][str(n)] = {"die_side_um": side, "lid_um": lid_widths(side) * side, "stack_sha256": meta["stack_sha256"], "nodes": net.n,
                                "operator_build_s": build_s, "units": rows}
        _write(out, doc)
    doc["complete"] = True
    _write(out, doc)


def _write(out, doc):
    with open(out, "w", encoding="utf-8", newline="\n") as f:
        json.dump(doc, f, indent=1)
        f.write("\n")


if __name__ == "__main__":
    main(sys.argv[1:])
