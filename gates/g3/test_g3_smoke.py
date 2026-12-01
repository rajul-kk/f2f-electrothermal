"""Synthetic unit tests for G3 dry-smoke runner (prepare, build/run resume, check, plan-sha pin); no Docker."""

import importlib.util
import io
import json
import re
import tarfile
from pathlib import Path

import pytest

_SPEC_SMOKE = importlib.util.spec_from_file_location("g3_smoke", Path(__file__).with_name("smoke.py"))
smoke = importlib.util.module_from_spec(_SPEC_SMOKE)
_SPEC_SMOKE.loader.exec_module(smoke)

_SPEC_ADAPTER = importlib.util.spec_from_file_location("g3_dry_adapter", Path(__file__).with_name("dry_adapter.py"))
adapter = importlib.util.module_from_spec(_SPEC_ADAPTER)
_SPEC_ADAPTER.loader.exec_module(adapter)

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
IDLE_MARKERS = (1000, 6000, 11000, 16000, 21000, 26000, 31000)


def _make_fixture(tmp_path):
    tgz = tmp_path / "flow_results.tgz"
    members = {
        f"{adapter.MEMBER_ROOT}/6_final.v": NETLIST.encode("utf-8"),
        f"{adapter.MEMBER_ROOT}/6_final.def": DEF.encode("utf-8"),
        f"{adapter.MEMBER_ROOT}/6_final.sdc": SDC.encode("utf-8"),
        f"{adapter.MEMBER_ROOT}/6_final.spef": b'*SPEF "IEEE 1481-1998"\n',
        f"{adapter.MEMBER_ROOT}/6_final.odb": b"ODB-FAKE",
    }
    with tarfile.open(tgz, "w:gz") as tf:
        for name, data in members.items():
            info = tarfile.TarInfo(name=name)
            info.size = len(data)
            tf.addfile(info, io.BytesIO(data))
    g81b = tmp_path / "g81b"
    g81b.mkdir()
    files = {
        "ibex_tb_g81b.v": TB,
        "main.cpp": "int main() { return 0; }\n",
        "models.v": BASE_MODELS,
        "crc32.hex": "00000013\n",
        "idle.hex": "00000013\n",
    }
    pins = {}
    for name, content in files.items():
        p = g81b / name
        p.write_text(content, encoding="utf-8", newline="\n")
        pins[name] = smoke.digest_file(p)
    out = tmp_path / "run"
    manifest = smoke.prepare(
        tgz,
        g81b,
        out,
        archive_sha=smoke.digest_file(tgz),
        g81b_pins=pins,
        crc32_span=(1000, 21000),
        idle_markers=IDLE_MARKERS,
    )
    return tgz, g81b, pins, out, manifest


def _fake_build(cmd, *, cwd, timeout, log_path):
    assert "verilator" in cmd[0] and timeout > 0
    simv = Path(cwd) / "obj/simv"
    simv.parent.mkdir(parents=True, exist_ok=True)
    simv.write_bytes(b"FAKE-SIMV")
    Path(log_path).write_text("build ok\n", encoding="utf-8")
    return 0


def _make_fake_sim(plan_doc, program):
    prog_spec = plan_doc["programs"][program]
    windows = prog_spec["windows"]
    clock_ps = plan_doc["clock_period_ps"]
    wlen = plan_doc["window_len_cycles"]

    def _run(cmd, *, cwd, timeout, log_path):
        assert timeout > 0
        cwd = Path(cwd)
        for idx, start_cyc in enumerate(windows):
            exp_s, exp_e = adapter.expected_vcd_window_ticks(start_cyc, wlen, clock_ps, 1.0)
            (cwd / f"w{idx:03d}.vcd").write_text(
                f"$timescale 1ps $end\n#{exp_s}\n0!\n#{exp_e}\n1!\n", encoding="utf-8", newline="\n"
            )
        if program == "crc32":
            log = (
                "MARK start cycle=1000\n"
                "MARK stop cycle=21000\n"
                "RESULT result=00000000 done=1 done_cycle=21010 start=1000 stop=21000 cycles=21016\n"
                f"WINDOWS written={len(windows)} requested={len(windows)} truncated=0\n"
            )
        else:
            marks = "".join(f"MARK phase={i} cycle={c}\n" for i, c in enumerate(IDLE_MARKERS))
            log = (
                marks
                + "RESULT result=9c2704d8 done=1 done_cycle=31010 start=-1 stop=-1 cycles=31016\n"
                + f"WINDOWS written={len(windows)} requested={len(windows)} truncated=0\n"
            )
        Path(log_path).write_text(log, encoding="utf-8", newline="\n")
        return 0

    return _run


