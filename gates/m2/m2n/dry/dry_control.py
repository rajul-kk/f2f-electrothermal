"""M2n dry-run control and watchdog helpers shipped beside frozen probe2/drt_watchdog.py.

Imports frozen drt_watchdog.py without modifying or copying its log-parsing or process-signaling
code and adds the behaviors needed for a two-arm full-flow dry run (1.00x then 1.10x on tpu):
  1. watch: decision-22 RAM cap (> 28 GiB) + dry-specific 21-pass DRT time projection:
       - Pass 0: compares only pass 0's own projected remaining time (as drt_watchdog.py).
       - Early passes 1..4: prices remaining early passes (to pass 4) from their samples as now,
         plus the tail (passes 5..20) estimated as 1.39x the projected total of passes 0..4
         (1.39 is the worst measured Ibex tail ratio, m2f-v1-ctl-r1: 3200 / 2308 s).
       - Tail passes 5..20: prices each future tail pass as
         max(observed mean of tail passes so far, 1.39 * measured_total(passes 0..4) / 16).
  2. verify-arm-fresh: confirms an arm that exited 0 produced fresh arm-local completion outputs
     (5_2_route.log with DRT-0198, 6_report.log, final_summary.txt, 6_final.{odb,sdc,spef}, all
     with mtime >= arm start epoch) so a stale Pin-3D scheduler status cannot spoof arm-2 ok=1.
  3. classify-stop: post-run failure classification with explicit --case-key (tpu_asap7_3D_<arm>)
     and final_failed detection when DRT-0198 completed before ord-final failed.
  4. check-arm2-budget: admits Arm 2 (1.10x) if Arm 1 completed cleanly and remaining budget >=
     1.0x Arm 1 wall time (recording estimate and margin); otherwise writes stop_reason_1p10.txt
     atomically and exits with code 10.
"""
import argparse
import math
import signal
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
# When run from the repo (tests), drt_watchdog.py lives in ../probe2/; on Kaggle it sits beside this file.
PROBE2 = HERE.parent / "probe2"
if not (HERE / "drt_watchdog.py").is_file() and PROBE2.is_dir() and str(PROBE2) not in sys.path:
    sys.path.insert(0, str(PROBE2))

import drt_watchdog as wd

SKIP_EXIT_CODE = 10
DEFAULT_ARM2_FACTOR = 1.0
DEFAULT_MIN_BUDGET_S = 600.0
EARLY_END_ITER = 4
TAIL_RATIO = 1.39   # worst measured Ibex passes 5..20 / passes 0..4 ratio (m2f-v1-ctl-r1: 3200 / 2308)


def _read_stop_reason_code(stop_file):
    path = Path(stop_file)
    if not path.is_file():
        return None
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        if line.startswith("reason:"):
            return line.partition(":")[2].strip() or "stopped"
    return "stopped"


