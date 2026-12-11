"""Summarise a downloaded M2n Probe 2 record: stage times/peaks (frontend/PDN, placement, CTS, GRT, DRT),
GRT congestion/overflow, DRT-0073 pin-access check, per-iteration DRT wall time/markers/RSS, sampled
machine peak memory (memory.log plus watchdog RAM sample), and decision-22 stop reason.

    python -B gates/m2/m2n/probe2/summarize.py gates/m2/m2n/probe2/runs/m2n-probe2-v1-r1
"""
import importlib.util
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


p1 = _load("_m2n_probe1_summarize", HERE.parent / "probe1" / "summarize.py")
wd = _load("_m2n_probe2_watchdog", HERE / "drt_watchdog.py")

STOP_MARK = "[run] Probe 2 stop after ord-route"   # run_probe2.sh's launcher patch, printed after ord-route passes

# Ordered Pin-3D OpenROAD stages and their phase group (from test/openroad/ORD_3D_NEW_FLOW.sh and Makefile).
STAGES = (
    ("1_1_yosys.log", "frontend_pdn"),
    ("2_1_floorplan.log", "frontend_pdn"),
    ("2_2_floorplan_io.log", "frontend_pdn"),
    ("2_tritonpart.log", "frontend_pdn"),
    ("2_3d_views.log", "frontend_pdn"),
    ("2_3_floorplan_3d.log", "frontend_pdn"),
    ("2_4_floorplan_io.log", "frontend_pdn"),
    ("2_4_floorplan_split.log", "frontend_pdn"),
    ("2_5_place_macro_upper.log", "frontend_pdn"),
    ("2_5_place_macro_bottom.log", "frontend_pdn"),
    ("2_6_floorplan_pdn_bottom.log", "frontend_pdn"),
    ("2_6_floorplan_pdn_upper.log", "frontend_pdn"),
    ("3_place_init.log", "placement"),
    ("3_place_init_upper.log", "placement"),
    ("3_place_init_bottom.log", "placement"),
    ("3_place_upper.log", "placement"),
    ("3_place_bottom.log", "placement"),
    ("3_3_gp2lg.log", "placement"),
    ("3_5_lg_upper.log", "placement"),
    ("3_4_lg_bottom.log", "placement"),
    ("4_0_cts.log", "cts"),
    ("4_1_cts_post.log", "cts"),
    ("5_1_grt.log", "grt"),
    ("5_2_route.log", "drt"),
)
STAGE_GROUP = dict(STAGES)

# OpenROAD 5_1_grt.log formats (verified in gates/m2/m2g/runs/m2g-v1-r1/.../5_1_grt.log:260-345, m2b-v2-r1:1192, s4_v1):
GRT_ROW = re.compile(
    r"^(?P<layer>\S+)\s+(?P<res>\d+)\s+(?P<dem>\d+)\s+(?P<pct>[\d.]+)%\s+"
    r"(?P<mh>\d+)\s*/\s*(?P<mv>\d+)\s*/\s*(?P<tot>\d+)\s*$"
)
GRT_CONG_NOTICE = re.compile(r"^\[(WARNING|ERROR) GRT-011[56]\]", re.M)
DRT_0073_LINE = re.compile(r"^\[(ERROR|WARNING) DRT-0073\]", re.M)
NO_AP_STD = re.compile(r"^#stdCellPinNoAp\s*=\s*(\d+)", re.M)
NO_AP_MACRO = re.compile(r"^#macroNoAp\s*=\s*(\d+)", re.M)


def parse_grt_log(text):
    """Parse GRT congestion report (GRT-0096), incremental congestion notices (GRT-0115/0116) and pin-access checks."""
    in_report = False
    total = None
    overflow_layers = {}
    for raw in text.splitlines():
        line = raw.rstrip("\r\n")
        if "[INFO GRT-0096] Final congestion report:" in line:
            in_report = True
            overflow_layers = {}
            continue
        if in_report:
            m = GRT_ROW.match(line)
            if m:
                row = {
                    "resource": int(m["res"]),
                    "demand": int(m["dem"]),
                    "usage_pct": float(m["pct"]),
                    "max_h": int(m["mh"]),
                    "max_v": int(m["mv"]),
                    "total_overflow": int(m["tot"]),
                }
                if m["layer"] == "Total":
                    total = row
                    in_report = False
                elif row["total_overflow"] > 0:
                    overflow_layers[m["layer"]] = row["total_overflow"]
            elif line.startswith("[INFO GRT-"):
                in_report = False

    notices = GRT_CONG_NOTICE.findall(text)
    m_std = NO_AP_STD.search(text)
    m_mac = NO_AP_MACRO.search(text)
    return {
        "total": total,
        "overflow_layers": overflow_layers,
        "congestion_warnings": notices.count("WARNING"),
        "congestion_errors": notices.count("ERROR"),
        "stdcell_pin_no_ap": int(m_std.group(1)) if m_std else None,
        "macro_pin_no_ap": int(m_mac.group(1)) if m_mac else None,
        "drt_0073_count": len(DRT_0073_LINE.findall(text)),
        "has_drt_0073": "DRT-0073" in text,
    }


