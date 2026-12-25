"""RQ1 check: is M3D's default-unit upper-tier hotspot (+33.6 K over F2F at n16, PACT operator) a grid or solver
artefact? One steady solve per stack x grid x solver x unit; per-die peak and mean rise in the die window.
Usage (solver image, PYTHONPATH=tools:<opentsense>:gates/grid64): python -B gates/rq1/hotspot.py <stacks dir> <out.json> N...
<stacks dir> holds stack_<variant>_n<N>/stack.yaml from `python -m f2fet stack`.
"""
import json
import sys
import time
from pathlib import Path

from f2fet import operator as op
from grid_check import pattern
from opentsense.stack import model
from opentsense.thermal import run

VARIANTS = ("f2f", "m3d")
UNITS = ("default", "crc32/w000")
SOLVERS = {"pact": run.run_pact, "ice": run.run_3dice}


def solve(stack, solver, unit, n, work):
    pat, (i0, i1, j0, j1) = pattern(stack, unit, n)
    t0 = time.monotonic()
    fields = SOLVERS[solver](stack, pat, str(work))
    row = {"wall_s": round(time.monotonic() - t0, 1), "power_W": float(sum(p.sum() for p in pat.values()))}
    for d in op.DIES:
        w = fields[d][i0:i1, j0:j1] - stack.ambient_K
        row[f"{d}_peak_rise_K"], row[f"{d}_mean_rise_K"] = float(w.max()), float(w.mean())
    return row


def main(stacks, out, ns):
    doc = {}
    for n in ns:
        for v in VARIANTS:
            stack = model.load(Path(stacks) / f"stack_{v}_n{n}" / "stack.yaml")
            for solver in SOLVERS:
                for unit in UNITS:
                    key = f"n{n}/{v}/{solver}/{unit}"
                    doc[key] = solve(stack, solver, unit, n, Path(out).parent / "work" / key.replace("/", "__"))
                    print(key, doc[key], flush=True)
    Path(out).write_text(json.dumps(doc, indent=1) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2], [int(n) for n in sys.argv[3:]])
