import hashlib
import importlib.util
import io
import json
import tarfile
from pathlib import Path
from types import SimpleNamespace

import pytest

HERE = Path(__file__).resolve().parent
_spec = importlib.util.spec_from_file_location("m2c_evaluate", HERE / "evaluate.py")
ev = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(ev)
G1 = ev.load_g1()
SPLIT_OK = ("INFO(OR): split topology 5_route total=178 valid=104 equivalent=74 violated=0 repaired=0 x=0\n"
            + ev.LEF_LOADED + "created 41 layers, 14 vias\n")


def fake_run(tmp_path, *, diff=ev.LEF_DIFF, split=SPLIT_OK, lef="patched lef", grt=ev.LEF_LOADED,
             before=ev.LEF_CHECKS["tech_lef_before_check.txt"], unsealed=(), tar_skip=(), override=None):
    """A download with the M2c record files sealed and a results archive whose partition files hash as pinned."""
    run = tmp_path / "run"
    rec = run / "record"
    files = {"tech_lef_before_check.txt": before,
             "tech_lef_after_check.txt": ev.LEF_CHECKS["tech_lef_after_check.txt"], "hb_spacing_patch.diff": diff,
             ev.LEF_AFTER[0]: lef}
    for case in ("gcd", "ibex"):
        for log in ("5_2_route.log", "6_report.log"):
            files[f"flow_logs/asap7_3D/{case}/openroad/{log}"] = split
        files[f"flow_logs/asap7_3D/{case}/openroad/5_1_grt.log"] = grt
    files |= override or {}
    for name, text in files.items():
        (rec / name).parent.mkdir(parents=True, exist_ok=True)
        (rec / name).write_text(text, encoding="utf-8", newline="\n")
    seal = "".join(f"{hashlib.sha256(t.encode()).hexdigest()}  record/{n}\n" for n, t in files.items()
                   if n not in unsealed)
    (rec / "complete.txt").write_text("G1 artifacts complete: m2c-v1-r1\n" + seal, encoding="utf-8", newline="\n")
    with tarfile.open(run / "flow_results.tgz", "w:gz") as tar:
        for name in (n for n in ev.G1B_PARTITION if n not in tar_skip):
            data = name.encode()
            info = tarfile.TarInfo(name)
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))
    return run


@pytest.fixture
def pins(monkeypatch):
    monkeypatch.setattr(ev, "G1B_PARTITION", {n: hashlib.sha256(n.encode()).hexdigest() for n in ev.G1B_PARTITION})
    monkeypatch.setattr(ev, "LEF_AFTER", (ev.LEF_AFTER[0], hashlib.sha256(b"patched lef").hexdigest()))


def row(vias=399, drc=0, crossing=(374, 1)):
    tiers = {"Upper_Bottom": crossing[0], "Upper_Bottom_IO": crossing[1]}
    return {"cases": {c: {"metrics": {"bond_vias": vias, "drc_markers": drc},
                          "reported": {"cross_tier_breakdown": tiers}} for c in ("gcd", "ibex")},
            "final_outputs_sha256": {}}


def test_lef_diff_is_the_three_spacing_rules():
    changed = [line for line in ev.LEF_DIFF.splitlines() if line.startswith(">")]
    assert changed == [">   SPACING 0.032 ;", ">     SPACING 0.064 BY 0.064 ;", ">   SAMENET hb_layer hb_layer 0.032 ;"]


def test_controls_pass_on_a_consistent_run(tmp_path, pins):
    assert ev.m2c_controls(fake_run(tmp_path), row(), G1) == []


@pytest.mark.parametrize(("kwargs", "vias", "expect"), [
    ({"diff": ev.LEF_DIFF.replace("0.064 BY 0.064", "0.1 BY 0.1")}, 399, "not the three registered"),
    ({"split": SPLIT_OK.replace("violated=0", "violated=2")}, 399, "split-topology"),
    ({"split": "no such line\n"}, 399, "split-topology"),
    ({"split": SPLIT_OK.replace("2A6M7M_add", "2A6M7M")}, 399, "patched tech LEF"),
    ({"split": SPLIT_OK.replace("total=178 valid=104 equivalent=74", "total=0 valid=0 equivalent=0")}, 399,
     "split-topology"),
    ({"split": SPLIT_OK.replace("valid=104", "valid=103")}, 399, "split-topology"),
    ({"lef": "other lef"}, 399, "bytes differ"),
    ({"grt": "no load line\n"}, 399, "5_1_grt.log does not show"),
    ({"before": "asap7_tech_1x_2A6M7M_add.lef: FAILED\n"}, 399, "differs from its pin"),
    ({"unsealed": ("hb_spacing_patch.diff",)}, 399, "hb_spacing_patch.diff is not sealed"),
    ({}, 374, "374 inter-tier vias for 375 nets"),
])
def test_controls_flag_each_broken_condition(tmp_path, pins, kwargs, vias, expect):
    assert any(expect in p for p in ev.m2c_controls(fake_run(tmp_path, **kwargs), row(vias), G1))


