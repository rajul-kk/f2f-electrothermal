"""M2e zero-Kaggle probe: how much of M2a's period loss could moving critical upper cells to the bottom tier win back?

    python -B gates/m2/m2e/probe.py PARTITION_TXT OUT_DIR    -> OUT_DIR/probe.json (+ one Tcl and log per state)

G1b's finished Ibex layout (G4c's v3 stage, verified by `dry_probe.verify_stage`) through G4c's pinned OpenSTA image
(`sta_ir.docker_runner`, unchanged), vectorless activity, M2a's 1.10 upper-cell derate (cell delay and checks, both
edges). PARTITION_TXT is G1b r1's TritonPart result (`results/.../partition.txt` in its flow_results.tgz, hash
pinned); label 1 is the upper tier (`2_3d_views.log`: "pin-heavier cluster moved to bottom tier", partition 0).

Only partition instances can move: buffers the flow adds after partitioning (placement, rebuffer, split and local
tree buffers) are re-made by the flow on whichever tier needs them. Probe v1 moved any upper cell, and 226 of its
400 picks were such buffers (`gates/m2/m2e/README.md`).

Greedy, iterative: each state lifts the derate from the cells moved so far (per-instance `set_timing_derate 1.0` on
top of the tier's 1.10), reports timing, and dumps every reg-to-reg endpoint's worst max path within WINDOW_PS of
that state's worst. The next STEP cells are the movable upper cells with the most extra delay on those paths, arc
delay x (1 - 1/1.10) summed over paths (unweighted). Combinational data-path arcs only: path points start at the
launch flop's output, so flops are never scored (shortcut: flop clock-to-output and setup arcs stay derated; score
them from the clock pin if a flop-moving variant is wanted). Reported per state: period_min, recovery against M2a, moved area
against the upper tier's, and the nets joining both tiers on the finished layout with the moved cells counted as
bottom (compare with k0's own count; the flow's CUT_NET_BUDGET counts a different, partition-time netlist).

`k<N>swap`: the last move set plus the bottom partition cells with the most output-pin slack (read before the swap;
flop setup checks not looked at), up to the moved area, derated 1.10 (moved up to keep the area balance).

Controls (exact): `k0` reproduces M2a's 1.10 period and WNS (checked before any move); `kall` (every upper cell
lifted) reproduces the underated 1574.83 ps, which shows the per-instance 1.0 replaces the tier's 1.10.

Bounds the chosen move sets only, with no cell or wire moved; another set of the same size could do better. No bars
(`gates/m2/m2e/draft.md`).
"""
import hashlib
import json
import re
import sys
import time
from collections import defaultdict
from itertools import pairwise
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "gates" / "g4c"))
import dry_probe as dp
import sta_ir as si

FACTOR = 1.10
WINDOW_PS = 200.0                     # above M2a's whole loss (150.78 ps), so each pick sees past the next bottleneck
STEP, LAST = 50, 400
P_BASE, P_M2A = 1574.83, 1725.61      # gates/m2/record/2026-11-27_derate_v1/probe.json
WNS_M2A = -525.609                    # same file, df_up_1.1
PARTITION_SHA256 = "ae0505e40f68d49811122f037f0c4034b07a8b4ac1d813b9bd6825fd5b91cf2d"
UPPER_LABEL = "1"
ALL = "*"                             # moved.txt line meaning every upper cell (the kall control)
STATE = {"df_bot": 1.0, "df_up": FACTOR, "wf_bot": 1.0, "wf_up": 1.0, "wf_hb": 1.0}

DUMP_TCL = """\
puts "== PATHS"
set r2r [list -from [all_registers -clock_pins] -to [all_registers -data_pins]]
set ws [get_property [lindex [find_timing_paths -path_delay max {*}$r2r -group_path_count 1] 0] slack]
foreach p [find_timing_paths -path_delay max {*}$r2r -group_path_count 100000 -endpoint_path_count 1 -slack_max [expr {$ws + %(window).6f}]] {
  puts "PATH [get_property $p slack]"
  foreach pt [get_property $p points] {
    set pin [get_property $pt pin]
    set ref -
    catch { set ref [get_property [get_cells -of_objects $pin] ref_name] }
    puts "PT [get_full_name $pin] [get_property $pt arrival] $ref"
  }
}
puts "== PATHS END"
"""

