"""Tests for summarize.py on log lines in the format the M2g run wrote (run: python -B -m pytest gates/m2/m2n/probe1)."""
import importlib.util
from pathlib import Path

import pytest

_spec = importlib.util.spec_from_file_location("probe1_summarize", Path(__file__).with_name("summarize.py"))
sm = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(sm)
M2G = Path(__file__).resolve().parents[2] / "m2g" / "runs" / "m2g-v1-r1"


def test_stage_costs_reads_minutes_and_hours():
    text = ("Build succeeded\nElapsed: 1:12.66  CPU: user 71.39 sys 1.75 (100%)  Peak: 321592 KB\n"
            "Elapsed: 1:02:03.50  CPU: user 1 sys 1 (99%)  Peak: 1048576 KB\n")
    (s1, m1), (s2, m2) = sm.stage_costs(text)
    assert abs(s1 - 72.66) < 1e-9 and abs(m1 - 314.05) < 0.01
    assert abs(s2 - 3723.5) < 1e-9 and m2 == 1024


def test_summarize_reached_pdn_failed_and_missing(tmp_path):
    rec = tmp_path / "record"
    logs = rec / "flow_logs" / "asap7_3D" / "tpu" / "openroad"
    logs.mkdir(parents=True)
    (logs / "2_1_floorplan.log").write_text("[INFO IFP-0100] Die BBox:  (  0.000  0.000 ) ( 130.000 130.000 ) um\n")
    (logs / "2_3_floorplan_3d.log").write_text("[INFO IFP-0100] Die BBox:  (  0.000  0.000 ) ( 98.100 98.100 ) um\n"
                                               "Elapsed: 0:10.00  CPU: x  Peak: 2048 KB\n")
    (logs / "2_tritonpart.log").write_text("INFO x: FINAL mode=UB_SWEEP best_tag=ub2.5 cut=1234 feasible=1 "
                                           "area_ratio={0.51 0.49} target_balance_err=0.01 -> p\n")
    (logs / "2_6_floorplan_pdn_bottom.log").write_text(
        "PROBE1 counts bottom std=8 macro=1 covers=12 cross_tier_nets=7\n"
        "PROBE1 macro_pg bottom pins=4 no_net=1 wrong_net=0 no_via=0 m0/VDD\n"
        "PROBE1 pg_check bottom BOT_VDD PASS (-floorplanning)\nPROBE1 pg_check bottom BOT_VSS PASS (-floorplanning)\n")
    (logs / "2_6_floorplan_pdn_upper.log").write_text(
        "PROBE1 counts upper std=10 macro=2 covers=9 cross_tier_nets=7\n"
        "PROBE1 macro_pg upper pins=8 no_net=0 wrong_net=2 no_via=1 m1/VDD\n"
        "PROBE1 pg_check upper TOP_VDD PASS (-floorplanning)\nPROBE1 pg_check upper TOP_VSS FAIL (-floorplanning) x\n"
        "Elapsed: 0:05.00  CPU: x  Peak: 4096 KB\n")
    run_logs = rec / "flow_run_logs" / "asap7_3D" / "ord" / "run"
    run_logs.mkdir(parents=True)
    (run_logs / "tpu_run.log").write_text("[run] make ord-3d-pdn-only\n[run] Probe 1 stop after ord-3d-pdn-only\n")
    jlogs = rec / "flow_logs" / "asap7_3D" / "jpeg" / "openroad"
    jlogs.mkdir(parents=True)
    (jlogs / "2_tritonpart.log.tmp").write_text("Elapsed: 0:20.00  CPU: x  Peak: 1024 KB\n")   # stopped mid-stage
    (run_logs / "jpeg_run.log").write_text("[run] make ord-3d-pdn-only\nupper PDN failed: x\n")
    (rec / "steps.log").write_text("[2026-12-03T00:00:00Z] start tpu_asap7_3D (at most 14000s)\n"
                                   "[2026-12-03T01:00:00Z] end tpu_asap7_3D rc=0 after 3600s\n"
                                   "[2026-12-03T01:00:01Z] start jpeg_asap7_3D (at most 10000s)\n"
                                   "[2026-12-03T01:10:00Z] end jpeg_asap7_3D rc=0 after 599s\n")
    (rec / "rc.txt").write_text("add_layers 0\ntpu_asap7_3D 0\njpeg_asap7_3D 0\njpeg_asap7_3D status-failed\n"
                                "swerv_wrapper_asap7_3D skipped\n")
    t0 = 1796256000   # 2026-12-03T00:00:00Z (memory.log stamps are UTC epochs)
    (rec / "memory.log").write_text(f"{t0 - 10} 9999\n{t0 + 60} 5000\n{t0 + 120} 7000\n{t0 + 4000} 8000\n")
    tpu, jpeg, swerv = sm.summarize(tmp_path)
    assert tpu["rc"] == 0 and tpu["wall_s"] == 3600 and tpu["reached_pdn"] is True
    assert tpu["stage_s"] == 15 and tpu["stage_peak_MiB"] == 4 and tpu["machine_peak_MiB"] == 7000
    assert tpu["die_um"] == (98.1, 98.1) and tpu["cut"] == 1234 and tpu["area_ratio"] == (0.51, 0.49)
    assert tpu["std_cells_up_bot"] == (10, 8) and tpu["macros_up_bot"] == (2, 1) and tpu["cross_tier_nets"] == 7
    assert tpu["macro_pg_pins_up_bot"] == (8, 4) and tpu["macro_pg_unbound_up_bot"] == (2, 1)
    assert tpu["macro_pg_no_via_up_bot"] == (1, 0)
    assert tpu["pg_check"] == "upper/TOP_VSS" and tpu["partial_logs"] is None
    assert jpeg["rc"] == 3 and jpeg["reached_pdn"] is False and jpeg["cut"] is None and jpeg["pg_check"] is None
    assert jpeg["partial_logs"] == ["2_tritonpart.log"] and jpeg["stage_s"] == 20
    assert swerv["rc"] == 98 and swerv["reached_pdn"] is False and swerv["machine_peak_MiB"] is None
    assert swerv["stage_s"] is None and swerv["stage_peak_MiB"] is None   # nothing timed is not zero cost


