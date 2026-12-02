"""G4c: one OpenROAD state (OpenSTA timing + PDNSim static IR) in the pinned ORFS image, rendered, run and parsed.

A state is stateless: one container per call (design review, 25 Nov), so no derate or resistance can leak between calls.
Tcl order is fixed by the pre-flight (record/2026-11-25_preflight): every OpenDB edit (PG rebuild by master suffix,
block terminals on each tier's top straps) before liberty/SDC/SPEF/VCD, or the annotation is lost silently (L102);
PDNSim before any timing derate; derates on both edges (p10).
"""
import csv
import math
import os
import re
import subprocess
import time
import uuid
from pathlib import Path

ORFS_IMAGE = "openroad/orfs@sha256:55266bc72fd67238407fa0c60da5a7f83c25ea14123829df769437d0dd0649ed"
OPENROAD = "/OpenROAD-flow-scripts/tools/install/OpenROAD/bin/openroad"
END_MARKER = "G4C_STATE_DONE"
VCD_SCOPE = "tb/dut"
# G3 power.py DEFAULT_ACTIVITY (r1 6_report.log:78-79), used for the vectorless `default` unit.
DEFAULT_ACTIVITY = 0.2
DEFAULT_DUTY = 0.5
NETS = {"BOT_VDD": 0.7, "BOT_VSS": 0.0, "TOP_VDD": 0.7, "TOP_VSS": 0.0}
TIER_NETS = {"bot": ("BOT_VDD", "BOT_VSS"), "up": ("TOP_VDD", "TOP_VSS")}
BOT_LAYERS = ("M1", "V1", "M2", "V2", "M3", "V3", "M4", "V4", "M5", "V5", "M6", "V6", "M7")
TOP_LAYERS = ("M1_m", "V1_m", "M2_m", "V2_m", "M3_m", "V3_m", "M4_m", "V4_m", "M5_m", "V5_m", "M6_m",
              "V1_add", "M2_add", "V2_add", "M3_add")
HB_LAYERS = ("hb_layer",)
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

VCD_ACTIVITY = """\
read_vcd -scope %(scope)s /vcd/unit.vcd
report_activity_annotation"""

VECTORLESS_ACTIVITY = """\
set reg_pins [get_pins -of_objects [all_registers] -filter "direction == output"]
set_power_activity -input -activity %(act)s -duty %(duty)s
set_power_activity -pins $reg_pins -activity %(act)s -duty %(duty)s
puts "ACTIVITY vectorless %(act)s %(duty)s"
"""

# Linearity control: stretching the clock period with one global activity on every pin halves every toggle rate
# exactly (smoke 25 Nov: groups x0.5000-0.5002, dynamic x0.5000), so dynamic current scales uniformly; only leakage stays.
CLOCK_STRETCH = """\
set clk [get_clocks core_clock]
create_clock -name core_clock -period [expr {%(f).12g * [get_property $clk period]}] [get_property $clk sources]
puts "CLOCK_STRETCH %(f).12g period=[get_property [get_clocks core_clock] period]"
"""

GLOBAL_ACTIVITY = """\
set_power_activity -global -activity %(act)s -duty %(duty)s
puts "ACTIVITY global %(act)s %(duty)s"
"""

IR_BODY = """\
proc scale_layers {layers f} {
  global tech
  foreach l $layers { set L [$tech findLayer $l]; $L setResistance [expr {[$L getResistance] * $f}] }
}
scale_layers {%(bot_layers)s} %(wf_bot).12g
scale_layers {%(top_layers)s} %(wf_up).12g
scale_layers {%(hb_layers)s} %(wf_hb).12g
foreach {n v} {%(net_volts)s} { set_pdnsim_net_voltage -net $n -voltage $v }
foreach n {%(nets)s} {
  puts "== IR $n"
  analyze_power_grid -net $n -source_type FULL -voltage_file /out/v_$n.csv
}
"""

