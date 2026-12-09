"""M2j arm A checks: patch lines, rule values, notebook packaging, DRC split and evaluator verdicts on synthetic DRC
reports and the real M2g download (no Docker, no Kaggle push)."""
import hashlib
import importlib.util
import io
import json
import re
import tarfile
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
_spec = importlib.util.spec_from_file_location("m2j_evaluate", HERE / "evaluate.py")
ev = importlib.util.module_from_spec(_spec)   # loaded by path so pytest with other gates never collides
_spec.loader.exec_module(ev)

m2b, m2c, m2e, m2f, m2g = ev.m2b, ev.m2c, ev.m2e, ev.m2f, ev.m2g
SPLIT_SUMMARY = "mode disabled_pass_through\ncandidate_nets 0\nsplit_nets 0\n"
PART = b"u.x\\[0\\] 0\nv 1\nboot_addr_i[0] 1\n"
INVERTED_V = b" INVx1_ASAP7_75t_R_upper \\u.x[0]  (.A(a));\n NAND2x1_ASAP7_75t_R_bottom v (.A(a),\n .B(b));\n"
FAKE_LEF = b"patched-0.200um-lef\n"
S8_CONFIG_SHA256 = "e331a03addecde361252cb46d6a0bc4333559a1416270062762eba79bb5f40c5"

MARKER_HB = (
    "violation type: Cut Spacing\n"
    "\tsrcs: net:_10431_ net:_11192_\n"
    "\tbbox = (8.9920, 8.8640) - (9.2160, 9.7280) on Layer hb_layer\n"
)
MARKER_M7 = (
    "violation type: Short\n"
    "\tsrcs: net:a net:b\n"
    "\tbbox = (1.0000, 1.0000) - (1.1000, 1.1000) on Layer M7\n"
)


def make_summary(drc=0, bond_vias=410, upper_bottom=374, upper_bottom_io=1):
    return (
        "=== OpenROAD Pin3DFlow – Final Metrics ===\n"
        "Out dir     : ./logs/asap7_3D/ibex/openroad\n"
        "Core Area                2735.29\n"
        "StdCell Area             1500.00\n"
        "Total Power              0.0145\n"
        "Wire Length              200000.0\n"
        "WNS                      -10.50\n"
        "TNS                      -100.0\n"
        f"DRC Violations           {drc}\n"
        "FEP Violations           10\n"
        f"HB VIA Count (Phys)      {bond_vias}\n"
        f"Cross-Tier Nets (All)    {upper_bottom + upper_bottom_io}\n"
        f"Upper_Bottom             {upper_bottom}\n"
        "Upper_IO                 10\n"
        "Bottom_IO                5\n"
        f"Upper_Bottom_IO          {upper_bottom_io}\n"
        "Unknown_Tier             0\n"
    )


def make_route_log(drc=0):
    return (
        "[INFO ORD-0030] Using 4 thread(s).\n"
        f"[INFO DRT-0199]   Number of violations = {drc}.\n"
    )


def make_route_table(cut=(0, 0), short=(0, 0)):
    """A route log ending in OpenROAD's final Viol/Layer table, columns (M7, hb_layer) truncated as in M2g's log."""
    return (make_route_log(drc=sum(cut) + sum(short)) +
            "Viol/Layer          M7 hb..er\n"
            f"Cut Spacing    {cut[0]:>6} {cut[1]:>6}\n"
            f"Short          {short[0]:>6} {short[1]:>6}\n"
            "[INFO DRT-0267] cpu time = 00:00:01\n")


def test_route_hb_markers_reads_m2g_shaped_table():
    tail = make_route_table(cut=(0, 3), short=(1, 0)).split("= 4.\n", 1)[1]
    assert ev.route_hb_markers(tail) == 3
    assert ev.route_hb_markers("Viol/Layer          M1\nShort               1\n") == 0


def make_report_log():
    return (
        f"{m2c.LEF_LOADED}created 41 layers, 14 vias\n"
        f"{ev.download.RCX_LINE}\n"
    )


