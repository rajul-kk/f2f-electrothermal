"""Tests for M2n Probe 2 (drt_watchdog.py, summarize.py, make_notebook.py, probe_lib.sh, and Pin-3D patches).

Run: python -B -m pytest gates/m2/m2n/probe2
"""
import importlib.util
import json
import re
import shutil
import signal
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
M2G = ROOT / "gates" / "m2" / "m2g" / "runs" / "m2g-v1-r1"
PIN3D = Path("D:/Work/open3d-thermal-ext/pin3d")


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


wd = _load("probe2_watchdog", HERE / "drt_watchdog.py")
sm = _load("probe2_summarize", HERE / "summarize.py")
mn2 = _load("probe2_make_notebook", HERE / "make_notebook.py")


SAMPLE_DRT_LOG = """\
[INFO DRT-0179] Init gr pin query.
[INFO DRT-0267] cpu time = 00:00:01, elapsed time = 00:00:00, memory = 783.61 (MB), peak = 783.36 (MB)
[INFO DRT-0181] Start track assignment.
[INFO DRT-0267] cpu time = 00:00:17, elapsed time = 00:00:09, memory = 1163.14 (MB), peak = 1162.91 (MB)
[INFO DRT-0187] Start routing data preparation.
[INFO DRT-0267] cpu time = 00:00:00, elapsed time = 00:00:00, memory = 1163.20 (MB), peak = 1162.91 (MB)
[INFO DRT-0194] Start detail routing.
[INFO DRT-0195] Start 0th optimization iteration.
    Completing 10% with 0 violations.
    elapsed time = 00:00:34, memory = 1745.49 (MB).
    Completing 100% with 9365 violations.
    elapsed time = 00:11:06, memory = 3122.50 (MB).
[INFO DRT-0199]   Number of violations = 11224.
[INFO DRT-0267] cpu time = 00:42:48, elapsed time = 00:11:08, memory = 3395.06 (MB), peak = 3612.91 (MB)
[INFO DRT-0195] Start 1st guides tiles iteration.
    Completing 50% with 4000 violations.
    elapsed time = 00:04:00, memory = 3800.00 (MB).
[INFO DRT-0199]   Number of violations = 2481.
[INFO DRT-0267] cpu time = 00:34:27, elapsed time = 00:08:56, memory = 3582.62 (MB), peak = 4211.93 (MB)
[INFO DRT-0198] Complete detail routing.
[INFO DRT-0267] cpu time = 01:17:15, elapsed time = 00:20:04, memory = 3582.62 (MB), peak = 4211.93 (MB)
Elapsed: 20:10.00  CPU: user 4600.00 sys 50.00 (380%)  Peak: 4313000 KB
"""


def test_parse_drt_log_ignores_pre_and_post_summaries_and_handles_all_kinds():
    parsed = wd.parse_drt_log(SAMPLE_DRT_LOG)
    assert parsed["complete"] is True
    assert parsed["total_elapsed_s"] == 1204
    assert parsed["total_peak_MB"] == pytest.approx(4211.93)
    assert parsed["in_progress_elapsed_s"] == 0.0 and parsed["in_progress_pct"] is None
    iters = parsed["iterations"]
    assert len(iters) == 2
    assert iters[0] == {
        "iter": 0, "kind": "optimization", "elapsed_s": 668,
        "violations": 11224, "memory_MB": 3395.06, "peak_MB": 3612.91, "complete": True,
    }
    assert iters[1] == {
        "iter": 1, "kind": "guides tiles", "elapsed_s": 536,
        "violations": 2481, "memory_MB": 3582.62, "peak_MB": 4211.93, "complete": True,
    }


def test_parse_drt_log_tracks_interrupted_iteration_and_fraction():
    partial_log = (
        "[INFO DRT-0195] Start 0th optimization iteration.\n"
        "[INFO DRT-0199]   Number of violations = 5000.\n"
        "[INFO DRT-0267] cpu time = 00:40:00, elapsed time = 00:10:00, memory = 3000.00 (MB), peak = 3500.00 (MB)\n"
        "[INFO DRT-0195] Start 1st stubborn tiles iteration.\n"
        "    Completing 30% with 4900 violations.\n"
        "    elapsed time = 00:03:20, memory = 4100.50 (MB).\n"
    )
    parsed = wd.parse_drt_log(partial_log)
    assert parsed["complete"] is False
    assert parsed["in_progress_elapsed_s"] == 200.0 and parsed["in_progress_pct"] == 30
    assert len(parsed["iterations"]) == 2
    assert parsed["iterations"][0]["complete"] is True
    assert parsed["iterations"][1]["complete"] is False
    assert parsed["iterations"][1]["elapsed_s"] == 200
    assert parsed["iterations"][1]["memory_MB"] == 4100.50
    assert parsed["iterations"][1]["violations"] is None