# Cell and net tiers, shared by the timing body and C3. Net tier from the masters of the cells on it: all
# bottom -> bot, all upper -> up, else (or none) -> hb. An empty list is an error: set_timing_derate with no
# objects would derate globally.
TIERS_TCL = """\
set_propagated_clock [all_clocks]
set bot_cells [get_cells -filter "ref_name =~ *_bottom"]
set up_cells [get_cells -filter "ref_name =~ *_upper"]
set nets_bot {}; set nets_up {}; set nets_hb {}
foreach net [get_nets *] {
  set nb 0; set nu 0
  foreach pin [get_pins -quiet -of_objects $net] {
    set ref [get_property [get_cells -of_objects $pin] ref_name]
    if {[string match *_bottom $ref]} { incr nb } elseif {[string match *_upper $ref]} { incr nu }
  }
  if {$nb > 0 && $nu == 0} { set t bot } elseif {$nu > 0 && $nb == 0} { set t up } else { set t hb }
  lappend nets_$t $net
  set net_tier([get_full_name $net]) $t
}
puts "NETTIERS bot=[llength $nets_bot] up=[llength $nets_up] hb=[llength $nets_hb]"
foreach l {bot_cells up_cells nets_bot nets_up nets_hb} { if {[llength [set $l]] == 0} { error "empty tier list $l" } }
"""

TIMING_BODY = """\
%(tiers)sforeach e {-early -late} {
  set_timing_derate -cell_delay $e %(df_bot).12g $bot_cells
  set_timing_derate -cell_delay $e %(df_up).12g $up_cells
  set_timing_derate -cell_check $e %(df_bot).12g $bot_cells
  set_timing_derate -cell_check $e %(df_up).12g $up_cells
  set_timing_derate -net_delay $e %(wf_bot).12g $nets_bot
  set_timing_derate -net_delay $e %(wf_up).12g $nets_up
  set_timing_derate -net_delay $e %(wf_hb).12g $nets_hb
}
puts "== TIMING"
report_worst_slack -max -digits 4
report_tns -digits 4
report_clock_min_period
"""

TIER_POWER_BODY = """\
puts "== TIERPOWER bot"
report_power -instances [get_cells -filter "ref_name =~ *_bottom"] -digits 8
puts "== TIERPOWER up"
report_power -instances [get_cells -filter "ref_name =~ *_upper"] -digits 8
puts "== TIERPOWER end"
"""

# C3: a reg-to-reg path whose cells cover both tiers, reported with both clock paths expanded at base, at a
# bottom- or upper-cell derate, and at a bottom- or upper-net derate (both edges each). NETTIER lines give the
# tier of the net driving each data-path pin, so the check can tell which wire rows a net derate must move.
C3_BODY = """\
%(tiers)sset pick ""
foreach p [find_timing_paths -path_delay max -from [all_registers -clock_pins] -to [all_registers -data_pins] -group_path_count 300 -endpoint_path_count 1] {
  set nb 0; set nu 0
  foreach pt [get_property $p points] {
    set ref [get_property [get_cells -of_objects [get_property $pt pin]] ref_name]
    if {[string match *_bottom $ref]} { incr nb } elseif {[string match *_upper $ref]} { incr nu }
  }
  if {$nb >= 2 && $nu >= 2} { set pick $p; break }
}
if {$pick eq ""} { puts "C3_NO_PATH" } else {
  set from [get_property $pick startpoint]; set to [get_property $pick endpoint]
  puts "C3_PATH from=[get_full_name $from] to=[get_full_name $to]"
  foreach pt [get_property $pick points] {
    set pin [get_property $pt pin]
    if {[catch {get_nets -quiet -of_objects $pin} net] || $net eq ""} { continue }
    set nn [get_full_name $net]
    if {[info exists net_tier($nn)]} { puts "NETTIER [get_full_name $pin] $net_tier($nn)" }
  }
  foreach {tag kind objs} [list base none {} bot110 -cell_delay $bot_cells up110 -cell_delay $up_cells \\
                                botnet110 -net_delay $nets_bot upnet110 -net_delay $nets_up] {
    if {$kind ne "none"} { foreach e {-early -late} { set_timing_derate $kind $e %(factor).12g $objs } }
    puts "== PATH $tag"
    report_checks -path_delay max -from $from -to $to -format full_clock_expanded -fields {input_pin} -digits 4
    unset_timing_derate
  }
}
"""


def render(activity, body):
    """Full Tcl: the fixed preamble (all OpenDB edits first), the activity block, one body, the end marker."""
    straps = " ".join(f"{n} {TOP_STRAP[n]}" for n in NETS)
    return PREAMBLE % {"straps": straps, "activity": activity} + body + f'puts "{END_MARKER}"\n'


