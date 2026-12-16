"""OpenSTA runner in the pinned ORFS image, from gates/g4c/sta_ir.py (full file in git history: docs/frozen-code.md)."""
import os
import re
import subprocess
import time
import uuid
from pathlib import Path

ORFS_IMAGE = "openroad/orfs@sha256:55266bc72fd67238407fa0c60da5a7f83c25ea14123829df769437d0dd0649ed"
OPENROAD = "/OpenROAD-flow-scripts/tools/install/OpenROAD/bin/openroad"
END_MARKER = "G4C_STATE_DONE"
# G3 power.py DEFAULT_ACTIVITY (r1 6_report.log:78-79), used for the vectorless `default` unit.
DEFAULT_ACTIVITY = 0.2
DEFAULT_DUTY = 0.5
NETS = {"BOT_VDD": 0.7, "BOT_VSS": 0.0, "TOP_VDD": 0.7, "TOP_VSS": 0.0}
# Supply enters each tier at its top PDN metal (pre-flight modelling assumption, an IR lower bound).
TOP_STRAP = {"BOT_VDD": "M6", "BOT_VSS": "M6", "TOP_VDD": "M6_m", "TOP_VSS": "M6_m"}
PREAMBLE = """\
set S /stage
read_db $S/6_final.odb
set block [ord::get_db_block]
set tech [ord::get_db_tech]
foreach inst [$block getInsts] {
  set m [[$inst getMaster] getName]
  if {[string match *_bottom $m]} { set p BOT } elseif {[string match *_upper $m]} { set p TOP } else { error "untiered master $m" }
  foreach it [$inst getITerms] {
    set sig [[$it getMTerm] getSigType]
    if {$sig eq "POWER"} { $it connect [$block findNet ${p}_VDD] } elseif {$sig eq "GROUND"} { $it connect [$block findNet ${p}_VSS] }
  }
}
foreach {n top} {%(straps)s} {
  set net [$block findNet $n]
  set bt [odb::dbBTerm_create $net $n]
  $bt setSigType [expr {[string match *VDD $n] ? "POWER" : "GROUND"}]
  set bp [odb::dbBPin_create $bt]
  set nbox 0
  foreach sw [$net getSWires] { foreach w [$sw getWires] {
    if {![$w isVia] && [[$w getTechLayer] getName] eq $top} {
      odb::dbBox_create $bp [$w getTechLayer] [$w xMin] [$w yMin] [$w xMax] [$w yMax]; incr nbox
    }
  } }
  $bp setPlacementStatus FIRM
  puts "BTERM $n boxes=$nbox"
}
foreach lib [lsort [glob $S/libs/*.lib]] { read_liberty $lib }
read_sdc $S/6_final.sdc
read_spef $S/6_final.spef
%(activity)s
puts "== POWER"
report_power -digits 8
"""
VECTORLESS_ACTIVITY = """\
set reg_pins [get_pins -of_objects [all_registers] -filter "direction == output"]
set_power_activity -input -activity %(act)s -duty %(duty)s
set_power_activity -pins $reg_pins -activity %(act)s -duty %(duty)s
puts "ACTIVITY vectorless %(act)s %(duty)s"
"""


def render(activity, body):
    """Full Tcl: the fixed preamble (all OpenDB edits first), the activity block, one body, the end marker."""
    straps = " ".join(f"{n} {TOP_STRAP[n]}" for n in NETS)
    return PREAMBLE % {"straps": straps, "activity": activity} + body + f'puts "{END_MARKER}"\n'


def vectorless_activity(act=DEFAULT_ACTIVITY, duty=DEFAULT_DUTY):
    return VECTORLESS_ACTIVITY % {"act": act, "duty": duty}