def test_prepare_manifest_covers_every_staged_input_and_refuses_tampering(tmp_path):
    tgz, g81b, pins, out, manifest = _make_fixture(tmp_path)
    plan_dir = out / "plan"
    manifest_path = out / "manifest.json"
    expected_staged = {
        "dry_plan.json", "tier_models.v", "ibex_tb_g3.v", "windows_crc32.txt",
        "windows_idle.txt", "6_final.v", "main.cpp", "crc32.hex", "idle.hex",
    }
    assert set(manifest["plan_tree_sha256"]) == expected_staged
    assert manifest["dry_plan_sha256"] == smoke.digest_file(plan_dir / "dry_plan.json")

    # Overwrite refused (A14).
    with pytest.raises(FileExistsError):
        smoke.prepare(tgz, g81b, out, archive_sha=smoke.digest_file(tgz), g81b_pins=pins,
                      crc32_span=(1000, 21000), idle_markers=IDLE_MARKERS)

    # Editing dry_plan.json fails plan-sha pin (L85).
    plan_path = plan_dir / "dry_plan.json"
    orig_plan = plan_path.read_bytes()
    plan_path.write_bytes(orig_plan + b" ")
    with pytest.raises(ValueError, match="SHA-256 mismatch"):
        smoke.load_manifest(manifest_path, plan_dir)
    plan_path.write_bytes(orig_plan)

    # Adding an unpinned file to plan/ fails tree hash.
    extra = plan_dir / "rogue.v"
    extra.write_text("// rogue\n", encoding="utf-8")
    with pytest.raises(ValueError, match="staged plan directory changed"):
        smoke.load_manifest(manifest_path, plan_dir)
    extra.unlink()

    # Editing a staged input (crc32.hex) fails tree hash.
    hex_path = plan_dir / "crc32.hex"
    orig_hex = hex_path.read_bytes()
    hex_path.write_bytes(b"ffffffff\n")
    with pytest.raises(ValueError, match="staged plan directory changed"):
        smoke.load_manifest(manifest_path, plan_dir)
    hex_path.write_bytes(orig_hex)


def test_smoke_build_and_program_resume_and_retain_failed_costs(tmp_path):
    _, _, _, out, _ = _make_fixture(tmp_path)
    manifest_path = out / "manifest.json"
    plan_dir = out / "plan"
    sim_dir = out / "sim"
    results_dir = out / "results"
    plan_doc = json.loads((plan_dir / "dry_plan.json").read_bytes())

    build_calls = [0]

    def counting_build(cmd, *, cwd, timeout, log_path):
        build_calls[0] += 1
        return _fake_build(cmd, cwd=cwd, timeout=timeout, log_path=log_path)

    assert smoke.smoke_build(manifest_path, plan_dir, sim_dir, run_cmd=counting_build,
                             memory_peak=lambda: 2048, image=smoke.IMAGE)
    assert build_calls[0] == 1
    # Second call resumes without rebuilding (A17).
    assert smoke.smoke_build(manifest_path, plan_dir, sim_dir, run_cmd=counting_build,
                             memory_peak=lambda: 2048, image=smoke.IMAGE)
    assert build_calls[0] == 1

    # Failed program run retains cost receipt (L86).
    def failing_sim(cmd, *, cwd, timeout, log_path):
        Path(log_path).write_text("HARNESS ERROR boom\n", encoding="utf-8")
        return 3

    assert not smoke.smoke_program(manifest_path, plan_dir, sim_dir, "crc32", results_dir / "crc32",
                                   run_cmd=failing_sim, memory_peak=lambda: 4096, image=smoke.IMAGE)
    failed_rec = json.loads((results_dir / "crc32/receipt.json").read_bytes())
    assert failed_rec["ok"] is False
    assert failed_rec["peak_container_bytes"] == 4096
    assert failed_rec["wall_s"] >= 0 and failed_rec["scratch_bytes"] > 0
    assert "rc=3" in failed_rec["error"]

    # Retry succeeds and subsequent call resumes without re-running (A17).
    sim_calls = [0]
    real_fake = _make_fake_sim(plan_doc, "crc32")

    def counting_sim(cmd, *, cwd, timeout, log_path):
        sim_calls[0] += 1
        return real_fake(cmd, cwd=cwd, timeout=timeout, log_path=log_path)

    assert smoke.smoke_program(manifest_path, plan_dir, sim_dir, "crc32", results_dir / "crc32",
                               run_cmd=counting_sim, memory_peak=lambda: 4096, image=smoke.IMAGE)
    assert sim_calls[0] == 1
    assert smoke.smoke_program(manifest_path, plan_dir, sim_dir, "crc32", results_dir / "crc32",
                               run_cmd=counting_sim, memory_peak=lambda: 4096, image=smoke.IMAGE)
    assert sim_calls[0] == 1


