"""Synthetic unit tests for G3 dry_adapter (DEF/TB join, tier models, windows, VCD/log checks)."""

import importlib.util
import io
import json
import tarfile
from itertools import pairwise
from pathlib import Path

import pytest

_SPEC = importlib.util.spec_from_file_location("g3_dry_adapter", Path(__file__).with_name("dry_adapter.py"))
adapter = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(adapter)

BASE_MODELS = (
    "module INVx1 (A, Y);\n  input A; output Y;\n  assign Y = ~A;\nendmodule\n\n"
    "module DFFx1 (CLK, D, QN);\n  input CLK, D; output reg QN;\n  always @(posedge CLK) QN <= ~D;\nendmodule\n"
)

NETLIST = (
    "module ibex_core (clk_i, rst_ni, out_o);\n"
    " input clk_i;\n input rst_ni;\n output out_o;\n wire n1;\n"
    " INVx1_bottom u0 (.A(clk_i), .Y(n1));\n"
    " INVx1_upper \\u1[0]  (.A(n1));\n"
    " DFFx1_upper u2__SPLITBUF__0 (.CLK(clk_i), .D(n1), .QN(out_o));\n"
    "endmodule\n"
)

DEF = (
    "VERSION 5.8 ;\n"
    "COMPONENTS 3 ;\n"
    "  - u0 INVx1_bottom + PLACED ( 0 0 ) N ;\n"
    "  - u1\\[0\\] INVx1_upper + PLACED ( 10 0 ) N ;\n"
    "  - u2__SPLITBUF__0 DFFx1_upper + PLACED ( 20 0 ) N ;\n"
    "END COMPONENTS\n"
    "END DESIGN\n"
)

TB = (
    "`timescale 1ns/1ps\n"
    "module tb;\n"
    "  reg clk = 0;\n"
    "  always #0.45 clk = ~clk;\n"
    "  ibex_core dut (.clk_i(clk), .rst_ni(1'b1), .out_o());\n"
    '`include "regions.vh"\n'
    "endmodule\n"
)

SDC = "create_clock -name core_clock -period 1200.0000 [get_ports {clk_i}]\n"


def _make_tgz(path, overrides=None, omit=()):
    members = {
        f"{adapter.MEMBER_ROOT}/6_final.v": NETLIST.encode("utf-8"),
        f"{adapter.MEMBER_ROOT}/6_final.def": DEF.encode("utf-8"),
        f"{adapter.MEMBER_ROOT}/6_final.sdc": SDC.encode("utf-8"),
        f"{adapter.MEMBER_ROOT}/6_final.spef": b'*SPEF "IEEE 1481-1998"\n',
        f"{adapter.MEMBER_ROOT}/6_final.odb": b"ODB-FAKE",
    }
    if overrides:
        members.update(overrides)
    for k in omit:
        members.pop(k, None)
    with tarfile.open(path, "w:gz") as tf:
        for name, data in members.items():
            info = tarfile.TarInfo(name=name)
            info.size = len(data)
            tf.addfile(info, io.BytesIO(data))
    return members


def test_extract_archive_members_checks_completeness_and_hashes(tmp_path):
    tgz = tmp_path / "flow_results.tgz"
    raw = _make_tgz(tgz)
    expected = {k: adapter.sha256_bytes(v) for k, v in raw.items()}
    found, hashes = adapter.extract_archive_members(tgz, expected_hashes=expected)
    assert hashes == expected
    assert found[f"{adapter.MEMBER_ROOT}/6_final.v"] == raw[f"{adapter.MEMBER_ROOT}/6_final.v"]

    # Mutated expected hash must fail (L82/L85).
    bad_expected = {**expected, f"{adapter.MEMBER_ROOT}/6_final.v": "0" * 64}
    with pytest.raises(ValueError, match="SHA-256 mismatch"):
        adapter.extract_archive_members(tgz, expected_hashes=bad_expected)

    # Missing archive member must fail (L82).
    tgz_missing = tmp_path / "missing.tgz"
    _make_tgz(tgz_missing, omit=(f"{adapter.MEMBER_ROOT}/6_final.odb",))
    with pytest.raises(ValueError, match="missing required members"):
        adapter.extract_archive_members(tgz_missing)


def test_verify_def_tb_join_positive_and_negative():
    report = adapter.verify_def_tb_join(NETLIST, DEF, TB, SDC)
    assert report["design"] == "ibex_core"
    assert report["instance_master_pairs_match"] == 3
    assert report["def_names_changed_by_bracket_unescape"] == 1
    assert report["port_names_match"] == 3
    assert report["clock_period_ps"] == 1200.0
    assert report["half_period_ns"] == pytest.approx(0.6)

    # Master mismatch in DEF must fail (A2/L23).
    bad_def = DEF.replace("INVx1_upper", "INVx1_bottom")
    with pytest.raises(ValueError, match="master mismatch"):
        adapter.verify_def_tb_join(NETLIST, bad_def, TB, SDC)

    # Missing DUT port in testbench must fail (L40).
    bad_tb = TB.replace(", .out_o()", "")
    with pytest.raises(ValueError, match="port mismatch"):
        adapter.verify_def_tb_join(NETLIST, DEF, bad_tb, SDC)