def parse_stop_reason(rec):
    """Read record/stop_reason.txt; returns (reason, detail) or (None, None)."""
    path = Path(rec) / "stop_reason.txt"
    if not path.is_file():
        return None, None
    kv = {}
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        if ":" in line:
            k, _, v = line.partition(":")
            kv[k.strip()] = v.strip()
    return kv.get("reason", "stopped"), kv.get("detail")


def read_ram_samples(path):
    """Read timestamped '<epoch> <MiB>' lines from memory.log or watchdog_memory.log."""
    if not path.is_file():
        return []
    out = []
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        parts = line.split()
        if len(parts) >= 2 and parts[0].isdigit() and parts[1].isdigit():
            out.append((int(parts[0]), int(parts[1])))
    return out


def _read_optional(path, missing):
    if path.is_file():
        return path.read_text(encoding="utf-8", errors="replace")
    missing.append(path.name)
    return ""


def summarize(run, design="tpu"):
    rec = Path(run) / "record"
    missing_files = []
    steps = _read_optional(rec / "steps.log", missing_files)
    rc_txt = _read_optional(rec / "rc.txt", missing_files)
    mem_txt = _read_optional(rec / "memory.log", missing_files)
    ends = {d: (int(s), p1.epoch(t)) for t, d, _, s in p1.STEP_END.findall(steps)}
    rcs = p1.final_rc(rc_txt)
    starts = {d: p1.epoch(t) for t, d in p1.STEP_START.findall(steps)}
    mem = [tuple(map(int, line.split())) for line in mem_txt.splitlines() if line.strip()]
    mem.extend(read_ram_samples(rec / "watchdog_memory.log"))

    logs = rec / "flow_logs" / "asap7_3D" / design / "openroad"
    texts = {p.name: p.read_text(encoding="utf-8", errors="replace") for p in sorted(logs.glob("*.log"))} \
        if logs.is_dir() else {}
    partial = sorted(p.name[:-4] for p in logs.glob("*.log.tmp") if p.name[:-4] not in texts) if logs.is_dir() else []
    partial_set = set(partial)
    texts.update({name: (logs / f"{name}.tmp").read_text(encoding="utf-8", errors="replace") for name in partial})

    grt_text = texts.get("5_1_grt.log", "")
    drt_text = texts.get("5_2_route.log", "")
    grt = parse_grt_log(grt_text)
    drt = wd.parse_drt_log(drt_text)

    ordered = [name for name, _ in STAGES if name in texts] + sorted(name for name in texts if name not in STAGE_GROUP)
    stages = []
    for name in ordered:
        costs = p1.stage_costs(texts[name])
        if not costs and name not in STAGE_GROUP:
            continue
        if name == "5_2_route.log":
            # A watchdog-killed DRT still gets renamed to 5_2_route.log with a time footer; DRT-0198 proves completion.
            status = "complete" if drt["complete"] else "interrupted"
        else:
            status = "partial" if name in partial_set else "complete"
        stages.append({
            "stage": name,
            "group": STAGE_GROUP.get(name, "other"),
            "elapsed_s": round(sum(s for s, _ in costs), 2) if costs else None,
            "peak_MiB": round(max(p for _, p in costs)) if costs else None,
            "status": status,
        })

    def group_stats(grp):
        rows = [r for r in stages if r["group"] == grp and r["elapsed_s"] is not None]
        if not rows:
            return None, None
        return round(sum(r["elapsed_s"] for r in rows)), max(r["peak_MiB"] for r in rows)

    fe_s, _ = group_stats("frontend_pdn")
    pl_s, pl_peak = group_stats("placement")
    cts_s, cts_peak = group_stats("cts")
    grt_s, grt_peak = group_stats("grt")
    drt_s, drt_peak = group_stats("drt")

    drt_0073_count = grt["drt_0073_count"] + len(DRT_0073_LINE.findall(drt_text))
    has_drt_0073 = grt["has_drt_0073"] or ("DRT-0073" in drt_text)

    completed_iters = [it for it in drt["iterations"] if it["complete"]]
    last_viol = next((it["violations"] for it in reversed(drt["iterations"]) if it["violations"] is not None), None)
    drt_log_peaks = [it["peak_MB"] for it in drt["iterations"] if it["peak_MB"] is not None]
    if drt["total_peak_MB"] is not None:
        drt_log_peaks.append(drt["total_peak_MB"])

    die = p1.DIE.search(texts.get("2_3_floorplan_3d.log", ""))
    cut = p1.CUT.search(texts.get("2_tritonpart.log", ""))
    secs, t_end = ends.get(design, (None, None))
    run_log = rec / "flow_run_logs" / "asap7_3D" / "ord" / "run" / f"{design}_run.log"
    stop_reason, stop_detail = parse_stop_reason(rec)
    window = [mib for t, mib in mem if design in starts and starts[design] <= t <= (t_end or float("inf"))]
    pdn = p1.pdn_checks(texts)

    grt_tot = grt["total"]
    grt_overflow = f"{grt_tot['max_h']}/{grt_tot['max_v']}/{grt_tot['total_overflow']}" if grt_tot else None

    summary = {
        "design": design,
        "rc": rcs.get(design),
        "wall_s": secs,
        "reached_route": run_log.is_file() and STOP_MARK in run_log.read_text(encoding="utf-8", errors="replace"),
        "drt_complete": drt["complete"],
        "stop_reason": stop_reason or "none",
        "machine_sampled_peak_MiB": max(window, default=None),
        "die_um": (float(die[3]) - float(die[1]), float(die[4]) - float(die[2])) if die else None,
        "cut": int(cut[1]) if cut else None,
        "area_ratio": (float(cut[2]), float(cut[3])) if cut else None,
        "std_cells_up_bot": pdn["std_cells_up_bot"],
        "cross_tier_nets": pdn["cross_tier_nets"],
        "pg_check": pdn["pg_check"],
        "frontend_pdn_s": fe_s,
        "placement_s": pl_s,
        "placement_peak_MiB": pl_peak,
        "cts_s": cts_s,
        "cts_peak_MiB": cts_peak,
        "grt_s": grt_s,
        "grt_peak_MiB": grt_peak,
        "drt_s": drt_s,
        "drt_peak_MiB": drt_peak,
        "grt_usage_pct": grt_tot["usage_pct"] if grt_tot else None,
        "grt_overflow_H_V_tot": grt_overflow,
        "grt_cong_warn_err": (grt["congestion_warnings"], grt["congestion_errors"]),
        "drt_0073": drt_0073_count if has_drt_0073 else 0,
        "drt_iters_done": len(completed_iters),
        "drt_last_markers": last_viol,
        "drt_log_peak_MB": round(max(drt_log_peaks), 2) if drt_log_peaks else None,
        "partial_logs": partial or None,
    }
    return {
        "summary": summary,
        "stages": stages,
        "drt_iterations": drt["iterations"],
        "grt": grt,
        "stop_detail": stop_detail,
        "missing_record_files": missing_files,
    }


