"""RQ7 array gate verdict (registration.md): guided mapping vs the best certified random mapping and the checkerboard.

Usage: python -B gates/rq7/evaluate.py <out result.json> <array json> ...   (one array_map.py output per window)
"""
import json
import sys

BEST_RANDOM_GAIN, CHECKER_GAIN = 0.01, 0.05
MAX_FAILED_STARTS, MIN_RANDOM = 2, 100
STACKS = ("f2f", "m3d_f0")


def cell(st):
    """One (window, stack): validity, the three numbers and the two tests."""
    failed = sum(1 for g in st["greedy"] if not g["certified"] or g["s_last"] is None)
    if failed > MAX_FAILED_STARTS or st["random"]["n"] < MIN_RANDOM or not st["rule_rows"]["checkerboard"]["certified"]:
        return {"valid": False, "failed_starts": failed, "random_certified": st["random"]["n"]}
    guided = max(g["s_last"] for g in st["greedy"] if g["certified"] and g["s_last"] is not None)
    best, checker = st["random"]["max"], st["rules"]["checkerboard"]
    return {"valid": True, "failed_starts": failed, "random_certified": st["random"]["n"], "guided": guided,
            "best_random": best, "checkerboard": checker, "gain_vs_best_random": guided / best - 1,
            "gain_vs_checkerboard": guided / checker - 1,
            "pass": guided >= (1 + BEST_RANDOM_GAIN) * best and guided >= (1 + CHECKER_GAIN) * checker}


def main(argv):
    out, cells = argv[0], {}
    for path in argv[1:]:
        doc = json.load(open(path, encoding="utf-8"))
        if doc["die_side_um"] != 3200.0:
            raise ValueError(f"{path}: die side {doc['die_side_um']}, the gate is at 3200 um")
        for s in STACKS:
            cells[f"{doc['window']}/{s}"] = cell(doc["stacks"][s])
    windows = {k.split("/")[0] for k in cells}
    if windows != {"w001", "w002", "w003"}:
        raise ValueError(f"windows {sorted(windows)}; the gate needs w001-w003")
    valid = all(c["valid"] for c in cells.values())
    verdict = "INVALID" if not valid else "PASS" if all(c["pass"] for c in cells.values()) else "FAIL"
    res = {"verdict": verdict, "bars": {"best_random_gain": BEST_RANDOM_GAIN, "checkerboard_gain": CHECKER_GAIN,
                                        "max_failed_starts": MAX_FAILED_STARTS, "min_random_certified": MIN_RANDOM},
           "cells": cells}
    with open(out, "w", encoding="utf-8", newline="\n") as f:
        json.dump(res, f, indent=1)
        f.write("\n")
    print(verdict)


if __name__ == "__main__":
    main(sys.argv[1:])
