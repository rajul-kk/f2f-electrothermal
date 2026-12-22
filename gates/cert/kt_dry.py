"""cert-kt dry: certified s* with silicon k(T) on the own network, against fixed k and f2fet's PACT certificate.

Per stack and unit: s* from PACT's R (G4b's certificate), from the network at fixed k (certificate parity), and from
the network with k(T) = k0 (T / 300)^-a for each variant in VARIANTS; one hot-ambient corner (CORNER_T_AMB) with the
nominal exponent.
Usage: python -B gates/cert/kt_dry.py <dry_v2 run dir> <out.json> [unit ...] [--stack=a,b] [--variant=a,b]
"""
import json
import sys
import time

import numpy as np
from f2fet import _g4 as g4
from f2fet import _g4b as dp
from f2fet import kt
from f2fet import network as nw
from f2fet.margin import load_leak_curve, load_operator_verified, load_power_verified
from opentsense.stack import model
from opentsense.thermal import electrothermal as et
from opentsense.thermal import runaway

G92E = "D:/Work/FYP-search/fyp/opentsense/gates/g92e/record/asap7/result.json"
STACKS = ("f2f", "m3d_f0")
UNITS = ("default", "crc32__w000", "idle__w000")
T_AMB, CORNER_T_AMB, RTOL = 300.0, 358.15, 1e-3
SI = ("silicon", "silicon_film")
VARIANTS = {"fixed": {}, "a1.3": dict.fromkeys(SI, 1.3), "a1.5": dict.fromkeys(SI, 1.5), "a1.3_film_fixed": {"silicon": 1.3}}


def bracket(cond, dyn, mk, guess):
    """kt.critical_scale on a bracket around guess, widened up to three times when it misses the boundary."""
    lo, hi = guess / 2, guess * 1.2
    for _ in range(4):
        try:
            return kt.critical_scale(cond, dyn, mk, lo=lo, hi=hi, rtol=RTOL)
        except RuntimeError as e:
            if "does not contain" not in str(e):
                raise
            lo, hi = lo / 4, hi * 4
    raise RuntimeError(f"no bracket around {guess:g}")


def main(argv):
    run, out = argv[0], argv[1]
    opts = dict(a[2:].split("=", 1) for a in argv[2:] if a.startswith("--"))
    units = [a for a in argv[2:] if not a.startswith("--")] or UNITS
    stacks = opts["stack"].split(",") if "stack" in opts else STACKS
    keep = opts["variant"].split(",") if "variant" in opts else list(VARIANTS)
    _, curve, curve_sha = load_leak_curve(G92E)
    doc = {"t_amb_K": T_AMB, "corner_t_amb_K": CORNER_T_AMB, "rtol": RTOL, "variants": VARIANTS,
           "leak_curve_sha256": curve_sha, "stacks": {}}
    for s in stacks:
        r_mat, _, meta = load_operator_verified(f"{run}/op_{s}")
        stack_path = f"{run}/stack_{s}/stack.yaml"
        if g4.digest_file(stack_path) != meta["stack_sha256"]:
            raise ValueError(f"{stack_path} is not the stack op_{s} was built from")
        r_op = runaway.operator(r_mat)
        net = nw.Network(model.load(stack_path))
        tiles = net.tiles()
        powers = {u: load_power_verified(f"{run}/power/{u}") for u in units}
        rows = {u: {"power_sha256": p[3]["power_sha256"]} for u, p in powers.items()}
        for u, (dyn, anchor, _, _) in powers.items():
            mk = lambda sc, an=anchor: et.LeakModel(g4.TEMPS_C, an[:, None] * curve[None, :], np.arange(len(an)), len(an), sc)
            for t_amb, key in ((T_AMB, "pact"), (CORNER_T_AMB, f"pact@{CORNER_T_AMB:g}K")):
                b = g4._certified_bracket(r_op, dyn, mk, t_amb, lo=1e-2, hi=1e6, rtol=RTOL, max_it=dp.MAX_IT, t_cap=dp.T_CAP)
                rows[u][key] = {**b, "certified": dp.certified(b)}
        cases = [(v, T_AMB) for v in keep if s != "f2f" or v != "a1.3_film_fixed"] + [("a1.3", CORNER_T_AMB)]
        built = {}  # one condensation per k(T) edge set
        for v, t_amb in cases:
            t0 = time.monotonic()
            mask = frozenset(m for m, a in VARIANTS[v].items() if a > 0 and m in set(net.mat))
            cond = kt.Conduction(net, VARIANTS[v], t_amb, tiles, like=built.get(mask))
            built.setdefault(mask, cond)
            setup = time.monotonic() - t0
            key = v if t_amb == T_AMB else f"{v}@{t_amb:g}K"
            for u, (dyn, anchor, _, _) in powers.items():
                mk = lambda sc, an=anchor: et.LeakModel(g4.TEMPS_C, an[:, None] * curve[None, :], np.arange(len(an)), len(an), sc)
                t1 = time.monotonic()
                try:
                    res = bracket(cond, dyn, mk, rows[u]["pact" if t_amb == T_AMB else f"pact@{t_amb:g}K"]["s_star"])
                except RuntimeError as e:
                    res = {"error": str(e)}
                rows[u][key] = {**res, "wall_s": round(time.monotonic() - t1, 1), "setup_s": round(setup, 1)}
                print(s, u, key, json.dumps(rows[u][key]), flush=True)
        doc["stacks"][s] = {"operator_sha256": meta["R_sha256"], "stack_sha256": meta["stack_sha256"],
                            "nodes": net.n, "units": rows}
        _write(out, doc)
    doc["complete"] = True
    _write(out, doc)


def _write(out, doc):
    with open(out, "w", encoding="utf-8", newline="\n") as f:
        json.dump(doc, f, indent=1)
        f.write("\n")


if __name__ == "__main__":
    main(sys.argv[1:])
