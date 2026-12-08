"""M2h evaluator checks on synthetic downloads and the real M2g download (no Docker, no Kaggle push)."""
import hashlib
import importlib.util
import io
import json
import re
import tarfile
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
_spec = importlib.util.spec_from_file_location("m2h_evaluate", HERE / "evaluate.py")
ev = importlib.util.module_from_spec(_spec)   # loaded by path so pytest with m2g never collides on sys.modules["evaluate"]
_spec.loader.exec_module(ev)

m2b, m2e, m2f, m2g = ev.m2b, ev.m2e, ev.m2f, ev.m2g
SPLIT_SUMMARY = "mode disabled_pass_through\ncandidate_nets 0\nsplit_nets 0\n"
PART = b"u.x\\[0\\] 0\nv 1\nboot_addr_i[0] 1\n"
INVERTED_V = b" INVx1_ASAP7_75t_R_upper \\u.x[0]  (.A(a));\n NAND2x1_ASAP7_75t_R_bottom v (.A(a),\n .B(b));\n"

LG_SEED2 = (
    "improve_placement\n"
    f"{ev.SEED_LOG_LINE}\n"
    f"{ev.SEED_END_PREFIX} improvement is 2.100000 percent.\n"
    f"{ev.IMPROVE_RESULTS}\n"
    "optimize_mirroring\n"
)
LG_SEED1 = LG_SEED2.replace(ev.SEED_LOG_LINE, "[INFO DPL-0401] Setting random seed to 1.")
LG_NO_END = f"improve_placement\n{ev.SEED_LOG_LINE}\noptimize_mirroring\n"
LG_TWO_SEEDS = LG_SEED2.replace(ev.SEED_LOG_LINE, f"{ev.SEED_LOG_LINE}\n[INFO DPL-0401] Setting random seed to 1.")
LG_ERROR_AFTER_END = LG_SEED2.replace(ev.IMPROVE_RESULTS, f"[ERROR DPL-0999] failed\n{ev.IMPROVE_RESULTS}")
LG_NO_RESULTS = LG_SEED2.replace(f"{ev.IMPROVE_RESULTS}\n", "")

DEF_M2G_LIKE = (
    b"VERSION 5.8 ;\nDESIGN ibex_core ;\n"
    b"COMPONENTS 2 ;\n"
    b"    - _1_ INVx1_ASAP7_75t_R_bottom + SOURCE DIST + PLACED ( 100 200 ) N ;\n"
    b"    - _2_ NAND2x1_ASAP7_75t_R_upper + PLACED ( 300 400 ) FS ;\n"
    b"END COMPONENTS\nEND DESIGN\n"
)
DEF_MOVED = DEF_M2G_LIKE.replace(b"( 100 200 )", b"( 154 200 )")
DEF_SAME_PLACEMENT_DIFF_HEADER = b"# header changed\n" + DEF_M2G_LIKE
DEF_TRUNCATED = (
    b"VERSION 5.8 ;\nCOMPONENTS 2 ;\n"
    b"    - _1_ INVx1_ASAP7_75t_R_bottom + PLACED ( 100 200 ) N ;\n"
    b"END COMPONENTS\n"
)
DEF_UNPLACED = (
    b"VERSION 5.8 ;\nCOMPONENTS 2 ;\n"
    b"    - _1_ INVx1_ASAP7_75t_R_bottom + PLACED ( 100 200 ) N ;\n"
    b"    - _2_ NAND2x1_ASAP7_75t_R_upper + UNPLACED ;\n"
    b"END COMPONENTS\n"
)
DEF_DUP = (
    b"VERSION 5.8 ;\nCOMPONENTS 2 ;\n"
    b"    - _1_ INVx1_ASAP7_75t_R_bottom + PLACED ( 100 200 ) N ;\n"
    b"    - _1_ NAND2x1_ASAP7_75t_R_upper + PLACED ( 300 400 ) FS ;\n"
    b"END COMPONENTS\n"
)
DEF_EMPTY = b"VERSION 5.8 ;\nCOMPONENTS 0 ;\nEND COMPONENTS\n"
DEF_EXTRA_UNPLACED = DEF_MOVED.replace(b"END COMPONENTS", b"    - _3_ BUFx2_ASAP7_75t_R_upper + UNPLACED ;\nEND COMPONENTS")
DEF_ONE_DECLARED_PLUS_EXTRA = DEF_EXTRA_UNPLACED.replace(b"COMPONENTS 2 ;", b"COMPONENTS 1 ;").replace(
    b"    - _2_ NAND2x1_ASAP7_75t_R_upper + PLACED ( 300 400 ) FS ;\n", b"")