def fake(tmp_path, *, drc=0, drc_report="", omit_drc_report=False, drc_tsv=None, summary=None, route_log=None,
         grt_log=None, report_log=None, lef_diff=ev.LEF_DIFF, lef_bytes=FAKE_LEF,
         lef_before=m2c.LEF_CHECKS["tech_lef_before_check.txt"],
         lef_after=m2c.LEF_CHECKS["tech_lef_after_check.txt"],
         patch=m2g.PATCH_LINE):
    run = tmp_path / "m2j-a-v1-r1"
    rec = run / "record"
    text_files = {
        m2f.SPLIT_SUMMARY: SPLIT_SUMMARY,
        m2f.SPLIT_LOG: f"x\n{m2f.SPLIT_LOG_LINE}\n",
        m2e.VIEWS: "\n".join(("x", *m2g.VIEWS_LINES, "y")) + "\n",
        m2g.PATCH: patch,
        m2g.IO_LOG: "\n".join(("x", *m2g.IO_LINES)) + "\n",
        "tech_lef_before_check.txt": lef_before,
        "tech_lef_after_check.txt": lef_after,
        "hb_spacing_patch.diff": lef_diff,
        ev.DRC_TSV: f"ibex\t{drc}\n" if drc_tsv is None else drc_tsv,
        m2b.SUMMARY: make_summary(drc=drc) if summary is None else summary,
        ev.GRT_LOG: f"{m2c.LEF_LOADED}created 41 layers, 14 vias\n" if grt_log is None else grt_log,
        ev.ROUTE_LOG: make_route_log(drc=drc) if route_log is None else route_log,
        m2b.REPORT: make_report_log() if report_log is None else report_log,
    }
    if not omit_drc_report:
        text_files[ev.DRC_REPORT] = drc_report
    for name, text in text_files.items():
        (rec / name).parent.mkdir(parents=True, exist_ok=True)
        (rec / name).write_text(text, encoding="utf-8", newline="\n")
    (rec / ev.LEF_AFTER[0]).write_bytes(lef_bytes)
    members = {n: b"" for n in m2e.G1B_TRITONPART}
    members[m2b.RESULTS + "partition.txt"] = PART
    members[m2b.RESULTS + "6_final.v"] = b" BUFx2 _1_ (.A(x));\n"
    members[m2g.VIEW_V] = INVERTED_V
    members[ev.FINAL_ODB] = b"fake-odb-m2j"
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
    monkeypatch.setattr(ev, "LEF_AFTER", (ev.LEF_AFTER[0], hashlib.sha256(FAKE_LEF).hexdigest()))
    monkeypatch.setattr(m2b, "controls", lambda run, kind: [])


def test_runner_matches_its_pin_and_patch_lines():
    data = (HERE / "run_m2j.sh").read_bytes()
    assert b"\r\n" not in data
    assert hashlib.sha256(data).hexdigest() == ev.RUNNER_SHA256
    text = data.decode("utf-8")
    for expected in (
        "s|^  SPACING 0\\.968 ;$|  SPACING 0.168 ;|",
        "s|^    SPACING 1\\.0 BY 1\\.0 ;$|    SPACING 0.2 BY 0.2 ;|",
        "s|^  SAMENET hb_layer hb_layer 0\\.968 ;$|  SAMENET hb_layer hb_layer 0.168 ;|",
        ev.LEF_BEFORE_SHA256,
        ev.LEF_AFTER[1],
        S8_CONFIG_SHA256,
        "^m2j-a-v1-r[0-9]+(-a2)?$",
    ):
        assert expected in text
    assert "sed -i" in text and "HB_LAYER_SPACING_UM ?=" not in text   # config.mk:132 stays at 0.968


def test_rule_values_and_diff_encode_0_200_um_pitch():
    added_lef = [line for line in ev.LEF_DIFF.splitlines() if line.startswith(">")]
    assert added_lef == [
        ">   SPACING 0.168 ;",
        ">     SPACING 0.2 BY 0.2 ;",
        ">   SAMENET hb_layer hb_layer 0.168 ;",
    ]
    assert round(0.032 + 0.168, 6) == ev.PITCH_UM


