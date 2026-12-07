"""M2f evaluator controls and scoring, on synthetic downloads (no Docker, no Kaggle files)."""
import hashlib
import io
import json
import tarfile

import evaluate as ev
import pytest

m2b = ev.m2b
SUMMARY = "mode disabled_pass_through\ncandidate_nets 0\nsplit_nets 0\n"
LOG = f"x\n{ev.SPLIT_LOG_LINE}\ny\n"


def fake(tmp_path, run_id="m2f-v1-r1", *, summary=SUMMARY, log=LOG, final_v=b" BUFx2 _1_ (.A(x));\n",
         views=ev.G1B_VIEWS_LINES, partition=b"p", patch=False, tritonpart=b""):
    run = tmp_path / run_id
    rec = run / "record"
    for name, text in ((ev.SPLIT_SUMMARY, summary), (ev.SPLIT_LOG, log),
                       (ev.m2e.VIEWS, "\n".join(("x", *views, "y")) + "\n")):
        (rec / name).parent.mkdir(parents=True, exist_ok=True)
        (rec / name).write_text(text, newline="\n")
    sealed = "record/tier_partition_patch.txt" if patch else "record/other.txt"
    (rec / "complete.txt").write_text(f"G1 artifacts complete: {run_id}\n{'0' * 64}  {sealed}\n", newline="\n")
    (run / "launch.json").write_text(json.dumps({"env": {"G1_RUN_ID": run_id}}))
    members = {n: tritonpart for n in ev.m2e.G1B_TRITONPART}
    members[m2b.RESULTS + "partition.txt"] = partition
    members[m2b.RESULTS + "6_final.v"] = final_v
    with tarfile.open(run / "flow_results.tgz", "w:gz") as tar:
        for name, data in members.items():
            info = tarfile.TarInfo(name)
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))
    return run


@pytest.fixture
def pins(monkeypatch):
    empty = hashlib.sha256(b"").hexdigest()
    monkeypatch.setattr(ev.m2e, "G1B_TRITONPART", {n: empty for n in ev.m2e.G1B_TRITONPART})
    monkeypatch.setattr(ev, "G1B_FINAL_PARTITION", hashlib.sha256(b"p").hexdigest())
    monkeypatch.setattr(m2b, "controls", lambda run, kind: [] if kind == "run" else ["unscaled libs expected"])
    monkeypatch.setattr(ev.m2e, "m2e_controls", lambda run, moved: ([], 1))


def test_split_controls_pass_on_pass_through(tmp_path):
    assert ev.split_controls(fake(tmp_path)) == []


@pytest.mark.parametrize(("kw", "msg"), [
    ({"summary": "mode enabled\nsplit_nets 0\n"}, "summary"),
    ({"summary": "mode disabled_pass_through\nsplit_nets 5\n"}, "summary"),
    ({"log": "INFO(OR): split_net_mode=enabled PIN3D_SPLIT_NET_FLOW=on\n"}, "PIN3D_SPLIT_NET_FLOW=off"),
    ({"final_v": b" BUFx2 n1__SPLITBUF__SRC_upper (.A(x));\n"}, "split buffers"),
])
def test_split_controls_flag_each_break(tmp_path, kw, msg):
    bad = ev.split_controls(fake(tmp_path, **kw))
    assert len(bad) == 1 and msg in bad[0]


def test_control_passes_with_tritonparts_partition(tmp_path, pins):
    assert ev.check(fake(tmp_path, "m2f-v1-ctl-r1"), "control", []) == ([], None)


@pytest.mark.parametrize(("kw", "msg"), [
    ({"patch": True}, "partition patch"),
    ({"partition": b"m2e"}, "TritonPart's own"),
    ({"views": ev.m2e.VIEWS_LINES}, "orientation"),
    ({"tritonpart": b"other"}, "TritonPart's own result"),
])
def test_control_flags_each_break(tmp_path, pins, kw, msg):
    bad, _ = ev.check(fake(tmp_path, "m2f-v1-ctl-r1", **kw), "control", [])
    assert len(bad) == 1 and msg in bad[0]


