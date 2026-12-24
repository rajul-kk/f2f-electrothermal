"""m3d-partition-margin step 1: G3's power maps (OpenSTA per instance, 32 x 32 tier bins) on a D1-style M3D layout.

Reuses G3's frozen power code (record 2026-11-23_power_v4) for the Tcl, the report parser, the join and the binning,
and writes the 16 x 16 power.npz the margin code reads; only the placed rectangles come from the layout's own odb instead of G2's inventory. TT tier libs as G3's maps.
Usage: python -B gates/m3d_part/power.py <stage dir with 6_final.odb/.sdc/.spef> <out dir> <unit> [vcd or -] [die side um]
"""
import importlib.util
import json
import shutil
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from o3dt import sta

G3 = ROOT / "gates/g3/record/2026-11-23_power_v4/stage"
_spec = importlib.util.spec_from_file_location("g3_power", G3 / "g3/power.py")
g3 = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(g3)

RECTS = """\
set block [ord::get_db_block]
set dbu [[ord::get_db_tech] getDbUnitsPerMicron]
set die [$block getDieArea]
puts "DIE [$die xMin] [$die yMin] $dbu"
foreach inst [$block getInsts] {
  set b [$inst getBBox]
  puts "RECT [$inst getName] [[$inst getMaster] getName] [$b xMin] [$b yMin] [$b xMax] [$b yMax]"
}
"""


def rect_rows(log):
    """Placed rectangles in um from the die origin, tier from the master's Pin-3D suffix."""
    x0, y0, dbu = next(map(int, ln.split()[1:]) for ln in log.splitlines() if ln.startswith("DIE "))
    rows = []
    for ln in log.splitlines():
        if ln.startswith("RECT "):
            _, name, master, *box = ln.split()
            xl, yl, xh, yh = map(int, box)
            tier = "upper" if master.endswith("_upper") else "bottom" if master.endswith("_bottom") else None
            if tier is None:
                raise ValueError(f"untiered master {master}")
            rows.append({"name": name, "tier": tier,
                         "rect_um": [(xl - x0) / dbu, (yl - y0) / dbu, (xh - xl) / dbu, (yh - yl) / dbu]})
    return rows


def run(stage, out, unit, vcd=None, pad_um=None):
    stage, out = Path(stage), Path(out) / unit
    libs = stage / "libs"
    if not libs.is_dir():
        shutil.copytree(G3 / "libs", libs)
    for name, h in g3.TT_TIER_LIBERTY_PINS.items():
        g3.verify_file(libs / name, h)
    lib_paths = [f"/stage/libs/{n}" for n in sorted(g3.TT_TIER_LIBERTY_PINS)]
    tcl = g3.render_opensta_tcl("/stage/6_final.odb", "/stage/6_final.sdc", "/stage/6_final.spef", lib_paths,
                                vcd_path=None if vcd is None else "/vcd/unit.vcd") + RECTS
    out.mkdir(parents=True, exist_ok=True)
    (out / "power.tcl").write_text(tcl, newline="\n")
    log, wall, peak = sta.docker_runner(stage, out / "power.tcl", out, vcd, timeout_s=1800, mem="2g")
    (out / "sta.log").write_text(log, encoding="utf-8")
    inst, meta = g3.parse_power_report(log, is_vcd=vcd is not None)
    joined, totals = g3.join_power_to_tiers(inst, rect_rows(log))
    maps, cons = g3.bin_tier_power_maps(joined, n=g3.BIN_GRID, padded_um=float(pad_um or g3.dry_stack.PAD_UM))
    np.savez(out / "maps_32x32.npz", **{f"{t}_{c}_W": maps[t][c] for t in maps for c in g3.CATEGORIES})
    pw = {f"{t}_{k}_W": m.reshape(16, 2, 16, 2).sum(axis=(1, 3)) for t in maps for k, m in
          (("dyn", maps[t]["internal"] + maps[t]["switching"]), ("leak", maps[t]["leakage"]), ("total", maps[t]["total"]))}
    np.savez(out / "power.npz", n=np.int64(16), **pw)
    (out / "power.npz.sha256").write_text(g3.digest_file(out / "power.npz") + "  power.npz\n")
    doc = {"unit": unit, "meta": meta, "tier_totals_W": totals, "conservation": cons, "wall_s": wall,
           "peak_bytes": peak, "maps_sha256": g3.digest_file(out / "maps_32x32.npz")}
    (out / "receipt.json").write_text(json.dumps(doc, indent=1))
    print(json.dumps({"unit": unit, "tier_totals_W": {t: v["total"] for t, v in totals.items()}, "wall_s": wall}))


if __name__ == "__main__":
    run(*[None if a == "-" else a for a in sys.argv[1:]])