def test_generate_tier_models_proves_unconnected_outputs_and_refuses_unproved_omissions():
    tier_v, report = adapter.generate_tier_models(NETLIST, BASE_MODELS)
    assert report["generated_tier_modules"] == 3
    assert report["distinct_base_modules_used"] == 2
    assert report["omitted_pin_instances"] == 1
    assert report["proved_unconnected_output_pins"] == ["Y"]
    assert "6_final.v" in report["omitted_pin_evidence_source"]
    assert "module INVx1_bottom (A, Y);" in tier_v
    assert "module INVx1_upper (A, Y);" in tier_v
    assert "module DFFx1_upper (CLK, D, QN);" in tier_v
    assert "always @(posedge CLK) QN <= ~D;" in tier_v

    # Unknown base model must be refused.
    bad_net_model = NETLIST.replace("INVx1_bottom", "NAND2_bottom")
    with pytest.raises(ValueError, match="unknown base models"):
        adapter.generate_tier_models(bad_net_model, BASE_MODELS)

    # Unknown pin must be refused.
    bad_net_pin = NETLIST.replace(".A(clk_i)", ".Z(clk_i)")
    with pytest.raises(ValueError, match="unknown base-model pins"):
        adapter.generate_tier_models(bad_net_pin, BASE_MODELS)

    # Omitting an input pin (CLK) must be refused because it is not a declared output.
    bad_omit_input = NETLIST.replace(".CLK(clk_i), ", "")
    with pytest.raises(ValueError, match="not proved as unconnected outputs"):
        adapter.generate_tier_models(bad_omit_input, BASE_MODELS)

    # Explicit empty connection on an input pin (.A()) must also be refused.
    bad_empty_input = NETLIST.replace(".A(clk_i)", ".A()")
    with pytest.raises(ValueError, match="not proved as unconnected outputs"):
        adapter.generate_tier_models(bad_empty_input, BASE_MODELS)

    # Even a pin named Y must be refused if the base model does not prove it is an output.
    models_no_output_decl = BASE_MODELS.replace("output Y;", "input Y;")
    with pytest.raises(ValueError, match="not proved as unconnected outputs"):
        adapter.generate_tier_models(NETLIST, models_no_output_decl)


def test_window_scheduling_enforces_min_gap_and_idle_phase_membership():
    # Abutting windows (gap == 0) must be rejected (L62).
    with pytest.raises(ValueError, match="gap 0 < required min_gap 1"):
        adapter.validate_window_schedule([1000, 2000], window_len=1000, min_gap=1)
    assert adapter.validate_window_schedule([1000, 2001], window_len=1000, min_gap=1) == [1000, 2001]

    crc = adapter.schedule_crc32_windows(1000, 21000, count=4, window_len=1000, min_gap=1)
    assert len(crc) == 4
    assert all(b - (a + 1000) >= 1 for a, b in pairwise(crc))

    # 6 alternating phases of 5,000 cycles each: independently specified compute (even) and sleep (odd).
    markers = [1000, 6000, 11000, 16000, 21000, 26000, 31000]
    expected_compute_phases = [(1000, 6000), (11000, 16000), (21000, 26000)]
    expected_sleep_phases = [(6000, 11000), (16000, 21000), (26000, 31000)]
    window_len, min_gap = 1000, 1

    idle = adapter.schedule_idle_windows(markers, per_phase=2, window_len=window_len, min_gap=min_gap)
    assert len(idle["compute"]) == 2 and len(idle["sleep"]) == 2
    assert idle["all"] == sorted(idle["compute"] + idle["sleep"])
    assert all(b - (a + window_len) >= min_gap for a, b in pairwise(idle["all"]))

    def wholly_inside(win_start, phases):
        return any(a + min_gap <= win_start and win_start + window_len <= b - min_gap for a, b in phases)

    # Every compute window must lie wholly inside a compute phase and outside all sleep phases.
    assert all(wholly_inside(w, expected_compute_phases) for w in idle["compute"])
    assert not any(wholly_inside(w, expected_sleep_phases) for w in idle["compute"])
    # Every sleep window must lie wholly inside a sleep phase and outside all compute phases.
    assert all(wholly_inside(w, expected_sleep_phases) for w in idle["sleep"])
    assert not any(wholly_inside(w, expected_compute_phases) for w in idle["sleep"])


