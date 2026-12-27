"""rq9-ntier-stack dry: certified s* of f2fet's M3D stack with 2 to 4 tiers (no bar).

Each extra tier repeats the M3D upper tier's three layers (BEOL, silicon film, ILD; docs/m3d-params.md) above the
last, so the heat of every tier crosses the films and ILDs below it to reach the bottom silicon, and the sink sits
on top as in G2. Power: the bottom tier keeps G3's bottom map, every upper tier a copy of G3's upper map (dynamic and
leakage anchor). The own network gives R (tiles bottom first, then upward); G4b's certificate gives s*. Two tiers is
the control: it must reproduce PACT's s* on dry_v2's m3d_f0.
Usage: python -B gates/rq9/ntier.py <dry_v2 run dir> <out.json> [unit ...]
"""
import dataclasses
import json
import sys
import time

import numpy as np
from f2fet import _g4 as g4
from f2fet import _g4b as dp
from f2fet import network as nw
from f2fet.margin import load_leak_curve, load_power_verified
from opentsense.stack import model
from opentsense.thermal import electrothermal as et
from opentsense.thermal import runaway

G92E = "D:/Work/FYP-search/fyp/opentsense/gates/g92e/record/asap7/result.json"
TIERS = (2, 3, 4)
T_AMBS = (300.0, 358.15)
UNITS = ("default", "crc32__w000")
RTOL = 1e-3


def ntier(stack, n):
    """The M3D stack with n tiers: tier k (k >= 2) is upper_beol_k, upper_k, ild_k, stacked top-down from tier n."""
    by = {layer.name: layer for layer in stack.layers}
    tiers = []
    for k in range(n, 1, -1):
        sfx = "" if k == 2 else str(k)
        tiers += [dataclasses.replace(by[b], name=b + sfx) for b in ("upper_beol", "upper", "ild")]
    layers = [by["lid"], by["tim"]] + tiers + [by["bottom_beol"], by["bottom"]]
    return dataclasses.replace(stack, name=f"{stack.name}_t{n}", layers=layers).validate()


def dies(n):
    return ["bottom", "upper"] + [f"upper{k}" for k in range(3, n + 1)]


def tile_operator(net, names):
    """Dense tile R (K/W) for the named dies, die-major then row-major over the die window (network.tiles' order)."""
    j0, j1, i0, i1 = net.stack.cells(next(lay for lay in net.stack.layers if lay.name == "bottom").regions[0].rect_um)
    r, c = np.meshgrid(np.arange(i0, i1), np.arange(j0, j1), indexing="ij")
    t = np.concatenate([((net.src[d] * net.ny + r) * net.nx + c).ravel() for d in names])
    B = np.zeros((net.n, len(t)))
    B[t, np.arange(len(t))] = 1.0
    return nw.factor(net.matrix()).solve(B)[t]


def main(argv):
    run, out = argv[0], argv[1]
    units = argv[2:] or UNITS
    base = model.load(f"{run}/stack_m3d_f0/stack.yaml")
    _, curve, curve_sha = load_leak_curve(G92E)
    powers = {u: load_power_verified(f"{run}/power/{u}") for u in units}
    doc = {"t_ambs_K": T_AMBS, "rtol": RTOL, "leak_curve_sha256": curve_sha,
           "base_stack_sha256": g4.digest_file(f"{run}/stack_m3d_f0/stack.yaml"), "tiers": {}}
    for n in TIERS:
        t0 = time.monotonic()
        R = tile_operator(nw.Network(ntier(base, n)), dies(n))
        r_op, build_s = runaway.operator(R), round(time.monotonic() - t0, 1)
        rows = {}
        for u, (dyn2, an2, _, p_meta) in powers.items():
            m = len(dyn2) // 2
            dyn = np.concatenate([dyn2[:m]] + [dyn2[m:]] * (n - 1))
            an = np.concatenate([an2[:m]] + [an2[m:]] * (n - 1))
            mk = lambda s, a=an: et.LeakModel(g4.TEMPS_C, a[:, None] * curve[None, :], np.arange(len(a)), len(a), s)
            for t_amb in T_AMBS:
                b = g4._certified_bracket(r_op, dyn, mk, t_amb, lo=1e-3, hi=1e6, rtol=RTOL, max_it=dp.MAX_IT,
                                          t_cap=dp.T_CAP)
                rows[f"{u}@{t_amb:g}K"] = {"s_star": b["s_star"], "certified": dp.certified(b),
                                           "power_W": float(dyn.sum()), "power_sha256": p_meta["power_sha256"]}
                print(n, u, t_amb, json.dumps(rows[f"{u}@{t_amb:g}K"]), flush=True)
        doc["tiers"][str(n)] = {"operator_build_s": build_s, "units": rows}
    doc["complete"] = True
    with open(out, "w", encoding="utf-8", newline="\n") as f:
        json.dump(doc, f, indent=1)
        f.write("\n")


if __name__ == "__main__":
    main(sys.argv[1:])