def test_stop_rule_ram_cap_and_never_after_drt_complete():
    # Exactly 28 GiB (28672 MiB) has not passed 28 GiB; 28673 MiB triggers ram_cap even with 0 completed iters.
    assert wd.check_stop_rule(28672, [], 0.0, 30000.0)[0] is None
    reason, detail, proj = wd.check_stop_rule(28673, [], 0.0, 30000.0)
    assert reason == "ram_cap" and "28673 MiB > 28672 MiB" in detail and proj is None

    # After DRT-0198 ('Complete detail routing.'), NEVER stop even if RAM > 28 GiB while outputs write.
    assert wd.check_stop_rule(30000, [668, 536], 0.0, 10.0, drt_complete=True) == (None, None, None)


def test_stop_rule_projected_time_never_from_pass0_alone_and_handles_ibex_numbers():
    # Before the active pass prints its first Completing sample, never fire time stop (pass 0 or pass 1 start).
    assert wd.check_stop_rule(12000, [], 0.0, 10000.0, in_progress_pct=None)[0] is None
    assert wd.check_stop_rule(12000, [668], 0.0, 3000.0, in_progress_pct=None)[0] is None

    # Pass 0 compares ONLY pass 0's own projected remaining time (never prices passes 1-5):
    # 30% after 2250 s -> pass 0 remaining is 5250 s <= 36000 s -> must NOT stop.
    reason, _, proj = wd.check_stop_rule(12000, [], 2250.0, 36000.0, in_progress_pct=30)
    assert reason is None and proj == pytest.approx(5250.0)
    # Pass 0 alone exceeding budget (30% after 12000 s -> 28000 s remaining > 25000 s) DOES stop.
    reason, detail, proj = wd.check_stop_rule(12000, [], 12000.0, 25000.0, in_progress_pct=30)
    assert reason == "projected_time" and proj == pytest.approx(28000.0) and "pass 0 remaining" in detail

    # Pass 1 with Ibex's actual numbers (pass 0 = 668 s; pass 1 at 10% = 41 s, 20% = 122 s, 50% = 271 s)
    # and 3000 s left at pass-1 start MUST NOT stop (actual passes 1-5 took 1527 s total).
    assert wd.check_stop_rule(12000, [668], 41.0, 3000.0 - 41.0, in_progress_pct=10)[0] is None
    assert wd.check_stop_rule(12000, [668], 122.0, 3000.0 - 122.0, in_progress_pct=20)[0] is None
    assert wd.check_stop_rule(12000, [668], 271.0, 3000.0 - 271.0, in_progress_pct=50)[0] is None

    # Pass 2 combines completed post-0 passes [536] with active estimate (50% in 250 s -> est 500 s -> avg 518 s).
    # Five passes (end iteration 4): after pass 2, two more remain.
    reason, _, proj = wd.check_stop_rule(12000, [9999, 536], 250.0, 1200.0, in_progress_pct=50)
    assert reason == "projected_time" and proj == pytest.approx(250.0 + 2 * 518.0)   # pass 0 (9999) ignored!

    # Last iteration (iter 4) running slower than mean (50% in 1200 s): remaining stays 1200 s (does NOT drop to 0).
    reason, _, proj = wd.check_stop_rule(12000, [1000] * 4, 1200.0, 900.0, in_progress_pct=50)
    assert reason == "projected_time" and proj == pytest.approx(1200.0)


@pytest.mark.skipif(not (M2G / "record" / "rc.txt").is_file(), reason="M2g run record not downloaded")
def test_real_ibex_drt_log_with_3000s_at_pass1_start_never_stops():
    """Replay every Completing progress point in real Ibex 5_2_route.log passes 1..5 with 3000 s left at pass-1 start."""
    lines = (M2G / "record" / "flow_logs" / "asap7_3D" / "ibex" / "openroad" / "5_2_route.log").read_text(
        encoding="utf-8"
    ).splitlines()
    pass1_idx = next(i for i, l in enumerate(lines) if l == "[INFO DRT-0195] Start 1st optimization iteration.")
    pass6_idx = next(i for i, l in enumerate(lines) if l == "[INFO DRT-0195] Start 6th optimization iteration.")
    elapsed_since_pass1 = 0
    for idx in range(pass1_idx, pass6_idx):
        parsed = wd.parse_drt_log("\n".join(lines[: idx + 1]))
        completed = [it["elapsed_s"] for it in parsed["iterations"] if it["complete"] and it["elapsed_s"] is not None]
        elapsed_since_pass1 = sum(completed[1:]) + parsed["in_progress_elapsed_s"]
        rem = 3000.0 - elapsed_since_pass1
        reason, _, _ = wd.check_stop_rule(
            used_mib=12000,
            completed_elapsed_s=completed,
            in_progress_elapsed_s=parsed["in_progress_elapsed_s"],
            rem_budget_s=rem,
            in_progress_pct=parsed["in_progress_pct"],
        )
        assert reason is None, f"stopped falsely at line {idx + 1}: {lines[idx]!r} (rem={rem})"


