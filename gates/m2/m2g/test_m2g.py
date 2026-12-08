"""M2g evaluator checks on synthetic downloads (no Docker, no Kaggle files), and the runner pin."""
import hashlib
import io
import json
import re
import tarfile
from pathlib import Path

import pytest

import evaluate as ev

m2b, m2e, m2f = ev.m2b, ev.m2e, ev.m2f
SPLIT_SUMMARY = "mode disabled_pass_through\ncandidate_nets 0\nsplit_nets 0\n"


G1B_IO = ("IO-PARTITION: TritonPart label 0 -> bottom, label 1 -> upper",   # G1b's own 2_4_floorplan_io.log
          "IO-PARTITION: ports upper=18 bottom=246 total=264 source=./results/asap7_3D/ibex/openroad/partition.txt")


PART = b"u.x\\[0\\] 0\nv 1\nboot_addr_i[0] 1\n"   # escaped as TritonPart writes it; a port line too
INVERTED_V = b" INVx1_ASAP7_75t_R_upper \\u.x[0]  (.A(a));\n NAND2x1_ASAP7_75t_R_bottom v (.A(a),\n .B(b));\n"
G1B_V = INVERTED_V.replace(b"_upper", b"_TMP").replace(b"_bottom", b"_upper").replace(b"_TMP", b"_bottom")


def fake(tmp_path, *, patch=ev.PATCH_LINE, views=ev.VIEWS_LINES, io_lines=ev.IO_LINES, partition=PART,
         view_v=INVERTED_V):
    run = tmp_path / "m2g-v1-r1"
    rec = run / "record"
    for name, text in ((m2f.SPLIT_SUMMARY, SPLIT_SUMMARY), (m2f.SPLIT_LOG, f"x\n{m2f.SPLIT_LOG_LINE}\n"),
                       (m2e.VIEWS, "\n".join(("x", *views, "y")) + "\n"), (ev.PATCH, patch),
                       (ev.IO_LOG, "\n".join(("x", *io_lines)) + "\n")):
        (rec / name).parent.mkdir(parents=True, exist_ok=True)
        (rec / name).write_text(text, newline="\n")
    members = {n: b"" for n in m2e.G1B_TRITONPART}
    members[m2b.RESULTS + "partition.txt"] = partition
    members[m2b.RESULTS + "6_final.v"] = b" BUFx2 _1_ (.A(x));\n"
    members[ev.VIEW_V] = view_v
    with tarfile.open(run / "flow_results.tgz", "w:gz") as tar:
        for name, data in members.items():
            info = tarfile.TarInfo(name)
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))
    return run


@pytest.fixture(autouse=True)
def pins(monkeypatch):
    empty = hashlib.sha256(b"").hexdigest()
    monkeypatch.setattr(m2e, "G1B_TRITONPART", {n: empty for n in m2e.G1B_TRITONPART})
    monkeypatch.setattr(m2f, "G1B_FINAL_PARTITION", hashlib.sha256(PART).hexdigest())
    monkeypatch.setattr(ev, "INVERTED_COUNTS", {("0", "upper"): 1, ("1", "bottom"): 1})
    monkeypatch.setattr(m2b, "controls", lambda run, kind: [])


def test_runner_matches_its_pin():
    data = (Path(ev.__file__).parent / "run_m2g.sh").read_bytes()
    assert hashlib.sha256(data).hexdigest() == ev.RUNNER_SHA256


def test_registration_state_requires_the_patch_and_m2g_ids():
    assert {ev.PATCH, ev.IO_LOG, m2e.VIEWS} <= set(m2b.READ)
    assert set(m2b.SCRIPT_SHA256) == {"run_m2g.sh", "rs_lib.sh", "add_layers.py", "scale_lib.py"}
    assert m2b.RUN_ID == {"run": r"m2g-v1-r\d+(-a2)?"}


def test_valid_download_passes(tmp_path):
    assert ev.check(fake(tmp_path)) == []


@pytest.mark.parametrize(("kw", "msg"), [
    ({"patch": "897:  set adjusted_part_map [::pin3d::choose_partition_orientation x]\n"}, "orientation patch"),
    ({"views": m2f.G1B_VIEWS_LINES}, "inverted orientation"),   # G1b's tier counts: the patch did not act
    ({"io_lines": G1B_IO}, "I/O pins"),
    ({"view_v": G1B_V}, "not the inverted orientation"),   # logs and patch as expected, netlist not inverted
    ({"partition": PART + b"w 0\n"}, "TritonPart's own"),
])
def test_each_break_is_flagged(tmp_path, kw, msg):
    bad = ev.check(fake(tmp_path, **kw))
    assert len(bad) == 1 and msg in bad[0]


def test_tier_counts_unescapes_partition_names_and_skips_ports():
    assert ev.tier_counts(INVERTED_V, PART) == {("0", "upper"): 1, ("1", "bottom"): 1}


def test_generated_kernel_matches_the_evaluator_pins():
    launch = Path(ev.__file__).parent / "runs" / "kernels" / "open3d-m2g-v1-r1" / "launch.json"
    if not launch.is_file():
        pytest.skip("kernel not generated (dry/rs/make_notebooks.py --m2g m2g-v1-r1)")
    doc = json.loads(launch.read_text(encoding="utf-8"))
    assert doc["sha256"] == m2b.SCRIPT_SHA256 and re.fullmatch(m2b.RUN_ID["run"], doc["env"]["G1_RUN_ID"])


def test_failed_download_controls_stop_early(tmp_path, monkeypatch):
    monkeypatch.setattr(m2b, "controls", lambda run, kind: ["record/complete.txt is not sealed for this run id"])
    assert ev.check(fake(tmp_path)) == ["record/complete.txt is not sealed for this run id"]