def check_dry_stop_rule(
    used_mib,
    completed_elapsed_s,
    in_progress_elapsed_s,
    rem_budget_s,
    ram_limit_mib=wd.DEFAULT_RAM_LIMIT_MIB,
    drt_end_iter=20,
    drt_complete=False,
    in_progress_pct=None,
    sample_age_s=0.0,
):
    """Decision-22 RAM cap + dry-specific 21-pass DRT projection (early passes 0..4 + tail 5..20).

    sample_age_s ages ONLY the active pass's remaining estimate by the elapsed wall time since the
    progress sample was first seen, keeping future-pass costs whole against live rem_budget_s.
    Returns (reason_code, detail, projected_remaining_s) or (None, None, proj).
    """
    if drt_complete:
        return None, None, None

    if used_mib is not None and used_mib > ram_limit_mib:
        detail = (
            f"machine RAM in use {used_mib} MiB > {ram_limit_mib} MiB (28 GiB) during DRT "
            f"(completed iterations: {len(completed_elapsed_s)})"
        )
        return "ram_cap", detail, None

    target_iters = drt_end_iter + 1
    k = len(completed_elapsed_s)
    remaining_iters = target_iters - k
    if remaining_iters <= 0:
        return None, None, None

    has_progress = in_progress_pct is not None and in_progress_pct > 0 and in_progress_elapsed_s > 0
    if not has_progress:
        return None, None, None

    frac = min(in_progress_pct, 100) / 100.0
    active_est_total = in_progress_elapsed_s / frac
    active_rem_s = max(0.0, (active_est_total - in_progress_elapsed_s) - max(0.0, float(sample_age_s)))

    if k == 0:
        # Pass 0 is the longest pass: compare only pass 0's own projected remaining time.
        proj_rem_s = active_rem_s
        scope = "pass 0 remaining"
    elif k <= EARLY_END_ITER:
        post0_early = completed_elapsed_s[1:]
        if not post0_early and in_progress_pct < 30 and active_rem_s <= rem_budget_s:
            return None, None, None
        early_target = min(drt_end_iter, EARLY_END_ITER) + 1
        future_early_iters = max(0, early_target - k - 1)
        early_per_iter = (sum(post0_early) + active_est_total) / (len(post0_early) + 1)
        early_rem_s = active_rem_s + early_per_iter * future_early_iters
        est_p04_total = sum(completed_elapsed_s) + active_est_total + early_per_iter * future_early_iters
        tail_total_iters = max(0, drt_end_iter - EARLY_END_ITER)
        tail_est_s = (TAIL_RATIO * est_p04_total) if tail_total_iters > 0 else 0.0
        proj_rem_s = early_rem_s + tail_est_s
        scope = (
            f"passes {k}..{min(drt_end_iter, EARLY_END_ITER)} rem {early_rem_s:.0f}s + "
            f"tail({tail_total_iters} passes, {TAIL_RATIO:.2f}x est p0-4 {est_p04_total:.0f}s) {tail_est_s:.0f}s"
            if tail_total_iters > 0
            else f"{remaining_iters} remaining through iter {drt_end_iter}"
        )
    else:
        # Tail passes (5..drt_end_iter): passes 0..4 are all measured.
        p04_total = sum(completed_elapsed_s[: EARLY_END_ITER + 1])
        tail_total_iters = drt_end_iter - EARLY_END_ITER
        base_tail_per_pass = (TAIL_RATIO * p04_total) / tail_total_iters
        completed_tail = completed_elapsed_s[EARLY_END_ITER + 1 :]
        future_tail_iters = drt_end_iter - k
        if not completed_tail and in_progress_pct < 30:
            obs_tail_mean = 0.0
        else:
            obs_tail_mean = (sum(completed_tail) + active_est_total) / (len(completed_tail) + 1)
        tail_per_pass = max(obs_tail_mean, base_tail_per_pass)
        proj_rem_s = active_rem_s + tail_per_pass * future_tail_iters
        scope = (
            f"tail iter {k} rem {active_rem_s:.0f}s + {future_tail_iters} future tail passes "
            f"at {tail_per_pass:.0f}s/pass (obs_mean={obs_tail_mean:.0f}s, base={base_tail_per_pass:.0f}s)"
        )

    if proj_rem_s > rem_budget_s:
        detail = (
            f"projected remaining DRT time {proj_rem_s:.0f}s "
            f"(active {in_progress_pct}% in {in_progress_elapsed_s:.0f}s, est {active_est_total:.0f}s, "
            f"{k} completed iter(s), {scope}) "
            f"> remaining session budget {rem_budget_s:.0f}s"
        )
        return "projected_time", detail, proj_rem_s
    return None, None, proj_rem_s


def watch_dry(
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
    mem_fn=wd.read_meminfo_used_mib,
    stop_fn=wd.stop_drt,
    now_fn=time.time,
):
    """Watch loop reusing drt_watchdog's parsing/signaling with check_dry_stop_rule."""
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

            parsed = wd.parse_drt_log(text)
            completed = [it["elapsed_s"] for it in parsed["iterations"] if it["complete"] and it["elapsed_s"] is not None]
            used_mib = sample_ram(now)
            if parsed["in_progress_pct"] is not None and parsed["in_progress_elapsed_s"] > 0:
                prog_key = (len(completed), parsed["in_progress_pct"], parsed["in_progress_elapsed_s"])
                if prog_key != last_prog_key:
                    last_prog_key = prog_key
                    prog_seen_at = now
            else:
                last_prog_key = None
                prog_seen_at = None

            live_rem_budget_s = deadline_epoch - now
            sample_age_s = max(0.0, now - prog_seen_at) if prog_seen_at is not None else 0.0
            reason, detail, proj = check_dry_stop_rule(
                used_mib=used_mib,
                completed_elapsed_s=completed,
                in_progress_elapsed_s=parsed["in_progress_elapsed_s"],
                rem_budget_s=live_rem_budget_s,
                ram_limit_mib=ram_limit_mib,
                drt_end_iter=drt_end_iter,
                drt_complete=parsed["complete"],
                in_progress_pct=parsed["in_progress_pct"],
                sample_age_s=sample_age_s,
            )
            if reason is not None:
                print(f"[watchdog] stopping DRT ({reason}): {detail}", flush=True)
                if stop_fn(stop_file, reason, detail, used_mib, completed, proj, live_rem_budget_s, drt_log_dir=log_dir):
                    return 0
                print("[watchdog] no live detail_route.tcl signaled (or DRT-0198 completed); rechecking state", flush=True)
                if final_log.is_file():
                    return 0
            sleep_fn(interval_s)
    finally:
        if ram_fh is not None:
            ram_fh.close()


