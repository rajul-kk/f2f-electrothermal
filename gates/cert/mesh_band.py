"""cert-mesh-band: grid convergence of the certified margin s* on the own network, F2F stack at lateral grid n.

s* (fixed k, G4b's dense certificate on the tile R, each column by AMG-preconditioned CG) at n16 and n32; the die
peak rise under the unit's dynamic plus anchor-leakage power at n16, n32 and n64 (multigrid, so n64 fits in RAM). The rise ratio r = (n64 - n32) / (n32 - n16) gives a
validated, not certified, band on s*: |s*(inf) - s*(n32)| <= |s*(n32) - s*(n16)| r / (1 - r) when 0 <= r < 1.
Usage: python -B gates/cert/mesh_band.py <out.json> [unit ...]
"""
import json
import sys
import time
from pathlib import Path

import numpy as np
import pyamg
from f2fet import _g4 as g4
from f2fet import _g4b as dp
from f2fet import network as nw
from f2fet import operator as op
from f2fet import stack_power as sp
from f2fet.margin import load_leak_curve
from opentsense.thermal import electrothermal as et
from opentsense.thermal import runaway

G3_V3, SOURCE = Path(__file__).resolve().parents[2] / "gates/g3/record/2026-11-23_power_v3", "v3-tt"  # as grid64
G92E = "D:/Work/FYP-search/fyp/opentsense/gates/g92e/record/asap7/result.json"
T_AMB, CG_TOL = 300.0, 1e-10
CERT_N, RISE_N = (16, 32), (16, 32, 64)


def unit_power(unit, n):
    """Dynamic and anchor-leakage W per die tile at grid n, in Network.tiles() order."""
    n_g3 = sp._g3_load_n(n)
    dyn, leak, _ = g4.load_g3_unit_power(G3_V3, unit, n_coarse=n_g3, expected_manifest_sha=g4.G3_POWER_SOURCES[SOURCE][0])
    half = n_g3 * n_g3
    split = lambda v: np.concatenate([sp._split_to(v[k * half:(k + 1) * half], n_g3, n).ravel() for k in range(len(op.DIES))])
    return split(dyn), split(leak)


def tile_rise(net, A, ml, p):
    """Tile rises (K) of tile power p (W), by AMG-preconditioned CG."""
    b = np.zeros(net.n)
    t = net.tiles()
    b[t] = p
    x, info = pyamg.krylov.cg(A, b, M=ml.aspreconditioner(), tol=CG_TOL, maxiter=500)
    if info:
        raise RuntimeError(f"CG did not converge ({info})")
    return x[t]


def peak_rises(net, A, ml, p):
    """Die peak rises (K) of tile power p."""
    rise = tile_rise(net, A, ml, p).reshape(len(op.DIES), -1)
    return {d: float(rise[k].max()) for k, d in enumerate(op.DIES)}


def band(s16, s32, r16, r32, r64):
    """Validated band on s*(n32) from the worst die's rise ratio; None when the rises do not converge geometrically."""
    ratios = [(r64[d] - r32[d]) / (r32[d] - r16[d]) for d in r16 if r32[d] != r16[d]]
    r = max(ratios, key=abs) if ratios else 0.0
    if not 0 <= r < 1:
        return {"rise_ratio": r, "band_rel": None}
    return {"rise_ratio": r, "band_rel": abs(s32 - s16) / s32 * r / (1 - r)}


def main(argv):
    out = argv[0]
    units = argv[1:] or g4.G3_POWER_SOURCES[SOURCE][3]
    _, curve, curve_sha = load_leak_curve(G92E)
    doc = {"t_amb_K": T_AMB, "rtol": dp.RTOL, "cg_tol": CG_TOL, "power_source": SOURCE, "leak_curve_sha256": curve_sha,
           "grids": {}, "units": {u: {} for u in units}}
    for n in RISE_N:
        t0 = time.monotonic()
        net = nw.Network(sp._f2f_stack(n=n)[0])
        A = net.matrix().tocsr()
        ml = pyamg.ruge_stuben_solver(A)  # 17 CG iterations at n16 vs 87 for smoothed aggregation
        nt = net.tiles().size
        r_op = runaway.operator(np.column_stack([tile_rise(net, A, ml, np.eye(1, nt, j)[0]) for j in range(nt)])) if n in CERT_N else None
        doc["grids"][n] = {"nodes": net.n, "setup_s": round(time.monotonic() - t0, 1)}
        for u in units:
            dyn, anchor = unit_power(u, n)
            row = {"rise_K": peak_rises(net, A, ml, dyn + anchor)}
            if r_op is not None:
                mk = lambda sc, an=anchor: et.LeakModel(g4.TEMPS_C, an[:, None] * curve[None, :], np.arange(len(an)), len(an), sc)
                prev = doc["units"][u].get("16", {}).get("s_star")
                lo, hi = (prev / 2, prev * 2) if prev else (1e-2, 1e6)
                b = g4._certified_bracket(r_op, dyn, mk, T_AMB, lo=lo, hi=hi, rtol=dp.RTOL, max_it=dp.MAX_IT, t_cap=dp.T_CAP)
                row.update(b, certified=dp.certified(b))
            doc["units"][u][str(n)] = row
            print(n, u, json.dumps(row), flush=True)
    for u, r in doc["units"].items():
        r["band"] = band(r["16"]["s_star"], r["32"]["s_star"], r["16"]["rise_K"], r["32"]["rise_K"], r["64"]["rise_K"])
    with open(out, "w", encoding="utf-8", newline="\n") as f:
        json.dump(doc, f, indent=1)
        f.write("\n")


if __name__ == "__main__":
    main(sys.argv[1:])
