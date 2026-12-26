"""RQ7 generalisation gate verdict (gen_registration.md): the RQ7 gate's cell test, judged per case and stack.

Usage: python -B gates/rq7/gen_evaluate.py <out result.json> <gen_dry.py json> ...   (one per case and window)
"""
import json
import sys
from pathlib import Path

import evaluate

WINDOWS = {"w001", "w002", "w003"}
CELLS = {"busy32/f2f", "busy32/m3d_f0", "half16/f2f", "half16/m3d_f0", "hot358/f2f", "hot358/m3d_f0",
         "adverse/f2f_adverse"}


def case(doc):
    """Case name from a gen_dry.py output: the mix, or the ambient or stack it changes."""
    if doc["t_amb_K"] != 300.0:
        return "hot358"
    return "adverse" if "f2f_adverse" in doc["stacks"] else doc["filler"]


def verdict(runs):
    """A cell over its windows: INVALID if any window is, else PASS only if every window passes."""
    if not all(r["valid"] for r in runs.values()):
        return "INVALID"
    return "PASS" if all(r["pass"] for r in runs.values()) else "FAIL"


def main(argv):
    out, cells = argv[0], {}
    for path in argv[1:]:
        doc = json.loads(Path(path).read_text(encoding="utf-8"))
        if doc["die_side_um"] != 3200.0:
            raise ValueError(f"{path}: die side {doc['die_side_um']}, the gate is at 3200 um")
        for s, st in doc["stacks"].items():
            cells.setdefault(f"{case(doc)}/{s}", {})[doc["window"]] = evaluate.cell(st)
    if set(cells) != CELLS or any(set(w) != WINDOWS for w in cells.values()):
        raise ValueError(f"cells {sorted((k, sorted(w)) for k, w in cells.items())}; the gate needs {sorted(CELLS)} "
                         f"in {sorted(WINDOWS)}")
    res = {"bars": {"best_random_gain": evaluate.BEST_RANDOM_GAIN, "checkerboard_gain": evaluate.CHECKER_GAIN,
                    "max_failed_starts": evaluate.MAX_FAILED_STARTS, "min_random_certified": evaluate.MIN_RANDOM},
           "verdicts": {k: verdict(w) for k, w in sorted(cells.items())}, "cells": cells}
    with open(out, "w", encoding="utf-8", newline="\n") as f:
        json.dump(res, f, indent=1)
        f.write("\n")
    for k, v in res["verdicts"].items():
        print(k, v)


if __name__ == "__main__":
    main(sys.argv[1:])
