"""M2n Probe 2 DRT log parser and owner stop-rule watchdog (decision 22 in goals.md).

Watches Pin-3D's live DRT log (5_2_route.log.tmp) while detailed routing runs, logs timestamped machine
RAM samples to record/watchdog_memory.log (same epoch MiB format as memory.log), and stops only the
OpenROAD detail_route.tcl process early (never after DRT-0198 'Complete detail routing.') if:
  1. Machine RAM in use (MemTotal - MemAvailable from /proc/meminfo) passes 28 GiB (28,672 MiB), OR
  2. Projected remaining time to finish iterations 0..DRT_END_ITER exceeds the session's remaining
     budget (BUDGET_S - TAR_RESERVE_S): during pass 0 only pass 0's own projected remaining time is
     compared with the budget; future passes are priced only from pass >= 1 Completing samples
     (waiting until >= 30% on pass 1 unless active_rem_s alone exceeds the budget) combined with
     completed passes after pass 0, never before a pass's first Completing sample.
Never stops on DRC marker count. Re-reads the DRT log for DRT-0198 immediately before signaling, and
writes record/stop_reason.txt atomically only after signaling a live matching OpenROAD detail_route.tcl
process so Makefile's _run_with_tmp_log still flushes/renames 5_2_route.log.

OpenROAD log formats parsed (verified in gates/m2/m2g/runs/m2g-v1-r1/.../{5_1_grt,5_2_route}.log):
  [INFO DRT-0195] Start 0th optimization iteration.          (also "guides tiles", "stubborn tiles")
      Completing 10% with 0 violations.
      elapsed time = 00:00:34, memory = 1745.49 (MB).        (10% progress lines inside an iteration)
  [INFO DRT-0199]   Number of violations = 11224.
  [INFO DRT-0267] cpu time = 00:42:48, elapsed time = 00:11:08, memory = 3395.06 (MB), peak = 3612.91 (MB)
  [INFO DRT-0198] Complete detail routing.
  [INFO GRT-0303] Global routing runtime = 00:00:04          (initial global_route completion)
"""
import argparse
import os
import re
import signal
import time
from datetime import datetime, timezone
from pathlib import Path

DEFAULT_RAM_LIMIT_MIB = 28 * 1024   # 28 GiB = 28,672 MiB (owner decision 22)
DEFAULT_DRT_END_ITER = 4            # DETAILED_ROUTE_END_ITERATION=4 runs iterations 0..4 (5 passes, decision 22)

DRT_START = re.compile(r"^\[INFO DRT-0195\] Start (\d+)(?:st|nd|rd|th) (.+?) iteration\.$")
DRT_PCT = re.compile(r"^\s+Completing (\d+)% with (\d+) violations\.$")
DRT_PROG = re.compile(r"^\s+elapsed time = (\d+):(\d+):(\d+), memory = ([\d.]+) \(MB\)\.$")
DRT_VIOL = re.compile(r"^\[INFO DRT-0199\]\s+Number of violations = (\d+)\.$")
DRT_STAT = re.compile(
    r"^\[INFO DRT-0267\] cpu time = (\d+):(\d+):(\d+), elapsed time = (\d+):(\d+):(\d+), "
    r"memory = ([\d.]+) \(MB\), peak = ([\d.]+) \(MB\)$"
)
DRT_DONE = re.compile(r"^\[INFO DRT-0198\] Complete detail routing\.$", re.M)
INIT_GRT_CMD = re.compile(r"^global_route -congestion_report_file\b", re.M)
INIT_GRT_DONE = re.compile(r"^\[INFO GRT-0303\] Global routing runtime =", re.M)
OR_ERR_LINE = re.compile(
    r"^(?:\[ERROR [A-Z]+-\d+\]|Error:|Command terminated by signal \d+|Command exited with non-zero status \d+).*$",
    re.M,
)


def hms_to_s(h, m, s):
    return int(h) * 3600 + int(m) * 60 + int(s)


