"""RQ7 array gate under silicon k(T): do the guided mappings keep their lead when k = k0 (T / 300)^-1.3? (dry, no bar)

Per held-out window and stack (3.2 mm a12 probe stacks): the guided mapping (best certified greedy end), the best
certified random mapping and the checkerboard, from the gate's record, re-certified with kt.critical_scale on the
own network (safe-side bisection, gates/m3d_part/kt_safe.py), and their gains recomputed against the gate's bars.
Usage: python -B gates/rq7/kt_check.py <gate record dir> <a12 probe run dir> <out.json>
"""
import json
import sys
import time
from pathlib import Path

import numpy as np
from opentsense.stack import model

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parents[0] / "cert"), str(HERE.parents[0] / "m3d_part")]
import array_map as am
import kt_dry
import kt_safe
import pairing_sweep as ps
from f2fet import _g4 as g4
from f2fet import kt
from f2fet import network as nw
from f2fet.margin import load_leak_curve, load_operator_verified

SIDE = "3200"
WINDOWS = ("w001", "w002", "w003")


def picks(st):
    """{name: (order, fixed-k s*)} for the guided, best random and checkerboard mappings of one gate cell."""
    g = max((r for r in st["greedy_rows"] if r["certified"]), key=lambda r: r["path"][-1])
    r = max((r for r in st["random_rows"] if r["certified"]), key=lambda r: r["s_star"])
    c = st["rule_rows"]["checkerboard"]
    return {"guided": (g["order"], g["path"][-1]), "best_random": (r["order"], r["s_star"]),
            "checkerboard": (c["order"], c["s_star"])}


def main(rec, run, out):
    kt.critical_scale = kt_safe.safe_scale
    _, curve, curve_sha = load_leak_curve(ps.G92E)
    doc = {"variant": kt_dry.VARIANTS["a1.3"], "t_amb_K": ps.T_AMB, "rtol": kt_dry.RTOL, "leak_curve_sha256": curve_sha,
           "cells": {}}
    conds = {}
    for w in WINDOWS:
        gate = json.loads((Path(rec) / f"array_{w}.json").read_text())
        scale = gate["power_scale"]
        cores = {p: (am.core_map(v[0], scale), am.core_map(v[1], scale)) for p, v in ps.core_maps(w).items()}
        cores["gated"] = (np.zeros_like(cores["idle"][0]), cores["idle"][1])
        for stack, op_dir in ps.op_dirs(run, SIDE).items():
            meta = load_operator_verified(op_dir)[2]
            if meta["R_sha256"] != gate["stacks"][stack]["operator_sha256"]:
                raise ValueError(f"{op_dir} is not the operator the gate ran on")
            if stack not in conds:
                path = op_dir.replace("/op_", "/stack_") + "/stack.yaml"
                if g4.digest_file(path) != meta["stack_sha256"]:
                    raise ValueError(f"{path} is not the stack {op_dir} was built from")
                net = nw.Network(model.load(path))
                conds[stack] = kt.Conduction(net, kt_dry.VARIANTS["a1.3"], ps.T_AMB, net.tiles())
            rows = {}
            for name, (order, s_fixed) in picks(gate["stacks"][stack]).items():
                dyn, an = am.assemble(order, cores)
                t0 = time.monotonic()
                try:
                    res = kt_dry.bracket(conds[stack], dyn, am._mk(an, curve), s_fixed)
                except RuntimeError as e:
                    res = {"error": str(e)}
                rows[name] = {"s_fixed": s_fixed, **res, "wall_s": round(time.monotonic() - t0, 1)}
                if "s_lo" in res:
                    rows[name]["ratio"] = res["s_star"] / s_fixed
                print(w, stack, name, json.dumps(rows[name]), flush=True)
            if all("s_lo" in r for r in rows.values()):
                # guided judged by its certified lower end against the others' upper ends: the conservative gain
                rows["gain_vs_random"] = rows["guided"]["s_lo"] / rows["best_random"]["s_hi"] - 1
                rows["gain_vs_checkerboard"] = rows["guided"]["s_lo"] / rows["checkerboard"]["s_hi"] - 1
            doc["cells"][f"{w}/{stack}"] = rows
            Path(out).write_text(json.dumps(doc, indent=1) + "\n", encoding="utf-8", newline="\n")
    doc["complete"] = True
    Path(out).write_text(json.dumps(doc, indent=1) + "\n", encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main(*sys.argv[1:4])