def test_stop_drt_writes_stop_reason_only_after_signal_succeeds(tmp_path):
    proc = tmp_path / "proc"
    (proc / "101").mkdir(parents=True)
    (proc / "101" / "cmdline").write_bytes(b"/tmp/rs/orfs/bin/openroad\0-no_init\0scripts_openroad/detail_route.tcl\0")
    (proc / "102").mkdir(parents=True)
    (proc / "102" / "cmdline").write_bytes(b"/tmp/rs/orfs/bin/openroad\0-no_init\0scripts_openroad/global_route.tcl\0")
    (proc / "103").mkdir(parents=True)
    (proc / "103" / "cmdline").write_bytes(b"/usr/bin/make\0ord-route\0")
    assert wd.find_drt_pids(proc) == [101]

    stop_file = tmp_path / "stop_reason.txt"

    def failing_kill(_pid, _sig):
        raise ProcessLookupError("already gone")

    assert wd.stop_drt(
        stop_file, "ram_cap", "machine RAM in use 29000 MiB > 28672 MiB",
        29000, [1200], None, 25000.0,
        proc_root=proc, grace_s=1.0, kill_fn=failing_kill, sleep_fn=lambda _: None,
    ) is False
    assert not stop_file.exists()

    killed = []

    def ok_kill(pid, sig):
        killed.append((pid, sig))
        if sig == signal.SIGTERM:
            shutil.rmtree(proc / str(pid))

    # If DRT-0198 appeared in 5_2_route.log.tmp before signaling, stop_drt must NOT signal or write stop_reason.txt.
    log_dir = tmp_path / "drt_logs"
    log_dir.mkdir()
    (log_dir / "5_2_route.log.tmp").write_text("[INFO DRT-0198] Complete detail routing.\n")
    assert wd.stop_drt(
        stop_file, "ram_cap", "machine RAM in use 29000 MiB > 28672 MiB",
        29000, [1200], None, 25000.0,
        drt_log_dir=log_dir, proc_root=proc, grace_s=2.0, kill_fn=ok_kill, sleep_fn=lambda _: None,
    ) is False
    assert killed == [] and not stop_file.exists()

    # Without DRT-0198, stop_drt signals live openroad and writes stop_reason.txt atomically.
    (log_dir / "5_2_route.log.tmp").write_text("[INFO DRT-0195] Start 0th optimization iteration.\n")
    assert wd.stop_drt(
        stop_file, "ram_cap", "machine RAM in use 29000 MiB > 28672 MiB",
        29000, [1200, 1100], None, 25000.0,
        drt_log_dir=log_dir, proc_root=proc, grace_s=2.0, kill_fn=ok_kill, sleep_fn=lambda _: None,
    ) is True
    assert killed == [(101, signal.SIGTERM)]
    text = stop_file.read_text(encoding="utf-8")
    assert "reason: ram_cap\n" in text and "ram_used_MiB: 29000\n" in text
    assert not (tmp_path / "stop_reason.txt.partial").exists()