def verify_arm_fresh(pin3d_dir, arm_start_epoch, case="tpu"):
    """Verify an arm wrote fresh arm-local completion evidence (mtime >= arm_start_epoch and DRT-0198).

    Returns list of problem strings; empty list means fresh completion evidence is verified.
    """
    p = Path(pin3d_dir)
    rel = Path("asap7_3D") / case / "openroad"
    logs = p / "logs" / rel
    res = p / "results" / rel
    required = [
        logs / "5_2_route.log",
        logs / "6_report.log",
        logs / "final_summary.txt",
        res / "6_final.odb",
        res / "6_final.sdc",
        res / "6_final.spef",
    ]
    problems = []
    for f in required:
        if not f.is_file():
            problems.append(f"missing {f.relative_to(p).as_posix()}")
            continue
        st = f.stat()
        if st.st_size == 0:
            problems.append(f"empty {f.relative_to(p).as_posix()}")
        if st.st_mtime < float(arm_start_epoch):
            problems.append(
                f"stale {f.relative_to(p).as_posix()} (mtime {st.st_mtime:.2f} < arm_start {float(arm_start_epoch):.2f})"
            )
    route_log = logs / "5_2_route.log"
    if route_log.is_file():
        route_text = route_log.read_text(encoding="utf-8", errors="replace")
        if wd.DRT_DONE.search(route_text) is None:
            problems.append("5_2_route.log lacks DRT-0198 ('Complete detail routing.')")
    return problems


def classify_arm_stop(drt_log_dir, rc_file, rem_budget_s, case_key, deadline_margin_s=60.0):
    """Classify a non-watchdog stop for one dry-run arm (adding final_failed after DRT-0198)."""
    step_rc = wd._last_case_rc(rc_file, case_key)
    if step_rc in (124, 137):
        return wd.classify_post_run_stop(
            drt_log_dir, rc_file, rem_budget_s, deadline_margin_s=deadline_margin_s, case_key=case_key
        )
    drt_text = wd._read_stage_log(drt_log_dir, "5_2_route.log")
    if wd.DRT_DONE.search(drt_text):
        final_text = wd._read_stage_log(drt_log_dir, "6_report.log")
        errs = wd.OR_ERR_LINE.findall(final_text)
        err_msg = errs[-1] if errs else "ord-final exited nonzero after DRT-0198"
        return "final_failed", f"DRT completed (DRT-0198), but ord-final failed: {err_msg}"
    return wd.classify_post_run_stop(
        drt_log_dir, rc_file, rem_budget_s, deadline_margin_s=deadline_margin_s, case_key=case_key
    )