_NUM = r"[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?"
_TOTAL_RE = re.compile(rf"^Total\s+({_NUM})\s+({_NUM})\s+({_NUM})\s+({_NUM})", re.MULTILINE)
_ANN_RE = re.compile(r"^Annotated (\d+) pin activities", re.MULTILINE)
_VCD_RE = re.compile(r"^vcd\s+(\d+)\s*$", re.MULTILINE)
_UNANN_RE = re.compile(r"^unannotated\s+(\d+)\s*$", re.MULTILINE)
_WS_RE = re.compile(rf"^worst slack max ({_NUM})", re.MULTILINE)
_TNS_RE = re.compile(rf"^tns max ({_NUM})", re.MULTILINE)
_PMIN_RE = re.compile(rf"^(\S+) period_min = ({_NUM}) fmax = ({_NUM})", re.MULTILINE)
_PATH_ROW = re.compile(r"^\s*(-?\d+\.\d+)\s+(-?\d+\.\d+)\s+[\^v]\s+(\S+)\s+\((\S+)\)")
_OUT_PINS = ("Y", "Q", "QN", "CON", "SN", "GCLK")


def _all(regex, text, what):
    hits = regex.findall(text)
    if not hits:
        raise ValueError(f"log has no {what}")
    return hits


def parse_log(text):
    """Markers, design power, annotation and (when present) timing from one state's log (L67/L72)."""
    out = {"end_marker": END_MARKER in text,
           "errors": [ln for ln in text.splitlines() if ln.startswith("[ERROR")]}
    out["power_total_W"] = float(_all(_TOTAL_RE, text, "design Total power line")[0][3])
    if _ANN_RE.search(text):
        out["annotation"] = {"annotated": int(_ANN_RE.search(text).group(1)),
                             "vcd": int(_all(_VCD_RE, text, "vcd annotation count")[0]),
                             "unannotated": int(_all(_UNANN_RE, text, "unannotated count")[0])}
    if "== TIMING" in text:
        timing = text.split("== TIMING", 1)[1]
        pmin = _all(_PMIN_RE, timing, "period_min")[0]
        out["timing"] = {"wns_ps": float(_all(_WS_RE, timing, "worst slack")[0]),
                         "tns_ps": float(_all(_TNS_RE, timing, "tns")[0]),
                         "period_min_ps": float(pmin[1]), "fmax_MHz": float(pmin[2])}
    return out


def docker_runner(stage_dir, tcl_path, out_dir, vcd_path=None, *, timeout_s=900, mem="4g"):
    """Run one Tcl in the pinned image; returns (log text, wall s, peak bytes or None). Only this unit's VCD is mounted."""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    # OpenROAD's exit code is the container's, so a failing state cannot pass as success (N5).
    inner = (f"{OPENROAD} -no_init -exit /tcl/state.tcl 2>&1; rc=$?; echo RC=$rc; "
             "echo PEAK_BYTES=$(cat /sys/fs/cgroup/memory.peak 2>/dev/null); exit $rc")
    name = f"g4c-{uuid.uuid4().hex[:12]}"
    cmd = ["docker", "run", "--rm", "--init", "--name", name, "-m", mem,
           "-v", f"{Path(stage_dir).resolve().as_posix()}:/stage:ro",
           "-v", f"{Path(tcl_path).resolve().as_posix()}:/tcl/state.tcl:ro",
           "-v", f"{out_dir.resolve().as_posix()}:/out"]
    if vcd_path is not None:
        cmd += ["-v", f"{Path(vcd_path).resolve().as_posix()}:/vcd/unit.vcd:ro"]
    cmd += [ORFS_IMAGE, "bash", "-c", inner]
    t0 = time.monotonic()
    try:
        proc = _run(cmd, timeout_s)
    except subprocess.TimeoutExpired as exc:  # A16: a hung state fails its unit, not the run
        # The timeout kills only the docker client; stop the container so it cannot outlive its slot.
        _run(["docker", "rm", "-f", name], 60)
        raise RuntimeError(f"docker state timed out after {timeout_s} s") from exc
    wall = time.monotonic() - t0
    text = proc.stdout + proc.stderr
    m = re.search(r"^PEAK_BYTES=(\d+)", text, re.MULTILINE)
    if proc.returncode != 0:
        raise RuntimeError(f"docker exited {proc.returncode}: {text[-2000:]}")
    return text, wall, int(m.group(1)) if m else None


def _run(cmd, timeout_s):
    return subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace",
                          timeout=timeout_s, check=False, env={**os.environ, "MSYS_NO_PATHCONV": "1"})
