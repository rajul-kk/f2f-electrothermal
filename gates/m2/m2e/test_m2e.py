"""M2e partition writer and evaluator controls, on synthetic files (no Docker, no downloads)."""
import hashlib
import io
import json
import tarfile

import evaluate as ev
import make_partition as mp
import pytest

NETLIST = """module top (a,
    y);
 input a;
 output y;
 wire n1;
 wire \\n2[0] ;
 INVx1_ASAP7_75t_R u1 (.A(a),
    .Y(n1));
 INVx1_ASAP7_75t_R \\u2[0]  (.A(n1),
    .Y(\\n2[0] ));
 INVx1_ASAP7_75t_R u3 (.A(\\n2[0] ),
    .Y(y));
endmodule
"""
LEF = "MACRO INVx1_ASAP7_75t_R\n  CLASS CORE ;\n  SIZE 0.2 BY 0.27 ;\nEND INVx1_ASAP7_75t_R\n"
PART = "a  0  \ny  1  \nu1  0  \nu2\\[0\\]  1  \nu3  1  \n"


def sha(text):
    return hashlib.sha256(text.encode()).hexdigest()


@pytest.fixture
def files(tmp_path, monkeypatch):
    (tmp_path / "lef").mkdir()
    (tmp_path / "lef" / "x.lef").write_text(LEF, newline="\n")
    for name, text in (("part.txt", PART), ("net.v", NETLIST)):
        (tmp_path / name).write_text(text, newline="\n")
    monkeypatch.setattr(mp, "PARTITION_SHA256", sha(PART))
    monkeypatch.setattr(mp, "NETLIST_SHA256", sha(NETLIST))
    # u1 (0) - n1 - u2 (1) - n2 - u3 (1); port a and y count as partition 0: cut nets n1 and y's net
    monkeypatch.setattr(mp, "TRITONPART", {"cut": 2, "ratio0": 1 / 3})
    return tmp_path


def run_mp(d, down, up=None, capsys=None):
    (d / "down.txt").write_text("".join(f"{n}\n" for n in down))
    args = [d / "part.txt", d / "net.v", d / "lef", d / "out.txt", d / "down.txt"]
    if up is not None:
        (d / "up.txt").write_text("".join(f"{n}\n" for n in up))
        args.append(d / "up.txt")
    mp.main(*args)
    return json.loads(capsys.readouterr().out)


def test_relabels_only_the_moved_label_bytes(files, capsys):
    doc = run_mp(files, ["u2[0]"], capsys=capsys)
    out = (files / "out.txt").read_bytes()
    assert out == PART.replace("u2\\[0\\]  1", "u2\\[0\\]  0").encode()
    assert doc["out_sha256"] == hashlib.sha256(out).hexdigest()
    assert doc["before"]["cut"] == 2 and doc["after"]["cut"] == 2   # n1 healed, n2 cut
    assert doc["after"]["instances"] == {"0": 2, "1": 1}
    assert doc["after"]["ratio0"] == pytest.approx(2 / 3)


def test_swap_moves_both_ways(files, capsys):
    doc = run_mp(files, ["u3"], up=["u1"], capsys=capsys)
    assert (doc["moved_down"], doc["moved_up"]) == (1, 1)
    assert b"u1  1  \n" in (files / "out.txt").read_bytes()


@pytest.mark.parametrize("down", [["u1"], ["a"], ["u3", "u3"], ["nope"]])
def test_rejects_bad_move_lists(files, capsys, down):
    with pytest.raises(SystemExit):
        run_mp(files, down, capsys=capsys)


def test_stops_when_tritonpart_numbers_do_not_reproduce(files, monkeypatch, capsys):
    monkeypatch.setattr(mp, "TRITONPART", {"cut": 3, "ratio0": 1 / 3})
    with pytest.raises(SystemExit, match="reproduce"):
        run_mp(files, ["u3"], capsys=capsys)


def test_tiers_reads_escaped_names():
    v = " INVx1_ASAP7_75t_R_upper _1_ (.A(x));\n INVx1_ASAP7_75t_R_bottom \\a[0]$q  (.A(x));\n"
    assert ev.tiers(v) == {"_1_": "upper", "a[0]$q": "bottom"}


