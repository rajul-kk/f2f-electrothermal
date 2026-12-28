"""Registered gate for o3dt.pathfind: scale, supply coupling, shapes and tiers, routed designs (bars in README.md).

Usage: python -B gates/a22_pathfind/pathfind_gate.py <out.json>
"""
import json
import sys
import time
from itertools import pairwise
from pathlib import Path

from o3dt.pathfind import ORIENTATIONS, pathfind

GRIDS, WALL_S = (16, 32, 64), 10.0
SHEETS = (0.05, 0.1, 0.2)
TIERS = (2, 3, 4, 5)
AIR, SILICON = 0.026, 130.0
SHAPES = (("rect", SILICON), ("l_shaped", AIR), ("l_shaped", SILICON), ("stepped_vcache", AIR),
          ("stepped_vcache", SILICON))
ROUTED = {"ibex": "gates/m3d/runs/dry_v2/power/default", "tpu": "gates/rq1/runs/tpu_prog_v2/power/W1"}
MESH_PP, ROUTED_DRIFT = 0.01, 0.05
KEEP = ("s_lo", "s_hi", "s_star", "certified", "first_limit", "rho_at_s_lo", "nominal", "pdn")


def run(**config):
    """One pathfind call without its per-tile maps, both tier orders by name."""
    r = pathfind(config)
    other = r["other_orientation"]
    row = {"config": r["config"], "orientation": r["orientation"], "orientation_decided": r["orientation_decided"],
           "orientation_gain": r["orientation_gain"], "wall_s": r["wall_s"], "leak_curve_sha256": r["leak_curve_sha256"]}
    for name, case in ((r["orientation"], r), (other["orientation"], other)):
        row[name] = {k: case[k] for k in KEEP if k in case}
        row[name]["z_share"] = [t["z_share"] for t in case.get("tiers", [])]
    print(config, r["orientation"], *(f"{o} [{row[o]['s_lo']:.5g}, {row[o]['s_hi']:.5g}]" for o in ORIENTATIONS),
          f"{r['wall_s']:.2f} s", flush=True)
    return row


def certified(rows):
    return all(c["certified"] for r in rows for o in ORIENTATIONS for c in (r[o], r[o].get("pdn", {}).get("no_pdn", r[o])))


def falls(above, below):
    """True if a margin drops between two cases with non-overlapping brackets."""
    return above["s_lo"] > below["s_hi"]


def evaluate(b1, b2, b3, b4):
    """Score the four bars from the recorded rows."""
    chains = {o: [b2[0][o]["pdn"]["no_pdn"], *(r[o] for r in b2)] for o in ORIENTATIONS}
    spacer = {(r["config"]["tiers"], r["config"]["shape"], r["config"]["spacer_k"]): r for r in b3}
    shift = [r[r["orientation"]]["pdn"]["s_star_shift"] for r in (b2[0], b2[-1])]
    routed = {d: [r for r in b4 if r["config"]["power_map"] == p] for d, p in ROUTED.items()}
    pairs = [(spacer[t, s, SILICON], spacer[t, s, AIR]) for t in TIERS for s in ("l_shaped", "stepped_vcache")]
    checks = {
        "b1_certified": certified(b1),
        "b1_wall": all(r["wall_s"] < WALL_S for r in b1 if r["config"]["grid_n"] >= 32),
        "b2_certified": certified(b2),
        "b2_monotone": all(falls(a, b) for c in chains.values() for a, b in pairwise(c[:len(SHEETS) + 1])),
        "b2_mesh": b2[-1]["config"]["grid_n"] == 2 * b2[0]["config"]["grid_n"] and abs(shift[1] - shift[0]) <= MESH_PP,
        "b3_certified": certified(b3),
        "b3_orientation_decided": all(r["orientation_decided"] for r in b3),
        "b3_silicon_above_air": all(falls(si[o], air[o]) for si, air in pairs for o in ORIENTATIONS),
        "b4_certified": certified(b4),
        "b4_decided_same_order": all(r["orientation_decided"] and r["orientation"] == rows[0]["orientation"]
                                     for rows in routed.values() for r in rows),
        "b4_mesh": all(abs(rows[-1][rows[-1]["orientation"]]["s_star"] / rows[-2][rows[-2]["orientation"]]["s_star"] - 1)
                       <= ROUTED_DRIFT for rows in routed.values()),
    }
    bars = {b: all(v for k, v in checks.items() if k.startswith(b)) for b in ("b1", "b2", "b3", "b4")}
    return {"checks": checks, "bars": bars, "verdict": "PASS" if all(bars.values()) else "FAIL"}


def main(out_path):
    t0 = time.perf_counter()
    b1 = [run(grid_n=n) for n in GRIDS]
    b2 = [run(pdn_enabled=True, pdn_sheet_ohm=r) for r in SHEETS] + [run(grid_n=32, pdn_enabled=True)]
    b3 = [run(tiers=t, shape=s, spacer_k=k) for t in TIERS for s, k in SHAPES]
    b4 = [run(grid_n=n, power_map=p) for p in ROUTED.values() for n in GRIDS]
    doc = {"b1_scale": b1, "b2_supply": b2, "b3_shapes_tiers": b3, "b4_routed": b4, "evaluation": evaluate(b1, b2, b3, b4),
           "report_only": {"tpu_supply_16x16x2": run(power_map=ROUTED["tpu"], pdn_enabled=True)},
           "wall_s": time.perf_counter() - t0, "complete": True}
    out = Path(out_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(doc, indent=1, allow_nan=False) + "\n", encoding="utf-8", newline="\n")
    print(json.dumps(doc["evaluation"]), flush=True)


if __name__ == "__main__":
    main(sys.argv[1])
