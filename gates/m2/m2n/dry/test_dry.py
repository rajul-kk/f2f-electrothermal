"""Tests for M2n Dry Run (dry_control.py, summarize.py, make_notebook.py, run_dry.sh, and Pin-3D invariants).

Run: python -B -m pytest gates/m2/m2n/dry
"""
import hashlib
import importlib.util
import io
import json
import os
import re
import shutil
import subprocess
import tarfile
import time
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
PROBE1 = HERE.parent / "probe1"
PROBE2 = HERE.parent / "probe2"
ROOT = HERE.parents[3]
M2G = ROOT / "gates" / "m2" / "m2g" / "runs" / "m2g-v1-r1"
PROBE2_LOG = PROBE2 / "runs" / "m2n-probe2-v1-r1" / "record" / "flow_logs" / "asap7_3D" / "tpu" / "openroad" / "5_2_route.log"
PIN3D = Path("D:/Work/open3d-thermal-ext/pin3d")


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


dc = _load("dry_control_testmod", HERE / "dry_control.py")
sm = _load("dry_summarize_testmod", HERE / "summarize.py")
mn_dry = _load("dry_make_notebook_testmod", HERE / "make_notebook.py")


SAMPLE_FINAL_SUMMARY = """\
=== OpenROAD Pin3DFlow – Final Metrics ===
Out dir     : ./logs/asap7_3D/tpu/openroad
Core Area              4337.54
StdCell Area           5100.25
Total Power            0.0412
Wire Length            198432.50
WNS                    {wns}
TNS                    {tns}
DRC Violations         {drc}
FEP Violations         {fep}
HB VIA Count (Phys)    410
Cross-Tier Nets (All)  292
Upper_Bottom           292
Upper_IO               0
Bottom_IO              0
Upper_Bottom_IO        0
Unknown_Tier           0
"""

SAMPLE_DRC_RPT = """\
violation type: Cut Spacing
    srcs: net:a net:b
    bbox = ( 10.0, 20.0 ) - ( 10.1, 20.1 ) on Layer hb_layer
violation type: Cut Spacing
    srcs: net:c net:d
    bbox = ( 12.0, 22.0 ) - ( 12.1, 22.1 ) on Layer hb_layer
violation type: Metal Spacing
    srcs: net:e net:f
    bbox = ( 15.0, 25.0 ) - ( 15.1, 25.1 ) on Layer M3
"""

SAMPLE_6_REPORT = """\
INFO(RC): verified RCX rules=/tmp/rs/pin3d/platforms/asap7_3D/asap7_tech_1x_2A6M7M.rcx_patterns.rules routing_layers=15
core_clock period_min = {pmin:.2f} fmax = {fmax:.2f}
Elapsed: 1:42.50  CPU: user 120.00 sys 10.00 (126%)  Peak: 1126400 KB
"""

SAMPLE_DRT_COMPLETE = """\
[INFO DRT-0194] Start detail routing.
[INFO DRT-0195] Start 0th optimization iteration.
[INFO DRT-0199]   Number of violations = 17634.
[INFO DRT-0267] cpu time = 00:50:00, elapsed time = 00:13:53, memory = 5149.49 (MB), peak = 5584.69 (MB)
[INFO DRT-0195] Start 1st optimization iteration.
[INFO DRT-0199]   Number of violations = 3.
[INFO DRT-0267] cpu time = 00:10:00, elapsed time = 00:03:08, memory = 5384.52 (MB), peak = 6170.92 (MB)
[INFO DRT-0198] Complete detail routing.
[INFO DRT-0267] cpu time = 01:00:00, elapsed time = 00:17:01, memory = 5384.52 (MB), peak = 6170.92 (MB)
Elapsed: 17:10.00  CPU: user 3600.00 sys 20.00 (351%)  Peak: 6319000 KB
"""

# Recorded Probe 2 pass 0..4 Completing samples (from m2n-probe2-v1-r1/record/.../5_2_route.log).
PROBE2_PASS_DURATIONS = [833, 730, 683, 445, 188]
PROBE2_PASS_SAMPLES = {
    0: [(10, 66), (20, 152), (30, 197), (50, 367), (100, 830)],
    1: [(10, 57), (20, 143), (30, 193), (40, 276), (50, 356), (80, 573), (100, 726)],
    2: [(10, 64), (20, 144), (30, 190), (50, 332), (100, 679)],
    3: [(10, 45), (30, 131), (50, 219), (100, 444)],
    4: [(10, 16), (30, 65), (50, 93), (100, 187)],
}