def test_watch_handles_tmp_rename_race_rechecks_and_logs_timestamped_ram(tmp_path):
    # Case 1: tmp log disappears between loop start and read (renamed to final log) -> logs timestamped RAM and exits 0.
    d1 = tmp_path / "race"
    d1.mkdir()
    final_log = d1 / "5_2_route.log"
    stop_file = tmp_path / "stop1.txt"
    ram_log = tmp_path / "wmem1.log"
    samples = iter([18500, 24300])

    def sleep_then_rename(_):
        final_log.write_text("[INFO DRT-0198] Complete detail routing.\n")

    assert wd.watch(d1, stop_file, 0.0, 39600.0, 1800.0, 28672, 5, 1.0, ram_log=ram_log,
                    sleep_fn=sleep_then_rename, mem_fn=lambda: next(samples), now_fn=lambda: 100.0) == 0
    assert not stop_file.exists() and ram_log.read_text(encoding="utf-8").strip() == "100 18500"

    # Case 2: stop_fn returns False (no live pid) -> watch rechecks instead of quitting and logs timestamped samples.
    d2 = tmp_path / "retry"
    d2.mkdir()
    (d2 / "5_2_route.log.tmp").write_text("[INFO DRT-0195] Start 0th optimization iteration.\n")
    ram_log2 = tmp_path / "wmem2.log"
    attempts = {"n": 0}
    mems = iter([29100, 28900])
    times = iter([100.0, 115.0])

    def stop_fails_once(*_args, **_kwargs):
        attempts["n"] += 1
        if attempts["n"] == 1:
            return False
        (d2 / "5_2_route.log.tmp").rename(d2 / "5_2_route.log")
        return False

    assert wd.watch(d2, tmp_path / "stop2.txt", 0.0, 39600.0, 1800.0, 28672, 5, 1.0, ram_log=ram_log2,
                    sleep_fn=lambda _: None, mem_fn=lambda: next(mems), stop_fn=stop_fails_once,
                    now_fn=lambda: next(times)) == 0
    assert attempts["n"] == 2 and ram_log2.read_text(encoding="utf-8").splitlines() == ["100 29100", "115 28900"]


def test_watch_anchors_progress_sample_timestamp_without_double_counting(tmp_path):
    """Same Completing 50% sample re-polled 4 times later must NOT trigger a stop (1000+1000 <= 2050);
    only when a new slower sample arrives pushing (seen_at + projected_remaining) > deadline does it stop."""
    d = tmp_path / "drt"
    d.mkdir()
    tmp_log = d / "5_2_route.log.tmp"
    tmp_log.write_text(
        "[INFO DRT-0195] Start 0th optimization iteration.\n"
        "    Completing 50% with 100 violations.\n"
        "    elapsed time = 00:16:40, memory = 3000.00 (MB).\n"   # 1000 s -> 1000 s remaining
    )
    # Fixed deadline = t0 + budget - tar_reserve = 0 + 3850 - 1800 = 2050.
    # At t=1000 (1050 s left), 1000+1000=2000 <= 2050. At t=1015..1060 (4 polls later, 990 s left),
    # same sample stays anchored at t=1000 -> MUST NOT stop. At t=1075, new slower 60% sample (1400 s elapsed ->
    # 933.3 s remaining -> 1075 + 933.3 = 2008.3 <= 2050) still fits; at t=1150, 70% in 2200 s (942.9 s rem ->
    # 1150 + 942.9 = 2092.9 > 2050) triggers projected_time stop!
    poll_times = iter([1000.0, 1015.0, 1030.0, 1045.0, 1060.0, 1075.0, 1150.0])
    stops = []
    poll = {"n": 0}

    def on_sleep(_):
        poll["n"] += 1
        if poll["n"] == 5:
            tmp_log.write_text(
                tmp_log.read_text()
                + "    Completing 60% with 90 violations.\n"
                + "    elapsed time = 00:23:20, memory = 3000.00 (MB).\n"   # 1400 s -> 933.3 s rem
            )
        elif poll["n"] == 6:
            tmp_log.write_text(
                tmp_log.read_text()
                + "    Completing 70% with 80 violations.\n"
                + "    elapsed time = 00:36:40, memory = 3000.00 (MB).\n"   # 2200 s -> 942.9 s rem
            )

    def fake_stop(_sf, reason, _detail, _mib, _comp, _proj, _rem, **_kw):
        stops.append((poll["n"], reason))
        return True

    assert wd.watch(d, tmp_path / "stop.txt", 0.0, 3850.0, 1800.0, 28672, 5, 1.0,
                    sleep_fn=on_sleep, mem_fn=lambda: 12000, stop_fn=fake_stop, now_fn=lambda: next(poll_times)) == 0
    assert stops == [(6, "projected_time")]