def test_check_stage_accepts_valid_fixture_and_rejects_truncated_log_vcd_or_plan_drift(tmp_path):
    _, _, _, out, _ = _make_fixture(tmp_path)
    manifest_path = out / "manifest.json"
    plan_dir = out / "plan"
    sim_dir = out / "sim"
    results_dir = out / "results"
    plan_doc = json.loads((plan_dir / "dry_plan.json").read_bytes())

    assert smoke.smoke_build(manifest_path, plan_dir, sim_dir, run_cmd=_fake_build,
                             memory_peak=lambda: 2048, image=smoke.IMAGE)
    for prog in smoke.PROGRAMS:
        assert smoke.smoke_program(manifest_path, plan_dir, sim_dir, prog, results_dir / prog,
                                   run_cmd=_make_fake_sim(plan_doc, prog), memory_peak=lambda: 4096, image=smoke.IMAGE)

    res = smoke.check(manifest_path, plan_dir, results_dir)
    assert res["status"] == "COMPLETE" and res["bars"] is None
    assert len(res["programs"]["crc32"]["windows"]) == 4
    assert len(res["programs"]["idle"]["windows"]) == 4

    # Truncated run.log (with updated artifact hash so it reaches check_sim_log) must fail check.
    log_path = results_dir / "crc32/run.log"
    rec_path = results_dir / "crc32/receipt.json"
    orig_log = log_path.read_bytes()
    orig_rec = rec_path.read_bytes()
    log_path.write_text(
        orig_log.decode("utf-8").replace("WINDOWS written=4 requested=4 truncated=0", "WINDOWS written=1 requested=4 truncated=1"),
        encoding="utf-8",
        newline="\n",
    )
    rec = json.loads(orig_rec)
    rec["artifacts_sha256"]["run.log"] = smoke.digest_file(log_path)
    adapter.write_json_atomic(rec, rec_path)
    with pytest.raises(ValueError, match="incomplete WINDOWS"):
        smoke.check(manifest_path, plan_dir, results_dir)
    log_path.write_bytes(orig_log)
    rec_path.write_bytes(orig_rec)

    # Truncated VCD (with updated artifact hash so it reaches check_vcd_timestamps) must fail check.
    vcd_path = results_dir / "crc32/w000.vcd"
    orig_vcd = vcd_path.read_bytes()
    lines = orig_vcd.decode("utf-8").splitlines()
    vcd_path.write_text("\n".join(lines[:-2]) + "\n", encoding="utf-8", newline="\n")
    rec = json.loads(orig_rec)
    rec["artifacts_sha256"]["w000.vcd"] = smoke.digest_file(vcd_path)
    adapter.write_json_atomic(rec, rec_path)
    with pytest.raises(ValueError, match="truncation/overrun"):
        smoke.check(manifest_path, plan_dir, results_dir)
    vcd_path.write_bytes(orig_vcd)
    rec_path.write_bytes(orig_rec)

    # A self-consistent log whose stop marker moved (routed netlist off G81b's cycle count) must fail check.
    text = orig_log.decode("utf-8")
    stop = re.search(r"MARK stop cycle=(\d+)", text).group(1)
    moved = str(int(stop) + 1)
    text = text.replace(f"MARK stop cycle={stop}", f"MARK stop cycle={moved}").replace(f"stop={stop}", f"stop={moved}")
    log_path.write_text(text, encoding="utf-8", newline="\n")
    rec = json.loads(orig_rec)
    rec["artifacts_sha256"]["run.log"] = smoke.digest_file(log_path)
    adapter.write_json_atomic(rec, rec_path)
    with pytest.raises(ValueError, match="differ from the planned"):
        smoke.check(manifest_path, plan_dir, results_dir)
    log_path.write_bytes(orig_log)
    rec_path.write_bytes(orig_rec)

    # Plan-sha pin drift in dry_plan.json must fail check.
    plan_path = plan_dir / "dry_plan.json"
    orig_plan = plan_path.read_bytes()
    plan_path.write_bytes(orig_plan + b" ")
    with pytest.raises(ValueError, match="SHA-256 mismatch"):
        smoke.check(manifest_path, plan_dir, results_dir)
    plan_path.write_bytes(orig_plan)