def test_vcd_timestamp_harness_half_period_and_schedule_binding(tmp_path):
    # Harness cycle N is observed at N * period - half_period:
    # Saved G81b crc32/w000.vcd (900 ps clock, half=450 ps, cycle 23,000) starts at 20,699,550 ps.
    g81b_start, g81b_end = adapter.expected_vcd_window_ticks(
        start_cycle=23000, window_len=1000, clock_period_ps=900.0, tick_ps=1.0
    )
    assert g81b_start == 20_699_550
    assert g81b_end == 21_599_550

    # G3 (1,200 ps clock, half=600 ps, cycle 1,000, len=1,000) starts at 1,199,400 ps and ends at 2,399,400 ps.
    g3_start, g3_end = adapter.expected_vcd_window_ticks(
        start_cycle=1000, window_len=1000, clock_period_ps=1200.0, tick_ps=1.0
    )
    assert g3_start == 1_199_400
    assert g3_end == 2_399_400

    out = tmp_path / "g3-plan"
    markers = [1000, 6000, 11000, 16000, 21000, 26000, 31000]
    doc = adapter.build_dry_smoke_inputs(
        out,
        netlist_text=NETLIST,
        def_text=DEF,
        tb_text=TB,
        sdc_text=SDC,
        base_models_text=BASE_MODELS,
        crc32_span=(1000, 21000),
        idle_phase_markers=markers,
    )
    plan_sha = adapter.sha256_bytes((out / "dry_plan.json").read_bytes())
    w0 = doc["programs"]["crc32"]["windows"][0]
    exp_s, exp_e = adapter.expected_vcd_window_ticks(w0, 1000, 1200.0, 1.0)

    good_vcd = f"$timescale 1ps $end\n#{exp_s}\n0!\n#{exp_e}\n1!\n"
    checked = adapter.check_vcd_timestamps(good_vcd, out, "crc32", 0, plan_sha)
    assert checked["observed_start_tick"] == exp_s
    assert checked["observed_end_tick"] == exp_e
    assert checked["start_cycle"] == w0

    # Late-opening VCD (+1 half-period = 600 ps late) must fail.
    late_vcd = f"$timescale 1ps $end\n#{exp_s + 600}\n0!\n#{exp_e}\n1!\n"
    with pytest.raises(ValueError, match="late-open check"):
        adapter.check_vcd_timestamps(late_vcd, out, "crc32", 0, plan_sha)

    # Truncated VCD must fail.
    short_vcd = f"$timescale 1ps $end\n#{exp_s}\n0!\n#{exp_e - 600}\n1!\n"
    with pytest.raises(ValueError, match="truncation/overrun check"):
        adapter.check_vcd_timestamps(short_vcd, out, "crc32", 0, plan_sha)

    # Overrun VCD (ending 2,000 cycles late) must also fail.
    overrun_vcd = f"$timescale 1ps $end\n#{exp_s}\n0!\n#{exp_e + 2_400_000}\n1!\n"
    with pytest.raises(ValueError, match="truncation/overrun check"):
        adapter.check_vcd_timestamps(overrun_vcd, out, "crc32", 0, plan_sha)

    # Tampering with windows_crc32.txt must fail the hash check before accepting VCD timestamps.
    win_file = out / "windows_crc32.txt"
    orig_bytes = win_file.read_bytes()
    win_file.write_bytes(orig_bytes + b"99999\n")
    with pytest.raises(ValueError, match="SHA-256 mismatch"):
        adapter.check_vcd_timestamps(good_vcd, out, "crc32", 0, plan_sha)
    win_file.write_bytes(orig_bytes)

    # A rewritten plan whose windows_sha256 matches its own tampered windows file must still fail (L85).
    plan_file = out / "dry_plan.json"
    plan_bytes = plan_file.read_bytes()
    plan_file.write_bytes(plan_bytes.replace(b"\"window_len_cycles\": 1000", b"\"window_len_cycles\": 999"))
    with pytest.raises(ValueError, match="dry_plan.json SHA-256 mismatch"):
        adapter.check_vcd_timestamps(good_vcd, out, "crc32", 0, plan_sha)
    plan_file.write_bytes(plan_bytes)


