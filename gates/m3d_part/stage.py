"""m3d-partition-min: a local OpenSTA stage of D1 r2's m3d_slow arm (Ibex, M3D view, upper tier 1.10x, swapped), and
its parity check: static timing on the stage must give the flow's own final period (1232.82 ps, D1 summary_r2).

The flow ran without OpenRCX: its final report loaded 5_route.odb and estimated parasitics from global routing with
the M3D view's layer RC (Pin-3D's setRC without M7 and V6). Step A repeats that estimate on 5_route.odb and writes it
as 6_final.spef; the stage is then a standard one (6_final.odb, 6_final.sdc, 6_final.spef, libs), so o3dt.sta and
the a12 split solver read it unchanged. The upper libs stay as shipped: the 1.10x slowdown is OpenSTA's derate on
the upper cells, as the a12 solver applies it (m2b/scale_lib.py, which D1 used, is its Liberty equivalent), so the
periods matching the flow's also checks that equivalence. Step B times the stage.
Usage: python -B gates/m3d_part/stage.py <flow_results.tgz> <stage dir> <out dir>
"""
import hashlib
import json
import shutil
import sys
import tarfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from o3dt import sta as si

TGZ_SHA = "fdb2d43adb9b58900f394470fef55ca46b1c40ee6db6b5e6b18225983534b1d8"
RES = "results/asap7_3D/ibex/openroad/"
LIBS = ROOT / "gates/g3/record/2026-11-22_power_v2/stage/libs"  # FF libs, LF bytes as D1's platform
D1_REC = ROOT / "gates/m3d_part/runs/d1r2/record/m3d_slow"
SET_RC = ROOT / "gates/m2/miv/pin3d_51a19d6/setRC_2A6M7M.tcl"
DROP_RC = ("set_layer_rc -layer M7 ", "set_layer_rc -via V6 ")  # as run_d1.sh's M3D view
FLOW_PERIOD_PS, PARITY_PS = 1232.82, 0.01  # the flow reports 2 decimals
TIMING = ('foreach e {-early -late} {\n'  # delay only: D1's scaled libs had no check tables to scale
          '  set_timing_derate -cell_delay $e 1.10 [get_cells -filter "ref_name =~ *_upper"] }\n'
          'set_propagated_clock [all_clocks]\nputs "== TIMING"\nreport_worst_slack -max -digits 4\nreport_tns -digits 4\n'
          'report_clock_min_period\n')


def sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def build(tgz, stage):
    """Stage dir: 5_route.odb, 6_final.odb, 6_final.sdc, the ten FF libs as D1 read them before scaling, setRC.tcl."""
    if sha(tgz) != TGZ_SHA:
        raise ValueError(f"{tgz} is not D1 r2's m3d_slow archive")
    stage = Path(stage)
    (stage / "libs").mkdir(parents=True, exist_ok=True)
    with tarfile.open(tgz) as t:
        for name in ("5_route.odb", "6_final.odb", "6_final.sdc"):
            (stage / name).write_bytes(t.extractfile(RES + name).read())
    for lib in sorted(LIBS.glob("*_FF_*.lib")):
        shutil.copyfile(lib, stage / "libs" / lib.name)
    for ln in (D1_REC / "upper_libs_before.sha256").read_text().splitlines():
        h, name = ln.split(maxsplit=1)
        if sha(stage / "libs" / Path(name).name) != h:
            raise ValueError(f"{name} differs from D1's upper lib before scaling")
    rc = [ln for ln in SET_RC.read_text().splitlines(keepends=True) if not ln.startswith(DROP_RC)]
    (stage / "setRC.tcl").write_text("".join(rc), newline="\n")


def estimate_tcl():
    """sta.render's Tcl on 5_route.odb with the flow's parasitic estimate, written out as SPEF, then timed."""
    tcl = si.render(si.vectorless_activity(), TIMING)
    for a, b in (("read_db $S/6_final.odb", "read_db $S/5_route.odb"),
                 ("read_spef $S/6_final.spef", "source $S/setRC.tcl\nestimate_parasitics -global_routing -spef_file /out/6_final.spef")):
        if tcl.count(a) != 1:
            raise ValueError(f"sta preamble changed: {a!r}")
        tcl = tcl.replace(a, b)
    return tcl


def timed(stage, out, name, tcl):
    """One docker STA run: its parsed timing, wall and peak."""
    (out / f"{name}.tcl").write_text(tcl, encoding="utf-8", newline="\n")
    text, wall, peak = si.docker_runner(stage, out / f"{name}.tcl", out, timeout_s=1800)
    (out / f"{name}.log").write_text(text, encoding="utf-8", newline="\n")
    t = si.parse_log(text)
    if not t["end_marker"] or t["errors"] or "timing" not in t:
        raise SystemExit(f"{name}: incomplete STA run: {t['errors'][:3]}")
    return {**t["timing"], "wall_s": round(wall, 1), "peak_bytes": peak}


def main(tgz, stage, out):
    stage, out = Path(stage), Path(out)
    out.mkdir(parents=True, exist_ok=True)
    build(tgz, stage)
    doc = {"flow_period_ps": FLOW_PERIOD_PS, "estimate": timed(stage, out, "estimate", estimate_tcl())}
    shutil.copyfile(out / "6_final.spef", stage / "6_final.spef")
    doc["stage"] = timed(stage, out, "stage", si.render(si.vectorless_activity(), TIMING))
    doc["stage_sha256"] = {p.relative_to(stage).as_posix(): sha(p) for p in sorted(stage.rglob("*")) if p.is_file()}
    doc["parity"] = all(abs(doc[k]["period_min_ps"] - FLOW_PERIOD_PS) <= PARITY_PS for k in ("estimate", "stage"))
    (out / "parity.json").write_text(json.dumps(doc, indent=1) + "\n", encoding="utf-8", newline="\n")
    print(json.dumps({k: doc[k] for k in ("estimate", "stage", "parity")}))
    sys.exit(0 if doc["parity"] else 3)


if __name__ == "__main__":
    main(*sys.argv[1:4])
