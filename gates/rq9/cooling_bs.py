"""rq9-cooling-bs dry: certified s* of rq9 split's folded 2-4 tier M3D stacks under G6's cooling map and with
backside power on the bottom tier (no bar).

Cooling: G6's coarse lid-top h_eff map as a shape only (C7f's mean-1 resample onto each stack's lid grid), times the
stack's own htc, so the cooler's total conductance is held. Backside: C6's backside build on the bottom tier: the
100 um bottom silicon thinned to 0.5 um (source 0.1 um, top), a 2 um backside power layer below it (adiabatic face),
and a silicon carrier on a 1 um oxide bond between the TIM and the top tier; carriers 50 and 200 um, backside k 71 and
10 (dry/c6/c6.py stacks(), values and sources in dry/c6/DESIGN.md's stack table; run record
dry/c6/record/2026-11-20_c6_v3). Frontside with uniform cooling is the control: its rows must equal split.py's (fixed k).
Usage (PYTHONPATH as run_cooling_bs.sh sets it):
    python -B gates/rq9/cooling_bs.py <dry_v2 run dir> <work dir> <out.json> [unit ...]
"""
import dataclasses
import json
import sys
import time
from pathlib import Path

import c7f
import ntier
import numpy as np
import split
from f2fet import _g4 as g4
from f2fet import _g4b as dp
from f2fet import network as nw
from f2fet.margin import load_leak_curve, load_power_verified
from f2fet.stack_power import build_m3d_stack
from opentsense.stack import model
from opentsense.thermal import electrothermal as et
from opentsense.thermal import runaway

H_EFF = "gates/g6/runs/coarse_v3/h_eff_n16.npy"
H_EFF_SHA256 = "7552e899da73c7290c34a1118eca3d05d7d9f3954638d4aca56c49ad88055c19"
CARRIERS_UM, K_BS = (50, 200), (71, 10)
BS_DIE_UM, BS_SRC_UM, BSPDN_UM, BOND_UM = 0.5, 0.1, 2.0, 1.0
OXIDE, BSPDN_CV = model.Material(1.4, 1.6e6), 2.0e6


def backside(stack, carrier_um, k_bs):
    """The stack with C6's backside build on its bottom tier (layers listed sink side first, bottom die last)."""
    bottom = stack.layers[-1]
    if bottom.name != "bottom" or stack.layers[1].name != "tim":
        raise ValueError("expected lid, tim, ..., bottom")
    rect = bottom.regions[0].rect_um

    def die_sized(name, material, um, n_sub=1):
        return model.Layer(name, "air", um, n_sub=n_sub, regions=[model.Region(material, rect)])

    top = [die_sized("carrier", "silicon", carrier_um, max(4, carrier_um // 12)), die_sized("bond", "oxide", BOND_UM)]
    thin = dataclasses.replace(bottom,thickness_um=BS_DIE_UM, source_um=BS_SRC_UM, n_sub=1)
    layers = stack.layers[:2] + top + stack.layers[2:-1] + [thin, die_sized("bspdn", "bspdn", BSPDN_UM)]
    mats = stack.materials | {"oxide": OXIDE, "bspdn": model.Material(k_bs, BSPDN_CV)}
    return dataclasses.replace(stack, name=f"{stack.name}_bs_tc{carrier_um}_kbs{k_bs}", materials=mats,
                               layers=layers).validate()


def network(stack, factor=None):
    """The own network, its sink conductance spread over the top cells by a mean-1 (ny, nx) factor when given."""
    net = nw.Network(stack)
    if factor is not None:
        net.g_sink = net.g_sink * np.asarray(factor).ravel()
    return net


def margins(r_op, powers, curve, n):
    """split.py's fixed-k certified s* per unit and ambient, on the folded per-tier maps."""
    rows = {}
    for u, (dyn2, an2, _, p_meta) in powers.items():
        dyn, an = split.folded(dyn2, n), split.folded(an2, n)
        mk = lambda s, a=an: et.LeakModel(g4.TEMPS_C, a[:, None] * curve[None, :], np.arange(len(a)), len(a), s)
        for t_amb in ntier.T_AMBS:
            b = g4._certified_bracket(r_op, dyn, mk, t_amb, lo=1e-3, hi=1e6, rtol=ntier.RTOL, max_it=dp.MAX_IT,
                                      t_cap=dp.T_CAP)
            rows[f"{u}@{t_amb:g}K"] = {"s_star": b["s_star"], "certified": dp.certified(b),
                                       "power_W": float(dyn.sum()), "power_sha256": p_meta["power_sha256"]}
    return rows


def main(argv):
    run, work, out = argv[:3]
    units = argv[3:] or ntier.UNITS
    if g4.digest_file(H_EFF) != H_EFF_SHA256:
        raise SystemExit(f"{H_EFF} differs from G6's coarse_v3 map")
    _, curve, curve_sha = load_leak_curve(ntier.G92E)
    powers = {u: load_power_verified(f"{run}/power/{u}") for u in units}
    doc = {"t_ambs_K": ntier.T_AMBS, "rtol": ntier.RTOL, "leak_curve_sha256": curve_sha, "h_eff": H_EFF,
           "h_eff_sha256": H_EFF_SHA256, "tiers": {}}
    for n in ntier.TIERS:
        side = split.side_um(n)
        meta = build_m3d_stack(Path(work) / f"stack_n{n}", n=16, die_side_um=side, lid_widths=split.lid_widths(side))
        if n == 2 and meta["stack_sha256"] != g4.digest_file(f"{run}/stack_m3d_f0/stack.yaml"):
            raise SystemExit("control: the 2-tier stack differs from dry_v2's m3d_f0")
        fs = ntier.ntier(model.load(str(Path(work) / f"stack_n{n}" / "stack.yaml")), n)
        stacks = {"fs": fs} | {f"bs_tc{tc}_kbs{k}": backside(fs, tc, k) for tc in CARRIERS_UM for k in K_BS}
        factor = c7f.load_g6_factor(H_EFF, fs.grid[::-1])
        cases = {}
        for name, st in stacks.items():
            for cool, f in (("uniform", None), ("g6", factor)):
                t0 = time.monotonic()
                net = network(st, f)
                r_op = runaway.operator(ntier.tile_operator(net, ntier.dies(n)))
                build_s = round(time.monotonic() - t0, 1)
                rows = margins(r_op, powers, curve, n)
                cases[f"{name}/{cool}"] = {"nodes": net.n, "operator_build_s": build_s, "units": rows}
                print(n, name, cool, json.dumps(rows), flush=True)
        doc["tiers"][str(n)] = {"die_side_um": side, "stack_sha256": meta["stack_sha256"],
                                "factor_min_max": [float(factor.min()), float(factor.max())], "cases": cases}
        split._write(out, doc)
    doc["complete"] = True
    split._write(out, doc)


if __name__ == "__main__":
    main(sys.argv[1:])
