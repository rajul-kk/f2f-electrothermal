import hashlib
import importlib.util
import json
import re
from pathlib import Path

import pytest

HERE = Path(__file__).parent
RUNNER = (HERE / "run_d1.sh").read_text(encoding="utf-8")
CONFIG = HERE.parent / "pin3d_51a19d6" / "config.mk"
_spec = importlib.util.spec_from_file_location("miv_d1_summarize", HERE / "summarize.py")
sm = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(sm)
_nb = importlib.util.spec_from_file_location("miv_d1_notebook", HERE / "make_notebook.py")
nb = importlib.util.module_from_spec(_nb)
_nb.loader.exec_module(nb)


def test_manifest_matches_the_shipped_sidecars():
    # the Kaggle preflight refuses a bundle whose sidecar differs from this manifest, so catch drift locally
    spec = importlib.util.spec_from_file_location("rs_nb", sm.ROOT / "dry/rs/make_notebooks.py")
    rs = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(rs)
    shipped = {p.name: p for p in (*rs.M2B_LIBS, HERE.parent / "m3d_view.py", nb.M2N / "probe2/probe_lib.sh",
                                   nb.M2N / "dry/dry_control.py", nb.M2N / "probe2/drt_watchdog.py")}
    manifest = dict((name, sha) for sha, name in re.findall(r"'([0-9a-f]{64})  (\S+)'", RUNNER))
    assert set(manifest) == set(shipped)
    for name, sha in manifest.items():
        assert hashlib.sha256(shipped[name].read_bytes()).hexdigest() == sha, name


def test_miv_config_anchors_are_single_whole_lines_of_the_pinned_config():
    if not CONFIG.exists():
        pytest.skip("fetch Pin-3D 51a19d6 files listed in ../pin3d_51a19d6.sha256")
    lines = CONFIG.read_text(encoding="utf-8").splitlines()
    anchors = re.findall(r"patch_once \"\$edit\" '([^']+)'", RUNNER)
    anchors.append(re.search(r"old_rcx='(export RCX_RULES[^']+)'", RUNNER)[1])
    assert len(anchors) == 4
    for a in anchors:
        assert lines.count(a) == 1, a


def test_reroute_anchor_is_one_whole_line_of_the_pinned_global_route():
    grt = CONFIG.parent / "scripts_openroad/global_route.tcl"
    if not grt.exists():
        pytest.skip("fetch Pin-3D 51a19d6 files listed in ../pin3d_51a19d6.sha256")
    anchor = re.search(r"local reroute='([^']+)'", RUNNER)[1]
    assert grt.read_text(encoding="utf-8").splitlines().count(anchor) == 1
    assert 'patch_once "$grt" "$reroute" "$reroute -allow_congestion"' in RUNNER


def test_summary_reads_the_arms_it_is_given(tmp_path):
    assert sm.main([str(tmp_path), "--arms", "f2f_slow", "m3d"]) == 1
    rows = json.loads((tmp_path / "summary.json").read_text())
    assert [r["arm"] for r in rows] == ["f2f_slow", "m3d"]
    assert rows[0]["grt_congested"] is None and "5_1_grt.log" in rows[0]["missing"]


def test_def_end_is_found_after_the_first_line():
    assert sm.hb_cut_shapes("VERSION 5.8 ;\nNETS 0 ;\nEND NETS\nEND DESIGN\n") == 0
    with pytest.raises(ValueError):
        sm.hb_cut_shapes("VERSION 5.8 ;\nNETS 0 ;\nEND NETS\n")


def test_summary_marks_skipped_and_empty_arms(tmp_path):
    (tmp_path / "record/f2f").mkdir(parents=True)
    (tmp_path / "record/f2f/exit_status.txt").write_text("skipped\n")
    (tmp_path / "record/f2f/stop_reason.txt").write_text("budget: 100 s remain\n")
    (tmp_path / "record/m3d").mkdir()
    assert sm.main([str(tmp_path)]) == 1
    rows = {r["arm"]: r for r in json.loads((tmp_path / "summary.json").read_text())}
    assert rows["f2f"]["status"] == "skipped"
    assert rows["m3d"]["status"] == rows["m3d_slow"]["status"] == "incomplete"
    assert "exit_status.txt" in rows["m3d"]["missing"]