def parse_drt_log(text):
    """Parse per-iteration wall time, DRC violations, memory, peak RSS, and active completion fraction.

    Ignores pre-iteration DRT-0267 lines (guide init, track assignment, data prep) and captures the
    post-DRT-0198 total DRT-0267 summary separately so it is never confused with an iteration.
    """
    iterations = []
    cur = None
    pending_pct = None
    cur_matched_pct = None
    done = False
    total_elapsed_s = None
    total_peak_mb = None

    for raw in text.splitlines():
        line = raw.rstrip("\r\n")
        if not done:
            m = DRT_START.match(line)
            if m:
                if cur is not None:
                    iterations.append(cur)
                cur = {
                    "iter": int(m.group(1)),
                    "kind": m.group(2),
                    "elapsed_s": None,
                    "violations": None,
                    "memory_MB": None,
                    "peak_MB": None,
                    "complete": False,
                }
                pending_pct = None
                cur_matched_pct = None
                continue
            if DRT_DONE.match(line):
                if cur is not None:
                    iterations.append(cur)
                    cur = None
                done = True
                continue
            if cur is not None:
                mc = DRT_PCT.match(line)
                if mc:
                    pending_pct = int(mc.group(1))
                    continue
                mp = DRT_PROG.match(line)
                if mp:
                    cur["elapsed_s"] = hms_to_s(mp.group(1), mp.group(2), mp.group(3))
                    cur["memory_MB"] = float(mp.group(4))
                    if pending_pct is not None:
                        cur_matched_pct = pending_pct
                    continue
                mv = DRT_VIOL.match(line)
                if mv:
                    cur["violations"] = int(mv.group(1))
                    continue
                ms = DRT_STAT.match(line)
                if ms:
                    cur["elapsed_s"] = hms_to_s(ms.group(4), ms.group(5), ms.group(6))
                    cur["memory_MB"] = float(ms.group(7))
                    cur["peak_MB"] = float(ms.group(8))
                    cur["complete"] = True
                    iterations.append(cur)
                    cur = None
                    pending_pct = None
                    cur_matched_pct = None
                    continue
        else:
            ms = DRT_STAT.match(line)
            if ms and total_elapsed_s is None:
                total_elapsed_s = hms_to_s(ms.group(4), ms.group(5), ms.group(6))
                total_peak_mb = float(ms.group(8))

    in_progress_elapsed_s = 0.0
    in_progress_pct = None
    if cur is not None:
        if cur["elapsed_s"] is not None:
            in_progress_elapsed_s = float(cur["elapsed_s"])
            in_progress_pct = cur_matched_pct
        iterations.append(cur)

    return {
        "iterations": iterations,
        "in_progress_elapsed_s": in_progress_elapsed_s,
        "in_progress_pct": in_progress_pct,
        "complete": done,
        "total_elapsed_s": total_elapsed_s,
        "total_peak_MB": total_peak_mb,
    }


def read_meminfo_used_mib(meminfo_path="/proc/meminfo"):
    """Machine RAM in use in MiB = int((MemTotal - MemAvailable) / 1024), matching rs_lib.sh:21."""
    try:
        lines = Path(meminfo_path).read_text(encoding="utf-8").splitlines()
    except OSError:
        return None
    total = avail = None
    for line in lines:
        if line.startswith("MemTotal:"):
            total = int(line.split()[1])
        elif line.startswith("MemAvailable:"):
            avail = int(line.split()[1])
    if total is None or avail is None:
        return None
    return (total - avail) // 1024


