"""Tests for the n3d probe: the summarizer on G1b r1's real files, and the runner's pins."""
import hashlib
import json
import importlib.util
import re
import shutil
import subprocess
import tarfile
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
G1B = ROOT / "gates" / "g1" / "runs" / "g1-v1-r1"
spec = importlib.util.spec_from_file_location("n3d_summarize", HERE / "summarize.py")
summ = importlib.util.module_from_spec(spec)
spec.loader.exec_module(summ)


@pytest.fixture(scope="module")
def g1b_as_arm_a(tmp_path_factory):
    """G1b r1's final files laid out as arm a of an n3d run."""
    run = tmp_path_factory.mktemp("run")
    case = "asap7_3D/ibex/openroad"
    with tarfile.open(G1B / "flow_logs.tgz") as t:
        for m in ("final_summary.txt", "6_report.log"):
            src = t.extractfile(f"flow_logs/{case}/{m}")
            dst = run / "record" / "flow_logs" / "asap7_3D" / "ibex" / "n3d_a" / m
            dst.parent.mkdir(parents=True, exist_ok=True)
            dst.write_bytes(src.read())
    with tarfile.open(G1B / "flow_results.tgz") as t:
        dst = run / "results" / "asap7_3D" / "ibex" / "n3d_a" / "6_final.def"
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_bytes(t.extractfile(f"results/{case}/6_final.def").read())
    (run / "record" / "run_id.txt").write_text("n3d-v1-r1\n")
    return run


def test_v2_run_summarizes_its_own_arms(g1b_as_arm_a, tmp_path, capsys):
    run = tmp_path / "v2"
    shutil.copytree(g1b_as_arm_a, run)
    (run / "record" / "run_id.txt").write_text("n3d-v2-r1\n")
    assert summ.main([str(run)]) == 1   # arms e and f are required and absent
    assert [r["arm"] for r in json.loads(capsys.readouterr().out)] == ["e", "f", "g", "b"]


def test_summarizer_reads_g1b_record_values(g1b_as_arm_a):
    row = summ.arm_row(g1b_as_arm_a, "a")
    # gates/g1/runs/g1-v1-r1 final_summary.txt and 6_report.log line 83
    assert (row["wns_ps"], row["tns_ps"], row["drc"], row["hb_vias"]) == (-10.93, -162.89, 99, 399)
    assert row["period_min_ps"] == 1210.93
    assert row["clock_nets"] == 115 and row["clock_tree_cells"] > 0


def test_missing_arm_reported_not_crashed(g1b_as_arm_a):
    assert summ.arm_row(g1b_as_arm_a, "c")["status"] == "missing"
    assert summ.main([str(g1b_as_arm_a)]) == 1   # arms b and c are required


@pytest.mark.parametrize("script", ["run_n3d.sh", "run_n3d2.sh"])
def test_runner_pins_match_files(script):
    text = (HERE / script).read_text(encoding="utf-8")
    for sha, name in re.findall(r"'([0-9a-f]{64})  ([\w.]+)'", text):
        if name in ("rs_lib.sh", "add_layers.py"):
            data = (ROOT / "dry" / "rs" / name).read_bytes().replace(b"\r\n", b"\n")
            assert hashlib.sha256(data).hexdigest() == sha, name
    g1b_sha = re.search(r"G1B_TGZ_SHA=([0-9a-f]{64})", text).group(1)
    assert hashlib.sha256((G1B / "flow_results.tgz").read_bytes()).hexdigest() == g1b_sha
    assert "c3dc734201471defd1a4dffb3bf17ccc8754d5a2" in text


@pytest.mark.skipif(shutil.which("bash") is None, reason="needs bash")
@pytest.mark.parametrize("script", ["run_n3d.sh", "run_n3d2.sh"])
def test_runner_syntax(script):
    subprocess.run(["bash", "-n", script], check=True, cwd=HERE)


def test_v2_notebook_ships_the_v2_runner(tmp_path):
    spec2 = importlib.util.spec_from_file_location("n3d_mk2", HERE / "make_notebook.py")
    mk = importlib.util.module_from_spec(spec2)
    spec2.loader.exec_module(mk)
    mk.main([str(tmp_path), "n3d-v2-r1"])
    meta = json.loads((tmp_path / "open3d-n3d-v2-r1" / "kernel-metadata.json").read_text(encoding="utf-8"))
    assert meta["code_file"] == "run_n3d2.ipynb"


def test_notebook_attaches_s1_and_g1b(tmp_path):
    spec2 = importlib.util.spec_from_file_location("n3d_mk", HERE / "make_notebook.py")
    mk = importlib.util.module_from_spec(spec2)
    spec2.loader.exec_module(mk)
    mk.main([str(tmp_path), "n3d-v1-r1"])
    import json
    meta = json.loads((tmp_path / "open3d-n3d-v1-r1" / "kernel-metadata.json").read_text(encoding="utf-8"))
    assert meta["kernel_sources"] == ["rajulkabir/open3d-rs-s1-build", "rajulkabir/open3d-g1-v1-r1"]
    cell = json.loads((tmp_path / "open3d-n3d-v1-r1" / "run_n3d.ipynb").read_text(encoding="utf-8"))["cells"][1]
    assert "/kaggle/working/notebook" in cell["source"] and "/kaggle/working/record'" not in cell["source"]
    with pytest.raises(SystemExit):
        mk.main([str(tmp_path), "n3d-v2"])


def test_incomplete_arm_not_ok(g1b_as_arm_a, tmp_path):
    """Review: an arm without 6_final.def, or with N/A in the summary, is incomplete, not ok or a crash."""
    run = tmp_path / "r"
    shutil.copytree(g1b_as_arm_a, run)
    (run / "results" / "asap7_3D" / "ibex" / "n3d_a" / "6_final.def").unlink()
    assert summ.arm_row(run, "a")["status"] == "incomplete"
    fs = run / "record" / "flow_logs" / "asap7_3D" / "ibex" / "n3d_a" / "final_summary.txt"
    fs.write_text(fs.read_text().replace("2.13e-02", "N/A"))
    (run / "record" / "flow_logs" / "asap7_3D" / "ibex" / "n3d_a" / "6_report.log").unlink()
    assert summ.arm_row(run, "a")["status"] == "incomplete"


def test_clock_use_across_newline_and_bounded_nets(tmp_path):
    d = tmp_path / "x.def"
    d.write_text("NETS 2 ;\n - a ( u1 Y ) ( u2 A ) + USE\n  CLOCK ;\n - b ( u3 Y ) ( u4 A ) ;\nEND NETS\n"
                 "SPECIALNETS 1 ;\n - c ( u5 Y ) + USE CLOCK ;\nEND SPECIALNETS\n")
    assert summ.clock_tree(d) == {"clock_nets": 1, "clock_tree_cells": 1}


def test_s2_build_sees_orfs_dependencies():
    """n3d-v1-r1: Build.sh found no swig; setup.sh installs it under orfs/dependencies/bin, which build_s2 must put on PATH."""
    body = re.search(r"^build_s2\(\) \{(.*?)^\}", (HERE / "run_n3d.sh").read_text(encoding="utf-8"), re.M | re.S).group(1)
    assert 'PATH="$B/orfs/dependencies/bin:$PATH"' in body