def test_classify_post_run_stop_all_failure_modes(tmp_path):
    logs = tmp_path / "logs"
    logs.mkdir()
    rc_file = tmp_path / "rc.txt"

    # rc 137 with plenty of time remaining -> killed (not session_deadline).
    rc_file.write_text("add_layers 0\ntpu_asap7_3D 137\n")
    reason, detail = wd.classify_post_run_stop(logs, rc_file, rem_budget_s=20000.0)
    assert reason == "killed" and "137" in detail

    # rc 137 with budget exhausted -> session_deadline.
    reason, detail = wd.classify_post_run_stop(logs, rc_file, rem_budget_s=10.0)
    assert reason == "session_deadline" and "137" in detail

    # Pin access DRT-0073 BEFORE initial global_route invocation -> pre_drt_failed (NOT initial_grt_failed).
    rc_file.write_text("add_layers 0\ntpu_asap7_3D 0\ntpu_asap7_3D status-failed\n")
    (logs / "5_1_grt.log").write_text(
        "[INFO DRT-0165] Start pin access.\n"
        "[ERROR DRT-0073] No access point for u0/B (AND2x1_ASAP7_75t_R_upper).\n"
        "Error: global_route.tcl, 273 DRT-0073\n"
    )
    reason, detail = wd.classify_post_run_stop(logs, rc_file, rem_budget_s=25000.0)
    assert reason == "pre_drt_failed" and "DRT-0073" in detail

    # Error AFTER logged initial global_route invocation without GRT-0303 -> initial_grt_failed.
    (logs / "5_1_grt.log").write_text(
        "[INFO DRT-0166] Complete pin access.\n"
        "global_route -congestion_report_file ./reports/asap7_3D/tpu/openroad/congestion.rpt -verbose\n"
        "[ERROR GRT-0116] Global routing finished with congestion. Check the congestion regions in the DRC Viewer.\n"
    )
    (logs / "5_2_route.log").write_text("Error: detail_route.tcl, 54 Global routing failed\n")
    reason, detail = wd.classify_post_run_stop(logs, rc_file, rem_budget_s=25000.0)
    assert reason == "initial_grt_failed" and "GRT-0116" in detail

    # Error AFTER initial global_route succeeded (GRT-0303 present, e.g. estimate_parasitics) -> post_grt_failed.
    (logs / "5_2_route.log").unlink()
    (logs / "5_1_grt.log").write_text(
        "global_route -congestion_report_file ./reports/asap7_3D/tpu/openroad/congestion.rpt -verbose\n"
        "[INFO GRT-0014] Routed nets: 22239\n"
        "[INFO GRT-0303] Global routing runtime = 00:00:04\n"
        "[ERROR RSZ-0001] estimate_parasitics failed\n"
    )
    reason, detail = wd.classify_post_run_stop(logs, rc_file, rem_budget_s=25000.0)
    assert reason == "post_grt_failed" and "RSZ-0001" in detail

    # Flow fails AFTER DRT-0194 (e.g. DRT-0198 then 'Design has unrouted nets.') -> drt_failed with error line.
    (logs / "5_2_route.log").write_text(
        "[INFO DRT-0194] Start detail routing.\n"
        "[INFO DRT-0198] Complete detail routing.\n"
        "Error: detail_route.tcl, 105 Design has unrouted nets.\n"
    )
    reason, detail = wd.classify_post_run_stop(logs, rc_file, rem_budget_s=25000.0)
    assert reason == "drt_failed" and "Design has unrouted nets." in detail

    # GNU time signal termination during initial global_route (no GRT-0303) -> initial_grt_failed with signal line.
    (logs / "5_2_route.log").unlink()
    (logs / "5_1_grt.log").write_text(
        "global_route -congestion_report_file ./reports/asap7_3D/tpu/openroad/congestion.rpt -verbose\n"
        "Command terminated by signal 11\n"
        "Elapsed: 0:12.00  CPU: x  Peak: 900000 KB\n"
    )
    reason, detail = wd.classify_post_run_stop(logs, rc_file, rem_budget_s=25000.0)
    assert reason == "initial_grt_failed" and "Command terminated by signal 11" in detail

    # GNU time signal termination during DRT (after DRT-0194) -> drt_failed preserves signal line.
    (logs / "5_2_route.log").write_text(
        "[INFO DRT-0194] Start detail routing.\n"
        "Command terminated by signal 11\n"
        "Elapsed: 10:00.00  CPU: x  Peak: 5000000 KB\n"
    )
    reason, detail = wd.classify_post_run_stop(logs, rc_file, rem_budget_s=25000.0)
    assert reason == "drt_failed" and "Command terminated by signal 11" in detail


