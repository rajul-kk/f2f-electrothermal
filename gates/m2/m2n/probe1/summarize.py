"""Summarise a downloaded M2n Probe 1 record: per design, did it reach the 3D PDN, how long, how much memory.

    python -B gates/m2/m2n/probe1/summarize.py gates/m2/m2n/probe1/runs/m2n-probe1-v1-r1
"""
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

DESIGNS = ("tpu", "jpeg", "swerv_wrapper")
ELAPSED = re.compile(r"^Elapsed: (?:(\d+):)?(\d+):([\d.]+)\s.*Peak: (\d+) KB", re.M)
DIE = re.compile(r"Die BBox:\s*\(\s*([\d.]+)\s+([\d.]+)\s*\)\s*\(\s*([\d.]+)\s+([\d.]+)\s*\)")
CUT = re.compile(r"FINAL mode=\S+ .*?\bcut=(\d+)\b.*?area_ratio=\{([\d.]+) ([\d.]+)\}")
STEP_END = re.compile(r"^\[(\S+)\] end (\S+)_asap7_3D rc=(\d+) after (\d+)s$", re.M)
STEP_START = re.compile(r"^\[(\S+)\] start (\S+)_asap7_3D ", re.M)
STOP_MARK = "[run] Probe 1 stop after ord-3d-pdn-only"   # run_probe1.sh's launcher patch, printed only after PDN passed
COUNTS = re.compile(r"^PROBE1 counts (\S+) std=(\d+) macro=(\d+) covers=\d+ cross_tier_nets=(\d+)", re.M)
MACRO_PG = re.compile(r"^PROBE1 macro_pg (\S+) pins=(\d+) no_net=(\d+) wrong_net=(\d+) no_via=(\d+)", re.M)
PG_CHECK = re.compile(r"^PROBE1 pg_check (\S+) (\S+) (PASS|FAIL)", re.M)
CHECK_ERROR = re.compile(r"^PROBE1 check_error", re.M)
RC_CODE = {"status-failed": 3, "skipped": 98}   # rs_lib.sh: pin3d() appends status-failed after step()'s rc; skip is 98


def stage_costs(text):
    """[(seconds, peak_MiB)] for every 'Elapsed: ... Peak: N KB' line in a log."""
    return [(int(h or 0) * 3600 + int(m) * 60 + float(s), int(kb) / 1024) for h, m, s, kb in ELAPSED.findall(text)]


def epoch(stamp):
    return datetime.strptime(stamp, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc).timestamp()


def final_rc(rc_txt):
    """{case: rc} from rs_lib.sh's rc.txt, the last line per case winning (a status check appends after the step)."""
    out = {}
    for line in rc_txt.splitlines():
        name, _, code = line.partition(" ")
        if name.endswith("_asap7_3D"):
            out[name[:-len("_asap7_3D")]] = RC_CODE.get(code) if code in RC_CODE else int(code)
    return out


def pdn_checks(texts):
    """Counts and power checks run_probe1.sh's probe1_pdn_check.tcl printed into the two PDN stage logs."""
    pdn = texts.get("2_6_floorplan_pdn_bottom.log", "") + "\n" + texts.get("2_6_floorplan_pdn_upper.log", "")
    n = {t: tuple(map(int, rest)) for t, *rest in COUNTS.findall(pdn)}   # each tier's own (std, macro, cross-tier)
    pg = {t: tuple(map(int, rest)) for t, *rest in MACRO_PG.findall(pdn)}   # (pins, no_net, wrong_net, no_via)
    checks = PG_CHECK.findall(pdn)

    def tiers(d, i):   # (upper, bottom); a tier whose check did not finish (e.g. its PDN failed) is None
        return tuple(d[t][i] if t in d else None for t in ("upper", "bottom")) if d else None
    fails = [f"{t}/{net}" for t, net, r in checks if r != "PASS"]
    return {
        "std_cells_up_bot": tiers(n, 0),
        "macros_up_bot": tiers(n, 1),
        "cross_tier_nets": n["bottom"][2] if "bottom" in n else None,
        "macro_pg_pins_up_bot": tiers(pg, 0),
        "macro_pg_unbound_up_bot": tuple(pg[t][1] + pg[t][2] if t in pg else None
                                         for t in ("upper", "bottom")) if pg else None,
        "macro_pg_no_via_up_bot": tiers(pg, 3),
        "pg_check": (" ".join(fails) or "PASS") + ("" if len(checks) == 4 else " (incomplete)") if checks else None,
        "check_error": bool(CHECK_ERROR.search(pdn)),
    }