def vcd_activity():
    return VCD_ACTIVITY % {"scope": VCD_SCOPE}


def vectorless_activity(act=DEFAULT_ACTIVITY, duty=DEFAULT_DUTY):
    return VECTORLESS_ACTIVITY % {"act": act, "duty": duty}


def linearity_activity(f, act=DEFAULT_ACTIVITY, duty=DEFAULT_DUTY):
    """Linearity control activity: the clock redefined at f x its SDC period (f = 1 too, so both calls match) and
    one global activity on every pin. Propagated vectorless activity does not scale exactly with the period
    (combinational power x0.518 at f = 2, smoke 25 Nov), so it would perturb current non-uniformly."""
    return CLOCK_STRETCH % {"f": f} + GLOBAL_ACTIVITY % {"act": act, "duty": duty}


def ir_body(wf_bot, wf_up, wf_hb):
    return IR_BODY % {"bot_layers": " ".join(BOT_LAYERS), "top_layers": " ".join(TOP_LAYERS),
                      "hb_layers": " ".join(HB_LAYERS), "wf_bot": wf_bot, "wf_up": wf_up, "wf_hb": wf_hb,
                      "net_volts": " ".join(f"{n} {v}" for n, v in NETS.items()), "nets": " ".join(NETS)}


def state_body(state):
    """IR (resistances scaled) then timing (cells and nets derated on both edges)."""
    return ir_body(state["wf_bot"], state["wf_up"], state["wf_hb"]) + TIMING_BODY % {**state, "tiers": TIERS_TCL}


def c3_body(factor=1.10):
    return C3_BODY % {"factor": factor, "tiers": TIERS_TCL}


def tier_power_body():
    return TIER_POWER_BODY


_NUM = r"[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?"
_TOTAL_RE = re.compile(rf"^Total\s+({_NUM})\s+({_NUM})\s+({_NUM})\s+({_NUM})", re.MULTILINE)
_ANN_RE = re.compile(r"^Annotated (\d+) pin activities", re.MULTILINE)
_VCD_RE = re.compile(r"^vcd\s+(\d+)\s*$", re.MULTILINE)
_UNANN_RE = re.compile(r"^unannotated\s+(\d+)\s*$", re.MULTILINE)
_WS_RE = re.compile(rf"^worst slack max ({_NUM})", re.MULTILINE)
_TNS_RE = re.compile(rf"^tns max ({_NUM})", re.MULTILINE)
_PMIN_RE = re.compile(rf"^(\S+) period_min = ({_NUM}) fmax = ({_NUM})", re.MULTILINE)
_ROW_RE = re.compile(rf"^\s*({_NUM})\s+({_NUM})\s+({_NUM})\s+({_NUM})\s+\S+\s*$")
_PATH_ROW = re.compile(r"^\s*(-?\d+\.\d+)\s+(-?\d+\.\d+)\s+[\^v]\s+(\S+)\s+\((\S+)\)")
_OUT_PINS = ("Y", "Q", "QN", "CON", "SN", "GCLK")
_NETTIER_RE = re.compile(r"^NETTIER (\S+) (bot|up|hb)\s*$", re.MULTILINE)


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


def parse_tier_power(text):
    """Sum of per-instance total power (W) per tier from the TIERPOWER sections."""
    out = {}
    for tier in ("bot", "up"):
        sec = text.split(f"== TIERPOWER {tier}\n", 1)[1].split("== TIERPOWER ", 1)[0]
        rows = [m for m in map(_ROW_RE.match, sec.splitlines()) if m]
        if not rows:
            raise ValueError(f"no instance power rows for tier {tier}")
        out[tier] = math.fsum(float(m.group(4)) for m in rows)
    return out


def path_rows(text, tag):
    """(section, increment, pin, master) rows of one full_clock_expanded report: the arrival section (launch clock
    and data path) then the required section (capture clock), up to the slack line."""
    sec = text.split(f"== PATH {tag}\n", 1)[1]
    arrival, required = sec[: sec.index("slack")].split("data arrival time", 1)
    return [(name, float(m.group(1)), m.group(3), m.group(4))
            for name, part in (("arrival", arrival), ("required", required))
            for m in map(_PATH_ROW.match, part.splitlines()) if m]


