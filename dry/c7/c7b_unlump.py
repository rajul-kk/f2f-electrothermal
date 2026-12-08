"""C7b gap check: PDNSim's own network (write_pg_spice) with each TSV landed where it is on its BSM1 stripe.

    python -B c7b_unlump.py <run dir> <net> <bsm1 ohm/sq> <bsm1 width um> <dbu>   -> JSON on stdout

PDNSim joins every TSV's BPR node to the nearest BSM1 node, a BSV1 crossing up to half a BSM2 pitch away, so the
BSM1 metal between a TSV and that crossing has no resistance. Here every BSM1 stripe (one x) gets a node at each
TSV's y, and the stripe's own edges are replaced by a chain through all its nodes at R_sq x length / width. All other
edges, sinks and sources are PDNSim's. Solved by c4's pgspice.solve_network, as pgspice.solve_spice.
"""
import collections
import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "c4"))
import pgspice  # noqa: E402


def unlump(path, r_sq, width_um, dbu):
    names, (i, j, g), sinks, sources = pgspice.read_spice(path)
    names = list(names)
    index = {n: k for k, n in enumerate(names)}
    keep_i, keep_j, keep_g = [], [], []
    stripe = collections.defaultdict(set)          # BSM1 x -> {y}
    moved = 0
    for a, b, c in zip(i, j, g):
        pa, pb = pgspice.parse_name(names[a]), pgspice.parse_name(names[b])
        la, lb = pa[1], pb[1]
        if la == lb == "BSM1":
            if pa[2] != pb[2]:
                raise ValueError(f"BSM1 edge across x: {names[a]} {names[b]} (this check assumes vertical stripes)")
            stripe[pa[2]].update((pa[3], pb[3]))
            continue
        if {la, lb} == {"BSM1", "BPR"}:            # a TSV: land it at the BPR node's y on this BSM1 stripe
            bsm1, bpr = (pa, pb) if la == "BSM1" else (pb, pa)
            new = f"Node_BSM1_{bsm1[2]}_{bpr[3]}"
            if new not in index:
                index[new] = len(names)
                names.append(new)
            stripe[bsm1[2]].update((bsm1[3], bpr[3]))
            moved += new != f"Node_BSM1_{bsm1[2]}_{bsm1[3]}"
            a, b = index[new], index[f"Node_BPR_{bpr[2]}_{bpr[3]}"]
        elif "BSM1" in (la, lb):                    # BSV1: its node is already on the stripe
            p = pa if la == "BSM1" else pb
            stripe[p[2]].add(p[3])
        keep_i.append(a)
        keep_j.append(b)
        keep_g.append(c)
    for x, ys in stripe.items():
        ys = sorted(ys)
        for y0, y1 in zip(ys, ys[1:]):
            a, b = f"Node_BSM1_{x}_{y0}", f"Node_BSM1_{x}_{y1}"
            for n in (a, b):
                if n not in index:
                    index[n] = len(names)
                    names.append(n)
            keep_i.append(index[a])
            keep_j.append(index[b])
            keep_g.append(width_um / (r_sq * (y1 - y0) / dbu))
    _, v, _ = pgspice.solve_network(names, np.array(keep_i), np.array(keep_j), np.array(keep_g), sinks, sources)
    return names, v, moved


def main(run, net, r_sq, width_um, dbu):
    v0 = 0.7 if net == "VDD" else 0.0
    names, v, moved = unlump(Path(run) / f"pg_{net}.sp", float(r_sq), float(width_um), int(dbu))
    worst = collections.defaultdict(float)
    for n, x in zip(names, v):
        worst[pgspice.parse_name(n)[1]] = max(worst[pgspice.parse_name(n)[1]], abs(x - v0) * 1e3)
    term = [abs(x - v0) * 1e3 for n, x in zip(names, v) if n.startswith("ITermNode")]
    print(json.dumps({"net": net, "tsvs_moved": moved, "worst_by_layer_mv": dict(worst),
                      "worst_terminal_mv": max(term) if term else None,
                      "median_terminal_mv": float(np.median(term)) if term else None}))


if __name__ == "__main__":
    main(*sys.argv[1:6])