# Exact-name tables (get_cells would read [] in a name as a pattern). moved.txt: cells lifted to 1.0; swap.txt
# (optional): bottom candidates, derated 1.10 by most output slack first until their area reaches the moved area.
LIFT_TCL = """\
foreach c $up_cells { set upobj([get_full_name $c]) $c }
foreach c $bot_cells { set botobj([get_full_name $c]) $c }
set moved {}
set fh [open /out/moved.txt r]
foreach name [split [string trim [read $fh]] "\\n"] {
  if {$name eq ""} { continue }
  if {$name eq "*"} { foreach c $up_cells { lappend moved $c; set mv([get_full_name $c]) 1 }; continue }
  if {![info exists upobj($name)]} { error "not an upper cell: $name" }
  lappend moved $upobj($name); set mv($name) 1
}
close $fh
if {[llength $moved] > 0} {
  foreach e {-early -late} {
    set_timing_derate -cell_delay $e 1.0 $moved
    set_timing_derate -cell_check $e 1.0 $moved
  }
}
set a_mv 0.0; set a_up 0.0
foreach c $up_cells {
  set a [get_property [get_lib_cells -of_objects $c] area]
  set a_up [expr {$a_up + $a}]
  if {[info exists mv([get_full_name $c])]} { set a_mv [expr {$a_mv + $a}] }
}
set sw {}
if {[file exists /out/swap.txt]} {
  set cand {}
  set fh [open /out/swap.txt r]
  foreach name [split [string trim [read $fh]] "\\n"] {
    if {$name eq "" || ![info exists botobj($name)]} { continue }
    set c $botobj($name)
    set s 1e30
    foreach pin [get_pins -of_objects $c -filter "direction == output"] {
      set ps [get_property $pin slack_max]
      if {$ps ne "" && $ps < $s} { set s $ps }
    }
    lappend cand [list $s $name]
  }
  close $fh
  set a_sw 0.0
  foreach x [lsort -real -decreasing -index 0 $cand] {
    if {$a_sw >= $a_mv} { break }
    set c $botobj([lindex $x 1])
    lappend sw $c; set su([lindex $x 1]) 1
    set a_sw [expr {$a_sw + [get_property [get_lib_cells -of_objects $c] area]}]
    set s_last [lindex $x 0]
  }
  foreach e {-early -late} {
    set_timing_derate -cell_delay $e %(factor).12g $sw
    set_timing_derate -cell_check $e %(factor).12g $sw
  }
  puts "SWAP cells=[llength $sw] area=$a_sw min_slack=$s_last candidates=[llength $cand]"
}
set cut 0
foreach net [get_nets *] {
  set nb 0; set nu 0
  foreach pin [get_pins -quiet -of_objects $net] {
    set cell [get_cells -of_objects $pin]
    set n [get_full_name $cell]
    set ref [get_property $cell ref_name]
    if {[info exists su($n)]} { incr nu } elseif {[string match *_bottom $ref] || [info exists mv($n)]} { incr nb } elseif {[string match *_upper $ref]} { incr nu }
  }
  if {$nb > 0 && $nu > 0} { incr cut }
}
puts "LIFT moved=[llength $moved] area_moved=$a_mv area_upper=$a_up cut_nets=$cut"
"""

_PATH = re.compile(r"^PATH (\S+)$")
_PT = re.compile(r"^PT (\S+) (\S+) (\S+)$")
_LIFT = re.compile(r"^LIFT moved=(\d+) area_moved=(\S+) area_upper=(\S+) cut_nets=(\d+)$", re.MULTILINE)
_SWAP = re.compile(r"^SWAP cells=(\d+) area=(\S+) min_slack=(\S+) candidates=(\d+)$", re.MULTILINE)


def read_partition(path):
    """(upper names, bottom names) of partition instances, in OpenSTA's spelling (the file escapes [ and ])."""
    data = Path(path).read_bytes()
    if hashlib.sha256(data).hexdigest() != PARTITION_SHA256:
        raise ValueError(f"{path}: not G1b r1's partition.txt")
    up, bot = set(), set()
    for line in data.decode().splitlines():
        if line.strip():
            name, label = line.split()
            (up if label == UPPER_LABEL else bot).add(name.replace("\\", ""))
    return up, bot


def parse_paths(text):
    """[(slack, [(pin, arrival, master), ...]), ...] from the dump section."""
    sec = text.split("== PATHS\n", 1)[1].split("== PATHS END", 1)[0]
    paths = []
    for line in sec.splitlines():
        if m := _PATH.match(line):
            paths.append((float(m.group(1)), []))
        elif m := _PT.match(line):
            paths[-1][1].append((m.group(1), float(m.group(2)), m.group(3)))
    if not paths or any(not pts for _, pts in paths):
        raise ValueError("no paths, or a path without points, in the dump")
    return paths


def score_cells(paths, factor=FACTOR):
    """{upper instance: extra delay (ps) the derate adds, summed over the paths}. A cell arc is a point on a cell's
    output pin; its delay is the arrival step from the point before (that cell's input pin)."""
    score = defaultdict(float)
    for _, pts in paths:
        for (_, t0, _), (pin, t1, master) in pairwise(pts):
            if master.endswith("_upper") and si._is_cell_arc(pin):
                score[pin.rsplit("/", 1)[0]] += (t1 - t0) * (1 - 1 / factor)
    return dict(score)


