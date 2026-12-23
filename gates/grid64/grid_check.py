"""f2fet-grid64: grid convergence of f2fet's F2F stack. One 3D-ICE steady solve per G3 v3-tt window at grid n, with the
die peak rises, the solve's wall time and the largest child RSS (3D-ICE's peak RAM).

    python -B gates/grid64/grid_check.py OUT N      (solver image or a Kaggle build with 3D-ICE on PATH;
                                                    PYTHONPATH=tools:<opentsense>)  -> OUT/n<N>.json
One N per process, so the child RSS maximum belongs to that grid alone.
"""
import json
import resource
import sys
import time
from pathlib import Path

import numpy as np

from f2fet import operator as op
from f2fet import stack_power as sp
from opentsense.thermal import run

ROOT = Path(__file__).resolve().parents[2]
G3_V3 = ROOT / "gates/g3/record/2026-11-23_power_v3"
SOURCE = "v3-tt"


def pattern(stack, unit, n):
    """{die: full-grid W} with the unit's dynamic + anchor-leakage maps (G3 32x32, split evenly above 32) in the die window."""
    g4 = sp.g4
    n_g3 = sp._g3_load_n(n)
    dyn, leak, _ = g4.load_g3_unit_power(G3_V3, unit, n_coarse=n_g3, expected_manifest_sha=g4.G3_POWER_SOURCES[SOURCE][0])
    half = n_g3 * n_g3
    i0, i1, j0, j1, _ = op._die_window(stack)
    nx, ny = stack.grid
    out = {}
    for k, die in enumerate(op.DIES):
        m = np.zeros((ny, nx))
        m[i0:i1, j0:j1] = sp._split_to(dyn[k * half:(k + 1) * half] + leak[k * half:(k + 1) * half], n_g3, n)
        out[die] = m
    return out, (i0, i1, j0, j1)


def main(out, n):
    out = Path(out)
    stack, meta = sp._f2f_stack(n=n)
    doc = {"n": n, "grid": list(stack.grid), "thermal_planes": meta.get("thermal_planes") or sum(1 for _ in stack.sublayers()),
           "power_source": SOURCE, "units": {}}
    for unit in sp.g4.G3_POWER_SOURCES[SOURCE][3]:
        pat, (i0, i1, j0, j1) = pattern(stack, unit, n)
        t0 = time.monotonic()
        fields = run.run_3dice(stack, pat, str(out / f"work_n{n}" / unit.replace("/", "__")))
        doc["units"][unit] = {"wall_s": time.monotonic() - t0, "power_W": float(sum(p.sum() for p in pat.values())),
                              **{f"{d}_peak_rise_K": float(fields[d][i0:i1, j0:j1].max() - stack.ambient_K) for d in op.DIES}}
        print(n, unit, doc["units"][unit], flush=True)
    doc["peak_child_rss_bytes"] = resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss * 1024
    out.mkdir(parents=True, exist_ok=True)
    (out / f"n{n}.json").write_text(json.dumps(doc, indent=1) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main(sys.argv[1], int(sys.argv[2]))