ODB_M2G_LIKE = b"fake-odb-m2g"
ODB_MOVED = b"fake-odb-m2h"


def fake(tmp_path, *, patch=m2g.PATCH_LINE, seed_patch=ev.SEED_PATCH_LINE, lg_bot=LG_SEED2, lg_up=LG_SEED2,
         odb=ODB_MOVED, def_bytes=DEF_MOVED):
    run = tmp_path / "m2h-v1-r1"
    rec = run / "record"
    files = (
        (m2f.SPLIT_SUMMARY, SPLIT_SUMMARY),
        (m2f.SPLIT_LOG, f"x\n{m2f.SPLIT_LOG_LINE}\n"),
        (m2e.VIEWS, "\n".join(("x", *m2g.VIEWS_LINES, "y")) + "\n"),
        (m2g.PATCH, patch),
        (m2g.IO_LOG, "\n".join(("x", *m2g.IO_LINES)) + "\n"),
        (ev.SEED_PATCH, seed_patch),
        (ev.LG_BOTTOM, lg_bot),
        (m2b.LG_UPPER, lg_up),
    )
    for name, text in files:
        (rec / name).parent.mkdir(parents=True, exist_ok=True)
        (rec / name).write_text(text, encoding="utf-8", newline="\n")
    members = {n: b"" for n in m2e.G1B_TRITONPART}
    members[m2b.RESULTS + "partition.txt"] = PART
    members[m2b.RESULTS + "6_final.v"] = b" BUFx2 _1_ (.A(x));\n"
    members[m2g.VIEW_V] = INVERTED_V
    members[ev.FINAL_ODB] = odb
    members[ev.FINAL_DEF] = def_bytes
    with tarfile.open(run / "flow_results.tgz", "w:gz") as tar:
        for name, data in members.items():
            info = tarfile.TarInfo(name)
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))
    return run


@pytest.fixture
def synthetic_pins(monkeypatch):
    empty = hashlib.sha256(b"").hexdigest()
    monkeypatch.setattr(m2e, "G1B_TRITONPART", {n: empty for n in m2e.G1B_TRITONPART})
    monkeypatch.setattr(m2f, "G1B_FINAL_PARTITION", hashlib.sha256(PART).hexdigest())
    monkeypatch.setattr(m2g, "INVERTED_COUNTS", {("0", "upper"): 1, ("1", "bottom"): 1})
    monkeypatch.setattr(ev, "M2G_FINAL_ODB_SHA256", hashlib.sha256(ODB_M2G_LIKE).hexdigest())
    monkeypatch.setattr(ev, "M2G_PLACEMENT_SHA256", ev.placement_digest(DEF_M2G_LIKE)[1])
    monkeypatch.setattr(m2b, "controls", lambda run, kind: [])


def test_runner_matches_its_pin():
    data = (HERE / "run_m2h.sh").read_bytes()
    assert b"\r\n" not in data
    assert hashlib.sha256(data).hexdigest() == ev.RUNNER_SHA256


def test_registration_state_requires_m2h_files_and_ids():
    assert {ev.SEED_PATCH, ev.LG_BOTTOM, m2b.LG_UPPER, m2g.PATCH, m2g.IO_LOG, m2e.VIEWS} <= set(m2b.READ)
    assert set(m2b.SCRIPT_SHA256) == {"run_m2h.sh", "rs_lib.sh", "add_layers.py", "scale_lib.py"}
    assert m2b.RUN_ID == {"run": r"m2h-v1-r\d+(-a2)?"}


def test_valid_download_passes(tmp_path, synthetic_pins):
    assert ev.check(fake(tmp_path)) == []