def test_parse_grt_log_overflow_congestion_and_drt0073():
    grt_log = """\
#stdCellPinNoAp        = 2
#macroNoAp             = 0
[ERROR DRT-0073] No access point for u0/B (AND2x1_ASAP7_75t_R_upper).
[ERROR DRT-0073] No access point for u1/A (INVx1_ASAP7_75t_R_upper).
[INFO GRT-0096] Final congestion report:
Layer         Resource        Demand        Usage (%)    Max H / Max V / Total Overflow
---------------------------------------------------------------------------------------
M2               68069         23444           34.44%             0 /  0 /  0
M3               89064         27538           30.92%             2 /  1 /  5
---------------------------------------------------------------------------------------
Total           943674        150761           15.98%             2 /  1 /  5
[WARNING GRT-0115] Global routing finished with congestion. Check the congestion regions in the DRC Viewer.
"""
    g = sm.parse_grt_log(grt_log)
    assert g["total"]["usage_pct"] == pytest.approx(15.98)
    assert g["total"]["max_h"] == 2 and g["total"]["max_v"] == 1 and g["total"]["total_overflow"] == 5
    assert g["overflow_layers"] == {"M3": 5}
    assert g["congestion_warnings"] == 1 and g["congestion_errors"] == 0
    assert g["stdcell_pin_no_ap"] == 2 and g["macro_pin_no_ap"] == 0
    assert g["drt_0073_count"] == 2 and g["has_drt_0073"] is True


def test_summarize_killed_renamed_drt_and_watchdog_peak_only_from_in_run_file(tmp_path):
    """A watchdog-killed DRT gets renamed to 5_2_route.log with a time footer: it must still read interrupted,
    drt_complete=False, and machine_sampled_peak_MiB combines memory.log with watchdog_peak_mib.txt (NOT post-run
    RAM in stop_reason.txt)."""
    rec = tmp_path / "record"
    logs = rec / "flow_logs" / "asap7_3D" / "tpu" / "openroad"
    logs.mkdir(parents=True)
    (logs / "2_3_floorplan_3d.log").write_text(
        "[INFO IFP-0100] Die BBox:  (  0.000  0.000 ) ( 65.860 65.860 ) um\n"
        "Elapsed: 0:08.00  CPU: x  Peak: 350000 KB\n"
    )
    (logs / "2_tritonpart.log").write_text(
        "INFO x: FINAL mode=UB_SWEEP best_tag=ub6 cut=521 feasible=1 area_ratio={0.47 0.53} -> p\n"
        "Elapsed: 2:04.00  CPU: x  Peak: 626152 KB\n"
    )
    (logs / "2_6_floorplan_pdn_bottom.log").write_text(
        "PROBE1 counts bottom std=20914 macro=0 covers=0 cross_tier_nets=292\n"
        "PROBE1 macro_pg bottom pins=0 no_net=0 wrong_net=0 no_via=0 \n"
        "PROBE1 pg_check bottom BOT_VDD PASS (-floorplanning)\n"
        "PROBE1 pg_check bottom BOT_VSS PASS (-floorplanning)\n"
        "Elapsed: 0:10.00  CPU: x  Peak: 512000 KB\n"
    )
    (logs / "2_6_floorplan_pdn_upper.log").write_text(
        "PROBE1 counts upper std=18956 macro=0 covers=0 cross_tier_nets=292\n"
        "PROBE1 macro_pg upper pins=0 no_net=0 wrong_net=0 no_via=0 \n"
        "PROBE1 pg_check upper TOP_VDD PASS (-floorplanning)\n"
        "PROBE1 pg_check upper TOP_VSS PASS (-floorplanning)\n"
        "Elapsed: 0:12.00  CPU: x  Peak: 524288 KB\n"
    )
    (logs / "3_place_upper.log").write_text("Elapsed: 1:30.00  CPU: x  Peak: 1048576 KB\n")
    (logs / "3_place_bottom.log").write_text("Elapsed: 1:20.00  CPU: x  Peak: 900000 KB\n")
    (logs / "4_0_cts.log").write_text("Elapsed: 8:00.00  CPU: x  Peak: 819200 KB\n")
    (logs / "4_1_cts_post.log").write_text("Elapsed: 1:00.00  CPU: x  Peak: 700000 KB\n")
    (logs / "5_1_grt.log").write_text(
        "#stdCellPinNoAp        = 0\n"
        "[INFO GRT-0096] Final congestion report:\n"
        "Total           1200000        240000           20.00%             0 /  0 /  0\n"
        "Elapsed: 25:00.00  CPU: x  Peak: 1536000 KB\n"
    )
    (logs / "5_2_route.log").write_text(
        "[INFO DRT-0195] Start 0th optimization iteration.\n"
        "[INFO DRT-0199]   Number of violations = 18000.\n"
        "[INFO DRT-0267] cpu time = 01:00:00, elapsed time = 00:20:00, memory = 6000.00 (MB), peak = 6500.00 (MB)\n"
        "[INFO DRT-0195] Start 1st optimization iteration.\n"
        "    Completing 20% with 18000 violations.\n"
        "    elapsed time = 00:05:00, memory = 7000.00 (MB).\n"
        "Elapsed: 25:02.00  CPU: user 5000.00 sys 50.00 (330%)  Peak: 7340032 KB\n"
    )
    run_logs = rec / "flow_run_logs" / "asap7_3D" / "ord" / "run"
    run_logs.mkdir(parents=True)
    (run_logs / "tpu_run.log").write_text("[run] make ord-route\n")
    (rec / "steps.log").write_text(
        "[2026-12-03T00:00:00Z] start tpu_asap7_3D (at most 37000s)\n"
        "[2026-12-03T01:00:00Z] end tpu_asap7_3D rc=0 after 3600s\n"
    )
    (rec / "rc.txt").write_text("add_layers 0\ntpu_asap7_3D 0\ntpu_asap7_3D status-failed\n")
    t0 = 1796256000
    (rec / "memory.log").write_text(f"{t0 + 60} 12000\n{t0 + 1800} 27500\n")
    # In-window watchdog sample (29100) enters peak; post-case sample (t0 + 3605, after end at t0 + 3600) is excluded.
    (rec / "watchdog_memory.log").write_text(f"{t0 + 1805} 29100\n{t0 + 3605} 30500\n")
    # Even if stop_reason.txt has a bogus/post-run ram_used_MiB, only in-window memory logs enter the peak.
    (rec / "stop_reason.txt").write_text(
        "reason: ram_cap\ndetail: machine RAM in use 29100 MiB > 28672 MiB\nram_used_MiB: 99999\n"
    )

    out = sm.summarize(tmp_path)
    s = out["summary"]
    assert s["rc"] == 3 and s["wall_s"] == 3600 and s["reached_route"] is False and s["drt_complete"] is False
    assert s["stop_reason"] == "ram_cap" and s["machine_sampled_peak_MiB"] == 29100
    assert s["placement_s"] == 170 and s["placement_peak_MiB"] == 1024
    assert s["cts_s"] == 540 and s["cts_peak_MiB"] == 800
    assert s["grt_s"] == 1500 and s["grt_peak_MiB"] == 1500
    assert s["grt_overflow_H_V_tot"] == "0/0/0" and s["drt_0073"] == 0
    assert s["drt_iters_done"] == 1 and s["drt_last_markers"] == 18000 and s["drt_log_peak_MB"] == 6500.0
    assert s["partial_logs"] is None and out["missing_record_files"] == []
    drt_stage = next(r for r in out["stages"] if r["stage"] == "5_2_route.log")
    assert drt_stage["status"] == "interrupted" and drt_stage["elapsed_s"] == 1502.0
    assert len(out["drt_iterations"]) == 2
    assert out["drt_iterations"][0]["complete"] is True and out["drt_iterations"][1]["complete"] is False


