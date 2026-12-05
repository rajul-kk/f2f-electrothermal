"""M2b evaluator controls: a sealed synthetic run passes; each broken control makes it INVALID.

The synthetic run reuses G1b r1's real partition, pre-partition netlist, commits and build identity, so the valid
case passes the same checks a real M2b download must.
"""
import hashlib
import importlib.util
import io
import json
import tarfile
from pathlib import Path

import pytest

_spec = importlib.util.spec_from_file_location("m2b_evaluate", Path(__file__).with_name("evaluate.py"))
ev = importlib.util.module_from_spec(_spec)   # loaded by path: gates/g1 and gates/c2 also have an evaluate.py
_spec.loader.exec_module(ev)

G1B = ev.ROOT / "gates" / "g1b" / "runs" / "g1-b-v1-r1"
pytestmark = pytest.mark.skipif(not (ev.PIN3D.is_dir() and G1B.is_dir()), reason="pinned clone or G1b run absent")


def sha(b):
    return hashlib.sha256(b).hexdigest()


def tgz(members):
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tar:
        for name, data in members.items():
            info = tarfile.TarInfo(name)
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))
    return buf.getvalue()


def make_run(tmp_path, break_=None):
    before, after = ev.expected_libs()
    run, rec = tmp_path / "run", tmp_path / "run" / "record"
    (rec / ev.IBEX_LOGS).mkdir(parents=True)
    with tarfile.open(G1B / "flow_results.tgz", "r:gz") as tar:
        members = {n: tar.extractfile(n).read() for n in ev.G1B_PARTITION}
    if break_ == "partition":
        members[next(iter(members))] += b"\n"
    members[ev.RESULTS + "6_final.sdc"] = b"create_clock -name core_clock -period 1200.0000 [get_ports {clk_i}]\n"
    (run / "flow_results.tgz").write_bytes(tgz(members))
    (run / "flow_logs.tgz").write_bytes(tgz({"x": b"x"}))
    if break_ == "after":
        after = {**after, ev.UPPER_LIBS[0]: "1" * 64}
    files = {
        "exit_status.txt": "0\n",
        "upper_libs_before.sha256": "".join(f"{d}  {n}\n" for n, d in before.items()),
        "upper_libs_after.sha256": "".join(f"{d}  {n}\n" for n, d in after.items()),
        "script.sha256": "".join(f"{d}  /kaggle/src/{n}\n" for n, d in ev.SCRIPT_SHA256.items()),
        "commits.txt": (G1B / "record" / "commits.txt").read_text(encoding="utf-8"),
        "build_identity.txt": (G1B / "record" / "build_identity.txt").read_text(encoding="utf-8"),
        "asap7_3D_config.mk": (G1B / "record" / "asap7_3D_config.mk").read_bytes().decode("utf-8")
                              + ("# edited\n" if break_ == "config" else ""),
        ev.SUMMARY: "" if break_ == "summary" else (G1B / "record" / ev.SUMMARY).read_text(encoding="utf-8"),
        ev.REPORT: "" if break_ == "report" else "read /tmp/rs/pin3d/platforms/asap7_3D/lib_upper/NLDM/x.upper.lib\n",
        ev.LG_UPPER: "read /tmp/rs/pin3d/platforms/asap7_3D/lib_upper/NLDM/x.upper.lib\n",
    }
    for name, text in files.items():
        if not (break_ == "missing" and name == "exit_status.txt"):
            (rec / name).write_bytes(text.encode("utf-8"))
    seal = ["G1 artifacts complete: m2b-v1-r1"]
    seal += [f"{sha((run / n).read_bytes())}  {n}" for n in ("flow_results.tgz", "flow_logs.tgz")]
    seal += [f"{sha(t.encode('utf-8'))}  record/{n}" for n, t in files.items()]
    if break_ == "seal":
        seal[-1] = "2" * 64 + "  record/" + ev.IBEX_LOGS + "6_report.log"
    (rec / "complete.txt").write_text("\n".join(seal) + "\n", encoding="utf-8", newline="\n")
    kernel = "owner/open3d-m2b-v1-r1"
    (run / "launch.json").write_text(json.dumps({
        "kernel": "owner/open3d-g1-b-v1-r1" if break_ == "kernel" else kernel, "env": {"G1_RUN_ID": "m2b-v1-r1"},
        "sha256": ev.SCRIPT_SHA256, "attached": ["owner/open3d-rs-s1-build"]}))
    return run


def test_sealed_run_is_valid(tmp_path):
    assert ev.controls(make_run(tmp_path)) == []


@pytest.mark.parametrize("break_, problem", [
    ("partition", "partition or pre-partition netlist differs"),
    ("after", "after scaling differ"),
    ("report", "does not show lib_upper"),
    ("seal", "6_report.log missing or differs from its seal"),
    ("missing", "record/exit_status.txt missing or differs"),
    ("kernel", "kernel or S1 attachment differs"),
    ("config", "patched platform config differs"),
    ("summary", "evidence missing or unreadable"),
])
def test_broken_control_is_invalid(tmp_path, break_, problem):
    assert any(problem in p for p in ev.controls(make_run(tmp_path, break_)))


def test_scaled_reference_is_the_pinned_equiv_run():
    assert ev.scaled_reference() == 1736.73


def test_non_finite_reported_values_become_null():
    assert ev._finite({"a": float("nan"), "b": [1.0, float("inf")], "c": "x"}) == {"a": None, "b": [1.0, None], "c": "x"}
