"""C7b gap check: PDNSim's own network (write_pg_spice) re-solved with a source at every node inside c5's bumps.

    python -B c7b_sources.py <c5 gen case dir> <run case dir> <net> <c5 record.json>   -> one JSON line on stdout

PDNSim writes a BPinNode for each of c5's 25 area-feed bumps but voltage sources at only 10 grid nodes, in 2 of the
5 bump columns (area_L100_p20). Here every node of the pin's layer inside a bump shape is a source at the net's voltage; edges and sinks are
PDNSim's. Worst and median are over the instance-pin nodes (ITermNode), as `c7b_def.py compare` reads them.
"""
import csv
import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "c4"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import c7b_def  # noqa: E402
import pgspice  # noqa: E402

SCALE = 2   # c5's DEF units are 1000 per um, PDNSim writes 2000


def bump_nodes(names, bumps):
    """Indices of nodes on a bump's layer inside its rectangle (c5 DBU boxes)."""
    out = set()
    for b in bumps:
        lo = [int(b[k]) * SCALE for k in ("xlo", "ylo", "xhi", "yhi")]
        for k, n in enumerate(names):
            if not n.startswith("ITermNode"):   # grid nodes and PDNSim's own BPinNode per bump
                _, layer, x, y = pgspice.parse_name(n)
                if layer == b["layer"] and lo[0] <= x <= lo[2] and lo[1] <= y <= lo[3]:
                    out.add(k)
    return out


def drops(names, edges, sinks, sources, v0):
    _, v, _ = pgspice.solve_network(names, *edges, sinks, sources)
    term = [abs(x - v0) * 1e3 for n, x in zip(names, v) if n.startswith("ITermNode")]
    return max(term), float(np.median(term))


def main(gen, run, net, record):
    v0 = c7b_def.VOLT[net]
    with open(Path(gen) / f"geom_{net}.tsv", encoding="utf-8") as f:
        bumps = [r for r in csv.DictReader(f, delimiter="\t") if r["kind"] == "bterm"]
    names, edges, sinks, sources = pgspice.read_spice(Path(run) / f"pg_{net}.sp")
    every = {**sources, **{k: v0 for k in bump_nodes(names, bumps)}}
    c5 = c7b_def.record_case(record, Path(gen).name)["nets"][net]
    print(json.dumps({"case": Path(gen).name, "net": net, "sources_pdnsim": len(sources),
                      "sources_every_bump": len(every), "pdnsim_mv": drops(names, edges, sinks, sources, v0),
                      "every_bump_mv": drops(names, edges, sinks, every, v0),
                      "c5_mv": [c5["worst_mv"], c5["median_mv"]]}))


if __name__ == "__main__":
    main(*sys.argv[1:5])