def check_stop_rule(
    used_mib,
    completed_elapsed_s,
    in_progress_elapsed_s,
    rem_budget_s,
    ram_limit_mib=DEFAULT_RAM_LIMIT_MIB,
    drt_end_iter=DEFAULT_DRT_END_ITER,
    drt_complete=False,
    in_progress_pct=None,
):
    """Decision 22 stop rule. Returns (reason_code, detail, projected_remaining_s) or (None, None, proj)."""
    # Never stop after DRT-0198 ('Complete detail routing.'): detail_route.tcl is writing final outputs.
    if drt_complete:
        return None, None, None

    if used_mib is not None and used_mib > ram_limit_mib:
        detail = (
            f"machine RAM in use {used_mib} MiB > {ram_limit_mib} MiB (28 GiB) during DRT "
            f"(completed iterations: {len(completed_elapsed_s)})"
        )
        return "ram_cap", detail, None

    target_iters = drt_end_iter + 1   # -droute_end_iter N runs iterations 0..N inclusive
    remaining_iters = target_iters - len(completed_elapsed_s)
    if remaining_iters <= 0:
        return None, None, None

    # Wait for the active pass's first Completing sample; never price later passes from pass 0.
    has_progress = in_progress_pct is not None and in_progress_pct > 0 and in_progress_elapsed_s > 0
    if not has_progress:
        return None, None, None

    frac = min(in_progress_pct, 100) / 100.0
    active_est_total = in_progress_elapsed_s / frac
    active_rem_s = active_est_total - in_progress_elapsed_s

    future_iters = remaining_iters - 1
    if not completed_elapsed_s:
        # Pass 0 is the longest pass: compare only pass 0's own projected remaining time with the budget.
        proj_rem_s = active_rem_s
    elif future_iters > 0:
        post0 = completed_elapsed_s[1:]   # passes 1..k-1 only
        # Before any post-0 pass completes, wait until >=30% of pass 1 to extrapolate across future passes
        # (10-20% tile chunks are noisy), unless the active pass alone already exceeds the remaining budget.
        if not post0 and in_progress_pct < 30 and active_rem_s <= rem_budget_s:
            return None, None, None
        future_per_iter = (sum(post0) + active_est_total) / (len(post0) + 1)
        proj_rem_s = active_rem_s + future_per_iter * future_iters
    else:
        proj_rem_s = active_rem_s

    if proj_rem_s > rem_budget_s:
        scope = "pass 0 remaining" if not completed_elapsed_s else f"{remaining_iters} remaining through iter {drt_end_iter}"
        detail = (
            f"projected remaining DRT time {proj_rem_s:.0f}s "
            f"(active {in_progress_pct}% in {in_progress_elapsed_s:.0f}s, est {active_est_total:.0f}s, "
            f"{len(completed_elapsed_s)} completed iter(s), {scope}) "
            f"> remaining session budget {rem_budget_s:.0f}s"
        )
        return "projected_time", detail, proj_rem_s
    return None, None, proj_rem_s


def find_drt_pids(proc_root="/proc"):
    """PIDs of running OpenROAD processes executing detail_route.tcl (never make/tee/watchdog)."""
    pids = []
    for entry in Path(proc_root).iterdir():
        if not entry.name.isdigit():
            continue
        try:
            raw = (entry / "cmdline").read_bytes()
        except OSError:
            continue
        argv = [part.decode("utf-8", errors="replace") for part in raw.split(b"\0") if part]
        if argv and os.path.basename(argv[0]) == "openroad" and any("detail_route.tcl" in a for a in argv[1:]):
            pids.append(int(entry.name))
    return sorted(pids)


def _drt_finished_now(drt_log_dir):
    """Freshly check whether 5_2_route.log appeared or DRT-0198 was logged in 5_2_route.log.tmp."""
    if drt_log_dir is None:
        return False
    log_dir = Path(drt_log_dir)
    if (log_dir / "5_2_route.log").is_file():
        return True
    tmp_log = log_dir / "5_2_route.log.tmp"
    try:
        return DRT_DONE.search(tmp_log.read_text(encoding="utf-8", errors="replace")) is not None
    except FileNotFoundError:
        return True