def test_local_s8_lef_reproduces_after_hash():
    s8_lef = ROOT / "gates" / "g2" / "scratch" / "asap7_tech_1x_2A6M7M_add.lef"
    if not s8_lef.is_file():
        pytest.skip("local S8 LEF copy absent")
    lef_before = s8_lef.read_bytes()
    assert hashlib.sha256(lef_before).hexdigest() == ev.LEF_BEFORE_SHA256
    lef_lines = lef_before.decode("utf-8").splitlines(keepends=True)
    subs = {
        "  SPACING 0.968 ;\n": "  SPACING 0.168 ;\n",
        "    SPACING 1.0 BY 1.0 ;\n": "    SPACING 0.2 BY 0.2 ;\n",
        "  SAMENET hb_layer hb_layer 0.968 ;\n": "  SAMENET hb_layer hb_layer 0.168 ;\n",
    }
    assert sum(line in subs for line in lef_lines) == 3
    lef_after = "".join(subs.get(line, line) for line in lef_lines).encode("utf-8")
    assert hashlib.sha256(lef_after).hexdigest() == ev.LEF_AFTER[1]


def test_registration_state_requires_m2j_files_ids_and_s8_config():
    required = {
        "tech_lef_before_check.txt", "tech_lef_after_check.txt", "hb_spacing_patch.diff", ev.LEF_AFTER[0],
        ev.DRC_TSV, ev.GRT_LOG, ev.ROUTE_LOG, ev.DRC_REPORT, m2g.PATCH, m2g.IO_LOG, m2e.VIEWS,
    }
    assert required <= set(m2b.READ)
    assert set(m2b.SCRIPT_SHA256) == {"run_m2j.sh", "rs_lib.sh", "add_layers.py", "scale_lib.py"}
    assert m2b.RUN_ID == {"run": r"m2j-a-v1-r\d+(-a2)?"}
    assert m2b.S8_CONFIG_SHA256 == S8_CONFIG_SHA256
    assert ev.BAR_MODE == "hb_layer_markers_zero"


def test_valid_zero_and_nonzero_drc_runs_pass_controls(tmp_path, synthetic_pins):
    assert ev.check(fake(tmp_path / "zero", drc=0, drc_report="")) == []
    assert ev.check(fake(tmp_path / "one", drc=1, drc_report=MARKER_HB)) == []
    assert ev.check(fake(tmp_path / "table", drc=2, drc_report=MARKER_HB + MARKER_M7,
                         route_log=make_route_table(cut=(0, 1), short=(1, 0)))) == []


@pytest.mark.parametrize(("kw", "msg"), [
    ({"omit_drc_report": True}, "missing or unreadable DRC report"),
    ({"drc": 1, "drc_report": ""}, "DRC report has 0 markers, not the 1"),
    ({"drc": 0, "drc_report": MARKER_HB}, "DRC report has 1 markers, not the 0"),
    ({"drc": 1, "drc_report": "violation type: Cut Spacing\n\tsrcs: net:a\n"}, "headers vs 0 complete markers"),
    ({"drc": 0, "route_log": make_route_log(drc=2)}, "final_route_drc.tsv count 0 differs"),
    ({"drc": 0, "drc_tsv": "gcd\t0\nibex\t0\n"}, "final_route_drc.tsv does not give one integer ibex DRC count"),
    ({"drc": 0, "drc_tsv": "ibex\t0\textra\n"}, "final_route_drc.tsv does not give one integer ibex DRC count"),
    ({"drc": 1, "drc_report": MARKER_HB + "stray line\n"}, "lines outside complete markers"),
    ({"drc": 2, "drc_report": MARKER_HB + MARKER_HB.replace("hb_layer", "M7"), "route_log": make_route_table(cut=(2, 0))},
     "route log's hb_layer column 0 differs from the DRC report's 1"),
    ({"summary": make_summary(drc=0, bond_vias=374, upper_bottom=374, upper_bottom_io=1)}, "374 inter-tier vias for 375 nets"),
    ({"summary": make_summary(drc=0, bond_vias=410, upper_bottom=0, upper_bottom_io=0)}, "for 0 nets"),
    ({"lef_diff": ev.LEF_DIFF.replace("0.2 BY 0.2", "0.1 BY 0.1")}, "not the three registered 0.200 um"),
    ({"lef_bytes": b"wrong-lef"}, "patched tech LEF's bytes differ"),
    ({"lef_before": "asap7_tech_1x_2A6M7M_add.lef: FAILED\n"}, "tech LEF before or after"),
    ({"lef_after": "asap7_tech_1x_2A6M7M_add.lef: FAILED\n"}, "tech LEF before or after"),
    ({"grt_log": "no lef line\n"}, "5_1_grt.log does not show the patched tech LEF"),
    ({"report_log": f"{ev.download.RCX_LINE}\n"}, "6_report.log does not show the patched tech LEF"),
    ({"report_log": f"{m2c.LEF_LOADED}created 41 layers, 14 vias\n"}, "6_report.log does not verify the S8 RCX"),
    ({"patch": "897:  set adjusted_part_map [::pin3d::choose_partition_orientation x]\n"}, "orientation patch"),
])
def test_each_break_is_flagged(tmp_path, synthetic_pins, kw, msg):
    bad = ev.check(fake(tmp_path, **kw))
    assert len(bad) == 1 and msg in bad[0]


