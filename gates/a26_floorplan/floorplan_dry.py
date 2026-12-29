"""#1 Dry Run: Native-size routed Ibex & TPU regime check + ASAP7 M8||M9 PDN mesh consistency (dry, no bar).

Reads certified native-size Ibex (52.352 um) and TPU (64.8 um) 2T-6T frontside margins from tier_wall_pvt, verifies
o3dt.pathfind PDN mesh consistency (16x16 vs 32x32, target <= 1 pp) at real ASAP7 M8||M9 sheet resistance
(0.0434 Ohm/sq from ORFS setRC.tcl), and logs available ORFS ASAP7 macro designs.
Usage: python -B gates/a26_floorplan/floorplan_dry.py <out.json>
"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

from o3dt import pathfind as pf

ROOT = Path(__file__).resolve().parents[2]
PVT_WALL_JSON = ROOT / "gates/rq9/record/2026-12-21_pvt_wall/result.json"
# Real ASAP7 M8 (8.448e-3 kOhm/um) || M9 (8.896e-3 kOhm/um) from ORFS setRC.tcl at 20% stripe density -> ~0.0434 Ohm/sq
ASAP7_M8_M9_SHEET_OHM = 0.0434
ORFS_MACRO_DESIGNS = ("riscv32i-mock-sram", "swerv_wrapper", "cva6", "coralnpu", "tinyRocket")


def main(out_path: str):
    t0 = time.perf_counter()
    pvt = json.loads(PVT_WALL_JSON.read_text(encoding="utf-8"))

    # 1. Extract certified native-size Ibex (default) and TPU (W1) frontside margins at 358.15 K (2T-6T)
    native_rows = []
    unit_for = {"ibex": "default@358.15K", "tpu": "W1@358.15K"}
    for row in pvt["rows"]:
        if row["cooling"] != "frontside" or row["tiers"] not in (2, 4, 5, 6):
            continue
        des = row["design"]
        ukey = unit_for[des]
        m = row["margins"][ukey]
        s_lo, s_hi = float(m["corners"]["TT"]["s_lo"]), float(m["corners"]["TT"]["s_hi"])
        s_star = 0.5 * (s_lo + s_hi)
        in_band = 0.5 <= s_star <= 5.0
        entry = {
            "design": des,
            "tiers": row["tiers"],
            "die_side_um": row["die_side_um"],
            "s_star_fixed": round(s_star, 4),
            "s_lo": round(s_lo, 4),
            "s_hi": round(s_hi, 4),
            "certified": bool(m["certified"]),
            "in_operating_band_0p5_to_5": in_band,
            "stack_sha256": row["stack_sha256"],
        }
        native_rows.append(entry)
        print(f"NATIVE {des:4s} {row['tiers']}T ({row['die_side_um']:6.2f}um): s*={s_star:7.4f} in_band={in_band} cert={entry['certified']}", flush=True)

    # 2. PDN mesh consistency check (16x16 vs 32x32) at real ASAP7 M8||M9 sheet resistance (0.0434 Ohm/sq)
    pdn_mesh = {}
    for gn in (16, 32):
        r0 = pf.pathfind({"tiers": 2, "grid_n": gn, "pdn_enabled": False})
        r1 = pf.pathfind({"tiers": 2, "grid_n": gn, "pdn_enabled": True, "pdn_sheet_ohm": ASAP7_M8_M9_SHEET_OHM})
        s0, s1 = float(r0["s_star"]), float(r1["s_star"])
        drop_pct = round((s1 / s0 - 1.0) * 100.0, 2)
        pdn_mesh[f"grid_{gn}"] = {
            "s_no_pdn": round(s0, 4), "s_with_pdn": round(s1, 4),
            "pdn_drop_pct": drop_pct, "certified": bool(r0["certified"] and r1["certified"]),
        }
        print(f"PDN_MESH n={gn}: s0={s0:.4f} s1={s1:.4f} drop={drop_pct:+.2f}%", flush=True)
    pdn_drift_pp = round(abs(pdn_mesh["grid_32"]["pdn_drop_pct"] - pdn_mesh["grid_16"]["pdn_drop_pct"]), 2)

    doc = {
        "asap7_m8_m9_sheet_ohm": ASAP7_M8_M9_SHEET_OHM,
        "orfs_asap7_macro_designs": list(ORFS_MACRO_DESIGNS),
        "native_regime_rows": native_rows,
        "pdn_mesh_consistency": {**pdn_mesh, "drift_16_vs_32_pp": pdn_drift_pp, "within_1pp": pdn_drift_pp <= 1.0},
        "wall_s": round(time.perf_counter() - t0, 2),
        "complete": True,
    }
    out = Path(out_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(doc, indent=1) + "\n", encoding="utf-8", newline="\n")
    print(f"A26_DRY_DONE: pdn_drift={pdn_drift_pp}pp within_1pp={pdn_drift_pp <= 1.0} wall={doc['wall_s']}s", flush=True)


if __name__ == "__main__":
    main(sys.argv[1])