def test_sim_log_requires_positive_windows_and_program_markers():
    # crc32 positive path.
    good_crc = (
        "MARK start cycle=100\n"
        "MARK stop cycle=490\n"
        "RESULT result=00000000 done=1 done_cycle=500 start=100 stop=490 cycles=506\n"
        "WINDOWS written=4 requested=4 truncated=0\n"
    )
    res_crc = adapter.check_sim_log(good_crc, "crc32", "00000000", expected_windows=4)
    assert res_crc["done"] == 1
    assert res_crc["windows_written"] == 4
    assert res_crc["start_marker_cycle"] == 100
    assert res_crc["stop_marker_cycle"] == 490

    # idle positive path.
    good_idle = (
        "MARK phase=0 cycle=1000\n"
        "MARK phase=1 cycle=6000\n"
        "MARK phase=2 cycle=11000\n"
        "RESULT result=9c2704d8 done=1 done_cycle=12000 start=-1 stop=-1 cycles=12006\n"
        "WINDOWS written=4 requested=4 truncated=0\n"
    )
    res_idle = adapter.check_sim_log(good_idle, "idle", "9c2704d8", expected_windows=4)
    assert len(res_idle["phase_markers"]) == 3

    # Truncated WINDOWS must fail even with passing RESULT (L67/L72).
    trunc_log = good_crc.replace("WINDOWS written=4 requested=4 truncated=0", "WINDOWS written=1 requested=4 truncated=1")
    with pytest.raises(ValueError, match="incomplete WINDOWS"):
        adapter.check_sim_log(trunc_log, "crc32", "00000000", expected_windows=4)

    # Missing WINDOWS marker must fail.
    no_win_log = good_crc.replace("WINDOWS written=4 requested=4 truncated=0\n", "")
    with pytest.raises(ValueError, match="WINDOWS completion marker"):
        adapter.check_sim_log(no_win_log, "crc32", "00000000", expected_windows=4)

    # Missing MARK start/stop for crc32 must fail.
    no_mark_crc = good_crc.replace("MARK stop cycle=490\n", "")
    with pytest.raises(ValueError, match="MARK start and one MARK stop"):
        adapter.check_sim_log(no_mark_crc, "crc32", "00000000", expected_windows=4)

    # Insufficient MARK phase markers for idle must fail.
    short_idle = good_idle.replace("MARK phase=2 cycle=11000\n", "")
    with pytest.raises(ValueError, match="MARK phase"):
        adapter.check_sim_log(short_idle, "idle", "9c2704d8", expected_windows=4)

    # Wrong checksum and tool error markers must fail.
    with pytest.raises(ValueError, match="checksum mismatch"):
        adapter.check_sim_log(good_crc, "crc32", "9c2704d8", expected_windows=4)
    with pytest.raises(ValueError, match="error marker"):
        adapter.check_sim_log("%Error: bad\n" + good_crc, "crc32", "00000000", expected_windows=4)


def test_build_dry_smoke_inputs_end_to_end_and_refuses_overwrite(tmp_path):
    out = tmp_path / "g3-dry"
    markers = [1000, 6000, 11000, 16000, 21000, 26000, 31000]
    doc = adapter.build_dry_smoke_inputs(
        out,
        netlist_text=NETLIST,
        def_text=DEF,
        tb_text=TB,
        sdc_text=SDC,
        base_models_text=BASE_MODELS,
        crc32_span=(1000, 21000),
        idle_phase_markers=markers,
    )
    assert doc["clock_period_ps"] == 1200.0
    assert (out / "tier_models.v").is_file()
    tb_out = (out / "ibex_tb_g3.v").read_text(encoding="utf-8")
    assert "always #0.6 clk = ~clk;" in tb_out
    assert "regions.vh" not in tb_out
    assert json.loads((out / "dry_plan.json").read_bytes()) == doc

    # Append-only guard: refuse to clobber an existing dry plan (A14).
    with pytest.raises(FileExistsError):
        adapter.build_dry_smoke_inputs(
            out,
            netlist_text=NETLIST,
            def_text=DEF,
            tb_text=TB,
            sdc_text=SDC,
            base_models_text=BASE_MODELS,
            crc32_span=(1000, 21000),
            idle_phase_markers=markers,
        )


def test_program_spans_generalises_to_test_programs_and_check_sim_log(tmp_path):
    out = tmp_path / "g3-test-plan"
    spans = {
        "matmult-int": (1000, 21000),
        "md5sum": (1000, 21000),
        "nsichneu": (1000, 21000),
        "qrduino": (1000, 21000),
    }
    doc = adapter.build_dry_smoke_inputs(
        out,
        netlist_text=NETLIST,
        def_text=DEF,
        tb_text=TB,
        sdc_text=SDC,
        base_models_text=BASE_MODELS,
        program_spans=spans,
    )
    assert list(doc["programs"]) == list(spans)
    for prog in spans:
        assert doc["programs"][prog]["split"] == "test"
        assert len(doc["programs"][prog]["windows"]) == 4
        assert (out / f"windows_{prog}.txt").is_file()
    log = (
        "MARK start cycle=1000\n"
        "MARK stop cycle=21000\n"
        "RESULT result=00000000 done=1 done_cycle=21010 start=1000 stop=21000 cycles=21016\n"
        "WINDOWS written=4 requested=4 truncated=0\n"
    )
    checked = adapter.check_sim_log(log, "matmult-int", "00000000", expected_windows=4)
    assert checked["start_marker_cycle"] == 1000 and checked["stop_marker_cycle"] == 21000