def write_stop_reason(stop_file, reason_code, detail, used_mib, completed_elapsed_s, proj_rem_s, rem_budget_s):
    """Write record/stop_reason.txt atomically via .partial rename."""
    stop_path = Path(stop_file)
    partial = stop_path.with_name(stop_path.name + ".partial")
    stamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    iters_csv = ",".join(str(int(x)) for x in completed_elapsed_s) if completed_elapsed_s else "none"
    proj_str = f"{proj_rem_s:.1f}" if proj_rem_s is not None else "n/a"
    body = (
        f"reason: {reason_code}\n"
        f"timestamp_utc: {stamp}\n"
        f"detail: {detail}\n"
        f"ram_used_MiB: {used_mib if used_mib is not None else 'n/a'}\n"
        f"completed_iters: {len(completed_elapsed_s)}\n"
        f"completed_iter_elapsed_s: {iters_csv}\n"
        f"projected_remaining_s: {proj_str}\n"
        f"remaining_budget_s: {rem_budget_s:.0f}\n"
    )
    partial.write_text(body, encoding="utf-8")
    os.replace(partial, stop_path)


def stop_drt(
    stop_file,
    reason_code,
    detail,
    used_mib,
    completed_elapsed_s,
    proj_rem_s,
    rem_budget_s,
    drt_log_dir=None,
    proc_root="/proc",
    grace_s=15.0,
    kill_fn=os.kill,
    sleep_fn=time.sleep,
):
    """Re-check DRT-0198 right before signaling; write stop_reason.txt only after a signal succeeds.

    Returns True iff at least one live matching DRT process was signaled (and stop_reason.txt written).
    """
    if _drt_finished_now(drt_log_dir):
        return False
    pids = find_drt_pids(proc_root)
    signaled = []
    for pid in pids:
        try:
            kill_fn(pid, signal.SIGTERM)
            signaled.append(pid)
        except OSError:
            pass
    if not signaled:
        return False
    write_stop_reason(stop_file, reason_code, detail, used_mib, completed_elapsed_s, proj_rem_s, rem_budget_s)
    deadline = time.monotonic() + grace_s
    alive = signaled
    while alive and time.monotonic() < deadline:
        sleep_fn(1.0)
        alive = [p for p in find_drt_pids(proc_root) if p in alive]
    kill_sig = getattr(signal, "SIGKILL", signal.SIGTERM)
    for pid in alive:
        try:
            kill_fn(pid, kill_sig)
        except OSError:
            pass
    return True


def _read_stage_log(log_dir, filename):
    for cand in (Path(log_dir) / filename, Path(log_dir) / f"{filename}.tmp"):
        if cand.is_file():
            return cand.read_text(encoding="utf-8", errors="replace")
    return ""


def _last_case_rc(rc_file, case_key="tpu_asap7_3D"):
    """Return the last numeric rc written for case_key in rc.txt (ignoring non-numeric labels like status-failed)."""
    rc_path = Path(rc_file)
    if not rc_path.is_file():
        return None
    last = None
    for line in rc_path.read_text(encoding="utf-8", errors="replace").splitlines():
        name, _, code = line.partition(" ")
        if name == case_key and code.strip().isdigit():
            last = int(code.strip())
    return last