def test_run_needs_its_sealed_patch(tmp_path, pins):
    assert ev.check(fake(tmp_path, patch=True), "run", []) == ([], 1)
    bad, _ = ev.check(fake(tmp_path / "b"), "run", [])
    assert bad == ["tier_partition_patch.txt is not sealed"]


@pytest.mark.parametrize(("run_id", "role"), [("m2f-v1-ctl-r1", "run"), ("m2f-v1-r1", "control")])
def test_swapped_downloads_are_invalid(tmp_path, pins, run_id, role):
    bad, _ = ev.check(fake(tmp_path, run_id, patch=True), role, [])
    assert bad == [f"run id {run_id} is not a {role} id"]


def test_m2b_control_problems_stop_the_check(tmp_path, pins, monkeypatch):
    monkeypatch.setattr(m2b, "controls", lambda run, kind: ["seal"])
    assert ev.check(fake(tmp_path, patch=True), "run", []) == (["seal"], None)


def test_missing_evidence_is_a_problem(tmp_path, pins):
    run = fake(tmp_path, patch=True)
    (run / "flow_results.tgz").unlink()
    bad, present = ev.check(run, "run", [])
    assert present is None and "missing or unreadable" in bad[0]


def test_script_pins_name_run_m2f():
    assert set(m2b.SCRIPT_SHA256) == {"run_m2f.sh", "rs_lib.sh", "add_layers.py", "scale_lib.py", "partition_m2e.txt"}
    assert "tier_partition_patch.txt" not in m2b.READ
    assert {ev.SPLIT_SUMMARY, ev.SPLIT_LOG, ev.m2e.VIEWS} <= set(m2b.READ)


@pytest.mark.parametrize(("base", "new", "verdict"), [
    (1574.83, 1650.0, "PASS"),      # recovery 0.502
    (1574.83, 1700.0, "FAIL"),      # recovery 0.170
    (1574.0, 1650.0, "INVALID"),    # G1b re-measured off M2a's pinned baseline
])
def test_main_scores_the_run_and_reports_the_control(tmp_path, monkeypatch, base, new, verdict):
    m2a = 1725.61
    for d in ("run", "ctl"):
        (tmp_path / d / "record" / m2b.SUMMARY).parent.mkdir(parents=True)
        (tmp_path / d / "record" / m2b.SUMMARY).write_text("", encoding="utf-8")
    monkeypatch.setattr(ev, "check", lambda run, role, moved: ([], 400 if role == "run" else None))
    monkeypatch.setattr(m2b.dp, "verify_stage", lambda: None)
    monkeypatch.setattr(m2b, "build_stage", lambda r, out, name, scaled=False: name)
    monkeypatch.setattr(m2b.g1, "final_summary", lambda text, case: ({}, None))
    monkeypatch.setattr(ev.diag, "run", lambda name, stage, out: {"name": name})

    def period(stage, out, f):
        if stage == m2b.dp.STAGE_DIR:
            return {"period_min_ps": base if f == 1.0 else m2a}
        if stage == "run":
            return {"period_min_ps": new if f == m2b.FACTOR else 1600.0}
        return {"period_min_ps": 1710.0 if f == m2b.FACTOR else 1580.0}
    monkeypatch.setattr(m2b, "period", period)
    ev.main(tmp_path / "run", tmp_path / "ctl", tmp_path / "eval")
    doc = json.loads((tmp_path / "eval" / "result.json").read_text(encoding="utf-8"))
    assert doc["verdict"] == verdict
    if verdict != "INVALID":
        assert doc["recovery"] == pytest.approx((m2a - new) / (m2a - base))
        r = doc["reported"]
        assert r["control_p_ps"] == 1710.0 and r["control_recovery"] == pytest.approx((m2a - 1710.0) / (m2a - base))
        assert r["df_up_1_on_control_layout"]["period_min_ps"] == 1580.0
        assert r["gain_over_m2e_ps"] == pytest.approx(1797.39 - new)
        assert r["diag_df_up_1.0"] == {"run": {"name": "run"}, "control": {"name": "control"}}