def fake_run(tmp_path, *, final=None, patch=ev.TP_PATCH, views=ev.VIEWS_LINES, cell_tier="bottom"):
    run = tmp_path / "run"
    rec = run / "record"
    (rec / ev.VIEWS).parent.mkdir(parents=True)
    (rec / "tier_partition_patch.txt").write_text(patch, newline="\n")
    (rec / ev.VIEWS).write_text("\n".join(("x", *views, "y")) + "\n", newline="\n")
    members = {n: b"" for n in ev.G1B_TRITONPART}
    members[ev.m2b.RESULTS + "partition.txt"] = b"p"
    members[ev.m2b.RESULTS + "6_final.v"] = f" INVx1_ASAP7_75t_R_{cell_tier} _1_ (.A(x));\n".encode()
    with tarfile.open(run / "flow_results.tgz", "w:gz") as tar:
        for name, data in members.items():
            info = tarfile.TarInfo(name)
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))
    return run


@pytest.fixture
def pins(monkeypatch):
    empty = hashlib.sha256(b"").hexdigest()
    monkeypatch.setattr(ev, "G1B_TRITONPART", {n: empty for n in ev.G1B_TRITONPART})
    monkeypatch.setattr(ev, "PARTITION_SHA256", hashlib.sha256(b"p").hexdigest())


def test_m2e_controls_pass_on_a_consistent_run(tmp_path, pins):
    assert ev.m2e_controls(fake_run(tmp_path), ["_1_", "_gone_"]) == ([], 1)


def test_m2e_controls_flag_a_netlist_without_moved_cells(tmp_path, pins):
    bad, present = ev.m2e_controls(fake_run(tmp_path), ["_gone_"])
    assert present == 0 and "test nothing" in bad[0]


@pytest.mark.parametrize(("kw", "msg"), [
    ({"patch": "193:file copy -force x\n"}, "patch"),
    ({"views": ev.VIEWS_LINES[:1]}, "orientation"),
    ({"cell_tier": "upper"}, "upper tier"),
])
def test_m2e_controls_flag_each_break(tmp_path, pins, kw, msg):
    bad, _ = ev.m2e_controls(fake_run(tmp_path, **kw), ["_1_"])
    assert len(bad) == 1 and msg in bad[0]


def test_m2e_controls_flag_partition_and_tritonpart(tmp_path, pins, monkeypatch):
    monkeypatch.setattr(ev, "PARTITION_SHA256", "0" * 64)
    monkeypatch.setattr(ev, "G1B_TRITONPART", {n: "0" * 64 for n in ev.G1B_TRITONPART})
    bad, _ = ev.m2e_controls(fake_run(tmp_path), ["_1_"])
    assert any("TritonPart" in b for b in bad) and any("shipped" in b for b in bad)


def test_m2e_controls_missing_evidence_is_a_problem(tmp_path, pins):
    run = fake_run(tmp_path)
    (run / "flow_results.tgz").unlink()
    bad, present = ev.m2e_controls(run, ["_1_"])
    assert present is None and "missing or unreadable" in bad[0]


@pytest.mark.parametrize(("base", "m2a", "new", "verdict"), [
    (1574.83, 1725.61, 1650.0, "PASS"),      # recovery 0.502
    (1574.83, 1725.61, 1700.0, "FAIL"),      # recovery 0.170
    (1574.0, 1725.61, 1650.0, "INVALID"),    # G1b re-measured off M2a's pinned baseline
])
def test_main_scores_recovery_from_the_remeasured_baselines(tmp_path, monkeypatch, base, m2a, new, verdict):
    m2b = ev.m2b
    run = tmp_path / "run"
    (run / "record" / m2b.SUMMARY).parent.mkdir(parents=True)
    (run / "record" / m2b.SUMMARY).write_text("", encoding="utf-8")
    monkeypatch.setattr(m2b, "scaled_reference", lambda: 1736.73)
    monkeypatch.setattr(m2b, "controls", lambda r, kind: [])
    monkeypatch.setattr(ev, "m2e_controls", lambda r, moved: ([], 400))
    monkeypatch.setattr(m2b.dp, "verify_stage", lambda: None)
    monkeypatch.setattr(m2b, "build_stage", lambda r, out, name, scaled=False: name)
    monkeypatch.setattr(m2b.g1, "final_summary", lambda text, case: ({}, None))

    def period(stage, out, f):
        if stage == m2b.dp.STAGE_DIR:
            return {"period_min_ps": base if f == 1.0 else m2a}
        return {"period_min_ps": (new if f == m2b.FACTOR else 1600.0) if stage == "run" else 1700.0}
    monkeypatch.setattr(m2b, "period", period)
    ev.main(run, tmp_path / "eval")
    doc = json.loads((tmp_path / "eval" / "result.json").read_text(encoding="utf-8"))
    assert doc["verdict"] == verdict
    if verdict != "INVALID":
        assert doc["recovery"] == pytest.approx((m2a - new) / (m2a - base))