def test_summarize_handles_missing_early_failure_record_files(tmp_path, capsys):
    (tmp_path / "record").mkdir()
    out = sm.summarize(tmp_path)
    assert out["missing_record_files"] == ["steps.log", "rc.txt", "memory.log"]
    assert out["summary"]["rc"] is None and out["summary"]["machine_sampled_peak_MiB"] is None
    sm.main(tmp_path)
    captured = capsys.readouterr().out
    assert "WARNING: missing record file(s): steps.log, rc.txt, memory.log" in captured


def test_make_notebook_builds_m2n_probe2_kernel(tmp_path):
    mn2.main([str(tmp_path), "m2n-probe2-v1-r1"])
    kdir = tmp_path / "open3d-m2n-probe2-v1-r1"
    meta = json.loads((kdir / "kernel-metadata.json").read_text(encoding="utf-8"))
    launch = json.loads((kdir / "launch.json").read_text(encoding="utf-8"))
    assert meta["id"] == "rajulkabir/open3d-m2n-probe2-v1-r1"
    assert set(launch["sha256"]) == {
        "run_probe2.sh", "rs_lib.sh", "add_layers.py", "probe_lib.sh", "drt_watchdog.py"
    }
    assert launch["env"] == {"G1_RUN_ID": "m2n-probe2-v1-r1"}
    mn1 = _load("probe1_make_notebook", HERE.parent / "probe1" / "make_notebook.py")
    mn1.main([str(tmp_path), "m2n-probe1-v1-r9"])
    p1_launch = json.loads((tmp_path / "open3d-m2n-probe1-v1-r9" / "launch.json").read_text(encoding="utf-8"))
    assert set(p1_launch["sha256"]) == {"run_probe1.sh", "rs_lib.sh", "add_layers.py"}
    assert p1_launch["sha256"]["run_probe1.sh"] == "5c4b0dd9297eb05dc2ca8381f2a1ab7ad30fa3a3bf4be8739b59149464b99b43"


