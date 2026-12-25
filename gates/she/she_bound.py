"""Time-averaged device self-heating bound for Ibex on G3's program power maps: dT = P_cell * Rth_device.

    python -B gates/she/she_bound.py   (prints JSON)
"""
import json
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
N_CELLS = 20552            # Ibex synthesised cells, G1b r1 synth_stat.txt
RTH_K_PER_W = {            # device thermal resistance range (see README: sources and status)
    "bulk_tcad_7nm": 1.05e3,   # 1.05 K/mW total, 7 nm bulk FinFET TCAD at 300 K (Yoo et al., JSTS 16(2) 2016, Fig. 4(b) p. 206)
    "x10_margin": 1.05e4,      # a factor 10 for oxide-isolated devices (SOI-like; the M3D top tier), assumed
}


def program_maps(root=ROOT):
    return sorted(p for p in (root / "gates" / "g3" / "record").rglob("maps_32x32.npz") if "default" not in p.parts)


def bound(maps):
    totals, tiles = [], []
    for f in maps:
        with np.load(f) as d:
            totals.append(sum(float(d[f"{t}_total_W"].sum()) for t in ("bottom", "upper")))
            tiles.append(max(float(d[f"{t}_total_W"].max()) for t in ("bottom", "upper")))
    if not totals:
        raise ValueError("no G3 program maps found")
    p_avg_cell = max(totals) / N_CELLS
    p_hot_cell = max(tiles)    # the hottest tile's whole power in one cell: an upper bound
    return {"units": len(totals), "max_total_W": max(totals), "max_tile_W": max(tiles),
            "avg_cell_W": p_avg_cell, "hot_cell_W": p_hot_cell,
            "dT_K": {k: {"avg_cell": p_avg_cell * r, "hot_cell": p_hot_cell * r} for k, r in RTH_K_PER_W.items()}}


if __name__ == "__main__":
    json.dump(bound(program_maps()), sys.stdout, indent=1)