def classify_post_run_stop(drt_log_dir, rc_file, rem_budget_s, deadline_margin_s=60.0, case_key="tpu_asap7_3D"):
    """Classify a non-watchdog stop after run_case fails: session_deadline, killed, initial_grt_failed,
    post_grt_failed, pre_drt_failed, or drt_failed."""
    step_rc = _last_case_rc(rc_file, case_key)
    if step_rc in (124, 137):
        if rem_budget_s <= deadline_margin_s:
            return (
                "session_deadline",
                f"{case_key} exited {step_rc} at session budget limit (remaining budget {rem_budget_s:.0f}s)",
            )
        return (
            "killed",
            f"{case_key} exited {step_rc} with {rem_budget_s:.0f}s remaining (not session deadline)",
        )

    grt_text = _read_stage_log(drt_log_dir, "5_1_grt.log")
    drt_text = _read_stage_log(drt_log_dir, "5_2_route.log")
    if "[INFO DRT-0194]" in drt_text:
        errs = OR_ERR_LINE.findall(drt_text)
        err_msg = errs[-1] if errs else "detail_route.tcl exited nonzero after DRT-0194"
        return "drt_failed", f"DRT stage failed after DRT-0194: {err_msg}"

    pre_repair = grt_text.split("SKIP_INCREMENTAL_REPAIR", 1)[0]
    m_cmd = INIT_GRT_CMD.search(pre_repair)
    if m_cmd:
        after_grt = pre_repair[m_cmd.start():]
        m_done = INIT_GRT_DONE.search(after_grt)
        if m_done is None:
            errs = OR_ERR_LINE.findall(grt_text[m_cmd.start():])
            if errs:
                err_msg = errs[-1]
            elif "Global routing failed" in drt_text:
                err_msg = "Global routing failed (detail_route.tcl)"
            else:
                err_msg = "initial global_route exited before GRT-0303"
            return "initial_grt_failed", f"DRT never started; initial GRT failed: {err_msg}"
        # Initial global_route finished cleanly (GRT-0303); failure occurred after it (e.g. estimate_parasitics).
        post_grt = grt_text[m_cmd.start() + m_done.end():]
        errs = OR_ERR_LINE.findall(post_grt) or OR_ERR_LINE.findall(drt_text)
        err_msg = errs[-1] if errs else "stage failed after initial global_route completed"
        return "post_grt_failed", f"DRT never started; failed after initial GRT: {err_msg}"

    # Failure before initial global_route invocation (e.g. pin_access DRT-0073 or earlier placement/CTS stages).
    log_dir = Path(drt_log_dir)
    candidates = []
    if grt_text:
        candidates.append(("5_1_grt.log", grt_text))
    if drt_text:
        candidates.append(("5_2_route.log", drt_text))
    if log_dir.is_dir():
        others = sorted(
            (p for p in list(log_dir.glob("*.log")) + list(log_dir.glob("*.log.tmp"))
             if p.name not in ("5_1_grt.log", "5_1_grt.log.tmp", "5_2_route.log", "5_2_route.log.tmp")),
            key=lambda p: p.stat().st_mtime,
            reverse=True,
        )
        for p in others:
            candidates.append((p.name, p.read_text(encoding="utf-8", errors="replace")))
    for name, text in candidates:
        errs = OR_ERR_LINE.findall(text)
        if errs:
            return "pre_drt_failed", f"DRT never started ({name}): {errs[-1]}"
    return "pre_drt_failed", "DRT never started; flow failed before detail routing"


