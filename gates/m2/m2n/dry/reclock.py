"""tpu-unclocked-flops: M2n's TT period states rerun with each unclocked flop's clock pin joined to its nearest same-tier
clocked flop's clock net, against the run's recorded logs; a bound, as the parasitics lack the new pins.
Usage: python -B gates/m2/m2n/dry/reclock.py <run dir with sta/*.tcl, sta/*.log and stage_*/> <out dir>
"""
import importlib.util
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
_spec = importlib.util.spec_from_file_location("_m2n_g4c_sta_ir", ROOT / "gates/g4c/sta_ir.py")
si = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(si)

RECLOCK = """\
set ff {}
foreach inst [$block getInsts] {
  set it [$inst findITerm CLK]
  if {$it ne "NULL" && [$it getNet] ne "NULL"} { lappend ff $inst }
}
set nre 0
foreach inst [$block getInsts] {
  set it [$inst findITerm CLK]
  if {$it eq "NULL" || [$it getNet] ne "NULL"} { continue }
  set tier [string range [[$inst getMaster] getName] end-5 end]
  lassign [$inst getLocation] x y
  set bd 1e18
  foreach o $ff {
    if {[string range [[$o getMaster] getName] end-5 end] ne $tier} { continue }
    lassign [$o getLocation] ox oy
    set d [expr {abs($ox - $x) + abs($oy - $y)}]
    if {$d < $bd} { set bd $d; set bn [[$o findITerm CLK] getNet] }
  }
  $it connect $bn
  incr nre
  puts "RECLK [$inst getName] [$bn getName] $bd"
}
puts "NRECLK $nre"
"""
ANCHOR = "foreach lib [lsort [glob $S/libs/*.lib]]"


def main(run, out):
    run, out = Path(run), Path(out)
    res = {}
    for old in sorted((run / "sta").glob("stage_*_df_up_*.tcl")):
        tag = old.stem
        text = old.read_text(encoding="utf-8")
        if text.count(ANCHOR) != 1:
            raise SystemExit(f"{tag}: liberty anchor not found once")
        out.mkdir(parents=True, exist_ok=True)
        tcl = out / f"{tag}.tcl"
        tcl.write_text(text.replace(ANCHOR, RECLOCK + ANCHOR), encoding="utf-8", newline="\n")
        log, _, _ = si.docker_runner(run / tag.split("_df_up_")[0], tcl, out / tag)
        (out / f"{tag}.log").write_text(log, encoding="utf-8", newline="\n")
        parsed = si.parse_log(log)
        if not parsed["end_marker"] or parsed["errors"] or "timing" not in parsed:
            raise SystemExit(f"{tag}: incomplete ({parsed['errors'][:3]})")
        was = si.parse_log(old.with_suffix(".log").read_text(encoding="utf-8"))["timing"]
        n = int(next(ln.split()[1] for ln in log.splitlines() if ln.startswith("NRECLK ")))
        res[tag] = {"reclocked": n, **{k: parsed["timing"][k] for k in ("period_min_ps", "wns_ps", "tns_ps")},
                    "recorded": {k: was[k] for k in ("period_min_ps", "wns_ps", "tns_ps")}}
        print(tag, res[tag], flush=True)
    (out / "reclock.json").write_text(json.dumps(res, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main(*sys.argv[1:])