def check_arm2_budget(
    arm1_rc,
    arm1_stop_reason,
    arm1_wall_s,
    rem_budget_s,
    factor=DEFAULT_ARM2_FACTOR,
    min_budget_s=DEFAULT_MIN_BUDGET_S,
):
    """Admit Arm 2 (1.10x) if Arm 1 completed cleanly and rem_budget_s >= max(min_budget_s, arm1_wall_s * factor).

    Returns (should_run, reason_code, detail, required_s).
    """
    if arm1_rc != 0 or arm1_stop_reason is not None:
        why = f"arm 1 (1.00x) rc={arm1_rc}"
        if arm1_stop_reason is not None:
            why += f", stop_reason={arm1_stop_reason}"
        if arm1_stop_reason in ("projected_time", "session_deadline"):
            return (
                False,
                "skipped_budget",
                f"skipped 1.10x arm because {why} (remaining budget {rem_budget_s:.0f}s)",
                None,
            )
        return (
            False,
            "skipped_arm1_failed",
            f"skipped 1.10x arm because {why}; no complete 1.00x baseline",
            None,
        )
    required_s = max(float(min_budget_s), float(math.ceil(max(0.0, float(arm1_wall_s)) * float(factor))))
    margin_s = rem_budget_s - required_s
    if rem_budget_s < required_s:
        detail = (
            f"remaining session budget {rem_budget_s:.0f}s < estimate {required_s:.0f}s "
            f"(1.00x wall {arm1_wall_s:.0f}s * {factor:.2f}x, floor {min_budget_s:.0f}s, margin {margin_s:+.0f}s)"
        )
        return False, "skipped_budget", detail, required_s
    detail = (
        f"proceeding with 1.10x arm: remaining budget {rem_budget_s:.0f}s >= estimate {required_s:.0f}s "
        f"(1.00x wall {arm1_wall_s:.0f}s * {factor:.2f}x, margin {margin_s:+.0f}s)"
    )
    return True, None, detail, required_s


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)

    p_watch = sub.add_parser("watch")
    p_watch.add_argument("--drt-log-dir", required=True)
    p_watch.add_argument("--stop-file", required=True)
    p_watch.add_argument("--ram-log", default=None)
    p_watch.add_argument("--t0", type=float, required=True)
    p_watch.add_argument("--budget", type=float, default=39600.0)
    p_watch.add_argument("--tar-reserve", type=float, default=1800.0)
    p_watch.add_argument("--ram-limit-mib", type=int, default=wd.DEFAULT_RAM_LIMIT_MIB)
    p_watch.add_argument("--drt-end-iter", type=int, default=20)
    p_watch.add_argument("--interval", type=float, default=15.0)

    p_fresh = sub.add_parser("verify-arm-fresh")
    p_fresh.add_argument("--pin3d", required=True)
    p_fresh.add_argument("--arm-start-epoch", type=float, required=True)
    p_fresh.add_argument("--stop-file", required=True)
    p_fresh.add_argument("--t0", type=float, required=True)
    p_fresh.add_argument("--budget", type=float, default=39600.0)
    p_fresh.add_argument("--tar-reserve", type=float, default=1800.0)
    p_fresh.add_argument("--case", default="tpu")

    p_cls = sub.add_parser("classify-stop")
    p_cls.add_argument("--drt-log-dir", required=True)
    p_cls.add_argument("--rc-file", required=True)
    p_cls.add_argument("--stop-file", required=True)
    p_cls.add_argument("--case-key", required=True)
    p_cls.add_argument("--t0", type=float, required=True)
    p_cls.add_argument("--budget", type=float, default=39600.0)
    p_cls.add_argument("--tar-reserve", type=float, default=1800.0)

    p_bud = sub.add_parser("check-arm2-budget")
    p_bud.add_argument("--arm1-rc", type=int, required=True)
    p_bud.add_argument("--arm1-stop-file", required=True)
    p_bud.add_argument("--arm1-wall-s", type=float, required=True)
    p_bud.add_argument("--stop-file", required=True)
    p_bud.add_argument("--t0", type=float, required=True)
    p_bud.add_argument("--budget", type=float, default=39600.0)
    p_bud.add_argument("--tar-reserve", type=float, default=1800.0)
    p_bud.add_argument("--factor", type=float, default=DEFAULT_ARM2_FACTOR)
    p_bud.add_argument("--min-budget-s", type=float, default=DEFAULT_MIN_BUDGET_S)

    a = ap.parse_args(argv)
    if a.cmd == "watch":
        def _on_term(_signum, _frame):
            raise SystemExit(0)

        signal.signal(signal.SIGTERM, _on_term)
        raise SystemExit(
            watch_dry(
                a.drt_log_dir, a.stop_file, a.t0, a.budget, a.tar_reserve,
                a.ram_limit_mib, a.drt_end_iter, a.interval, ram_log=a.ram_log,
            )
        )

    rem_budget_s = a.budget - a.tar_reserve - (time.time() - a.t0)

    if a.cmd == "verify-arm-fresh":
        problems = verify_arm_fresh(a.pin3d, a.arm_start_epoch, case=a.case)
        if problems:
            detail = "arm exited 0 without fresh completion evidence: " + "; ".join(problems)
            wd.write_stop_reason(a.stop_file, "stale_or_incomplete_outputs", detail, None, [], None, rem_budget_s)
            print(f"[verify-arm-fresh] FAIL: {detail}", flush=True)
            raise SystemExit(4)
        print("[verify-arm-fresh] PASS: fresh DRT-0198 and final outputs verified", flush=True)
        raise SystemExit(0)

    if a.cmd == "classify-stop":
        reason, detail = classify_arm_stop(a.drt_log_dir, a.rc_file, rem_budget_s, case_key=a.case_key)
        if reason is not None:
            post_ram = wd.read_meminfo_used_mib()
            if post_ram is not None:
                detail = f"{detail} (post-run RAM {post_ram} MiB)"
            wd.write_stop_reason(a.stop_file, reason, detail, None, [], None, rem_budget_s)
            print(f"[post-run] recorded stop_reason ({reason}): {detail}", flush=True)
        raise SystemExit(0)

    arm1_stop = _read_stop_reason_code(a.arm1_stop_file)
    ok, reason, detail, req_s = check_arm2_budget(
        a.arm1_rc, arm1_stop, a.arm1_wall_s, rem_budget_s, factor=a.factor, min_budget_s=a.min_budget_s
    )
    print(f"[budget] {detail}", flush=True)
    if not ok:
        wd.write_stop_reason(a.stop_file, reason, detail, None, [], req_s, rem_budget_s)
        raise SystemExit(SKIP_EXIT_CODE)
    raise SystemExit(0)


if __name__ == "__main__":
    main()