def test_prepare_run_and_check_for_four_test_programs(tmp_path):
    tgz = tmp_path / "flow_results.tgz"
    members = {
        f"{adapter.MEMBER_ROOT}/6_final.v": NETLIST.encode("utf-8"),
        f"{adapter.MEMBER_ROOT}/6_final.def": DEF.encode("utf-8"),
        f"{adapter.MEMBER_ROOT}/6_final.sdc": SDC.encode("utf-8"),
        f"{adapter.MEMBER_ROOT}/6_final.spef": b'*SPEF "IEEE 1481-1998"\n',
        f"{adapter.MEMBER_ROOT}/6_final.odb": b"ODB-FAKE",
    }
    with tarfile.open(tgz, "w:gz") as tf:
        for name, data in members.items():
            info = tarfile.TarInfo(name=name)
            info.size = len(data)
            tf.addfile(info, io.BytesIO(data))
    g81b = tmp_path / "g81b"
    g81b.mkdir()
    files = {
        "ibex_tb_g81b.v": TB,
        "main.cpp": "int main() { return 0; }\n",
        "models.v": BASE_MODELS,
        **{f"{p}.hex": "00000013\n" for p in smoke.TEST_PROGRAMS},
    }
    pins = {}
    for name, content in files.items():
        p = g81b / name
        p.write_text(content, encoding="utf-8", newline="\n")
        pins[name] = smoke.digest_file(p)
    markers = {p: (1000, 21000) for p in smoke.TEST_PROGRAMS}
    out = tmp_path / "test_run"
    manifest = smoke.prepare(
        tgz,
        g81b,
        out,
        programs=smoke.TEST_PROGRAMS,
        archive_sha=smoke.digest_file(tgz),
        g81b_pins=pins,
        program_markers=markers,
    )
    assert manifest["programs"] == list(smoke.TEST_PROGRAMS)
    plan_dir, sim_dir, results_dir = out / "plan", out / "sim", out / "results"
    manifest_path = out / "manifest.json"
    plan_doc = json.loads((plan_dir / "dry_plan.json").read_bytes())

    assert smoke.smoke_build(manifest_path, plan_dir, sim_dir, run_cmd=_fake_build, memory_peak=lambda: 2048, image=smoke.IMAGE)
    for prog in smoke.TEST_PROGRAMS:
        def _fake_test_sim(cmd, *, cwd, timeout, log_path, p=prog):
            cwd = Path(cwd)
            wins = plan_doc["programs"][p]["windows"]
            for idx, sc in enumerate(wins):
                s, e = adapter.expected_vcd_window_ticks(sc, 1000, 1200.0, 1.0)
                (cwd / f"w{idx:03d}.vcd").write_text(f"$timescale 1ps $end\n#{s}\n0!\n#{e}\n1!\n", encoding="utf-8", newline="\n")
            Path(log_path).write_text(
                "MARK start cycle=1000\nMARK stop cycle=21000\n"
                "RESULT result=00000000 done=1 done_cycle=21010 start=1000 stop=21000 cycles=21016\n"
                "WINDOWS written=4 requested=4 truncated=0\n",
                encoding="utf-8",
                newline="\n",
            )
            return 0

        assert smoke.smoke_program(
            manifest_path, plan_dir, sim_dir, prog, results_dir / prog,
            run_cmd=_fake_test_sim, memory_peak=lambda: 4096, image=smoke.IMAGE,
        )
    res = smoke.check(manifest_path, plan_dir, results_dir)
    assert res["status"] == "COMPLETE"
    assert list(res["programs"]) == list(smoke.TEST_PROGRAMS)
    assert sum(len(v["windows"]) for v in res["programs"].values()) == 16
