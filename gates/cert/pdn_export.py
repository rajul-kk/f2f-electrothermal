"""cert-pdn export: PDNSim's voltages and its own network (write_pg_spice) for each tier net of G3 v3's F2F Ibex,
under G4c's preamble (tier nets, supply at the top PDN metal's straps) and the vectorless default activity.

Usage, under a light slot: python -B gates/cert/pdn_export.py <out dir>
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "gates/g4c"))
import sta_ir  # noqa: E402

STAGE = ROOT / "gates/g3/record/2026-11-23_power_v3/stage"
BODY = """\
set die [$block getDieArea]
puts "DIE [$die xMin] [$die yMin] [$die xMax] [$die yMax] DBU [$tech getDbUnitsPerMicron]"
foreach {n v} {%(net_volts)s} { set_pdnsim_net_voltage -net $n -voltage $v }
foreach n {%(nets)s} {
  puts "== IR $n"
  analyze_power_grid -net $n -source_type FULL -voltage_file /out/v_$n.csv
  write_pg_spice -net $n /out/pg_$n.sp
}
"""


def main(argv):
    out = Path(argv[0])
    if out.exists():
        raise SystemExit(f"{out} exists: records are append-only")
    out.mkdir(parents=True)
    body = BODY % {"net_volts": " ".join(f"{n} {v}" for n, v in sta_ir.NETS.items()), "nets": " ".join(sta_ir.NETS)}
    tcl = out / "export.tcl"
    tcl.write_text(sta_ir.render(sta_ir.vectorless_activity(), body), encoding="utf-8", newline="\n")
    text, wall, peak = sta_ir.docker_runner(STAGE, tcl, out, timeout_s=1800, mem="2500m")
    (out / "export.log").write_text(text, encoding="utf-8")
    if sta_ir.END_MARKER not in text:
        raise SystemExit("no end marker in the OpenROAD log")
    print(f"PDN_EXPORT_DONE wall_s={wall:.0f} peak_bytes={peak}")


if __name__ == "__main__":
    main(sys.argv[1:])