def pick(score, movable, moved, n):
    """The n highest-scoring movable cells not yet moved (ties by name), and the score share they could not reach:
    the fraction of the paths' extra delay, over cells still derated, sitting on upper cells that are not partition
    instances (moved cells are lifted, so their formula score is not extra delay any more)."""
    total = sum(v for c, v in score.items() if c not in moved)
    blocked = sum(v for c, v in score.items() if c not in movable)
    new = [c for c, _ in sorted(score.items(), key=lambda kv: (-kv[1], kv[0])) if c in movable and c not in moved]
    return new[:n], (blocked / total if total else 0.0)


def lift_body(timing_body):
    """The timing body with the lift inserted after the tier derates and before the reports."""
    head, sep, tail = timing_body.partition('puts "== TIMING"')
    if not sep:
        raise ValueError("timing body has no report marker")
    return head + LIFT_TCL % {"factor": FACTOR} + sep + tail


def run_state(out, name, body, moved, swap=None):
    d = out / name
    d.mkdir(parents=True, exist_ok=True)
    (d / "moved.txt").write_text("".join(f"{c}\n" for c in moved), encoding="utf-8", newline="\n")
    if swap is not None:
        (d / "swap.txt").write_text("".join(f"{c}\n" for c in sorted(swap)), encoding="utf-8", newline="\n")
    tcl = out / f"{name}.tcl"
    tcl.write_text(si.render(si.vectorless_activity(), body), encoding="utf-8", newline="\n")
    print(f"[{time.strftime('%H:%M:%S')}] {name}", flush=True)
    text, wall, peak = si.docker_runner(dp.STAGE_DIR, tcl, d)
    (out / f"{name}.log").write_text(text, encoding="utf-8", newline="\n")
    p = si.parse_log(text)
    m = _LIFT.search(text)
    if not p["end_marker"] or p["errors"] or "timing" not in p or not m:
        raise RuntimeError(f"{name}: incomplete state (marker {p['end_marker']}, errors {p['errors'][:3]})")
    row = {"state": name, "moved": int(m.group(1)), **p["timing"], "wall_s": wall, "peak_bytes": peak,
           "recovery": (P_M2A - p["timing"]["period_min_ps"]) / (P_M2A - P_BASE),
           "area_moved_um2": float(m.group(2)), "area_upper_um2": float(m.group(3)), "cut_nets": int(m.group(4))}
    if s := _SWAP.search(text):
        row.update(swap_cells=int(s.group(1)), swap_area_um2=float(s.group(2)), swap_min_slack_ps=float(s.group(3)))
    return text, row


def main(partition, out):
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    dp.verify_stage()
    up, bot = read_partition(partition)
    timing_body = si.TIMING_BODY % {**STATE, "tiers": si.TIERS_TCL}
    body = lift_body(timing_body) + DUMP_TCL % {"window": WINDOW_PS}
    doc = {"complete": False, "factor": FACTOR, "window_ps": WINDOW_PS, "step": STEP, "partition_sha256":
           PARTITION_SHA256, "movable_upper_names": len(up), "rows": []}   # 8,734 instances + 18 upper ports
    moved = []
    text, row = run_state(out, "k0", body, moved)
    if (row["period_min_ps"], row["wns_ps"]) != (P_M2A, WNS_M2A):
        raise RuntimeError(f"k0 is not M2a's 1.10 state: {row['period_min_ps']} ps, WNS {row['wns_ps']} ps")
    while True:
        paths = parse_paths(text)
        new, blocked = pick(score_cells(paths), up, set(moved), STEP)
        row.update(paths=len(paths), blocked_score_share=blocked)
        doc["rows"].append(row)
        dp.write_json_atomic(out / "probe.json", doc)
        if len(moved) >= LAST or not new:
            break
        moved += new
        text, row = run_state(out, f"k{len(moved)}", body, moved)
    _, row = run_state(out, "kall", lift_body(timing_body), [ALL])
    doc["rows"].append(row)
    doc["controls"] = {"k0_is_m2a": True, "kall_is_base": row["period_min_ps"] == P_BASE}
    dp.write_json_atomic(out / "probe.json", doc)
    _, row = run_state(out, f"k{len(moved)}swap", lift_body(timing_body), moved, swap=bot)
    doc["rows"].append(row)
    doc["complete"] = True
    dp.write_json_atomic(out / "probe.json", doc)
    keys = ("state", "moved", "period_min_ps", "recovery", "cut_nets", "blocked_score_share")
    print(json.dumps([{k: r.get(k) for k in keys} for r in doc["rows"]]))
    ok = all(doc["controls"].values())
    print("M2E_PROBE_COMPLETE" if ok else "M2E_PROBE_CONTROL_FAILED", flush=True)
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
