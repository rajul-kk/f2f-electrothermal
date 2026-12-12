"""Offline checks for the M2n recovery gate."""
import hashlib
import importlib.util
import json
import shutil
import subprocess
import tarfile
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
RUN_ID = "m2n-gated-v1-r1"
RUNNER = HERE / "run_gated.sh"
_spec = importlib.util.spec_from_file_location("_m2n_gated_evaluate_test", HERE / "evaluate.py")
gate = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(gate)


@pytest.mark.parametrize(("base", "derate", "new", "verdict", "recovery"), [
    (1049.24, 1142.58, 1095.91, "PASS", 0.5),
    (1049.24, 1142.58, 1095.92, "FAIL", (1142.58 - 1095.92) / 93.34),
    (1049.24, 1142.58, 1040.00, "PASS", (1142.58 - 1040.00) / 93.34),
    (1049.24, 1142.58, 1150.00, "FAIL", (1142.58 - 1150.00) / 93.34),
    (1049.24, 1067.33, 1049.24, "INVALID", None),
    (1049.24, 1067.34, 1049.24, "INVALID", None),
    (1049.24, 1067.35, 1049.24, "PASS", 1.0),
    (1049.24, 1142.58, float("nan"), "INVALID", None),
    (1049.24, float("inf"), 1090.0, "INVALID", None),
])
def test_recovery(base, derate, new, verdict, recovery):
    result = gate.score(base, derate, new)
    assert result["verdict"] == verdict
    assert result["recovery"] == pytest.approx(recovery)
    assert bool(result["reasons"]) == (verdict == "INVALID")


@pytest.mark.parametrize(("text", "sealed", "error"), [
    (gate.PATCH_LINE, True, None),
    (gate.PATCH_LINE.replace("897:", "898:"), True, "differs from the registered line"),
    (gate.PATCH_LINE * 2, True, "differs from the registered line"),
    (gate.PATCH_LINE, False, "unsealed"),
])
def test_verify_orientation(tmp_path, text, sealed, error):
    (tmp_path / "orientation_patch.txt").write_bytes(text.encode("utf-8"))
    entries = {"record/orientation_patch.txt"} if sealed else set()
    if error:
        with pytest.raises(ValueError, match=error):
            gate.verify_orientation(tmp_path, entries)
    else:
        gate.verify_orientation(tmp_path, entries)


def test_runner_writes_exact_patch_evidence(tmp_path):
    git = shutil.which("git")
    git_bash = Path(git).parents[1] / "bin" / "bash.exe" if git else None
    bash = str(git_bash) if git_bash and git_bash.is_file() else shutil.which("bash")
    if not bash:
        pytest.skip("patch fixture needs Bash")
    views = tmp_path / "scripts_openroad" / "generate_3d_views.tcl"
    views.parent.mkdir()
    views.write_bytes(
        b"proc ::pin3d::swap_partition_labels {part_map} {\n" + b"\n" * 895
        + b"  set adjusted_part_map [::pin3d::choose_partition_orientation $part_map $cell_map $norm_to_base $top_pins]\n"
    )
    body = RUNNER.read_text(encoding="utf-8").split("patch_orientation() {\n", 1)[1].split("\n}\n", 1)[0]
    subprocess.run(
        [bash, "-s", "--", tmp_path.as_posix()],
        input='P=$1\nR=$1\npatch_orientation() {\n' + body + "\n}\npatch_orientation\n",
        text=True, check=True, capture_output=True,
    )
    assert (tmp_path / "orientation_patch.txt").read_bytes().decode("utf-8") == gate.PATCH_LINE


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def make_record(run, *, complete):
    rec = run / "record"
    arm = gate.ARM
    logs = rec / f"arm_{arm}" / "flow_logs" / gate.FLOW_CASE
    logs.mkdir(parents=True)
    (logs / "5_2_route.log").write_text("[INFO DRT-0198] Complete detail routing.\n" if complete else "")
    (logs / "6_report.log").write_text("clk period_min = 1100 fmax = 909.09\n")
    g1 = gate.dry.g1
    rows = [g1.HEADER, f"Out dir     : ./logs/{gate.FLOW_CASE}"]
    rows += [f"{label}  1" for label, *_ in g1.BARS] + [f"{label}  1" for label in g1.BREAKDOWN]
    (logs / "final_summary.txt").write_text("\n".join(rows) + "\n", encoding="utf-8")

    archive = run / f"flow_results_{arm}.tgz"
    with tarfile.open(archive, "w:gz") as tar:
        for name in gate.dry.FINAL_FILES:
            fixture = run / name
            fixture.write_text(name)
            tar.add(fixture, arcname=gate.dry.TPU_RESULTS + name)
    files = {
        "run_id.txt": RUN_ID + "\n",
        "exit_status.txt": "0\n",
        "script.sha256": f"{sha(RUNNER)}  /kaggle/working/run_gated.sh\n",
        "orientation_patch.txt": gate.PATCH_LINE,
        "steps.log": "",
        "rc.txt": f"tpu_asap7_3D_{arm} 0\n",
        f"flow_results_{arm}.sha256": f"{sha(archive)}  {archive.name}\n",
    }
    for name, text in files.items():
        (rec / name).write_text(text, encoding="utf-8", newline="\n")
    listing = "".join(f"{sha(path)}  {path.relative_to(run).as_posix()}\n"
                      for path in sorted(rec.rglob("*")) if path.is_file())
    (rec / "complete.txt").write_text(f"M2n Gated record complete: {RUN_ID}\n" + listing)


@pytest.mark.parametrize(("complete", "tampered", "verdict"), [
    (True, False, "PASS"),
    (False, False, "INVALID"),
    (True, True, "INVALID"),
])
def test_evaluate_only_times_a_sealed_completed_arm(tmp_path, monkeypatch, complete, tampered, verdict):
    run, out = tmp_path / "run", tmp_path / "evaluation"
    out.mkdir()
    make_record(run, complete=complete)
    if tampered:
        (run / "record" / "orientation_patch.txt").write_text("changed after sealing")
    monkeypatch.setattr(gate, "DRY_RUN", tmp_path / "missing-dry-record")
    monkeypatch.setattr(gate, "read_controls", lambda: (1049.24, 1142.58))
    monkeypatch.setattr(gate.dry, "verify_tt_libs", dict)
    si = gate.dry._load("_m2n_g4c_sta_ir", gate.dry.ROOT / "gates" / "g4c" / "sta_ir.py")
    calls = []

    def run_state(stage, tcl, out_dir):
        assert stage.name == f"stage_{gate.ARM}"
        assert (stage / "6_final.odb").read_text() == "6_final.odb"
        assert "set_timing_derate -cell_delay $e" in tcl.read_text()
        calls.append(out_dir.name)
        period = 1095.91 if out_dir.name.endswith("_1.1") else 1050
        return (f"Total 0.1 0.2 0.3 0.6\n== TIMING\nclk period_min = {period} fmax = 910\n"
                f"worst slack max -10\ntns max -100\n{si.END_MARKER}\n", 0.0, None)

    monkeypatch.setattr(si, "docker_runner", run_state)
    result = gate.evaluate(run, out)
    assert json.loads((out / "result.json").read_text()) == result
    assert result["verdict"] == verdict
    if verdict == "PASS":
        assert calls == [f"stage_{gate.ARM}_df_up_1.1", f"stage_{gate.ARM}_df_up_1"]
        assert result["reported"]["p_new_at_df_up_1p00_ps"] == 1050
        assert result["reported"]["drc_markers"][gate.ARM]["total"] == 1
    else:
        assert calls == []
        assert result["reasons"]