def _sha256_file(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _write_arm_fixture(rec, arm, *, pmin, wns, tns, drc, fep, part_hash, drt_complete=True, include_final=True):
    arm_dir = rec / f"arm_{arm}"
    logs = arm_dir / "flow_logs" / "asap7_3D" / "tpu" / "openroad"
    reps = arm_dir / "flow_reports" / "asap7_3D" / "tpu" / "openroad"
    run_logs = arm_dir / "flow_run_logs" / "asap7_3D" / "ord" / "run"
    logs.mkdir(parents=True)
    reps.mkdir(parents=True)
    run_logs.mkdir(parents=True)

    (logs / "2_tritonpart.log").write_text(
        "INFO: FINAL mode=UB_SWEEP best_tag=ub6.0 cut=521 area_ratio={0.470598 0.529402}\n"
        "Elapsed: 2:56.74  CPU: user 210.88 sys 146.34 (202%)  Peak: 634180 KB\n",
        encoding="utf-8",
    )
    (logs / "2_3_floorplan_3d.log").write_text(
        "Die BBox: ( 0.0 0.0 ) ( 65.86 65.86 )\n"
        "Elapsed: 0:07.55  CPU: user 6.00 sys 1.00 (92%)  Peak: 402000 KB\n",
        encoding="utf-8",
    )
    (logs / "2_6_floorplan_pdn_bottom.log").write_text(
        "PROBE1 counts bottom std=20914 macro=0 covers=18956 cross_tier_nets=292\n"
        "PROBE1 macro_pg bottom pins=0 no_net=0 wrong_net=0 no_via=0 \n"
        "PROBE1 pg_check bottom BOT_VDD PASS (-floorplanning)\n"
        "PROBE1 pg_check bottom BOT_VSS PASS (-floorplanning)\n"
        "Elapsed: 0:20.32  CPU: user 18.00 sys 2.00 (98%)  Peak: 595000 KB\n",
        encoding="utf-8",
    )
    (logs / "2_6_floorplan_pdn_upper.log").write_text(
        "PROBE1 counts upper std=18956 macro=0 covers=20914 cross_tier_nets=292\n"
        "PROBE1 macro_pg upper pins=0 no_net=0 wrong_net=0 no_via=0 \n"
        "PROBE1 pg_check upper TOP_VDD PASS (-floorplanning)\n"
        "PROBE1 pg_check upper TOP_VSS PASS (-floorplanning)\n"
        "Elapsed: 0:26.54  CPU: user 24.00 sys 2.00 (98%)  Peak: 715000 KB\n",
        encoding="utf-8",
    )
    (logs / "3_place_upper.log").write_text(
        "Elapsed: 2:13.68  CPU: user 200.00 sys 10.00 (157%)  Peak: 1009664 KB\n",
        encoding="utf-8",
    )
    (logs / "4_0_cts.log").write_text(
        "Elapsed: 1:51.18  CPU: user 100.00 sys 10.00 (99%)  Peak: 779264 KB\n",
        encoding="utf-8",
    )
    (logs / "5_1_grt.log").write_text(
        "[INFO GRT-0096] Final congestion report:\n"
        "Total       10000    1406    14.06%   0 / 0 / 0\n"
        "Elapsed: 32:43.27  CPU: user 1900.00 sys 50.00 (99%)  Peak: 1556480 KB\n",
        encoding="utf-8",
    )
    if drt_complete:
        (logs / "5_2_route.log").write_text(SAMPLE_DRT_COMPLETE, encoding="utf-8")
    else:
        (logs / "5_2_route.log.tmp").write_text(
            "[INFO DRT-0194] Start detail routing.\n"
            "[INFO DRT-0195] Start 0th optimization iteration.\n"
            "    Completing 40% with 12000 violations.\n"
            "    elapsed time = 00:05:00, memory = 5100.00 (MB).\n",
            encoding="utf-8",
        )
    if include_final:
        (logs / "6_report.log").write_text(
            SAMPLE_6_REPORT.format(pmin=pmin, fmax=1e6 / pmin), encoding="utf-8"
        )
        (logs / "final_summary.txt").write_text(
            SAMPLE_FINAL_SUMMARY.format(wns=wns, tns=tns, drc=drc, fep=fep), encoding="utf-8"
        )
        (reps / "5_route_drc.rpt").write_text(SAMPLE_DRC_RPT, encoding="utf-8")
        (run_logs / "tpu_run.log").write_text(
            "[run] flow completed for asap7_3D/tpu (openroad)\n", encoding="utf-8"
        )
    (arm_dir / "partition_inputs.sha256").write_text(
        f"{part_hash}  results/asap7_3D/tpu/openroad/2_2_floorplan_io.v\n"
        f"{part_hash}  results/asap7_3D/tpu/openroad/partition.txt\n",
        encoding="utf-8",
    )
    (arm_dir / "evidence_check.txt").write_text(
        "threads_4: PASS\nrcx_rules: PASS\nlib_upper_3_5_lg_upper.log: PASS\n"
        "lib_upper_6_report.log: PASS\ndrc_match: PASS (3)\ndrc_report_nonempty: PASS\n",
        encoding="utf-8",
    )


def _seal_record(run_dir, run_id="m2n-dry-v1-r1"):
    rec = Path(run_dir) / "record"
    lines = [f"M2n Dry record complete: {run_id}"]
    files = sorted(
        (p for p in rec.rglob("*") if p.is_file() and not p.name.startswith("complete.txt")),
        key=lambda p: p.relative_to(run_dir).as_posix(),
    )
    for p in files:
        lines.append(f"{_sha256_file(p)}  {p.relative_to(run_dir).as_posix()}")
    (rec / "complete.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")


def _make_tt_fixture(tmp_path, arms=("1p00", "1p10")):
    g3_stage = tmp_path / "g3_stage"
    (g3_stage / "libs").mkdir(parents=True)
    sha_lines = []
    for tier in ("bottom", "upper"):
        for family in ("AO", "INVBUF", "OA", "SEQ", "SIMPLE"):
            rel = f"libs/asap7sc7p5t_{family}_RVT_TT.{tier}.lib"
            content = f"library({family}_{tier}) {{}}\n".encode("utf-8")
            (g3_stage / rel).write_bytes(content)
            sha_lines.append(f"{hashlib.sha256(content).hexdigest()} *./{rel}\n")
    sha_file = tmp_path / "stage.sha256"
    sha_file.write_text("".join(sha_lines), encoding="utf-8")
    list_sha = _sha256_file(sha_file)

    run_dir = tmp_path / "run"
    rec = run_dir / "record"
    rec.mkdir(parents=True)
    (rec / "exit_status.txt").write_text("0\n", encoding="utf-8")
    (rec / "steps.log").write_text(
        "[2026-12-03T10:00:00Z] start tpu_asap7_3D_1p00 (at most 36800s)\n"
        "[2026-12-03T12:30:00Z] end tpu_asap7_3D_1p00 rc=0 after 9000s\n"
        "[2026-12-03T12:31:00Z] start tpu_asap7_3D_1p10 (at most 27740s)\n"
        "[2026-12-03T15:05:00Z] end tpu_asap7_3D_1p10 rc=0 after 9240s\n",
        encoding="utf-8",
    )
    (rec / "rc.txt").write_text("".join(f"tpu_asap7_3D_{a} 0\n" for a in arms), encoding="utf-8")
    (rec / "memory.log").write_text("", encoding="utf-8")

    for arm, pmin in (("1p00", 780.50), ("1p10", 842.90)):
        if arm not in arms:
            continue
        _write_arm_fixture(rec, arm, pmin=pmin, wns="-1.00", tns="-10.00", drc=3, fep=2, part_hash="a" * 64)
        archive = run_dir / f"flow_results_{arm}.tgz"
        with tarfile.open(archive, "w:gz") as tar:
            for fname in sm.FINAL_FILES:
                payload = f"{arm}:{fname}\n".encode("utf-8")
                ti = tarfile.TarInfo(name=sm.TPU_RESULTS + fname)
                ti.size = len(payload)
                tar.addfile(ti, io.BytesIO(payload))
        (rec / f"flow_results_{arm}.sha256").write_text(
            f"{_sha256_file(archive)}  flow_results_{arm}.tgz\n", encoding="utf-8"
        )

    _seal_record(run_dir)
    return run_dir, g3_stage, sha_file, list_sha


def _fake_sta_runner(fake_pmin, calls):
    def runner(stage, tcl_path, out_dir):
        tcl_text = Path(tcl_path).read_text(encoding="utf-8")
        m = re.search(r"set_timing_derate -cell_delay \$e (\S+) \$up_cells", tcl_text)
        df_up = float(m.group(1))
        calls.append((stage.name, df_up))
        pmin = fake_pmin[(stage.name, df_up)]
        log = (
            "Total  0.01  0.01  0.001  0.021\n"
            "== TIMING\n"
            f"worst slack max {780.0 - pmin:.4f}\n"
            "tns max -100.0000\n"
            f"core_clock period_min = {pmin:.2f} fmax = {1e6 / pmin:.2f}\n"
            "G4C_STATE_DONE\n"
        )
        return log, 12.5, 500_000_000
    return runner


# --- Fix 1 tests: scheduler cleanup + fresh arm-local completion evidence ---

def test_fix1_verify_arm_fresh_rejects_stale_or_incomplete_and_accepts_fresh(tmp_path):
    p = tmp_path / "pin3d"
    logs = p / "logs" / "asap7_3D" / "tpu" / "openroad"
    res = p / "results" / "asap7_3D" / "tpu" / "openroad"
    logs.mkdir(parents=True)
    res.mkdir(parents=True)

    # Create all required files with an OLD mtime (simulating Arm 1 leftovers when scheduler skipped Arm 2).
    old_t = time.time() - 600.0
    arm_start = time.time() - 10.0
    files = {
        logs / "5_2_route.log": SAMPLE_DRT_COMPLETE,
        logs / "6_report.log": SAMPLE_6_REPORT.format(pmin=800.0, fmax=1250.0),
        logs / "final_summary.txt": SAMPLE_FINAL_SUMMARY.format(wns="0.00", tns="0.00", drc=0, fep=0),
        res / "6_final.odb": "odb\n",
        res / "6_final.sdc": "sdc\n",
        res / "6_final.spef": "spef\n",
    }
    for fp, body in files.items():
        fp.write_text(body, encoding="utf-8")
        os.utime(fp, (old_t, old_t))

    stale_probs = dc.verify_arm_fresh(p, arm_start)
    assert len(stale_probs) == 6 and all("stale" in msg for msg in stale_probs)

    # CLI verify-arm-fresh records stale_or_incomplete_outputs and exits 4.
    stop_file = tmp_path / "stop_reason_1p10.txt"
    with pytest.raises(SystemExit) as exc:
        dc.main([
            "verify-arm-fresh", "--pin3d", str(p), "--arm-start-epoch", str(arm_start),
            "--stop-file", str(stop_file), "--t0", "0",
        ])
    assert exc.value.code == 4
    assert "reason: stale_or_incomplete_outputs" in stop_file.read_text(encoding="utf-8")

    # Touch all files with mtime >= arm_start -> PASS.
    fresh_t = arm_start + 5.0
    for fp in files:
        os.utime(fp, (fresh_t, fresh_t))
    assert dc.verify_arm_fresh(p, arm_start) == []

    # Fresh 5_2_route.log without DRT-0198 -> FAIL.
    (logs / "5_2_route.log").write_text("[INFO DRT-0194] Start detail routing.\n", encoding="utf-8")
    os.utime(logs / "5_2_route.log", (fresh_t, fresh_t))
    no_drt = dc.verify_arm_fresh(p, arm_start)
    assert any("DRT-0198" in msg for msg in no_drt)

    # Confirm run_dry.sh clears Pin-3D scheduler status JSON and dispatch dir before Arm 2.
    sh_text = (HERE / "run_dry.sh").read_text(encoding="utf-8")
    assert "run_logs/status/ord__asap7_3D__tpu.json" in sh_text
    assert "run_logs/dispatch/ord/asap7_3D/tpu" in sh_text


# --- Fix 2 tests: dry-specific 21-pass DRT projection + Probe 2 regression test ---

def test_fix2_dry_drt_projection_probe2_regression_and_tail_pricing():
    # Probe 2's real pass-1 sample (30% at 193 s) with 12,000 s left MUST NOT stop under dry projection
    # (whereas frozen drt_watchdog.check_stop_rule projects 12,674 s > 12,000 s).
    frozen_reason, _, frozen_proj = dc.wd.check_stop_rule(
        22000, [833], 193.0, 12000.0, drt_end_iter=20, in_progress_pct=30
    )
    assert frozen_reason == "projected_time" and frozen_proj > 12000.0

    dry_reason, _, dry_proj = dc.check_dry_stop_rule(
        22000, [833], 193.0, 12000.0, drt_end_iter=20, in_progress_pct=30
    )
    assert dry_reason is None
    assert dry_proj == pytest.approx(7115.14, abs=1.0)

    # Every recorded Probe 2 pass 0..4 Completing sample must NOT stop at 12,000 s remaining.
    for pass_idx, samples in PROBE2_PASS_SAMPLES.items():
        completed = PROBE2_PASS_DURATIONS[:pass_idx]
        for pct, elap in samples:
            reason, detail, proj = dc.check_dry_stop_rule(
                22518, completed, float(elap), 12000.0, drt_end_iter=20, in_progress_pct=pct
            )
            assert reason is None, f"pass {pass_idx} {pct}% ({elap}s) stopped unexpectedly: {detail}"
            if proj is not None:
                assert proj < 12000.0

    # Tail passes (5..20): passes 0..4 measured total = 2,879 s -> base tail/pass = 1.39 * 2879 / 16 = 250.113125 s.
    base_per_pass = 1.39 * sum(PROBE2_PASS_DURATIONS) / 16.0
    # Fast pass 5 (50% in 60 s -> est 120 s < base): future 15 passes priced at base_per_pass.
    r_ok, _, p_fast = dc.check_dry_stop_rule(
        22000, PROBE2_PASS_DURATIONS, 60.0, 4000.0, drt_end_iter=20, in_progress_pct=50
    )
    assert r_ok is None and p_fast == pytest.approx(60.0 + 15.0 * base_per_pass, abs=0.5)
    r_stop, detail, _ = dc.check_dry_stop_rule(
        22000, PROBE2_PASS_DURATIONS, 60.0, 3500.0, drt_end_iter=20, in_progress_pct=50
    )
    assert r_stop == "projected_time" and "base=250s" in detail

    # Slow pass 5 (50% in 300 s -> est 600 s > base): future 15 passes priced at observed 600 s/pass.
    r_slow, detail_slow, p_slow = dc.check_dry_stop_rule(
        22000, PROBE2_PASS_DURATIONS, 300.0, 9000.0, drt_end_iter=20, in_progress_pct=50
    )
    assert r_slow == "projected_time" and p_slow == pytest.approx(9300.0, abs=0.5)
    assert "obs_mean=600s" in detail_slow

    # RAM cap and DRT-0198 guard still hold.
    assert dc.check_dry_stop_rule(28673, [833], 193.0, 20000.0, drt_end_iter=20, in_progress_pct=30)[0] == "ram_cap"
    assert dc.check_dry_stop_rule(30000, PROBE2_PASS_DURATIONS, 0.0, 10.0, drt_end_iter=20, drt_complete=True) == (None, None, None)


@pytest.mark.skipif(not PROBE2_LOG.is_file(), reason="local Probe 2 5_2_route.log not present")
def test_fix2_real_probe2_log_prefix_replay_never_stops_at_12000s():
    lines = PROBE2_LOG.read_text(encoding="utf-8", errors="replace").splitlines()
    for i, line in enumerate(lines):
        if "elapsed time =" not in line or "[INFO DRT-0267]" in line:
            continue
        parsed = dc.wd.parse_drt_log("\n".join(lines[: i + 1]))
        completed = [it["elapsed_s"] for it in parsed["iterations"] if it["complete"] and it["elapsed_s"] is not None]
        reason, detail, _ = dc.check_dry_stop_rule(
            22518, completed, parsed["in_progress_elapsed_s"], 12000.0,
            drt_end_iter=20, drt_complete=parsed["complete"], in_progress_pct=parsed["in_progress_pct"],
        )
        assert reason is None, f"real Probe 2 log stopped at line {i + 1}: {detail}"


# --- Fix 3 test: 1.0x Arm 2 admission with margin logging ---

def test_fix3_check_arm2_budget_admits_1x_and_records_margin(tmp_path):
    # 5 h baseline (18,000 s) with 5.2 h left (18,720 s) -> admitted at 1.0x with +720s margin.
    ok, reason, detail, req = dc.check_arm2_budget(0, None, 18000.0, 18720.0)
    assert ok is True and reason is None and req == 18000.0
    assert "margin +720s" in detail and "estimate 18000s" in detail

    # 5 h baseline (18,000 s) with 4.9 h left (17,640 s) -> skipped cleanly with -360s margin.
    ok, reason, detail, req = dc.check_arm2_budget(0, None, 18000.0, 17640.0)
    assert ok is False and reason == "skipped_budget" and req == 18000.0
    assert "margin -360s" in detail

    # Arm 1 failed / stopped still skips cleanly.
    ok, reason, detail, _ = dc.check_arm2_budget(3, "ram_cap", 4000.0, 32000.0)
    assert ok is False and reason == "skipped_arm1_failed" and "ram_cap" in detail
    ok, reason, detail, _ = dc.check_arm2_budget(3, "projected_time", 20000.0, 16000.0)
    assert ok is False and reason == "skipped_budget" and "projected_time" in detail

    # CLI check-arm2-budget writes stop_reason_1p10.txt atomically and exits 10 on skip.
    stop_1p00 = tmp_path / "stop_reason_1p00.txt"
    stop_1p10 = tmp_path / "stop_reason_1p10.txt"
    with pytest.raises(SystemExit) as exc:
        dc.main([
            "check-arm2-budget",
            "--arm1-rc", "0", "--arm1-stop-file", str(stop_1p00),
            "--arm1-wall-s", "19000", "--stop-file", str(stop_1p10),
            "--t0", "0", "--budget", "39600", "--tar-reserve", "1800",
        ])
    assert exc.value.code == dc.SKIP_EXIT_CODE
    assert "reason: skipped_budget" in stop_1p10.read_text(encoding="utf-8")


# --- Fix 4 test: verified archive + timing-only fallback + no clearing Arm 1 without verified archive ---

@pytest.mark.skipif(shutil.which("wsl") is None, reason="WSL not available")
def test_fix4_archive_fallback_and_refusal_to_clear_arm1_in_wsl():
    script = r"""
set -uo pipefail
REPO=/mnt/d/Work/open3d-thermal
T=$(mktemp -d)
trap 'rm -rf "$T"' EXIT
OUT="$T/out"
R="$OUT/record"
B="$T/rs"
P="$B/pin3d"
TAR_RESERVE_S=1800
mkdir -p "$R" "$P/results/asap7_3D/tpu/openroad" "$P/objects/asap7_3D/tpu/openroad" \
         "$P/platforms/asap7_3D/lib_upper/NLDM" "$P/platforms/asap7_3D/lib_bottom/NLDM" \
         "$P/logs/asap7_3D/tpu/openroad" "$P/run_logs/status" "$P/run_logs/dispatch/ord/asap7_3D/tpu"
echo odb > "$P/results/asap7_3D/tpu/openroad/6_final.odb"
echo sdc > "$P/results/asap7_3D/tpu/openroad/6_final.sdc"
echo spef > "$P/results/asap7_3D/tpu/openroad/6_final.spef"
echo up > "$P/platforms/asap7_3D/lib_upper/NLDM/a.upper.lib"
echo bot > "$P/platforms/asap7_3D/lib_bottom/NLDM/a.bottom.lib"
echo '{}' > "$P/run_logs/status/ord__asap7_3D__tpu.json"
echo job > "$P/run_logs/dispatch/ord/asap7_3D/tpu/task.meta"
log() { echo "[test] $*" >> "$R/steps.log"; }

# Source only the function definitions from run_dry.sh (lines between CURRENT_ARM= and probe_setup_common).
eval "$(sed -n '/^CURRENT_ARM=/,/^probe_setup_common$/{ /^probe_setup_common$/d; p; }' "$REPO/gates/m2/m2n/dry/run_dry.sh")"

# Case A: fail full results+objects tar (fake tar on PATH rejects 'objects'), succeed on timing-only fallback.
REAL_TAR=$(command -v tar)
mkdir -p "$T/fakebin"
cat > "$T/fakebin/tar" <<EOF
#!/bin/bash
for arg in "\$@"; do
    if [[ "\$arg" == "objects" ]]; then exit 2; fi
done
exec "$REAL_TAR" "\$@"
EOF
chmod +x "$T/fakebin/tar"
PATH="$T/fakebin:$PATH" save_arm 1p00
[[ $ARM_ARCHIVE_OK_1p00 -eq 1 && $ARM_SAVED_1p00 -eq 1 ]] || { echo "FAIL Case A flags"; exit 1; }
verify_archive "$OUT/flow_results_1p00.tgz" "$R/flow_results_1p00.sha256" || { echo "FAIL Case A verify"; exit 1; }
grep -q 'timing-only fallback archive verified' "$R/archive_failure_1p00.txt" || { echo "FAIL Case A log"; exit 1; }
"$REAL_TAR" -tzf "$OUT/flow_results_1p00.tgz" | grep -q '6_final.odb' || { echo "FAIL Case A odb"; exit 1; }
"$REAL_TAR" -tzf "$OUT/flow_results_1p00.tgz" | grep -q 'a.upper.lib' || { echo "FAIL Case A lib"; exit 1; }

# Case B: fail BOTH full and fallback tar -> ARM_ARCHIVE_OK_1p00=0, ARM_SAVED_1p00=0, no archive left, tree intact.
ARM_ARCHIVE_OK_1p00=0; ARM_SAVED_1p00=0
rm -f "$OUT/flow_results_1p00.tgz" "$R/flow_results_1p00.sha256" "$R/archive_failure_1p00.txt"
cat > "$T/fakebin/tar" <<'EOF'
#!/bin/bash
exit 2
EOF
chmod +x "$T/fakebin/tar"
PATH="$T/fakebin:$PATH" save_arm 1p00
[[ $ARM_ARCHIVE_OK_1p00 -eq 0 && $ARM_SAVED_1p00 -eq 0 ]] || { echo "FAIL Case B flags"; exit 1; }
[[ ! -e "$OUT/flow_results_1p00.tgz" && ! -e "$OUT/flow_results_1p00.tgz.partial" ]] || { echo "FAIL Case B leftover"; exit 1; }
[[ -f "$P/results/asap7_3D/tpu/openroad/6_final.odb" ]] || { echo "FAIL Case B tree erased"; exit 1; }

# Case C: clear_arm_workspace removes status JSON, dispatch dir, and working outputs cleanly.
clear_arm_workspace || { echo "FAIL Case C clear"; exit 1; }
[[ ! -e "$P/run_logs/status/ord__asap7_3D__tpu.json" && ! -e "$P/run_logs/dispatch/ord/asap7_3D/tpu" ]] || { echo "FAIL Case C state left"; exit 1; }
echo "FIX4_AND_CLEAR_OK"
"""
    proc = subprocess.run(
        ["wsl", "-e", "bash", "-s"],
        input=script.replace("\r\n", "\n").encode("utf-8"),
        capture_output=True,
        timeout=30,
    )
    out = proc.stdout.decode("utf-8", errors="replace")
    err = proc.stderr.decode("utf-8", errors="replace")
    assert proc.returncode == 0, f"WSL test failed: {out}\n{err}"
    assert "FIX4_AND_CLEAR_OK" in out


# --- Fix 5 tests: --measure-tt verifies record seal, sealed archive hash, and arm completion ---

def test_fix5_measure_tt_verifies_seal_archive_hash_and_completion(tmp_path):
    fake_pmin = {
        ("stage_1p00", 1.0): 1000.00,
        ("stage_1p00", 1.1): 1085.50,
        ("stage_1p10", 1.0): 992.25,
        ("stage_1p10", 1.1): 1068.00,
    }

    # 1. Missing record/complete.txt -> refused.
    run_unsealed, g3, sha_f, list_sha = _make_tt_fixture(tmp_path / "unsealed")
    (run_unsealed / "record" / "complete.txt").unlink()
    with pytest.raises(ValueError, match="missing record seal"):
        sm.measure_tt_periods(
            run_unsealed, tmp_path / "out_unsealed", runner_fn=_fake_sta_runner(fake_pmin, []),
            stage_dir=g3, sha_file=sha_f, expected_list_sha=list_sha,
        )

    # 2. Tampered record file after seal -> refused.
    run_tampered_rec, g3, sha_f, list_sha = _make_tt_fixture(tmp_path / "tampered_rec")
    (run_tampered_rec / "record" / "rc.txt").write_text("tampered\n", encoding="utf-8")
    with pytest.raises(ValueError, match="seal verification failed"):
        sm.measure_tt_periods(
            run_tampered_rec, tmp_path / "out_trec", runner_fn=_fake_sta_runner(fake_pmin, []),
            stage_dir=g3, sha_file=sha_f, expected_list_sha=list_sha,
        )

    # 3. Tampered flow_results_1p10.tgz (archive hash != sealed flow_results_1p10.sha256):
    #    Arm 1p00 is still measured & reported alone; Arm 1p10 rejected and comparable_delta=False.
    run_bad_arch, g3, sha_f, list_sha = _make_tt_fixture(tmp_path / "bad_arch")
    (run_bad_arch / "flow_results_1p10.tgz").write_bytes(b"corrupted-archive")
    calls = []
    doc = sm.measure_tt_periods(
        run_bad_arch, tmp_path / "out_bad_arch", runner_fn=_fake_sta_runner(fake_pmin, calls),
        stage_dir=g3, sha_file=sha_f, expected_list_sha=list_sha,
    )
    assert calls == [("stage_1p00", 1.0), ("stage_1p00", 1.1)]
    assert doc["arm_verification"]["1p00"]["verified"] is True
    assert doc["arm_verification"]["1p10"]["verified"] is False
    assert any("sha256 differs" in r for r in doc["arm_verification"]["1p10"]["reasons"])
    assert doc["comparable_delta"] is False
    assert doc["p_base_ps"] == 1000.0 and doc["p_derate_fixed_ps"] == 1085.5 and doc["delta_fixed_ps"] == 85.5
    assert doc["p_derate_rerun_ps"] is None and doc["delta_rerun_ps"] is None and doc["layout_shift_1p00_ps"] is None

    # 4. Arm 1p10 has stop_reason final_failed (even with valid sealed archive hash):
    #    Arm 1p00 measured & reported alone; Arm 1p10 rejected and no cross-arm delta published.
    run_final_fail, g3, sha_f, list_sha = _make_tt_fixture(tmp_path / "final_fail")
    (run_final_fail / "record" / "stop_reason_1p10.txt").write_text(
        "reason: final_failed\ndetail: RCX mismatch\n", encoding="utf-8"
    )
    _seal_record(run_final_fail)
    calls2 = []
    doc2 = sm.measure_tt_periods(
        run_final_fail, tmp_path / "out_ff", runner_fn=_fake_sta_runner(fake_pmin, calls2),
        stage_dir=g3, sha_file=sha_f, expected_list_sha=list_sha,
    )
    assert calls2 == [("stage_1p00", 1.0), ("stage_1p00", 1.1)]
    assert doc2["arm_verification"]["1p10"]["verified"] is False
    assert any("stop_reason=final_failed" in r for r in doc2["arm_verification"]["1p10"]["reasons"])
    assert doc2["comparable_delta"] is False and doc2["delta_rerun_ps"] is None
    assert doc2["p_base_ps"] == 1000.0 and doc2["delta_fixed_ps"] == 85.5


# --- Re-check regression tests (findings 1-4) ---

@pytest.mark.skipif(shutil.which("wsl") is None, reason="WSL not available")
def test_recheck1_tar_create_ok_but_list_verify_fails_returns_nonzero_and_triggers_fallback():
    script = r"""
set -uo pipefail
REPO=/mnt/d/Work/open3d-thermal
T=$(mktemp -d)
trap 'rm -rf "$T"' EXIT
OUT="$T/out"; R="$OUT/record"; B="$T/rs"; P="$B/pin3d"; TAR_RESERVE_S=1800
mkdir -p "$R" "$P/results/asap7_3D/tpu/openroad" "$P/objects/asap7_3D/tpu/openroad" \
         "$P/platforms/asap7_3D/lib_upper/NLDM" "$P/platforms/asap7_3D/lib_bottom/NLDM"
echo odb > "$P/results/asap7_3D/tpu/openroad/6_final.odb"
echo sdc > "$P/results/asap7_3D/tpu/openroad/6_final.sdc"
echo spef > "$P/results/asap7_3D/tpu/openroad/6_final.spef"
echo up > "$P/platforms/asap7_3D/lib_upper/NLDM/a.upper.lib"
echo bot > "$P/platforms/asap7_3D/lib_bottom/NLDM/a.bottom.lib"
log() { echo "[test] $*" >> "$R/steps.log"; }
eval "$(sed -n '/^CURRENT_ARM=/,/^probe_setup_common$/{ /^probe_setup_common$/d; p; }' "$REPO/gates/m2/m2n/dry/run_dry.sh")"

REAL_TAR=$(command -v tar)
mkdir -p "$T/fakebin"
# Fake tar: -czf always succeeds, -tzf fails if archive contains 'objects/' (forcing fallback to timing-only).
cat > "$T/fakebin/tar" <<EOF
#!/bin/bash
if [[ "\${1:-}" == "-tzf" ]]; then
    if "$REAL_TAR" -tzf "\$2" | grep -q '^objects/'; then exit 2; fi
    exec "$REAL_TAR" "\$@"
fi
exec "$REAL_TAR" "\$@"
EOF
chmod +x "$T/fakebin/tar"
PATH="$T/fakebin:$PATH" save_arm 1p00
[[ $ARM_ARCHIVE_OK_1p00 -eq 1 && $ARM_SAVED_1p00 -eq 1 ]] || { echo "FAIL fallback not verified"; exit 1; }
grep -q 'full results+objects tar failed (rc=1)' "$R/archive_failure_1p00.txt" || { echo "FAIL full verify rc"; exit 1; }
grep -q 'timing-only fallback archive verified' "$R/archive_failure_1p00.txt" || { echo "FAIL fallback log"; exit 1; }

# Now fail -tzf unconditionally (both full and fallback): create succeeds, verify fails -> nonzero, not saved!
ARM_ARCHIVE_OK_1p10=0; ARM_SAVED_1p10=0
cat > "$T/fakebin/tar" <<EOF
#!/bin/bash
if [[ "\${1:-}" == "-tzf" ]]; then exit 2; fi
exec "$REAL_TAR" "\$@"
EOF
chmod +x "$T/fakebin/tar"
PATH="$T/fakebin:$PATH" save_arm 1p10
[[ $ARM_ARCHIVE_OK_1p10 -eq 0 && $ARM_SAVED_1p10 -eq 0 ]] || { echo "FAIL arm2 marked saved on verify fail"; exit 1; }
[[ ! -e "$OUT/flow_results_1p10.tgz" && ! -e "$R/flow_results_1p10.sha256" ]] || { echo "FAIL unverified left"; exit 1; }
echo "RECHECK1_OK"
"""
    proc = subprocess.run(
        ["wsl", "-e", "bash", "-s"],
        input=script.replace("\r\n", "\n").encode("utf-8"),
        capture_output=True,
        timeout=30,
    )
    out = proc.stdout.decode("utf-8", errors="replace")
    err = proc.stderr.decode("utf-8", errors="replace")
    assert proc.returncode == 0, f"WSL test failed: {out}\n{err}"
    assert "RECHECK1_OK" in out


def test_recheck2_watch_dry_stalled_progress_ages_active_only_and_stops_on_future_floor(tmp_path):
    log_dir = tmp_path / "logs"
    log_dir.mkdir()
    # Passes 0..4 completed (2,879 s -> 15 future tail passes floor = 3,751.7 s); pass 5 at 50% in 60 s (60 s left).
    log_text = (
        "[INFO DRT-0194] Start detail routing.\n"
        "[INFO DRT-0195] Start 0th optimization iteration.\n"
        "[INFO DRT-0267] cpu time = 00:50:00, elapsed time = 00:13:53, memory = 5149.49 (MB), peak = 5584.69 (MB)\n"
        "[INFO DRT-0195] Start 1st optimization iteration.\n"
        "[INFO DRT-0267] cpu time = 00:46:42, elapsed time = 00:12:10, memory = 5438.09 (MB), peak = 5974.01 (MB)\n"
        "[INFO DRT-0195] Start 2nd optimization iteration.\n"
        "[INFO DRT-0267] cpu time = 00:43:19, elapsed time = 00:11:23, memory = 5457.37 (MB), peak = 5993.51 (MB)\n"
        "[INFO DRT-0195] Start 3rd optimization iteration.\n"
        "[INFO DRT-0267] cpu time = 00:27:29, elapsed time = 00:07:25, memory = 5512.39 (MB), peak = 6170.92 (MB)\n"
        "[INFO DRT-0195] Start 4th optimization iteration.\n"
        "[INFO DRT-0267] cpu time = 00:10:52, elapsed time = 00:03:08, memory = 5384.52 (MB), peak = 6170.92 (MB)\n"
        "[INFO DRT-0195] Start 5th optimization iteration.\n"
        "    Completing 50% with 80 violations.\n"
        "    elapsed time = 00:01:00, memory = 5400.00 (MB).\n"
    )
    (log_dir / "5_2_route.log.tmp").write_text(log_text, encoding="utf-8")

    # Deadline = t0 + budget - tar_reserve = 6000.
    # Poll 1 at t=1000 (live rem = 5000 s, proj = 60 + 3751.7 = 3811.7 s <= 5000 s -> must NOT stop).
    # Poll 2 at t=2500 (stalled 1500 s: live rem = 3500 s, active aged to 0, future floor = 3751.7 s > 3500 s -> STOP).
    times = iter([1000.0, 2500.0])
    stops = []

    def fake_stop(stop_file, reason, detail, used_mib, completed, proj, rem_s, drt_log_dir=None):
        stops.append((reason, proj, rem_s, detail))
        return True

    rc = dc.watch_dry(
        log_dir, tmp_path / "stop.txt", t0=0.0, budget_s=7800.0, tar_reserve_s=1800.0,
        ram_limit_mib=28672, drt_end_iter=20, interval_s=15.0,
        sleep_fn=lambda _s: None, mem_fn=lambda: 22000, stop_fn=fake_stop, now_fn=lambda: next(times),
    )
    assert rc == 0
    assert len(stops) == 1
    reason, proj, rem_s, _ = stops[0]
    assert reason == "projected_time"
    assert proj == pytest.approx(15.0 * (1.39 * 2879.0 / 16.0), abs=0.5)
    assert rem_s == pytest.approx(3500.0)


@pytest.mark.skipif(shutil.which("wsl") is None, reason="WSL not available")
def test_recheck3_pre_launch_arm2_budget_recheck_skips_after_cleanup_and_scaling():
    sh_text = (HERE / "run_dry.sh").read_text(encoding="utf-8")
    # Structural order check: pre_launch budget recheck runs AFTER cleanup & scale_libs and BEFORE run_arm 1p10.
    i_clean = sh_text.index("if ! clear_arm_workspace; then")
    i_scale = sh_text.index("step scale_libs python3")
    i_recheck = sh_text.index("check_arm2_or_skip pre_launch")
    i_arm2 = sh_text.index("run_arm 1p10")
    assert i_clean < i_scale < i_recheck < i_arm2

    # Behavioral check in WSL: check_arm2_or_skip pre_launch skips cleanly with skipped_budget when time ran low.
    script = r"""
set -uo pipefail
REPO=/mnt/d/Work/open3d-thermal
T=$(mktemp -d)
trap 'rm -rf "$T"' EXIT
R="$T/record"; mkdir -p "$R"
bundle="$REPO/gates/m2/m2n/dry"
T0=0; BUDGET_S=39600; TAR_RESERVE_S=1800; ARM2_BUDGET_FACTOR=1.0
arm1_rc=0; arm1_wall_s=18000
log() { echo "[test] $*" >> "$R/steps.log"; }
eval "$(sed -n '/^check_arm2_or_skip() {/,/^}/p' "$REPO/gates/m2/m2n/dry/run_dry.sh")"
(check_arm2_or_skip pre_launch; echo "SHOULD_NOT_REACH")
rc=$?
[[ $rc -eq 0 ]] || { echo "FAIL rc=$rc"; exit 1; }
grep -q '^reason: skipped_budget$' "$R/stop_reason_1p10.txt" || { echo "FAIL stop_reason"; exit 1; }
grep -q '^tpu_asap7_3D_1p10 skipped$' "$R/rc.txt" || { echo "FAIL rc.txt"; exit 1; }
echo "RECHECK3_OK"
"""
    proc = subprocess.run(
        ["wsl", "-e", "bash", "-s"],
        input=script.replace("\r\n", "\n").encode("utf-8"),
        capture_output=True,
        timeout=30,
    )
    out = proc.stdout.decode("utf-8", errors="replace")
    err = proc.stderr.decode("utf-8", errors="replace")
    assert proc.returncode == 0, f"WSL test failed: {out}\n{err}"
    assert "RECHECK3_OK" in out and "SHOULD_NOT_REACH" not in out


def test_recheck4_measure_tt_rejects_unsealed_completion_evidence_files(tmp_path):
    run_dir, g3, sha_f, list_sha = _make_tt_fixture(tmp_path)
    # Remove Arm 1p10's 3 completion-evidence logs from record/complete.txt while keeping those files intact on disk
    # and keeping every remaining entry in record/complete.txt hash-valid.
    seal_path = run_dir / "record" / "complete.txt"
    unsealed_rel = {
        "record/arm_1p10/flow_logs/asap7_3D/tpu/openroad/5_2_route.log",
        "record/arm_1p10/flow_logs/asap7_3D/tpu/openroad/6_report.log",
        "record/arm_1p10/flow_logs/asap7_3D/tpu/openroad/final_summary.txt",
    }
    kept = [ln for ln in seal_path.read_text(encoding="utf-8").splitlines() if ln.split("  ", 1)[-1] not in unsealed_rel]
    seal_path.write_text("\n".join(kept) + "\n", encoding="utf-8")

    fake_pmin = {("stage_1p00", 1.0): 1000.00, ("stage_1p00", 1.1): 1085.50}
    calls = []
    doc = sm.measure_tt_periods(
        run_dir, tmp_path / "tt_out", runner_fn=_fake_sta_runner(fake_pmin, calls),
        stage_dir=g3, sha_file=sha_f, expected_list_sha=list_sha,
    )
    # Arm 1p00 is verified and reported alone; Arm 1p10 is rejected for unsealed completion logs.
    assert calls == [("stage_1p00", 1.0), ("stage_1p00", 1.1)]
    assert doc["arm_verification"]["1p00"]["verified"] is True
    assert doc["arm_verification"]["1p10"]["verified"] is False
    joined = " ".join(doc["arm_verification"]["1p10"]["reasons"])
    for rel in unsealed_rel:
        assert rel in joined
    assert doc["comparable_delta"] is False
    assert doc["p_base_ps"] == 1000.0 and doc["delta_fixed_ps"] == 85.5
    assert doc["p_derate_rerun_ps"] is None and doc["delta_rerun_ps"] is None


# --- Core functionality & regression tests ---

def test_dry_control_classify_final_failed_and_case_key(tmp_path):
    logs = tmp_path / "logs"
    logs.mkdir()
    rc_file = tmp_path / "rc.txt"
    rc_file.write_text("tpu_asap7_3D_1p00 0\ntpu_asap7_3D_1p10 3\n", encoding="utf-8")
    (logs / "5_2_route.log").write_text(SAMPLE_DRT_COMPLETE, encoding="utf-8")
    (logs / "6_report.log").write_text("[ERROR RCX-0001] extraction rules mismatch\n", encoding="utf-8")

    reason, detail = dc.classify_arm_stop(logs, rc_file, rem_budget_s=10000.0, case_key="tpu_asap7_3D_1p10")
    assert reason == "final_failed" and "RCX-0001" in detail

    rc_file.write_text("tpu_asap7_3D_1p10 124\n", encoding="utf-8")
    reason, detail = dc.classify_arm_stop(logs, rc_file, rem_budget_s=15.0, case_key="tpu_asap7_3D_1p10")
    assert reason == "session_deadline" and "tpu_asap7_3D_1p10" in detail

    rc_file.write_text("tpu_asap7_3D_1p00 0\ntpu_asap7_3D_1p10 137\n", encoding="utf-8")
    reason, detail = dc.classify_arm_stop(logs, rc_file, rem_budget_s=5000.0, case_key="tpu_asap7_3D_1p10")
    assert reason == "killed" and "tpu_asap7_3D_1p10" in detail


def test_summarize_both_arms_complete_and_drc_split(tmp_path):
    rec = tmp_path / "record"
    rec.mkdir()
    (rec / "steps.log").write_text(
        "[2026-12-03T10:00:00Z] start tpu_asap7_3D_1p00 (at most 36800s)\n"
        "[2026-12-03T12:30:00Z] end tpu_asap7_3D_1p00 rc=0 after 9000s\n"
        "[2026-12-03T12:31:00Z] start tpu_asap7_3D_1p10 (at most 27740s)\n"
        "[2026-12-03T15:05:00Z] end tpu_asap7_3D_1p10 rc=0 after 9240s\n",
        encoding="utf-8",
    )
    (rec / "rc.txt").write_text("tpu_asap7_3D_1p00 0\ntpu_asap7_3D_1p10 0\n", encoding="utf-8")
    t1 = int(sm.p1.epoch("2026-12-03T11:00:00Z"))
    t2 = int(sm.p1.epoch("2026-12-03T13:30:00Z"))
    (rec / "memory.log").write_text(f"{t1} 20100\n{t2} 21400\n", encoding="utf-8")
    (rec / "watchdog_memory_1p00.log").write_text(f"{t1 + 10} 22500\n", encoding="utf-8")
    (rec / "watchdog_memory_1p10.log").write_text(f"{t2 + 10} 23100\n", encoding="utf-8")

    _write_arm_fixture(rec, "1p00", pmin=780.50, wns="-0.50", tns="-2.10", drc=3, fep=2, part_hash="a" * 64)
    _write_arm_fixture(rec, "1p10", pmin=842.90, wns="-62.90", tns="-1800.00", drc=3, fep=45, part_hash="a" * 64)

    data = sm.summarize(tmp_path)
    assert data["missing_record_files"] == []
    assert data["partition_inputs_match"] is True

    s0 = data["arms"]["1p00"]["summary"]
    s1 = data["arms"]["1p10"]["summary"]
    assert s0["rc"] == 0 and s0["wall_s"] == 9000 and s0["machine_sampled_peak_MiB"] == 22500
    assert s1["rc"] == 0 and s1["wall_s"] == 9240 and s1["machine_sampled_peak_MiB"] == 23100
    assert s0["drt_complete"] is True and s0["final_complete"] is True
    assert s0["drc_total"] == 3 and s0["drc_hb_nonhb"] == "2/1"
    assert s0["ff_period_min_ps"] == 780.5 and s1["ff_period_min_ps"] == 842.9
    assert data["slowdown"][0]["delta_ps"] == pytest.approx(62.4)
    assert data["slowdown"][0]["delta_pct"] == pytest.approx(7.995, abs=1e-3)


def test_summarize_arm2_skipped_budget_and_arm1_stopped(tmp_path):
    rec = tmp_path / "record"
    rec.mkdir()
    (rec / "steps.log").write_text(
        "[2026-12-03T10:00:00Z] start tpu_asap7_3D_1p00 (at most 36800s)\n"
        "[2026-12-03T15:20:00Z] end tpu_asap7_3D_1p00 rc=0 after 19200s\n",
        encoding="utf-8",
    )
    (rec / "rc.txt").write_text("tpu_asap7_3D_1p00 0\ntpu_asap7_3D_1p10 skipped\n", encoding="utf-8")
    (rec / "memory.log").write_text("", encoding="utf-8")
    (rec / "stop_reason_1p10.txt").write_text(
        "reason: skipped_budget\ndetail: remaining session budget 17600s < estimate 19200s\n",
        encoding="utf-8",
    )
    _write_arm_fixture(rec, "1p00", pmin=780.50, wns="-0.50", tns="-2.10", drc=3, fep=2, part_hash="b" * 64)

    data = sm.summarize(tmp_path)
    assert data["arms"]["1p00"]["summary"]["rc"] == 0
    assert data["arms"]["1p10"]["summary"]["rc"] == 98
    assert data["arms"]["1p10"]["summary"]["stop_reason"] == "skipped_budget"
    assert data["slowdown"][0]["delta_ps"] is None


def test_measure_tt_periods_verified_both_arms(tmp_path):
    run_dir, g3_stage, sha_file, list_sha = _make_tt_fixture(tmp_path)
    fake_pmin = {
        ("stage_1p00", 1.0): 1000.00,
        ("stage_1p00", 1.1): 1085.50,
        ("stage_1p10", 1.0): 992.25,
        ("stage_1p10", 1.1): 1068.00,
    }
    calls = []
    out_dir = tmp_path / "tt_out"
    doc = sm.measure_tt_periods(
        run_dir, out_dir, runner_fn=_fake_sta_runner(fake_pmin, calls),
        stage_dir=g3_stage, sha_file=sha_file, expected_list_sha=list_sha,
    )
    assert calls == [
        ("stage_1p00", 1.0), ("stage_1p00", 1.1),
        ("stage_1p10", 1.0), ("stage_1p10", 1.1),
    ]
    assert doc["seal_verified"] is True and doc["comparable_delta"] is True
    assert doc["p_base_ps"] == 1000.0
    assert doc["p_derate_fixed_ps"] == 1085.5 and doc["delta_fixed_ps"] == 85.5
    assert doc["p_derate_rerun_ps"] == 1068.0 and doc["delta_rerun_ps"] == 68.0
    assert doc["p_1p10_at_1p00_ps"] == 992.25 and doc["layout_shift_1p00_ps"] == -7.75
    assert (out_dir / "tt_periods.json").is_file()

    summary = sm.summarize(run_dir, tt_periods=doc)
    assert len(summary["slowdown"]) == 4
    assert summary["slowdown"][1]["delta_ps"] == 85.5
    assert summary["slowdown"][2]["delta_ps"] == 68.0
    assert summary["slowdown"][3]["delta_ps"] == -7.75


def test_make_notebook_builds_and_pins_all_sidecars(tmp_path):
    mn_dry.main([str(tmp_path), "m2n-dry-v1-r1"])
    kdir = tmp_path / "open3d-m2n-dry-v1-r1"
    assert (kdir / "run_dry.ipynb").is_file()
    launch = json.loads((kdir / "launch.json").read_text(encoding="utf-8"))
    assert launch["env"] == {"G1_RUN_ID": "m2n-dry-v1-r1"}
    expected_sidecars = {
        "run_dry.sh", "rs_lib.sh", "add_layers.py", "scale_lib.py",
        "probe_lib.sh", "drt_watchdog.py", "dry_control.py",
    }
    assert set(launch["sha256"]) == expected_sidecars
    assert launch["attached"] == ["rajulkabir/open3d-rs-s1-build"]

    # Confirm frozen Probe 1 / Probe 2 files remain byte-identical to their pinned records.
    def lf_sha(path):
        return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()

    assert lf_sha(PROBE1 / "run_probe1.sh") == "5c4b0dd9297eb05dc2ca8381f2a1ab7ad30fa3a3bf4be8739b59149464b99b43"
    assert lf_sha(PROBE2 / "probe_lib.sh") == "9393143fa80e23f126159b7023831c987f941bfe4a22e34fec2ac89b794f49c1"
    assert lf_sha(PROBE2 / "drt_watchdog.py") == "2963d8fcca95823c297c7dcadd5d92a8cdf0ee42accf49257515a4a48c7afd30"


@pytest.mark.skipif(not PIN3D.is_dir(), reason="external Pin-3D clone not present")
def test_pin3d_dry_invariants_and_grt_patch_anchor():
    tpu_cfg = (PIN3D / "designs" / "asap7_3D" / "tpu" / "config.mk").read_text(encoding="utf-8").splitlines()
    assert tpu_cfg.count("export DETAILED_ROUTE_END_ITERATION = 20") == 1

    views = (PIN3D / "scripts_openroad" / "generate_3d_views.tcl").read_text(encoding="utf-8").splitlines()
    assert views.count(
        "  set adjusted_part_map [::pin3d::choose_partition_orientation $part_map $cell_map $norm_to_base $top_pins]"
    ) == 1

    grt = (PIN3D / "scripts_openroad" / "global_route.tcl").read_text(encoding="utf-8").splitlines()
    assert grt.count(
        "  log_cmd global_route -end_incremental -congestion_report_file [file join $::env(REPORTS_DIR) $report_name]"
    ) == 1


@pytest.mark.skipif(not M2G.is_dir(), reason="local M2g download not present")
def test_parsers_match_real_m2g_record():
    logs = M2G / "record" / "flow_logs" / "asap7_3D" / "ibex" / "openroad"
    reps = M2G / "record" / "flow_reports" / "asap7_3D" / "ibex" / "openroad"
    clk, pmin, fmax = sm.parse_ff_period_min((logs / "6_report.log").read_text(encoding="utf-8", errors="replace"))
    assert clk == "core_clock" and pmin == pytest.approx(1199.06) and fmax == pytest.approx(833.99)
    drc = sm.parse_drc_report((reps / "5_route_drc.rpt").read_text(encoding="utf-8", errors="replace"))
    assert drc["total"] == 342 and drc["hb_layer"] == 333 and drc["non_hb_layer"] == 9