def test_pdn_checks_keep_the_bottom_tier_when_the_upper_pdn_failed():
    bottom = ("PROBE1 counts bottom std=8 macro=3 covers=12 cross_tier_nets=7\n"
              "PROBE1 macro_pg bottom pins=6 no_net=0 wrong_net=0 no_via=2 m0/VDD\n"
              "PROBE1 pg_check bottom BOT_VDD FAIL (-floorplanning) x\nPROBE1 pg_check bottom BOT_VSS PASS (-floorplanning)")
    out = sm.pdn_checks({"2_6_floorplan_pdn_bottom.log": bottom, "2_6_floorplan_pdn_upper.log": "upper PDN failed: x\n"})
    assert out["macros_up_bot"] == (None, 3) and out["macro_pg_no_via_up_bot"] == (None, 2)
    assert out["pg_check"] == "bottom/BOT_VDD (incomplete)" and out["cross_tier_nets"] == 7


@pytest.mark.skipif(not (M2G / "record" / "rc.txt").is_file(), reason="M2g run record not downloaded")
def test_real_m2g_record_reads_the_3d_die(monkeypatch):
    monkeypatch.setattr(sm, "DESIGNS", ("ibex",))
    (ibex,) = sm.summarize(M2G)
    assert ibex["rc"] == 0 and ibex["wall_s"] == 7442 and ibex["reached_pdn"] is False   # M2g ran on to the end
    assert ibex["die_um"] == pytest.approx((52.323, 52.323)) and ibex["cut"] == 329
    assert ibex["machine_peak_MiB"] == 21712 and ibex["std_cells_up_bot"] is None