def test_multiple_post_seal_failures_all_reported_l127(tmp_path, synthetic_pins):
    run = fake(tmp_path, omit_drc_report=True, lef_bytes=b"wrong", patch="wrong\n")
    bad = ev.check(run)
    expected = ("orientation patch", "patched tech LEF", "missing or unreadable DRC report")
    assert len(bad) == len(expected)
    for token in expected:
        assert any(token in item for item in bad), f"missing {token!r} in {bad}"


def test_failed_download_controls_stop_early(tmp_path, monkeypatch):
    monkeypatch.setattr(m2b, "controls", lambda run, kind: ["record/complete.txt is not sealed for this run id"])
    assert ev.check(tmp_path / "missing_run") == ["record/complete.txt is not sealed for this run id"]


def _stub_sta(monkeypatch, anchors=(1574.83, 1725.61)):
    monkeypatch.setattr(m2b.dp, "verify_stage", lambda: {})
    monkeypatch.setattr(m2b, "build_stage", lambda r, o, name: o / name)

    def fake_period(stage, o, df_up):
        if stage == m2b.dp.STAGE_DIR:
            p = anchors[0] if df_up == 1.0 else anchors[1]
        else:
            p = 1545.00 if df_up == 1.0 else 1575.00
        return {"period_min_ps": p, "wns_ps": -(p - 1200.0), "power_total_W": 0.0145}

    monkeypatch.setattr(m2b, "period", fake_period)
    monkeypatch.setattr(m2f.diag, "run", lambda name, stage, d: {"period_min_ps": 1545.0})


