"""o3dt.kaggle builds the same kernel folders as the frozen builders, and its checks refuse what would fail on Kaggle."""
import hashlib
import importlib.util
import json
import os
import shutil
from pathlib import Path

import pytest

from o3dt import kaggle
from o3dt.cli import main

ROOT = Path(__file__).resolve().parents[1]
RS = ROOT / "dry" / "rs"
M2G = ROOT / "gates" / "m2" / "m2g" / "run_m2g.sh"
M2G_SIDECARS = [RS / "rs_lib.sh", RS / "add_layers.py", ROOT / "gates" / "m2" / "m2b" / "scale_lib.py"]
N3D2 = ROOT / "gates" / "m2" / "n3d" / "run_n3d2.sh"


def _load(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _files(d):
    return {p.relative_to(d).as_posix(): p.read_bytes() for p in sorted(Path(d).rglob("*")) if p.is_file()}


def test_m2g_kernel_equals_the_frozen_builders(tmp_path):
    _load(RS / "make_notebooks.py", "rs_mn").main([str(tmp_path / "old"), "--m2g", "m2g-v1-r1"])
    assert main(["kernel", str(M2G), "m2g-v1-r1", "--parent", str(tmp_path / "new"),
                 *[f"--sidecar={p}" for p in M2G_SIDECARS]]) == 0
    old, new = _files(tmp_path / "old"), _files(tmp_path / "new")
    assert old and old == new
    rec = ROOT / "gates" / "m2" / "m2g" / "runs" / "kernels"
    if rec.is_dir():                     # the kernel that ran (runs/ stays local)
        assert _files(rec) == new


def test_n3d_kernel_with_a_second_attachment_equals_its_builder(tmp_path):
    _load(ROOT / "gates" / "m2" / "n3d" / "make_notebook.py", "n3d_mn").main([str(tmp_path / "old"), "n3d-v2-r1"])
    kaggle.flow_kernel(tmp_path / "new", N3D2, "n3d-v2-r1", [RS / "rs_lib.sh", RS / "add_layers.py"],
                       [kaggle.S1_BUILD, "open3d-g1-v1-r1"])
    assert _files(tmp_path / "old") == _files(tmp_path / "new")


def test_sidecars_are_found_by_the_hash_the_runner_pins(tmp_path):
    assert kaggle.find_sidecars(M2G, ROOT) == M2G_SIDECARS
    miv = kaggle.find_sidecars(ROOT / "gates" / "m2" / "miv" / "dry" / "run_d1.sh", ROOT)
    assert [p.name for p in miv] == ["rs_lib.sh", "add_layers.py", "scale_lib.py", "m3d_view.py", "probe_lib.sh",
                                     "dry_control.py", "drt_watchdog.py"]
    assert main(["kernel", str(M2G), "m2g-v1-r1", "--parent", str(tmp_path / "new")]) == 0
    _load(RS / "make_notebooks.py", "rs_mn2").main([str(tmp_path / "old"), "--m2g", "m2g-v1-r1"])
    assert _files(tmp_path / "old") == _files(tmp_path / "new")


def test_a_sidecar_with_other_bytes_than_the_runner_pins_is_refused(tmp_path):
    fake = tmp_path / "scale_lib.py"
    fake.write_text("print('changed')\n")
    with pytest.raises(ValueError, match="pins"):
        kaggle.flow_kernel(tmp_path, M2G, "m2g-v9-r1", M2G_SIDECARS[:2] + [fake])


def test_a_sidecar_the_runner_does_not_read_and_an_existing_kernel_are_refused(tmp_path):
    with pytest.raises(ValueError, match="does not read"):
        kaggle.flow_kernel(tmp_path, M2G, "m2g-v9-r1", M2G_SIDECARS + [RS / "make_notebooks.py"])
    kaggle.flow_kernel(tmp_path, M2G, "m2g-v9-r1", M2G_SIDECARS)
    assert main(["kernel", str(M2G), "m2g-v9-r1", "--parent", str(tmp_path),
                 *[f"--sidecar={p}" for p in M2G_SIDECARS]]) == 2


X_SHA = hashlib.sha256(b"x").hexdigest()
SCRIPT = {"run.sh": "1" * 64}


def _download(d, code="0", marker=True, bound=("record/a.txt",), present=("record/a.txt",), digest=X_SHA, run_id="r1"):
    (d / "notebook").mkdir(parents=True)
    (d / "record").mkdir()
    (d / "notebook" / "script.sha256").write_text(f"{'1' * 64}  run.sh\n")
    (d / "notebook" / "notebook_exit_code.txt").write_text(code + "\n")
    (d / "record" / "run_id.txt").write_text(run_id + "\n")
    if marker:
        (d / "record" / "complete.txt").write_text("done\n" + "".join(f"{digest}  {b}\n" for b in bound))
    for f in present:
        (d / f).write_bytes(b"x")
    return d


def test_missing_lists_what_a_download_lacks(tmp_path):
    assert kaggle.missing(_download(tmp_path / "ok"), "r1", SCRIPT) == []
    assert kaggle.missing(_download(tmp_path / "gap", present=())) == ["record/a.txt"]
    assert kaggle.missing(_download(tmp_path / "nomark", marker=False)) == ["record/complete.txt"]
    assert kaggle.missing(_download(tmp_path / "failed", code="1", marker=False)) == []
    assert kaggle.missing(tmp_path / "empty") == ["notebook/notebook_exit_code.txt", "notebook/script.sha256"]


def test_missing_refuses_wrong_bytes_a_bad_manifest_and_another_run(tmp_path):
    assert kaggle.missing(_download(tmp_path / "hash", digest="0" * 64)) == ["record/a.txt (sha256 differs)"]
    bad = _download(tmp_path / "bad")
    (bad / "record" / "complete.txt").write_text("done\nnot a sum line\n")
    assert kaggle.missing(bad) == ["record/complete.txt (malformed)"]
    assert kaggle.missing(_download(tmp_path / "other", run_id="r0"), "r1") == [
        "record/run_id.txt (names 'r0', not 'r1')"]
    assert kaggle.missing(_download(tmp_path / "script"), "r1", {"run.sh": "2" * 64}) == [
        "notebook/script.sha256 (differs from launch.json)"]


def _fake_cli(monkeypatch, results):
    """kaggle.kaggle replaced: each call takes the next result (a download folder to copy in, or an error)."""
    def fake(*args, check=False, **_):
        r = results.pop(0)
        if isinstance(r, Exception):
            raise r
        stage = Path(args[args.index("-p") + 1])
        shutil.copytree(r, stage, dirs_exist_ok=True)
        return ""
    monkeypatch.setattr(kaggle, "kaggle", fake)
    monkeypatch.setattr(kaggle, "cli_path", str)


def test_pull_promotes_only_a_complete_download_of_this_run(tmp_path, monkeypatch):
    good = _download(tmp_path / "src" / "good", run_id="x-r1")
    kdir = tmp_path / "kernel"
    kdir.mkdir()
    (kdir / "launch.json").write_text(json.dumps({"env": {"G1_RUN_ID": "x-r1"}, "sha256": SCRIPT}))
    _fake_cli(monkeypatch, [ValueError("kaggle kernels exited 1: 403"), good])
    assert kaggle.pull("o/open3d-x-r1", tmp_path / "out", kdir) == []
    assert (tmp_path / "out" / "launch.json").is_file() and (tmp_path / "out" / "record" / "a.txt").is_file()
    with pytest.raises(ValueError, match="not empty"):
        kaggle.pull("o/open3d-x-r1", tmp_path / "out", kdir)
    stale = _download(tmp_path / "src" / "stale", run_id="x-r0")
    _fake_cli(monkeypatch, [ValueError("exited 1"), stale, stale])
    gaps = kaggle.pull("o/open3d-x-r1", tmp_path / "out2", kdir)
    assert gaps[0] == "record/run_id.txt (names 'x-r0', not 'x-r1')" and not (tmp_path / "out2").exists()
    _fake_cli(monkeypatch, [ValueError("exited 1")] * 3)
    assert main(["pull", "o/open3d-x-r1", str(tmp_path / "out3")]) == 2


def test_cli_path(tmp_path):
    assert kaggle.cli_path(tmp_path, windows=False) == str(tmp_path.resolve())
    if os.name == "nt":
        assert kaggle.cli_path("D:/Work/x y/z") == "/mnt/d/Work/x y/z"


def test_kaggle_quotes_its_arguments_and_a_failed_push_raises(tmp_path, monkeypatch):
    token = tmp_path / "t"
    token.write_text("tok\n")
    monkeypatch.setattr(kaggle, "TOKEN", token)
    seen = []

    def run(cmd, env, **_):
        seen.append(cmd)
        return type("R", (), {"returncode": 1, "stdout": "", "stderr": "403"})()
    monkeypatch.setattr(kaggle.subprocess, "run", run)
    assert kaggle.kaggle("kernels", "output", "a/b", "-p", "/mnt/d/my runs") == "403"
    if os.name == "nt":   # one shell string for WSL: the spaced path must stay one argument
        assert seen[0][-1].endswith("'/mnt/d/my runs'")
    else:
        assert seen[0] == ["kaggle", "kernels", "output", "a/b", "-p", "/mnt/d/my runs"]
    with pytest.raises(ValueError, match="exited 1"):
        kaggle.push(tmp_path)


def test_a_kernel_missing_a_pinned_sidecar_is_refused(tmp_path):
    with pytest.raises(ValueError, match="differ from the hashes"):
        kaggle.flow_kernel(tmp_path, M2G, "m2g-v1-r9", [RS / "rs_lib.sh"])
    assert not any(tmp_path.iterdir())