def _is_cell_arc(pin):
    return pin.rsplit("/", 1)[-1] in _OUT_PINS


# C3 derate states: (kind, which) -- a cell derate hits cell arcs of masters ending in `which`; a net derate hits
# data-path wire rows whose NETTIER tier is `which`.
C3_STATES = {"bot110": ("cell", "_bottom"), "up110": ("cell", "_upper"),
             "botnet110": ("net", "bot"), "upnet110": ("net", "up")}


def c3_check(text, factor=1.10, tol_ps=1e-3):
    """Each derate lands on its tier only (both edges, launch and capture clock included).

    Cell states: every cell-arc row of the derated tier scales by `factor`, every other row stays. Net states:
    data-path wire rows on nets of the derated tier scale, other NETTIER wire rows and all cell arcs stay;
    clock-path wire rows have no printed tier and are not checked. Each state must move at least one row.
    """
    if "C3_NO_PATH" in text or "C3_PATH" not in text:
        return {"ok": False, "reason": "no reg-to-reg path covering both tiers"}
    tiers = dict(_NETTIER_RE.findall(text))
    base = path_rows(text, "base")
    res = {"ok": bool(base), "rows": len(base), "nettier_pins": len(tiers)}
    for tag, (kind, which) in C3_STATES.items():
        rows = path_rows(text, tag)
        if [(r[0], r[2]) for r in rows] != [(r[0], r[2]) for r in base]:
            res.update(ok=False, reason=f"{tag}: pin sequence differs from base")
            return res
        worst, moved, checked = 0.0, 0, 0
        for (sec, i0, pin, master), (_, i1, _, _) in zip(base, rows):
            if kind == "cell":
                hit = _is_cell_arc(pin) and master.endswith(which)
            elif _is_cell_arc(pin):
                hit = False
            elif sec == "arrival" and pin in tiers:
                hit = tiers[pin] == which
            else:
                continue
            worst = max(worst, abs(i1 - (i0 * factor if hit else i0)))
            moved += hit and abs(i0) > 10 * tol_ps
            checked += 1
        res[tag] = {"max_err_ps": worst, "moved_rows": moved, "checked_rows": checked}
        res["ok"] = res["ok"] and worst <= tol_ps and moved >= 1
    return res


def read_ir(out_dir):
    """Per tier: mean and max VDD drop and VSS bounce (V) from PDNSim voltage CSVs (6 decimals, 1 uV)."""
    raw, counts = {}, {}
    for net, vnom in NETS.items():
        with open(Path(out_dir) / f"v_{net}.csv", encoding="utf-8", newline="") as f:
            drops = [abs(vnom - float(r["Voltage"])) for r in csv.DictReader(f)]
        if not drops or not all(math.isfinite(d) for d in drops):
            raise ValueError(f"{net}: empty or non-finite voltage CSV")
        raw[net] = (math.fsum(drops) / len(drops), max(drops))
        counts[net] = len(drops)
    ir = {tier: {"vdd_avg": raw[vdd][0], "vdd_max": raw[vdd][1], "vss_avg": raw[vss][0], "vss_max": raw[vss][1]}
          for tier, (vdd, vss) in TIER_NETS.items()}
    return ir, counts


def guard_issues(parsed, ref_power_W, ref_vcd_pins, counts=None, ref_counts=None, *, power_rtol=1e-6):
    """Per-call validity (C1 every call, L102): end marker, no errors, annotation, power, CSV node counts."""
    issues = []
    if not parsed["end_marker"]:
        issues.append("missing end marker")
    if parsed["errors"]:
        issues.append(f"{len(parsed['errors'])} ERROR lines")
    if abs(parsed["power_total_W"] - ref_power_W) > power_rtol * ref_power_W:
        issues.append(f"power {parsed['power_total_W']!r} != reference {ref_power_W!r}")
    if ref_vcd_pins is not None:
        ann = parsed.get("annotation")
        if ann is None:
            issues.append("no activity annotation report")
        elif ann["unannotated"] != 0 or ann["vcd"] != ref_vcd_pins:
            issues.append(f"annotation {ann} != reference vcd pins {ref_vcd_pins}")
    if ref_counts is not None and counts != ref_counts:
        issues.append(f"voltage CSV node counts {counts} != reference {ref_counts}")
    return issues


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