@pytest.mark.parametrize(("kw", "msg"), [
    ({"seed_patch": "57:[catch { improve_placement } ]\n"}, "placement seed patch"),
    ({"seed_patch": "57:[catch { improve_placement -random_seed 1 } ]\n"}, "placement seed patch"),
    ({"lg_bot": LG_SEED1}, "3_4_lg_bottom.log"),
    ({"lg_bot": LG_NO_END}, "3_4_lg_bottom.log"),
    ({"lg_up": LG_SEED1}, "3_5_lg_upper.log"),
    ({"lg_up": LG_TWO_SEEDS}, "3_5_lg_upper.log"),
    ({"lg_up": LG_ERROR_AFTER_END}, "3_5_lg_upper.log"),
    ({"lg_bot": LG_NO_RESULTS}, "3_4_lg_bottom.log"),
    ({"def_bytes": DEF_EXTRA_UNPLACED}, "placement check failed"),
    ({"def_bytes": DEF_ONE_DECLARED_PLUS_EXTRA}, "placement check failed"),
    ({"odb": ODB_M2G_LIKE}, "6_final.odb is identical to M2g"),
    ({"def_bytes": DEF_M2G_LIKE}, "6_final.def cell placement is identical to M2g"),
    ({"def_bytes": DEF_SAME_PLACEMENT_DIFF_HEADER}, "6_final.def cell placement is identical to M2g"),
    ({"def_bytes": DEF_TRUNCATED}, "placement check failed"),
    ({"def_bytes": DEF_UNPLACED}, "placement check failed"),
    ({"def_bytes": DEF_DUP}, "placement check failed"),
    ({"def_bytes": DEF_EMPTY}, "placement check failed"),
    ({"patch": "897:  set adjusted_part_map [::pin3d::choose_partition_orientation x]\n"}, "orientation patch"),
])
def test_each_break_is_flagged(tmp_path, synthetic_pins, kw, msg):
    bad = ev.check(fake(tmp_path, **kw))
    assert len(bad) == 1 and msg in bad[0]


def test_multiple_post_seal_failures_all_reported_l127(tmp_path, synthetic_pins):
    run = fake(tmp_path, patch="wrong\n", seed_patch="wrong\n", lg_bot=LG_SEED1, lg_up=LG_SEED1,
               odb=ODB_M2G_LIKE, def_bytes=DEF_M2G_LIKE)
    bad = ev.check(run)
    expected = ("orientation patch", "placement seed patch", "3_4_lg_bottom.log",
                "3_5_lg_upper.log", "6_final.odb", "6_final.def")
    assert len(bad) == len(expected)
    for token in expected:
        assert any(token in item for item in bad), f"missing {token!r} in {bad}"


def test_failed_download_controls_stop_early(tmp_path, monkeypatch):
    monkeypatch.setattr(m2b, "controls", lambda run, kind: ["record/complete.txt is not sealed for this run id"])
    assert ev.check(tmp_path / "missing_run") == ["record/complete.txt is not sealed for this run id"]


def test_real_m2g_download_fails_all_new_checks(monkeypatch):
    real_m2g = HERE.parent / "m2g" / "runs" / "m2g-v1-r1"
    if not real_m2g.is_dir():
        pytest.skip("real M2g download absent (gates/m2/m2g/runs/m2g-v1-r1)")
    # 1. With real download controls: stops early on run id / seal mismatch (L127).
    unpatched = ev.check(real_m2g)
    assert unpatched == ["record/complete.txt is not sealed for this run id"]
    # 2. Bypassing only m2b.controls so every file reader runs on real M2g artifacts:
    #    M2g's own orientation/partition/split checks pass, and all 5 new M2h checks fail together.
    monkeypatch.setattr(m2b, "controls", lambda run, kind: [])
    bad = ev.check(real_m2g)
    expected = (ev.SEED_PATCH, "3_4_lg_bottom.log", "3_5_lg_upper.log", "6_final.odb", "6_final.def")
    assert len(bad) == len(expected), f"unexpected problems on real M2g download: {bad}"
    for token in expected:
        assert any(token in item for item in bad), f"missing {token!r} in {bad}"


def test_make_notebooks_m2h_matches_evaluator_pins(tmp_path):
    mn_path = HERE.parents[2] / "dry" / "rs" / "make_notebooks.py"
    spec = importlib.util.spec_from_file_location("make_notebooks_for_m2h", mn_path)
    mn = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mn)
    mn.main([str(tmp_path), "--m2h", "m2h-v1-r1"])
    doc = json.loads((tmp_path / "open3d-m2h-v1-r1" / "launch.json").read_text(encoding="utf-8"))
    assert doc["sha256"] == m2b.SCRIPT_SHA256
    assert re.fullmatch(m2b.RUN_ID["run"], doc["env"]["G1_RUN_ID"])