def watch(
    drt_log_dir,
    stop_file,
    t0,
    budget_s,
    tar_reserve_s,
    ram_limit_mib,
    drt_end_iter,
    interval_s,
    ram_log=None,
    sleep_fn=time.sleep,
    mem_fn=read_meminfo_used_mib,
    stop_fn=stop_drt,
    now_fn=time.time,
):
    log_dir = Path(drt_log_dir)
    final_log = log_dir / "5_2_route.log"
    tmp_log = log_dir / "5_2_route.log.tmp"
    ram_fh = open(ram_log, "a", encoding="utf-8") if ram_log is not None else None
    deadline_epoch = t0 + budget_s - tar_reserve_s
    last_prog_key = None
    prog_seen_at = None

    def sample_ram(now_epoch):
        val = mem_fn()
        if val is not None and ram_fh is not None:
            ram_fh.write(f"{int(now_epoch)} {int(val)}\n")
            ram_fh.flush()
        return val

    try:
        while True:
            if final_log.is_file():
                return 0
            now = now_fn()
            try:
                text = tmp_log.read_text(encoding="utf-8", errors="replace")
            except FileNotFoundError:
                if final_log.is_file():
                    return 0
                sample_ram(now)
                sleep_fn(interval_s)
                continue

            parsed = parse_drt_log(text)
            completed = [it["elapsed_s"] for it in parsed["iterations"] if it["complete"] and it["elapsed_s"] is not None]
            used_mib = sample_ram(now)
            # Anchor each distinct progress sample to the timestamp it was first seen so repeated polls
            # compare (prog_seen_at + projected_remaining) against the fixed session deadline without double-counting.
            if parsed["in_progress_pct"] is not None and parsed["in_progress_elapsed_s"] > 0:
                prog_key = (len(completed), parsed["in_progress_pct"], parsed["in_progress_elapsed_s"])
                if prog_key != last_prog_key:
                    last_prog_key = prog_key
                    prog_seen_at = now
            else:
                last_prog_key = None
                prog_seen_at = None

            rem_budget_for_proj = deadline_epoch - (prog_seen_at if prog_seen_at is not None else now)
            reason, detail, proj = check_stop_rule(
                used_mib=used_mib,
                completed_elapsed_s=completed,
                in_progress_elapsed_s=parsed["in_progress_elapsed_s"],
                rem_budget_s=rem_budget_for_proj,
                ram_limit_mib=ram_limit_mib,
                drt_end_iter=drt_end_iter,
                drt_complete=parsed["complete"],
                in_progress_pct=parsed["in_progress_pct"],
            )
            if reason is not None:
                rem_to_record = rem_budget_for_proj if reason == "projected_time" else (deadline_epoch - now)
                print(f"[watchdog] stopping DRT ({reason}): {detail}", flush=True)
                if stop_fn(stop_file, reason, detail, used_mib, completed, proj, rem_to_record, drt_log_dir=log_dir):
                    return 0
                print("[watchdog] no live detail_route.tcl signaled (or DRT-0198 completed); rechecking state", flush=True)
                if final_log.is_file():
                    return 0
            sleep_fn(interval_s)
    finally:
        if ram_fh is not None:
            ram_fh.close()


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--drt-log-dir", required=True)
    ap.add_argument("--stop-file", required=True)
    ap.add_argument("--ram-log", default=None)
    ap.add_argument("--t0", type=float, required=True)
    ap.add_argument("--budget", type=float, default=39600.0)
    ap.add_argument("--tar-reserve", type=float, default=1800.0)
    ap.add_argument("--ram-limit-mib", type=int, default=DEFAULT_RAM_LIMIT_MIB)
    ap.add_argument("--drt-end-iter", type=int, default=DEFAULT_DRT_END_ITER)
    ap.add_argument("--interval", type=float, default=15.0)
    ap.add_argument("--classify-stop", action="store_true")
    ap.add_argument("--rc-file")
    a = ap.parse_args(argv)
    if a.classify_stop:
        if not a.rc_file:
            ap.error("--classify-stop requires --rc-file")
        rem_budget_s = a.budget - a.tar_reserve - (time.time() - a.t0)
        reason, detail = classify_post_run_stop(a.drt_log_dir, a.rc_file, rem_budget_s)
        if reason is not None:
            post_ram = read_meminfo_used_mib()
            if post_ram is not None:
                detail = f"{detail} (post-run RAM {post_ram} MiB)"
            write_stop_reason(a.stop_file, reason, detail, None, [], None, rem_budget_s)
            print(f"[post-run] recorded stop_reason ({reason}): {detail}", flush=True)
        raise SystemExit(0)

    def _on_term(_signum, _frame):
        raise SystemExit(0)

    signal.signal(signal.SIGTERM, _on_term)
    raise SystemExit(
        watch(
            a.drt_log_dir, a.stop_file, a.t0, a.budget, a.tar_reserve,
            a.ram_limit_mib, a.drt_end_iter, a.interval, ram_log=a.ram_log,
        )
    )


if __name__ == "__main__":
    main()