def test_tier_helper_uses_master_suffix_only():
    script = (HERE / "probe_lib.sh").read_text(encoding="utf-8")
    m = re.search(r"proc probe_tier_of_inst \{inst\} \{.*?\n\}", script, re.S)
    assert m is not None
    code = "\n".join(line for line in m.group(0).splitlines() if not line.lstrip().startswith("#"))
    assert "getMaster" in code
    assert "getName]" in code
    assert "[$inst getName]" not in code
    tcl_body = "\n".join(
        line for line in script.split('cat > "$PROBE1_PDN_TCL"')[1].splitlines()
        if not line.lstrip().startswith("#")
    )
    assert "pin3d_pdn_macro_tier_of_inst" not in tcl_body


def test_probe_lib_installs_trap_before_lscpu_and_fails_on_seal_error():
    lib = (HERE / "probe_lib.sh").read_text(encoding="utf-8")
    setup = lib.split("probe_setup_common() {", 1)[1]
    assert setup.index("trap 'finish_probe $?' EXIT") < setup.index("lscpu")
    assert "session_start" not in setup
    finish = lib.split("finish_probe() {", 1)[1].split("\n}\n", 1)[0]
    assert "(( rc == 0 )) && rc=1" in finish


@pytest.mark.skipif(not PIN3D.is_dir(), reason="local Pin-3D tree not present")
def test_dry_patches_match_once_on_pinned_pin3d():
    """Every patch_once target in probe_lib.sh and run_probe2.sh must match exactly once in Pin-3D."""
    checks = [
        (
            "Makefile",
            '\t$(call _run_with_tmp_log,$(LOG_DIR)/2_tritonpart.log,$(OPENROAD_CMD) $(OPENROAD_SCRIPTS_DIR)/tier_partition.tcl)',
        ),
        ("scripts_openroad/pdn_only_upper.tcl", '  puts "upper PDN failed: $error_message"'),
        ("scripts_openroad/pdn_only_upper.tcl", r'handoff_write_stage_outputs $stage_paths \ '),
        ("scripts_openroad/pdn_only_bottom.tcl", '  puts "bottom PDN failed: $error_message"'),
        ("scripts_openroad/pdn_only_bottom.tcl", r'handoff_write_stage_outputs $stage_paths \ '),
        ("test/openroad/ORD_3D_NEW_FLOW.sh", "  run_make ord-route"),
        ("designs/asap7_3D/tpu/config.mk", "export DETAILED_ROUTE_END_ITERATION = 20"),
        (
            "scripts_openroad/global_route.tcl",
            "  log_cmd global_route -end_incremental -congestion_report_file [file join $::env(REPORTS_DIR) $report_name]",
        ),
    ]
    for rel, target in checks:
        target = target.rstrip(" ")
        lines = (PIN3D / rel).read_text(encoding="utf-8").splitlines()
        hits = [i + 1 for i, line in enumerate(lines) if line == target]
        assert len(hits) == 1, f"{rel}: expected 1 exact match for {target!r}, got {hits}"


@pytest.mark.skipif(not (M2G / "record" / "rc.txt").is_file(), reason="M2g run record not downloaded")
def test_real_m2g_record_parses_stages_grt_and_drt():
    out = sm.summarize(M2G, design="ibex")
    s = out["summary"]
    assert s["rc"] == 0 and s["wall_s"] == 7442 and s["stop_reason"] == "none" and s["drt_complete"] is True
    assert s["placement_s"] == 387 and s["cts_s"] == 456 and s["grt_s"] == 1142 and s["drt_s"] == 4241
    assert s["grt_overflow_H_V_tot"] == "0/0/0" and s["drt_0073"] == 0
    assert s["drt_iters_done"] == 21   # -droute_end_iter 20 runs iterations 0..20 inclusive
    drt_stage = next(r for r in out["stages"] if r["stage"] == "5_2_route.log")
    assert drt_stage["status"] == "complete"
    assert out["drt_iterations"][0]["elapsed_s"] == 668 and out["drt_iterations"][0]["violations"] == 11224
    assert out["drt_iterations"][5]["elapsed_s"] == 75 and out["drt_iterations"][5]["violations"] == 310
    assert out["drt_iterations"][-1]["iter"] == 20 and out["drt_iterations"][-1]["violations"] == 342