@pytest.mark.parametrize("case", ["gcd", "ibex"])
@pytest.mark.parametrize(("log", "text", "expect"), [
    ("5_2_route.log", SPLIT_OK.replace("violated=0", "violated=1"), "5_2_route.log: no split-topology"),
    ("6_report.log", SPLIT_OK.replace("violated=0", "violated=1"), "6_report.log: no split-topology"),
    ("6_report.log", SPLIT_OK.replace("2A6M7M_add", "2A6M7M"), "6_report.log does not show"),
    ("5_1_grt.log", "no load line\n", "5_1_grt.log does not show"),
])
def test_each_case_and_log_is_checked_alone(tmp_path, pins, case, log, text, expect):
    run = fake_run(tmp_path, override={f"flow_logs/asap7_3D/{case}/openroad/{log}": text})
    problems = ev.m2c_controls(run, row(), G1)
    assert len(problems) == 1 and problems[0].startswith(f"{case} ") and expect in problems[0]


def test_checker_pin_mismatch_stops(monkeypatch):
    monkeypatch.setattr(ev, "G1_CHECKER_SHA256", "0" * 64)
    with pytest.raises(SystemExit, match="checker changed"):
        ev.load_g1()


def test_controls_flag_a_changed_partition(tmp_path, pins, monkeypatch):
    first = next(iter(ev.G1B_PARTITION))
    monkeypatch.setitem(ev.G1B_PARTITION, first, "0" * 64)
    assert any("differs from G1b" in p for p in ev.m2c_controls(fake_run(tmp_path), row(), G1))


@pytest.mark.parametrize(("drc", "problems", "verdict"), [(0, [], "PASS"), (3, [], "FAIL"), (0, ["x"], "INVALID")])
def test_main_verdict(tmp_path, monkeypatch, drc, problems, verdict):
    g1b = {"replicates": [{"cases": {"gcd": {}, "ibex": {}}, "final_outputs_sha256": {}}]}
    ref = tmp_path / "g1b.json"
    ref.write_text(json.dumps(g1b), encoding="utf-8")
    monkeypatch.setattr(ev, "G1B", ref)
    monkeypatch.setattr(ev, "G1B_SHA256", hashlib.sha256(ref.read_bytes()).hexdigest())
    monkeypatch.setattr(ev, "load_g1", lambda: SimpleNamespace(replicate=lambda run: row(drc=drc), json_value=str))
    monkeypatch.setattr(ev, "m2c_controls", lambda run, r, g1: list(problems))
    ev.main(tmp_path / "run", tmp_path / "out")
    doc = json.loads((tmp_path / "out" / "result.json").read_text(encoding="utf-8"))
    assert doc["verdict"] == verdict and doc["problems"] == problems


def test_unsealed_record_still_runs_later_controls(tmp_path, pins):
    problems = ev.m2c_controls(fake_run(tmp_path, unsealed=(ev.LEF_AFTER[0],), grt=""), row(), G1)
    assert any("not sealed" in p for p in problems) and any("5_1_grt.log" in p for p in problems)


def test_missing_partition_member_is_invalid_in_main(tmp_path, pins, monkeypatch):
    run = fake_run(tmp_path, tar_skip=(next(iter(ev.G1B_PARTITION)),))
    ref = tmp_path / "g1b.json"
    ref.write_text(json.dumps({"replicates": [{}]}), encoding="utf-8")
    monkeypatch.setattr(ev, "G1B", ref)
    monkeypatch.setattr(ev, "G1B_SHA256", hashlib.sha256(ref.read_bytes()).hexdigest())
    monkeypatch.setattr(ev, "load_g1", lambda: SimpleNamespace(replicate=lambda r: row(), json_value=str,
                                                               download=G1.download))
    ev.main(run, tmp_path / "out")
    doc = json.loads((tmp_path / "out" / "result.json").read_text(encoding="utf-8"))
    assert doc["verdict"] == "INVALID" and doc["problems"][0].startswith("KeyError")


def test_main_invalid_when_replicate_raises(tmp_path, monkeypatch):
    ref = tmp_path / "g1b.json"
    ref.write_text(json.dumps({"replicates": [{}]}), encoding="utf-8")
    monkeypatch.setattr(ev, "G1B", ref)
    monkeypatch.setattr(ev, "G1B_SHA256", hashlib.sha256(ref.read_bytes()).hexdigest())

    def broken(run):
        raise ValueError("seal mismatch")
    monkeypatch.setattr(ev, "load_g1", lambda: SimpleNamespace(replicate=broken, json_value=str))
    ev.main(tmp_path / "run", tmp_path / "out")
    doc = json.loads((tmp_path / "out" / "result.json").read_text(encoding="utf-8"))
    assert doc["verdict"] == "INVALID" and doc["problems"] == ["ValueError: seal mismatch"]


def test_controls_flag_no_crossing_nets(tmp_path, pins):
    assert any("for 0 nets" in p for p in ev.m2c_controls(fake_run(tmp_path), row(crossing=(0, 0)), G1))