@pytest.mark.parametrize(("drc", "report", "omit", "anchors", "bar_mode", "verdict", "expect_verdicts"), [
    (0, "", False, (1574.83, 1725.61), "hb_layer_markers_zero", "PASS",
     {"all_markers_zero": "PASS", "hb_layer_markers_zero": "PASS"}),
    (1, MARKER_M7, False, (1574.83, 1725.61), "hb_layer_markers_zero", "PASS",
     {"all_markers_zero": "FAIL", "hb_layer_markers_zero": "PASS"}),
    (1, MARKER_M7, False, (1574.83, 1725.61), "all_markers_zero", "FAIL",
     {"all_markers_zero": "FAIL", "hb_layer_markers_zero": "PASS"}),
    (1, MARKER_HB, False, (1574.83, 1725.61), "hb_layer_markers_zero", "FAIL",
     {"all_markers_zero": "FAIL", "hb_layer_markers_zero": "FAIL"}),
    (2, MARKER_HB + MARKER_M7, False, (1574.83, 1725.61), "hb_layer_markers_zero", "FAIL",
     {"all_markers_zero": "FAIL", "hb_layer_markers_zero": "FAIL"}),
    (0, "", True, (1574.83, 1725.61), "hb_layer_markers_zero", "INVALID", None),
    (0, "", False, (1575.00, 1725.61), "hb_layer_markers_zero", "INVALID", None),
])
def test_main_verdicts_and_drc_split(tmp_path, synthetic_pins, monkeypatch, drc, report, omit, anchors, bar_mode,
                                     verdict, expect_verdicts):
    run = fake(tmp_path / "run", drc=drc, drc_report=report, omit_drc_report=omit)
    out = tmp_path / "out"
    monkeypatch.setattr(ev, "BAR_MODE", bar_mode)
    _stub_sta(monkeypatch, anchors=anchors)
    ev.main(run, out)
    doc = json.loads((out / "result.json").read_text(encoding="utf-8"))
    assert doc["verdict"] == verdict
    if expect_verdicts is not None:
        assert doc["verdicts"] == expect_verdicts
        assert doc["drc_markers"] == drc
        assert doc["p_base_ps"] == 1574.83 and doc["p_m2a_ps"] == 1725.61 and doc["p_new_ps"] == 1575.00
        assert doc["recovery"] == pytest.approx((1725.61 - 1575.00) / (1725.61 - 1574.83))
        if drc == 2:
            assert doc["hb_layer_drc_markers"] == 1 and doc["non_hb_layer_drc_markers"] == 1
            split = doc["reported"]["drc_split"]
            assert split == {
                "hb_layer_markers": 1,
                "non_hb_layer_markers": 1,
                "hb_layer_by_type": {"Cut Spacing": 1},
                "non_hb_layer_by_type": {"Short": 1},
                "non_hb_layer_by_layer_and_rule": {"M7": {"Short": 1}},
            }
    else:
        assert doc["problems"]


def test_real_m2g_download_fails_only_lef_patch_and_splits_333_plus_9(monkeypatch):
    real_m2g = HERE.parent / "m2g" / "runs" / "m2g-v1-r1"
    if not real_m2g.is_dir():
        pytest.skip("real M2g download absent (gates/m2/m2g/runs/m2g-v1-r1)")
    assert ev.check(real_m2g) == ["record/complete.txt is not sealed for this run id"]
    monkeypatch.setattr(m2b, "controls", lambda run, kind: [])
    bad = ev.check(real_m2g)
    expected = ("tech_lef_before_check.txt", "tech_lef_after_check.txt", "hb_spacing_patch.diff", "tech_lef_after.lef")
    assert len(bad) == len(expected), f"unexpected problems on real M2g download: {bad}"
    for token in expected:
        assert any(token in item for item in bad), f"missing {token!r} in {bad}"
    drc_bad, info = ev.drc_controls(real_m2g)
    assert drc_bad == []
    assert info["drc_markers"] == 342
    assert info["hb_layer_markers"] == 333 and info["non_hb_layer_markers"] == 9


def test_make_notebook_m2j_matches_evaluator_pins(tmp_path):
    spec = importlib.util.spec_from_file_location("m2j_make_notebook", HERE / "make_notebook.py")
    mn = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mn)
    mn.main([str(tmp_path), "m2j-a-v1-r1"])
    kdir = tmp_path / "open3d-m2j-a-v1-r1"
    doc = json.loads((kdir / "launch.json").read_text(encoding="utf-8"))
    meta = json.loads((kdir / "kernel-metadata.json").read_text(encoding="utf-8"))
    assert doc["sha256"] == m2b.SCRIPT_SHA256
    assert re.fullmatch(m2b.RUN_ID["run"], doc["env"]["G1_RUN_ID"])
    assert doc["attached"] == ["rajulkabir/open3d-rs-s1-build"]
    assert meta["id"] == "rajulkabir/open3d-m2j-a-v1-r1"
    assert meta["code_file"] == "run_m2j.ipynb"
    assert meta["is_private"] is True and meta["enable_gpu"] is False
    assert (kdir / "run_m2j.ipynb").is_file()