def summarize(run):
    rec = Path(run) / "record"
    steps = (rec / "steps.log").read_text(encoding="utf-8")
    ends = {d: (int(s), epoch(t)) for t, d, _, s in STEP_END.findall(steps)}
    rcs = final_rc((rec / "rc.txt").read_text(encoding="utf-8"))
    starts = {d: epoch(t) for t, d in STEP_START.findall(steps)}
    mem = [tuple(map(int, line.split())) for line in (rec / "memory.log").read_text().splitlines() if line.strip()]
    rows = []
    for d in DESIGNS:
        logs = rec / "flow_logs" / "asap7_3D" / d / "openroad"
        texts = {p.name: p.read_text(encoding="utf-8", errors="replace") for p in sorted(logs.glob("*.log"))} \
            if logs.is_dir() else {}
        # a stage stopped mid-way leaves only "<log>.tmp" (Pin-3D's Makefile _run_with_tmp_log renames it at the end)
        partial = sorted(p.name[:-4] for p in logs.glob("*.log.tmp") if p.name[:-4] not in texts) if logs.is_dir() else []
        texts.update({name: (logs / f"{name}.tmp").read_text(encoding="utf-8", errors="replace") for name in partial})
        costs = [c for t in texts.values() for c in stage_costs(t)]
        die = DIE.search(texts.get("2_3_floorplan_3d.log", ""))   # the 3D die; 2_1_floorplan.log holds the 2D one
        cut = CUT.search(texts.get("2_tritonpart.log", ""))
        secs, t_end = ends.get(d, (None, None))
        run_log = rec / "flow_run_logs" / "asap7_3D" / "ord" / "run" / f"{d}_run.log"
        window = [mib for t, mib in mem if d in starts and starts[d] <= t <= (t_end or float("inf"))]
        rows.append({
            "design": d, "rc": rcs.get(d), "wall_s": secs,
            "reached_pdn": run_log.is_file() and STOP_MARK in run_log.read_text(encoding="utf-8", errors="replace"),
            # a stage killed before GNU time's footer has no Elapsed line: rely on wall_s and machine_peak_MiB then
            "stage_s": round(sum(s for s, _ in costs)) if costs else None,
            "stage_peak_MiB": round(max(p for _, p in costs)) if costs else None,
            "machine_peak_MiB": max(window, default=None),
            "die_um": (float(die[3]) - float(die[1]), float(die[4]) - float(die[2])) if die else None,
            "cut": int(cut[1]) if cut else None, "area_ratio": (float(cut[2]), float(cut[3])) if cut else None,
            **pdn_checks(texts), "partial_logs": partial or None,
        })
    return rows


def main(run):
    rows = summarize(run)
    failed_copy = Path(run) / "record" / "record_copy_failed.txt"
    if failed_copy.is_file():   # missing logs then read as "never reached", so say so first
        print("WARNING: record copy failed; values below may be missing, not absent: "
              + failed_copy.read_text(encoding="utf-8").strip().replace("\n", "; "))
    cols = list(rows[0])
    print("| " + " | ".join(cols) + " |")
    print("|" + "---|" * len(cols))
    for r in rows:
        print("| " + " | ".join(str(r[c]) for c in cols) + " |")


if __name__ == "__main__":
    main(sys.argv[1])