def _print_table(rows):
    if not rows:
        print("(none)")
        return
    cols = list(rows[0])
    print("| " + " | ".join(cols) + " |")
    print("|" + "---|" * len(cols))
    for r in rows:
        print("| " + " | ".join(str(r[c]) for c in cols) + " |")


def main(run, design="tpu"):
    data = summarize(run, design=design)
    rec = Path(run) / "record"
    if data["missing_record_files"]:
        print("WARNING: missing record file(s): " + ", ".join(data["missing_record_files"]))
    failed_copy = rec / "record_copy_failed.txt"
    if failed_copy.is_file():
        print("WARNING: record copy failed; values below may be missing, not absent: "
              + failed_copy.read_text(encoding="utf-8").strip().replace("\n", "; "))
    watchdog_exit = rec / "watchdog_exit.txt"
    if watchdog_exit.is_file():
        print("WARNING: drt_watchdog.py exited unexpectedly: "
              + watchdog_exit.read_text(encoding="utf-8").strip().replace("\n", "; "))
    if data["stop_detail"]:
        print(f"STOP ({data['summary']['stop_reason']}): {data['stop_detail']}")
    print("## Summary\n")
    _print_table([data["summary"]])
    print("\n## Stages\n")
    _print_table(data["stages"])
    print("\n## DRT Iterations\n")
    _print_table(data["drt_iterations"])


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else "tpu")
