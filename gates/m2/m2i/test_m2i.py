"""Unit tests for M2i pure-Python logic (derate composition, anchor check, SS rebasing, refusals).

Runs without docker and without PYTHONPATH:
    python -B -m pytest gates/m2/m2i -q
"""
import gzip
import hashlib
import importlib.util
import json
import math
import os
import shutil
import subprocess
from pathlib import Path

import numpy as np
import pytest

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


m2i = _load("m2i_runner_under_test", HERE / "run_m2i_g4c.py")
cp = m2i.cp
si = m2i.si


@pytest.fixture(scope="module")
def real_grid():
    doc = json.loads(m2i.DERATE_TV.read_bytes())
    return cp.derate_grid_from_json(doc)


# ---------------------------------------------------------------------------
# 1. Derate composition tests
# ---------------------------------------------------------------------------

def test_compose_state_at_25c_nominal(real_grid):
    stats = {"bot_mean_K": 298.15, "up_mean_K": 298.15}
    v = {"bot": cp.V_NOM, "up": cp.V_NOM}
    st = m2i.compose_derated_state_for(stats, v, real_grid, upper_derate=1.10)
    assert math.isclose(st["df_bot"], 1.0, abs_tol=1e-12)
    assert math.isclose(st["df_up_thermal"], 1.0, abs_tol=1e-12)
    assert math.isclose(st["df_up"], 1.10, abs_tol=1e-12)
    assert math.isclose(st["wf_bot"], 1.0, abs_tol=1e-12)
    assert math.isclose(st["wf_up"], 1.0, abs_tol=1e-12)
    assert math.isclose(st["wf_hb"], 1.0, abs_tol=1e-12)
    assert st["out_of_grid"] is False


def test_compose_state_multiplicative_at_elevated_temp_and_tcl(real_grid):
    stats = {"bot_mean_K": 318.15, "up_mean_K": 313.15}  # 45 C bot, 40 C up
    v = {"bot": 0.695, "up": 0.698}
    raw = cp.state_for(stats, v, real_grid)
    comp = m2i.compose_state(raw, upper_derate=1.10)

    assert comp["df_bot"] == raw["df_bot"]
    assert comp["df_up_thermal"] == raw["df_up"]
    assert math.isclose(comp["df_up"], raw["df_up"] * 1.10, rel_tol=1e-12)
    assert comp["wf_bot"] == raw["wf_bot"]
    assert comp["wf_up"] == raw["wf_up"]
    assert comp["wf_hb"] == raw["wf_hb"]

    # Verify rendered OpenROAD Tcl puts composed df_up on upper cells only, leaving bot cells and nets un-1.10'd.
    tcl = si.state_body(comp)
    assert f"set_timing_derate -cell_delay $e {comp['df_bot']:.12g} $bot_cells" in tcl
    assert f"set_timing_derate -cell_delay $e {comp['df_up']:.12g} $up_cells" in tcl
    assert f"set_timing_derate -cell_check $e {comp['df_up']:.12g} $up_cells" in tcl
    assert f"set_timing_derate -net_delay $e {comp['wf_up']:.12g} $nets_up" in tcl


@pytest.mark.parametrize("bad_u", [0.0, -1.1, float("nan"), float("inf")])
def test_compose_state_rejects_invalid_upper_derate(bad_u):
    base = {"df_bot": 1.0, "df_up": 1.0, "wf_bot": 1.0, "wf_up": 1.0, "wf_hb": 1.0}
    with pytest.raises(ValueError):
        m2i.compose_state(base, upper_derate=bad_u)


def test_compose_state_rejects_nonpositive_state_field():
    base = {"df_bot": 1.0, "df_up": 0.0, "wf_bot": 1.0, "wf_up": 1.0, "wf_hb": 1.0}
    with pytest.raises(ValueError):
        m2i.compose_state(base, upper_derate=1.10)


# ---------------------------------------------------------------------------
# 2. SS state rebasing, timing-only Tcl, and SS stage builder
# ---------------------------------------------------------------------------

def test_ss_state_rebased_matches_native_pvt_at_100c(real_grid):
    st_100 = m2i.ss_state_for(100.0, 100.0, real_grid, temp_mode="rebased")
    assert math.isclose(st_100["df_bot"], 1.0, abs_tol=1e-12)
    assert math.isclose(st_100["df_up"], 1.0, abs_tol=1e-12)
    assert st_100["wf_bot"] > 1.0
    assert st_100["out_of_grid"] is False

    st_25 = m2i.ss_state_for(25.0, 25.0, real_grid, temp_mode="rebased")
    st_44 = m2i.ss_state_for(44.0, 41.0, real_grid, temp_mode="rebased")
    # 25 C is cooler than the 100 C SS library PVT, so rebased cell derate < 1.0 and rises toward 1.0 at 44 C.
    assert st_25["df_bot"] < st_44["df_bot"] < 1.0
    assert st_25["df_up"] < st_44["df_up"] < st_44["df_bot"]
    assert math.isclose(st_25["wf_bot"], 1.0, abs_tol=1e-12)
    assert st_44["wf_bot"] > st_44["wf_up"] > 1.0


def test_ss_state_g4c_25c_mode(real_grid):
    st_25 = m2i.ss_state_for(25.0, 25.0, real_grid, temp_mode="g4c-25c")
    assert math.isclose(st_25["df_bot"], 1.0, abs_tol=1e-12)
    assert math.isclose(st_25["df_up"], 1.0, abs_tol=1e-12)
    st_50 = m2i.ss_state_for(50.0, 50.0, real_grid, temp_mode="g4c-25c")
    assert st_50["df_bot"] > 1.0


def test_timing_only_body_omits_pdnsim(real_grid):
    st = m2i.ss_state_for(25.0, 25.0, real_grid, temp_mode="rebased")
    tcl = si.render(si.vectorless_activity(), m2i.timing_only_body(st))
    assert "analyze_power_grid" not in tcl
    assert "set_pdnsim_net_voltage" not in tcl
    assert "report_clock_min_period" in tcl
    assert si.END_MARKER in tcl


def test_build_ss_stage_scales_only_upper_and_checks_pvt(tmp_path):
    sample_lib = (
        "library (sample_ss) {\n"
        "  nom_temperature : 100.0;\n"
        "  nom_voltage : 0.63;\n"
        "  cell (INVx1_ASAP7_75t_R) {\n"
        "    pin (Y) {\n"
        "      timing () {\n"
        "        timing_type : combinational;\n"
        "        cell_rise (delay_template) {\n"
        '          values ("10.0, 20.0");\n'
        "        }\n"
        "      }\n"
        "    }\n"
        "  }\n"
        "}\n"
    )
    tt_stage = tmp_path / "tt_stage"
    tt_stage.mkdir()
    for fn in ("6_final.odb", "6_final.sdc", "6_final.spef"):
        (tt_stage / fn).write_text(f"dummy {fn}\n", encoding="utf-8")

    stock = tmp_path / "stock"
    stock.mkdir()
    lib_gz = stock / "sample_ss.lib.gz"
    lib_gz.write_bytes(gzip.compress(sample_lib.encode("utf-8")))
    pin = hashlib.sha256(lib_gz.read_bytes()).hexdigest()

    out_stage = tmp_path / "stage_ss"
    info = m2i.build_ss_stage(
        tt_stage,
        stock,
        out_stage,
        upper_scale=1.10,
        families=(("sample_ss.lib.gz", "sample_ss"),),
        stock_pins={"sample_ss.lib.gz": pin},
    )
    bot_txt = (out_stage / "libs/sample_ss.bottom.lib").read_text(encoding="utf-8")
    up_txt = (out_stage / "libs/sample_ss.upper.lib").read_text(encoding="utf-8")
    assert "cell (INVx1_ASAP7_75t_R_bottom) {" in bot_txt
    assert '"10.0, 20.0"' in bot_txt
    assert "cell (INVx1_ASAP7_75t_R_upper) {" in up_txt
    assert '"11, 22"' in up_txt
    assert "libs/sample_ss.upper.lib" in info["stage_sha256"]

    # Wrong PVT (25 C / 0.7 V) must be refused.
    bad_lib = sample_lib.replace("100.0", "25.0").replace("0.63", "0.7")
    lib_gz.write_bytes(gzip.compress(bad_lib.encode("utf-8")))
    bad_pin = hashlib.sha256(lib_gz.read_bytes()).hexdigest()
    with pytest.raises(ValueError, match="unexpected SS PVT"):
        m2i.build_ss_stage(
            tt_stage,
            stock,
            tmp_path / "stage_ss_bad",
            families=(("sample_ss.lib.gz", "sample_ss"),),
            stock_pins={"sample_ss.lib.gz": bad_pin},
        )


# ---------------------------------------------------------------------------
# 3. Anchor check tests + INVALID stop behavior
# ---------------------------------------------------------------------------

@pytest.mark.parametrize(
    ("layout", "measured", "expected_ok"),
    [
        ("g1b", 1725.61, True),
        ("g1b", 1725.619, True),
        ("g1b", 1725.601, True),
        ("g1b", 1725.621, False),
        ("g1b", 1725.599, False),
        ("m2g", 1574.53, True),
        ("m2g", 1574.539, True),
        ("m2g", 1574.521, True),
        ("m2g", 1574.541, False),
        ("m2g", float("nan"), False),
        ("m2g", float("inf"), False),
    ],
)
def test_check_anchor(layout, measured, expected_ok):
    res = m2i.check_anchor(layout, measured)
    assert res["ok"] is expected_ok
    if not expected_ok:
        assert res["reason"]


def test_check_anchor_rejects_unknown_layout_or_non_110_derate():
    with pytest.raises(ValueError):
        m2i.check_anchor("other", 1725.61)
    with pytest.raises(ValueError):
        m2i.check_anchor("g1b", 1725.61, upper_derate=1.05)


def _fake_openroad_log(period_min_ps, power_w=0.015, vcd_pins=None):
    lines = [
        f"Total {power_w * 0.6:.8e} {power_w * 0.39:.8e} {power_w * 0.01:.8e} {power_w:.8e}",
    ]
    if vcd_pins is not None:
        lines += [f"Annotated {vcd_pins} pin activities", f"vcd {vcd_pins}", "unannotated 0"]
    lines += [
        "== TIMING",
        f"worst slack max {1200.0 - period_min_ps:.4f}",
        "tns max -1000.0000",
        f"core_clock period_min = {period_min_ps:.2f} fmax = {1e6 / period_min_ps:.2f}",
        si.END_MARKER,
    ]
    return "\n".join(lines) + "\n"


def test_ss_mode_stops_as_invalid_when_anchor_fails(tmp_path):
    tt_stage = tmp_path / "tt_stage"
    tt_stage.mkdir()
    for fn in ("6_final.odb", "6_final.sdc", "6_final.spef"):
        (tt_stage / fn).write_text("dummy\n", encoding="utf-8")

    calls = []

    def fake_runner(stage_dir, tcl_path, out_dir, vcd_path=None):
        calls.append(Path(out_dir).name)
        # Return drifted period (1726.00 ps vs G1b anchor 1725.61 ps).
        return _fake_openroad_log(1726.00), 0.1, 1024

    out_dir = tmp_path / "out_invalid"
    summary, rc = m2i.run_ss_mode(
        "g1b",
        tt_stage,
        {"6_final.odb": "dummy"},
        out_dir,
        runner=fake_runner,
    )
    assert rc == 1
    assert summary["verdict"] == "INVALID"
    assert summary["anchor_ok"] is False
    assert summary["complete"] is False
    assert calls == ["anchor_25C"]  # Stopped before building SS stage or running SS timing.
    assert not (out_dir / "stage_ss").exists()
    assert json.loads((out_dir / "anchor.json").read_bytes())["ok"] is False


def test_ss_mode_runs_native_25c_and_temps_after_anchor_passes(tmp_path, monkeypatch):
    tt_stage = tmp_path / "tt_stage"
    tt_stage.mkdir()
    for fn in ("6_final.odb", "6_final.sdc", "6_final.spef"):
        (tt_stage / fn).write_text("dummy\n", encoding="utf-8")

    # Stub build_ss_stage so this unit test stays instant and does not read external NLDM files.
    def fake_build_ss(tt_dir, stock_dir, out_stage, *, upper_scale=1.10):
        out_stage.mkdir(parents=True, exist_ok=True)
        return {"stock_sha256": {}, "stage_sha256": {"dummy": "abc"}}

    monkeypatch.setattr(m2i, "build_ss_stage", fake_build_ss)

    temps_path = tmp_path / "temps.json"
    temps_path.write_text(
        json.dumps({"matmult-int/w000": {"bot_mean_K": 318.15, "up_mean_K": 314.15}}),
        encoding="utf-8",
    )

    calls = []

    def fake_runner(stage_dir, tcl_path, out_dir, vcd_path=None):
        name = Path(out_dir).name
        calls.append(name)
        if name == "anchor_25C":
            return _fake_openroad_log(1574.53), 0.1, 1024
        if name == "ss_native":
            return _fake_openroad_log(2400.00), 0.1, 1024
        if name == "at_25C":
            return _fake_openroad_log(2280.00), 0.1, 1024
        return _fake_openroad_log(2320.00), 0.1, 1024

    out_dir = tmp_path / "out_ss_ok"
    summary, rc = m2i.run_ss_mode(
        "m2g",
        tt_stage,
        {"6_final.odb": "dummy"},
        out_dir,
        temps_json_path=temps_path,
        runner=fake_runner,
    )
    assert rc == 0
    assert summary["verdict"] == "COMPLETE"
    assert summary["anchor_ok"] is True
    assert calls[:3] == ["anchor_25C", "ss_native", "at_25C"]
    assert len(calls) == 4 and calls[3].startswith("t_matmult-int_w000")
    assert summary["ss_native"]["timing"]["period_min_ps"] == 2400.00
    assert summary["at_25C"]["timing"]["period_min_ps"] == 2280.00
    assert summary["at_temps"]["matmult-int/w000"]["timing"]["period_min_ps"] == 2320.00


def test_ss_m2g_fallback_checks_out_dir_before_extracting(tmp_path, monkeypatch):
    import io
    import tarfile

    archive = tmp_path / "flow_results.tgz"
    members = {
        "6_final.odb": b"odb-payload\n",
        "6_final.sdc": b"sdc-payload\n",
        "6_final.spef": b"spef-payload\n",
    }
    with tarfile.open(archive, "w:gz") as tf:
        for fname, data in members.items():
            info = tarfile.TarInfo(f"results/asap7_3D/ibex/openroad/{fname}")
            info.size = len(data)
            tf.addfile(info, io.BytesIO(data))
    member_shas = {k: hashlib.sha256(v).hexdigest() for k, v in members.items()}
    archive_sha = hashlib.sha256(archive.read_bytes()).hexdigest()

    tt_libs = tmp_path / "tt_libs"
    tt_libs.mkdir()
    lib_pins = {}
    for lname in ("a.bottom.lib", "a.upper.lib"):
        p = tt_libs / lname
        p.write_text(f"library ({lname}) {{}}\n", encoding="utf-8")
        lib_pins[lname] = hashlib.sha256(p.read_bytes()).hexdigest()

    monkeypatch.setattr(m2i, "DEFAULT_M2G_ARCHIVE", archive)
    monkeypatch.setattr(m2i, "DEFAULT_TT_TIERLIB_DIR", tt_libs)
    monkeypatch.setattr(m2i, "M2G_ARCHIVE_SHA", archive_sha)
    monkeypatch.setattr(m2i, "M2G_MEMBER_SHAS", member_shas)
    monkeypatch.setattr(m2i, "TT_LIB_PINS", lib_pins)
    monkeypatch.setattr(
        m2i,
        "build_ss_stage",
        lambda tt_dir, stock_dir, out_stage, *, upper_scale=1.10: (
            out_stage.mkdir(parents=True, exist_ok=True) or {"stock_sha256": {}, "stage_sha256": {"dummy": "abc"}}
        ),
    )

    def fake_runner(stage_dir, tcl_path, out_dir, vcd_path=None):
        name = Path(out_dir).name
        if name == "anchor_25C":
            return _fake_openroad_log(1574.53), 0.1, 1024
        return _fake_openroad_log(2300.00), 0.1, 1024

    monkeypatch.setattr(si, "docker_runner", fake_runner)
    missing_g3 = tmp_path / "no_such_g3"

    # Case 1: Fresh --out succeeds without failing as nonempty-without-manifest.
    fresh_out = tmp_path / "fresh_ss"
    rc = m2i.main(["--layout", "m2g", "--corner", "ss", "--m2g-g3-dir", str(missing_g3), "--out", str(fresh_out)])
    assert rc == 0
    assert json.loads((fresh_out / "summary.json").read_bytes())["verdict"] == "COMPLETE"

    # Case 2: Existing --out under --no-resume refuses without touching existing stage_tt_m2g.
    existing_out = tmp_path / "existing_ss"
    sentinel = existing_out / "stage_tt_m2g" / "6_final.odb"
    sentinel.parent.mkdir(parents=True)
    sentinel.write_text("do-not-overwrite\n", encoding="utf-8")
    with pytest.raises(FileExistsError):
        m2i.main([
            "--layout", "m2g", "--corner", "ss", "--no-resume",
            "--m2g-g3-dir", str(missing_g3), "--out", str(existing_out),
        ])
    assert sentinel.read_text(encoding="utf-8") == "do-not-overwrite\n"


def test_c0_check_catches_temperature_shift_on_both_layouts(tmp_path, monkeypatch):
    ref_nom = {
        "status": "converged",
        "bottom_peak_K": 316.0,
        "upper_peak_K": 313.0,
        "bottom_mean_K": 315.5,
        "upper_mean_K": 312.5,
        "newton_picard_max_abs_K": 1e-14,
        "upper_solution_certified": True,
    }
    margin_doc = {"nominal": dict(ref_nom)}

    unit = "matmult-int/w000"
    g1b_c0 = tmp_path / "g1b_c0"
    (g1b_c0 / unit).mkdir(parents=True)
    (g1b_c0 / unit / "margin_n16.json").write_text(
        json.dumps({
            "power_manifest_sha256": "pm_sha",
            "maps_sha256": "maps_sha",
            "ambients": {m2i.AMBIENT_NAME: {"nominal": dict(ref_nom)}},
        }),
        encoding="utf-8",
    )
    monkeypatch.setattr(m2i, "G1B_G4_C0_DIR", g1b_c0)

    class FakeCase:
        def __init__(self, shift_k):
            self.shift_k = shift_k

        def solve(self, v):
            arr = np.array([315.0, 316.0, 312.0, 313.0], dtype=float) + self.shift_k
            return arr, "converged"

    for layout in ("g1b", "m2g"):
        ok_res = m2i._c0_check(layout, FakeCase(0.0), "pm_sha", "maps_sha", margin_doc, unit)
        assert ok_res["ok"] is True
        assert ok_res["max_abs_K"] <= m2i.C0_TOL_K

        # A 2 K shift in case.solve() must fail on BOTH G1b and M2g.
        shifted = m2i._c0_check(layout, FakeCase(2.0), "pm_sha", "maps_sha", margin_doc, unit)
        assert shifted["ok"] is False
        assert shifted["max_abs_K"] >= 1.99

    # Picard certificate is still enforced on M2g (and G1b).
    uncert_margin = {"nominal": {**ref_nom, "upper_solution_certified": False}}
    assert m2i._c0_check("m2g", FakeCase(0.0), "pm_sha", "maps_sha", uncert_margin, unit)["ok"] is False
    bad_pic = {"nominal": {**ref_nom, "newton_picard_max_abs_K": 1e-3}}
    assert m2i._c0_check("m2g", FakeCase(0.0), "pm_sha", "maps_sha", bad_pic, unit)["ok"] is False


@pytest.mark.parametrize("pair", [{"bot_c": 160.0, "up_c": 120.0}, {"bot_c": -5.0, "up_c": 40.0}])
def test_ss_mode_rejects_out_of_grid_temps_before_sta(tmp_path, monkeypatch, pair):
    tt_stage = tmp_path / "tt_stage"
    tt_stage.mkdir()
    for fn in ("6_final.odb", "6_final.sdc", "6_final.spef"):
        (tt_stage / fn).write_text("dummy\n", encoding="utf-8")

    monkeypatch.setattr(
        m2i,
        "build_ss_stage",
        lambda tt_dir, stock_dir, out_stage, *, upper_scale=1.10: {"stock_sha256": {}, "stage_sha256": {}},
    )
    temps_path = tmp_path / "oob_temps.json"
    temps_path.write_text(json.dumps({"oob_case": pair}), encoding="utf-8")

    calls = []

    def fake_runner(stage_dir, tcl_path, out_dir, vcd_path=None):
        calls.append(Path(out_dir).name)
        return _fake_openroad_log(1574.53), 0.1, 1024

    with pytest.raises(ValueError, match="outside derate grid|out_of_grid"):
        m2i.run_ss_mode(
            "m2g",
            tt_stage,
            {"6_final.odb": "dummy"},
            tmp_path / "out_oob",
            temps_json_path=temps_path,
            runner=fake_runner,
        )
    assert calls == []


def test_ss_mode_unique_slugs_and_resume_case_validation(tmp_path, monkeypatch):
    tt_stage = tmp_path / "tt_stage"
    tt_stage.mkdir()
    for fn in ("6_final.odb", "6_final.sdc", "6_final.spef"):
        (tt_stage / fn).write_text("dummy\n", encoding="utf-8")

    monkeypatch.setattr(
        m2i,
        "build_ss_stage",
        lambda tt_dir, stock_dir, out_stage, *, upper_scale=1.10: (
            out_stage.mkdir(parents=True, exist_ok=True) or {"stock_sha256": {}, "stage_sha256": {"dummy": "abc"}}
        ),
    )

    temps_path = tmp_path / "collide.json"
    temps_path.write_text(
        json.dumps({
            "foo/bar": {"bot_c": 40.0, "up_c": 38.0},
            "foo_bar": {"bot_c": 80.0, "up_c": 75.0},
        }),
        encoding="utf-8",
    )

    calls = []
    temp_periods = iter([2310.0, 2490.0])

    def fake_runner(stage_dir, tcl_path, out_dir, vcd_path=None):
        name = Path(out_dir).name
        calls.append(name)
        if name == "anchor_25C":
            return _fake_openroad_log(1574.53), 0.1, 1024
        if name == "ss_native":
            return _fake_openroad_log(2400.00), 0.1, 1024
        if name == "at_25C":
            return _fake_openroad_log(2280.00), 0.1, 1024
        return _fake_openroad_log(next(temp_periods)), 0.1, 1024

    out_dir = tmp_path / "out_collide"
    summary, rc = m2i.run_ss_mode(
        "m2g", tt_stage, {"6_final.odb": "dummy"}, out_dir, temps_json_path=temps_path, runner=fake_runner
    )
    assert rc == 0
    assert len(calls) == 5  # anchor + ss_native + at_25C + both distinct temp cases
    assert summary["at_temps"]["foo/bar"]["timing"]["period_min_ps"] == 2310.0
    assert summary["at_temps"]["foo_bar"]["timing"]["period_min_ps"] == 2490.0

    # Tamper the stored case key on disk (keeping settings_hash identical) and verify resume rejects it.
    res_files = sorted((out_dir / "results_ss").glob("t_*.json"))
    assert len(res_files) == 2
    tampered = json.loads(res_files[0].read_bytes())
    tampered["case"] = "wrong/case"
    m2i.write_json_atomic(res_files[0], tampered)
    with pytest.raises(ValueError, match="stored case"):
        m2i.run_ss_mode(
            "m2g", tt_stage, {"6_final.odb": "dummy"}, out_dir, temps_json_path=temps_path, runner=fake_runner
        )


def test_shared_helpers_reused():
    assert m2i.sha256 is m2i.tierlib.digest_file
    assert not hasattr(m2i, "_tagged")
    assert not hasattr(m2i, "_c2_ratios")
    assert not hasattr(m2i, "_linearity")


# ---------------------------------------------------------------------------
# 4. TT evaluator guard & coupled-loop composition test (fake runner, no docker)
# ---------------------------------------------------------------------------

def test_tt_evaluator_composes_derate_and_checks_layout_node_counts(tmp_path):
    node_counts = m2i.NODE_COUNTS["m2g"]

    def make_runner(bad_top_count=False):
        def fake_runner(stage_dir, tcl_path, out_dir, vcd_path=None):
            out = Path(out_dir)
            for net, vnom in si.NETS.items():
                n = node_counts[net] - (1 if bad_top_count and net == "TOP_VDD" else 0)
                drop = 0.001 if "VDD" in net else -0.001
                rows = "\n".join(f"{vnom - drop:.6f}" for _ in range(min(n, 2)))
                # Use exact row count by writing compact CSV lines.
                with open(out / f"v_{net}.csv", "w", encoding="utf-8", newline="\n") as fh:
                    fh.write("Voltage\n")
                    line = f"{vnom - drop:.6f}\n"
                    fh.write(line * n)
            return _fake_openroad_log(1590.12, power_w=0.006, vcd_pins=50000), 0.1, 1024
        return fake_runner

    calls_dir = tmp_path / "calls"
    ev = m2i.make_tt_evaluator(
        tmp_path, "matmult-int/w000", si.vcd_activity(), tmp_path / "u.vcd",
        0.006, 50000, node_counts, calls_dir, make_runner(bad_top_count=False), upper_derate=1.10,
    )
    res = ev({"df_bot": 1.02, "df_up": 1.01, "wf_bot": 1.05, "wf_up": 1.03, "wf_hb": 1.04}, tag="k0")
    assert math.isclose(res["composed_state"]["df_up"], 1.01 * 1.10, rel_tol=1e-12)
    tcl = (calls_dir / "k0/state.tcl").read_text(encoding="utf-8")
    assert f"{1.01 * 1.10:.12g} $up_cells" in tcl
    assert list((calls_dir / "k0").glob("v_*.csv")) == []  # CSVs cleaned up

    ev_bad = m2i.make_tt_evaluator(
        tmp_path, "matmult-int/w000", si.vcd_activity(), tmp_path / "u.vcd",
        0.006, 50000, node_counts, tmp_path / "calls_bad", make_runner(bad_top_count=True), upper_derate=1.10,
    )
    with pytest.raises(m2i.GuardError, match="voltage CSV node counts"):
        ev_bad({"df_bot": 1.0, "df_up": 1.0, "wf_bot": 1.0, "wf_up": 1.0, "wf_hb": 1.0}, tag="k0")


# ---------------------------------------------------------------------------
# 5. Argument, temperature JSON, and refusal logic tests
# ---------------------------------------------------------------------------

def test_validate_units():
    assert m2i.validate_units([]) == m2i.TEST_UNITS
    assert len(m2i.validate_units([])) == 16
    assert m2i.validate_units(["matmult-int/w000", "qrduino/w003"]) == ("matmult-int/w000", "qrduino/w003")
    with pytest.raises(ValueError, match="refused"):
        m2i.validate_units(["crc32/w000"])
    with pytest.raises(ValueError, match="refused"):
        m2i.validate_units(["default"])
    with pytest.raises(ValueError, match="duplicate"):
        m2i.validate_units(["md5sum/w000", "md5sum/w000"])


def test_parse_temps_json_formats_and_errors():
    # Format 1: TT summary.json
    summ = {"cases": {"matmult-int/w000": {"final_T": {"bot_mean_K": 318.15, "up_mean_K": 313.15}}}}
    p1 = m2i.parse_temps_json(summ)
    assert math.isclose(p1["matmult-int/w000"]["bot_c"], 45.0, abs_tol=1e-9)
    assert math.isclose(p1["matmult-int/w000"]["up_c"], 40.0, abs_tol=1e-9)

    # Format 2: flat Celsius dict
    p2 = m2i.parse_temps_json({"bot_c": 42.5, "up_c": 39.0})
    assert p2 == {"supplied": {"bot_c": 42.5, "up_c": 39.0}}

    # Format 3: named dict with Kelvin
    p3 = m2i.parse_temps_json({"worst": {"bot_K": 320.15, "up_K": 315.15}})
    assert math.isclose(p3["worst"]["bot_c"], 47.0, abs_tol=1e-9)

    for bad in ({}, {"bot_c": 40.0}, {"bot_c": float("nan"), "up_c": 40.0}, {"bot_c": 500.0, "up_c": 40.0}):
        with pytest.raises(ValueError):
            m2i.parse_temps_json(bad)


def test_check_out_dir_refusals(tmp_path):
    man = {"settings_hash": "aaa", "settings": {"layout": "m2g"}}
    fresh = tmp_path / "new_dir"
    assert m2i.check_out_dir(fresh, man) == "fresh"

    existing_nonempty = tmp_path / "nonempty"
    existing_nonempty.mkdir()
    (existing_nonempty / "stray.txt").write_text("x", encoding="utf-8")
    with pytest.raises(FileExistsError):
        m2i.check_out_dir(existing_nonempty, man)
    with pytest.raises(FileExistsError):
        m2i.check_out_dir(existing_nonempty, man, no_resume=True)

    resumable = tmp_path / "resumable"
    resumable.mkdir()
    m2i.write_json_atomic(resumable / "manifest.json", man)
    assert m2i.check_out_dir(resumable, man) == "resume"
    with pytest.raises(FileExistsError):
        m2i.check_out_dir(resumable, man, no_resume=True)
    with pytest.raises(ValueError, match="other settings"):
        m2i.check_out_dir(resumable, {"settings_hash": "bbb", "settings": {"layout": "g1b"}})


def test_parse_args_refusals(tmp_path):
    args = m2i.parse_args(["--layout", "m2g", "--out", str(tmp_path / "o")])
    assert args.layout == "m2g" and args.corner == "tt" and args.upper_derate == 1.10

    with pytest.raises(SystemExit):
        m2i.parse_args(["--layout", "bad", "--out", str(tmp_path / "o")])
    with pytest.raises(SystemExit):
        m2i.parse_args(["--layout", "g1b", "--out", str(tmp_path / "o"), "--upper-derate", "0"])
    with pytest.raises(SystemExit):
        m2i.parse_args(["--layout", "g1b", "--out", str(tmp_path / "o"), "--corner", "ss", "matmult-int/w000"])
    with pytest.raises(SystemExit):
        m2i.parse_args(["--layout", "g1b", "--out", str(tmp_path / "o"), "--corner", "ss", "--temps-json", str(tmp_path / "missing.json")])
    tjson = tmp_path / "t.json"
    tjson.write_text('{"bot_c": 40, "up_c": 38}\n', encoding="utf-8")
    with pytest.raises(SystemExit):
        m2i.parse_args(["--layout", "g1b", "--out", str(tmp_path / "o"), "--corner", "tt", "--temps-json", str(tjson)])


def test_run_m2i_g3_sh_syntax_and_refuses_existing_dir(tmp_path):
    script = HERE / "run_m2i_g3.sh"
    bash = Path(r"C:\Program Files\Git\bin\bash.exe")
    if not bash.is_file():
        pytest.skip("Git Bash not present")
    syn = subprocess.run([str(bash), "-n", str(script)], capture_output=True, text=True, check=False)
    assert syn.returncode == 0, syn.stderr

    existing = tmp_path / "already_exists"
    existing.mkdir()
    refuse = subprocess.run([str(bash), str(script), str(existing)], capture_output=True, text=True, check=False)
    assert refuse.returncode == 2
    assert "refusing to overwrite" in refuse.stderr

    missing = tmp_path / "does_not_exist"
    refuse_res = subprocess.run(
        [str(bash), str(script), "--resume", str(missing)], capture_output=True, text=True, check=False
    )
    assert refuse_res.returncode == 2
    assert "does not exist" in refuse_res.stderr


_SIM_IMG = "sha256:76e2685256694157a3b1937008377de4f8554be7b712776f88dbbde878716e98"
_ORFS_IMG = "openroad/orfs@sha256:55266bc72fd67238407fa0c60da5a7f83c25ea14123829df769437d0dd0649ed"
_M2G_ARCHIVE_SHA = "787519d8741cac6cf75a9cbfaa8ea7aafedee30a6bdfeb410b40e5abc1ea9c4c"
_PROGS = ("matmult-int", "md5sum", "nsichneu", "qrduino")


def _sha256_file(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _write_fake_program(dry_out, prog, simv_sha):
    man = json.loads((dry_out / "manifest.json").read_bytes())
    plan = json.loads((dry_out / "plan/dry_plan.json").read_bytes())
    start_c, stop_c = man["planned_markers"][prog]
    prog_spec = plan["programs"][prog]
    prog_dir = dry_out / "results" / prog
    prog_dir.mkdir(parents=True, exist_ok=True)
    log_txt = (
        f"MARK start cycle={start_c}\n"
        f"MARK stop cycle={stop_c}\n"
        f"RESULT result={prog_spec['expected_result']} done=1 done_cycle={stop_c + 10} "
        f"start={start_c} stop={stop_c} cycles={stop_c + 20}\n"
        f"WINDOWS written={len(prog_spec['windows'])} requested={len(prog_spec['windows'])} truncated=0\n"
    )
    (prog_dir / "run.log").write_text(log_txt, encoding="utf-8", newline="\n")
    wlen = plan["window_len_cycles"]
    period = plan["clock_period_ps"]
    half = period / 2.0
    for idx, sc in enumerate(prog_spec["windows"]):
        t0 = round(sc * period - half)
        t1 = round((sc + wlen) * period - half)
        vcd = f"$timescale 1ps $end\n$enddefinitions $end\n#{t0}\n#{t1}\n"
        (prog_dir / f"w{idx:03d}.vcd").write_text(vcd, encoding="utf-8", newline="\n")
    art = {
        p.relative_to(prog_dir).as_posix(): _sha256_file(p)
        for p in sorted(prog_dir.rglob("*"))
        if p.is_file() and p.name != "receipt.json"
    }
    rec = {
        "stage": "smoke",
        "program": prog,
        "ok": True,
        "image": _SIM_IMG,
        "dry_plan_sha256": man["dry_plan_sha256"],
        "simv_sha256": simv_sha,
        "expected_windows": len(prog_spec["windows"]),
        "returncode": 0,
        "artifacts_sha256": art,
    }
    (prog_dir / "receipt.json").write_text(json.dumps(rec, indent=2) + "\n", encoding="utf-8", newline="\n")


def _stage_fake_g3_dry(bash, out_dir):
    m2g_tgz = ROOT / "gates/m2/m2g/runs/m2g-v1-r1/flow_results.tgz"
    otr = Path(r"D:\Work\FYP-search\fyp\opentsense")
    pin = Path(r"D:\Work\open3d-thermal-ext\pin3d")
    tierlib = ROOT / "gates/g4/record/2026-11-23_tierlib_v1/results/tt"
    if not (m2g_tgz.is_file() and otr.is_dir() and pin.is_dir() and tierlib.is_dir()):
        pytest.skip("real M2g/OpenTSense/Pin-3D/tierlib inputs not present")

    dry_out = out_dir / "dry"
    dry_s = dry_out / "stage"
    dry_g81b = dry_s / "g81b"
    dry_g81b.mkdir(parents=True)
    for name in ("dry_adapter.py", "inspect_netlist.py", "smoke.py"):
        shutil.copy2(ROOT / "gates/g3" / name, dry_s / name)
    shutil.copy2(m2g_tgz, dry_s / "flow_results.tgz")
    shutil.copy2(otr / "gates/g81b/tb/ibex_tb_g81b.v", dry_g81b / "ibex_tb_g81b.v")
    shutil.copy2(otr / "gates/g81b/tb/main.cpp", dry_g81b / "main.cpp")
    shutil.copy2(otr / "gates/g81b/runs/main/sim/models.v", dry_g81b / "models.v")
    for prog in _PROGS:
        shutil.copy2(otr / f"gates/g81b/runs/main/sw/{prog}.hex", dry_g81b / f"{prog}.hex")

    smoke = _load("test_m2i_g3_smoke", dry_s / "smoke.py")
    smoke.prepare(dry_s / "flow_results.tgz", dry_g81b, dry_out, programs=_PROGS, archive_sha=_M2G_ARCHIVE_SHA)
    shutil.rmtree(dry_s / "__pycache__", ignore_errors=True)  # the runner stages under python -B, so no bytecode

    for sub, target in (("stage", dry_out / "stage.sha256"), ("plan", dry_out / "plan.sha256")):
        p_posix = (dry_out / sub).as_posix()
        res = subprocess.run(
            [str(bash), "-c", f'cd "{p_posix}" && find . -type f -print0 | LC_ALL=C sort -z | xargs -0 sha256sum'],
            capture_output=True, text=True, check=True,
        )
        target.write_text(res.stdout, encoding="utf-8", newline="\n")

    # Fake completed build receipt + simv.
    simv = dry_out / "sim/obj/simv"
    simv.parent.mkdir(parents=True)
    simv.write_bytes(b"fake-simv-binary\n")
    simv_sha = _sha256_file(simv)
    man = json.loads((dry_out / "manifest.json").read_bytes())
    brec = {
        "stage": "build",
        "ok": True,
        "image": _SIM_IMG,
        "dry_plan_sha256": man["dry_plan_sha256"],
        "plan_tree_sha256": man["plan_tree_sha256"],
        "returncode": 0,
        "simv_sha256": simv_sha,
    }
    (dry_out / "sim/build_receipt.json").write_text(json.dumps(brec, indent=2) + "\n", encoding="utf-8", newline="\n")
    return simv_sha


def _make_fake_docker(tmp_path):
    fakebin = tmp_path / "fakebin"
    fakebin.mkdir()
    log_path = tmp_path / "fake_docker.log"
    helper = fakebin / "fake_docker.py"
    helper.write_text(
        "import hashlib, json, os, sys\n"
        "from pathlib import Path\n"
        "args = sys.argv[1:]\n"
        "log_p = Path(os.environ['FAKE_DOCKER_LOG'])\n"
        "if args[:2] == ['image', 'inspect']:\n"
        "    print(args[2])\n"
        "    sys.exit(0)\n"
        "if args and args[0] == 'stop':\n"
        "    with log_p.open('a', encoding='utf-8') as fh:\n"
        "        fh.write(f'stop {args[-1]}\\n')\n"
        "    sys.exit(0)\n"
        "assert args and args[0] == 'run', args\n"
        "mounts, ctr_env = {}, {}\n"
        "i = 1\n"
        "while i < len(args):\n"
        "    if args[i] == '-v':\n"
        "        spec = args[i + 1]\n"
        "        parts = spec.rsplit(':', 2)\n"
        "        if len(parts) == 3 and parts[2] in ('ro', 'rw'):\n"
        "            host, ctr = parts[0], parts[1]\n"
        "        else:\n"
        "            host, ctr = spec.rsplit(':', 1)\n"
        "        mounts[ctr] = Path(host)\n"
        "        i += 2\n"
        "    elif args[i] == '-e' and '=' in args[i + 1]:\n"
        "        ek, ev = args[i + 1].split('=', 1)\n"
        "        ctr_env[ek] = ev\n"
        "        i += 2\n"
        "    else:\n"
        "        i += 1\n"
        "out = mounts['/out']\n"
        "def sha(p):\n"
        "    return hashlib.sha256(p.read_bytes()).hexdigest()\n"
        "if '/stage/smoke.py' in args:\n"
        "    k = args.index('/stage/smoke.py')\n"
        "    sub = args[k + 1]\n"
        "    if sub == 'build':\n"
        "        with log_p.open('a', encoding='utf-8') as fh:\n"
        "            fh.write('dry/build\\n')\n"
        "        if os.environ.get('FAKE_DOCKER_FAIL_BUILD'):\n"
        "            sys.exit(int(os.environ['FAKE_DOCKER_FAIL_BUILD']))\n"
        "        brec_p = out / 'sim/build_receipt.json'\n"
        "        if brec_p.is_file():\n"
        "            json.loads(brec_p.read_bytes())\n"
        "        simv_p = out / 'sim/obj/simv'\n"
        "        simv_p.parent.mkdir(parents=True, exist_ok=True)\n"
        "        simv_p.write_bytes(b'fake-simv-binary\\n')\n"
        "        man = json.loads((out / 'manifest.json').read_bytes())\n"
        "        brec = {\n"
        "            'stage': 'build', 'ok': True, 'image': ctr_env['OPENTSENSE_IMAGE'],\n"
        "            'dry_plan_sha256': man['dry_plan_sha256'], 'plan_tree_sha256': man['plan_tree_sha256'],\n"
        "            'returncode': 0, 'simv_sha256': sha(simv_p),\n"
        "        }\n"
        "        brec_p.write_text(json.dumps(brec, indent=2) + '\\n', encoding='utf-8', newline='\\n')\n"
        "        sys.exit(0)\n"
        "    assert sub == 'run', args\n"
        "    prog = args[k + 5]\n"
        "    with log_p.open('a', encoding='utf-8') as fh:\n"
        "        fh.write(f'dry/{prog}\\n')\n"
        "    man = json.loads((out / 'manifest.json').read_bytes())\n"
        "    plan = json.loads((out / 'plan/dry_plan.json').read_bytes())\n"
        "    brec = json.loads((out / 'sim/build_receipt.json').read_bytes())\n"
        "    sc, ec = man['planned_markers'][prog]\n"
        "    ps = plan['programs'][prog]\n"
        "    pdir = out / 'results' / prog\n"
        "    pdir.mkdir(parents=True, exist_ok=True)\n"
        "    if (pdir / 'receipt.json').is_file():\n"
        "        json.loads((pdir / 'receipt.json').read_bytes())\n"
        "    (pdir / 'run.log').write_text(\n"
        "        f'MARK start cycle={sc}\\nMARK stop cycle={ec}\\n'\n"
        "        f\"RESULT result={ps['expected_result']} done=1 done_cycle={ec+10} start={sc} stop={ec} cycles={ec+20}\\n\"\n"
        "        f\"WINDOWS written={len(ps['windows'])} requested={len(ps['windows'])} truncated=0\\n\",\n"
        "        encoding='utf-8', newline='\\n',\n"
        "    )\n"
        "    wlen, per = plan['window_len_cycles'], plan['clock_period_ps']\n"
        "    for idx, w in enumerate(ps['windows']):\n"
        "        t0, t1 = round(w * per - per / 2.0), round((w + wlen) * per - per / 2.0)\n"
        "        (pdir / f'w{idx:03d}.vcd').write_text(\n"
        "            f'$timescale 1ps $end\\n$enddefinitions $end\\n#{t0}\\n#{t1}\\n',\n"
        "            encoding='utf-8', newline='\\n',\n"
        "        )\n"
        "    art = {p.relative_to(pdir).as_posix(): sha(p) for p in sorted(pdir.rglob('*')) if p.is_file() and p.name != 'receipt.json'}\n"
        "    rec = {\n"
        "        'stage': 'smoke', 'program': prog, 'ok': True, 'image': ctr_env['OPENTSENSE_IMAGE'],\n"
        "        'dry_plan_sha256': man['dry_plan_sha256'], 'simv_sha256': brec['simv_sha256'],\n"
        "        'expected_windows': len(ps['windows']), 'returncode': 0, 'artifacts_sha256': art,\n"
        "    }\n"
        "    (pdir / 'receipt.json').write_text(json.dumps(rec, indent=2) + '\\n', encoding='utf-8', newline='\\n')\n"
        "    sys.exit(0)\n"
        "if '/stage/g3/power.py' in args:\n"
        "    k = args.index('/stage/g3/power.py')\n"
        "    assert args[k + 1] == 'unit'\n"
        "    uid = args[k + 2]\n"
        "    vcd_sha = args[args.index('--vcd-sha256') + 1] if '--vcd-sha256' in args else None\n"
        "    with log_p.open('a', encoding='utf-8') as fh:\n"
        "        fh.write(f'power/{uid}\\n')\n"
        "    stage = mounts['/stage']\n"
        "    inv = json.loads((stage / 'inventory.json').read_bytes())\n"
        "    man = json.loads((out / 'power_manifest.json').read_bytes())\n"
        "    udir = out / 'results' / uid\n"
        "    udir.mkdir(parents=True, exist_ok=True)\n"
        "    if (udir / 'receipt.json').is_file():\n"
        "        json.loads((udir / 'receipt.json').read_bytes())\n"
        "    mp = udir / 'maps_32x32.npz'\n"
        "    if os.environ.get('FAKE_DOCKER_SKIP_MAPS_UNIT') == uid:\n"
        "        if mp.exists():\n"
        "            mp.unlink()\n"
        "        maps_sha = '0' * 64\n"
        "    else:\n"
        "        mp.write_bytes(f'fake-npz-{uid}\\n'.encode('utf-8'))\n"
        "        maps_sha = sha(mp)\n"
        "    if uid == 'default' and os.environ.get('FAKE_DOCKER_DELETE_REL'):\n"
        "        target = out.parent / os.environ['FAKE_DOCKER_DELETE_REL']\n"
        "        if target.exists():\n"
        "            target.unlink()\n"
        "    if uid == 'default' and os.environ.get('FAKE_DOCKER_BLOCK_COMPLETE'):\n"
        "        (out.parent / 'complete.sha256').mkdir(exist_ok=True)\n"
        "    ce = {'leaf_W': 1e-3, 'tile_W': 1e-3, 'rel_err': 0.0}\n"
        "    cons = {t: {c: dict(ce) for c in ('internal', 'switching', 'leakage', 'total')} for t in ('bottom', 'upper')}\n"
        "    meta = {'instance_count': len(inv['rectangles'])}\n"
        "    if uid != 'default':\n"
        "        meta['annotation'] = {'coverage_fraction': 1.0, 'meets_99pct_proposal': True, 'unmatched_scopes': []}\n"
        "    rec = {\n"
        "        'stage': 'power', 'unit_id': uid, 'arm': 'default' if uid == 'default' else 'vcd',\n"
        "        'status': 'ok', 'ok': True, 'image': ctr_env['ORFS_IMAGE'],\n"
        "        'liberty_sha256': man['liberty_sha256'], 'vcd_sha256': vcd_sha,\n"
        "        'meta': meta, 'tier_totals_W': {t: {c: 1e-3 for c in ('internal', 'switching', 'leakage', 'total')} for t in ('bottom', 'upper')},\n"
        "        'conservation': cons, 'maps_sha256': maps_sha,\n"
        "    }\n"
        "    (udir / 'receipt.json').write_text(json.dumps(rec, indent=2) + '\\n', encoding='utf-8', newline='\\n')\n"
        "    sys.exit(0)\n"
        "raise SystemExit(f'unexpected fake docker args: {args}')\n",
        encoding="utf-8",
        newline="\n",
    )
    wrapper = fakebin / "docker"
    wrapper.write_text(
        f'#!/bin/bash\nexec python -B "{helper.as_posix()}" "$@"\n',
        encoding="utf-8",
        newline="\n",
    )
    return fakebin, log_path


def _run_g3_resume(bash, out_dir, fakebin, log_path, extra_env=None):
    script = HERE / "run_m2i_g3.sh"
    env = os.environ.copy()
    env["FAKE_DOCKER_LOG"] = str(log_path)
    if extra_env:
        env.update(extra_env)
    # Convert Windows path to POSIX (/c/...) so PATH colon-splitting does not break it,
    # and assert fake docker shadows any host docker binary before invoking the script.
    cmd = (
        f'FAKEBIN=$(cygpath -u "{fakebin.as_posix()}"); '
        'export PATH="$FAKEBIN:$PATH"; '
        '[[ "$(command -v docker)" == "$FAKEBIN/docker" ]] || { echo "fake docker not on PATH" >&2; exit 99; }; '
        f'bash "{script.as_posix()}" --resume "{out_dir.as_posix()}"'
    )
    return subprocess.run([str(bash), "-c", cmd], capture_output=True, text=True, env=env, check=False)


def test_run_m2i_g3_sh_resume_refuses_changed_stage_hash(tmp_path):
    bash = Path(r"C:\Program Files\Git\bin\bash.exe")
    if not bash.is_file():
        pytest.skip("Git Bash not present")
    out_dir = tmp_path / "run_bad"
    _stage_fake_g3_dry(bash, out_dir)
    fakebin, log_path = _make_fake_docker(tmp_path)
    (out_dir / "run.log").write_text("prior line\n", encoding="utf-8", newline="\n")
    (out_dir / "status.txt").write_text("status=FAILED rc=124\n", encoding="utf-8", newline="\n")

    # Case 1: Tamper recorded dry/stage.sha256.
    stage_sha = out_dir / "dry/stage.sha256"
    orig_stage_sha = stage_sha.read_text(encoding="utf-8")
    stage_sha.write_text(orig_stage_sha.replace("0", "f", 1), encoding="utf-8", newline="\n")
    res = _run_g3_resume(bash, out_dir, fakebin, log_path)
    assert res.returncode == 3, res.stderr
    assert "resume refused" in res.stderr
    assert not log_path.exists()
    assert (out_dir / "run.log").read_text(encoding="utf-8") == "prior line\n"
    assert (out_dir / "status.txt").read_text(encoding="utf-8") == "status=FAILED rc=124\n"

    # Case 2: Tamper both dry/stage/smoke.py and dry/stage.sha256 so existing dir self-matches,
    # proving fresh-input re-verification catches drift against repo inputs.
    smoke_p = out_dir / "dry/stage/smoke.py"
    orig_smoke = smoke_p.read_bytes()
    smoke_p.write_bytes(orig_smoke + b"# drifted\n")
    res_hash = subprocess.run(
        [str(bash), "-c", f'cd "{(out_dir / "dry/stage").as_posix()}" && find . -type f -print0 | LC_ALL=C sort -z | xargs -0 sha256sum'],
        capture_output=True, text=True, check=True,
    )
    stage_sha.write_text(res_hash.stdout, encoding="utf-8", newline="\n")
    res2 = _run_g3_resume(bash, out_dir, fakebin, log_path)
    assert res2.returncode == 3, res2.stderr
    assert "fresh dry inputs do not match" in res2.stderr
    assert not log_path.exists()

    # Case 3: Restore stage, tamper manifest.json -> refused.
    smoke_p.write_bytes(orig_smoke)
    stage_sha.write_text(orig_stage_sha, encoding="utf-8", newline="\n")
    man_p = out_dir / "dry/manifest.json"
    man_p.write_text(man_p.read_text(encoding="utf-8") + " ", encoding="utf-8", newline="\n")
    res3 = _run_g3_resume(bash, out_dir, fakebin, log_path)
    assert res3.returncode == 3, res3.stderr
    assert "manifest.json does not match" in res3.stderr
    assert not log_path.exists()


def test_run_m2i_g3_sh_resume_skips_completed_program_and_power_unit(tmp_path):
    bash = Path(r"C:\Program Files\Git\bin\bash.exe")
    if not bash.is_file():
        pytest.skip("Git Bash not present")
    out_dir = tmp_path / "run_resume"
    simv_sha = _stage_fake_g3_dry(bash, out_dir)
    fakebin, log_path = _make_fake_docker(tmp_path)
    (out_dir / "run.log").write_text("prior run line\n", encoding="utf-8", newline="\n")

    # Stage 1 fake tree (like g3_m2g_b): build + matmult-int done; md5sum has tampered VCD hash (must rerun);
    # nsichneu and qrduino missing; power not staged yet.
    _write_fake_program(out_dir / "dry", "matmult-int", simv_sha)
    _write_fake_program(out_dir / "dry", "md5sum", simv_sha)
    (out_dir / "dry/results/md5sum/w000.vcd").write_text("corrupted\n", encoding="utf-8", newline="\n")

    res1 = _run_g3_resume(bash, out_dir, fakebin, log_path)
    assert res1.returncode == 0, f"stdout={res1.stdout}\nstderr={res1.stderr}\nlog={(out_dir / 'run.log').read_text(encoding='utf-8')}"
    calls1 = log_path.read_text(encoding="utf-8").splitlines()
    assert "dry/build" not in calls1
    assert "dry/matmult-int" not in calls1
    assert calls1[:3] == ["dry/md5sum", "dry/nsichneu", "dry/qrduino"]
    assert "power/default" in calls1 and len(calls1) == 3 + 17
    run_log1 = (out_dir / "run.log").read_text(encoding="utf-8")
    assert run_log1.startswith("prior run line\n")
    assert "resume out=" in run_log1
    assert "resume skip dry/build" in run_log1
    assert "resume skip dry/matmult-int" in run_log1
    assert (out_dir / "status.txt").read_text(encoding="utf-8").strip() == "status=COMPLETE rc=0"
    assert (out_dir / "complete.sha256").is_file()

    # Stage 2 fake tree (like g3_m2g): all 4 dry programs done, power staged, default + matmult-int/w000 done;
    # remove the other 15 power units and complete.sha256, then resume again.
    pwr_man = json.loads((out_dir / "power/power_manifest.json").read_bytes())
    keep_units = {"default", "matmult-int/w000"}
    for uid in pwr_man["vcd_units"]:
        if uid not in keep_units:
            shutil.rmtree(out_dir / "power/results" / uid)
    (out_dir / "complete.sha256").unlink()
    log_path.unlink()

    res2 = _run_g3_resume(bash, out_dir, fakebin, log_path)
    assert res2.returncode == 0, f"stdout={res2.stdout}\nstderr={res2.stderr}"
    calls2 = log_path.read_text(encoding="utf-8").splitlines()
    assert not any(c.startswith("dry/") for c in calls2)
    assert "power/default" not in calls2
    assert "power/matmult-int/w000" not in calls2
    assert len(calls2) == 15
    run_log2 = (out_dir / "run.log").read_text(encoding="utf-8")
    assert "resume skip power/default" in run_log2
    assert "resume skip power/matmult-int/w000" in run_log2

    # Tampering power/stage.sha256 must also refuse resume with zero docker calls.
    log_path.unlink()
    pwr_sha = out_dir / "power/stage.sha256"
    pwr_sha.write_text(pwr_sha.read_text(encoding="utf-8").replace("0", "f", 1), encoding="utf-8", newline="\n")
    res3 = _run_g3_resume(bash, out_dir, fakebin, log_path)
    assert res3.returncode == 3, res3.stderr
    assert "resume refused" in res3.stderr
    assert not log_path.exists()


@pytest.fixture(scope="module")
def _completed_g3_run(tmp_path_factory):
    bash = Path(r"C:\Program Files\Git\bin\bash.exe")
    if not bash.is_file():
        pytest.skip("Git Bash not present")
    root = tmp_path_factory.mktemp("g3_complete_base")
    out_dir = root / "run_done"
    fakebin, log_path = _make_fake_docker(root)
    simv_sha = _stage_fake_g3_dry(bash, out_dir)
    for prog in _PROGS:
        _write_fake_program(out_dir / "dry", prog, simv_sha)
    res = _run_g3_resume(bash, out_dir, fakebin, log_path)
    assert res.returncode == 0, f"stdout={res.stdout}\nstderr={res.stderr}"
    assert (out_dir / "complete.sha256").is_file()
    return bash, out_dir, fakebin


def test_run_m2i_g3_sh_resume_refuses_tampered_complete_sha256(tmp_path, _completed_g3_run):
    bash, base_dir, fakebin = _completed_g3_run
    out_dir = tmp_path / "run_done"
    shutil.copytree(base_dir, out_dir)
    log_path = tmp_path / "docker.log"

    orig_manifest = (out_dir / "complete.sha256").read_bytes()
    rec_p = out_dir / "power/results/default/receipt.json"
    rec = json.loads(rec_p.read_bytes())
    rec["tier_totals_W"]["bottom"]["total"] += 0.5  # maps_sha256 stays intact
    rec_p.write_text(json.dumps(rec, indent=2) + "\n", encoding="utf-8", newline="\n")

    res = _run_g3_resume(bash, out_dir, fakebin, log_path)
    assert res.returncode == 3, f"stdout={res.stdout}\nstderr={res.stderr}"
    assert "resume refused: complete.sha256 does not verify" in res.stderr
    assert (out_dir / "complete.sha256").read_bytes() == orig_manifest
    assert not log_path.exists()


def test_run_m2i_g3_sh_finalization_checks_artifacts_and_manifest_order(tmp_path, _completed_g3_run):
    bash, completed_dir, fakebin = _completed_g3_run
    base_dir = tmp_path / "base"
    shutil.copytree(completed_dir, base_dir)
    (base_dir / "complete.sha256").unlink()
    shutil.rmtree(base_dir / "power/results/default")

    cases = [
        ("missing_maps", {"FAKE_DOCKER_SKIP_MAPS_UNIT": "default"}),
        ("missing_simv", {"FAKE_DOCKER_DELETE_REL": "dry/sim/obj/simv"}),
        ("missing_vcd", {"FAKE_DOCKER_DELETE_REL": "dry/results/qrduino/w000.vcd"}),
        ("manifest_write_fail", {"FAKE_DOCKER_BLOCK_COMPLETE": "1"}),
    ]
    for name, extra_env in cases:
        case_dir = tmp_path / name
        shutil.copytree(base_dir, case_dir)
        case_log = tmp_path / f"{name}_docker.log"
        res = _run_g3_resume(bash, case_dir, fakebin, case_log, extra_env=extra_env)
        assert res.returncode != 0, f"{name} unexpectedly succeeded"
        status_txt = (case_dir / "status.txt").read_text(encoding="utf-8").strip()
        assert status_txt.startswith("status=FAILED "), f"{name}: got {status_txt!r}"
        assert "COMPLETE" not in status_txt
        if name != "manifest_write_fail":
            assert not (case_dir / "complete.sha256").exists(), f"{name} wrote complete.sha256"


def test_run_m2i_g3_sh_resume_deletes_malformed_receipt_before_relaunch(tmp_path, _completed_g3_run):
    bash, completed_dir, fakebin = _completed_g3_run
    out_dir = tmp_path / "run_malformed"
    shutil.copytree(completed_dir, out_dir)
    (out_dir / "complete.sha256").unlink()
    log_path = tmp_path / "docker.log"

    # Corrupt build, program, and power receipts with malformed JSON; keep sibling files intact.
    (out_dir / "dry/sim/build_receipt.json").write_text("{truncated\n", encoding="utf-8", newline="\n")
    (out_dir / "dry/sim/keep.txt").write_text("keep-build\n", encoding="utf-8", newline="\n")
    (out_dir / "dry/results/md5sum/receipt.json").write_text("{truncated\n", encoding="utf-8", newline="\n")
    (out_dir / "dry/results/md5sum/keep.txt").write_text("keep-prog\n", encoding="utf-8", newline="\n")
    (out_dir / "power/results/default/receipt.json").write_text("{truncated\n", encoding="utf-8", newline="\n")
    (out_dir / "power/results/default/keep.txt").write_text("keep-pwr\n", encoding="utf-8", newline="\n")

    res = _run_g3_resume(bash, out_dir, fakebin, log_path)
    assert res.returncode == 0, f"stdout={res.stdout}\nstderr={res.stderr}\nlog={(out_dir / 'run.log').read_text(encoding='utf-8')}"
    calls = log_path.read_text(encoding="utf-8").splitlines()
    assert calls == ["dry/build", "dry/md5sum", "power/default"]
    assert (out_dir / "dry/sim/keep.txt").read_text(encoding="utf-8") == "keep-build\n"
    assert (out_dir / "dry/results/md5sum/keep.txt").read_text(encoding="utf-8") == "keep-prog\n"
    assert (out_dir / "power/results/default/keep.txt").read_text(encoding="utf-8") == "keep-pwr\n"
    assert json.loads((out_dir / "dry/sim/build_receipt.json").read_bytes())["ok"] is True
    assert json.loads((out_dir / "dry/results/md5sum/receipt.json").read_bytes())["ok"] is True
    assert json.loads((out_dir / "power/results/default/receipt.json").read_bytes())["ok"] is True


def test_run_m2i_g3_sh_build_failure_stops_active_container(tmp_path):
    bash = Path(r"C:\Program Files\Git\bin\bash.exe")
    if not bash.is_file():
        pytest.skip("Git Bash not present")
    out_dir = tmp_path / "run_build_fail"
    _stage_fake_g3_dry(bash, out_dir)
    (out_dir / "dry/sim/build_receipt.json").unlink()
    fakebin, log_path = _make_fake_docker(tmp_path)

    res = _run_g3_resume(bash, out_dir, fakebin, log_path, extra_env={"FAKE_DOCKER_FAIL_BUILD": "124"})
    assert res.returncode == 1, f"stdout={res.stdout}\nstderr={res.stderr}"
    assert (out_dir / "status.txt").read_text(encoding="utf-8").strip() == "status=FAILED rc=1"
    calls = log_path.read_text(encoding="utf-8").splitlines()
    assert "dry/build" in calls
    assert any(c.startswith("stop m2i-g3-build-") for c in calls), f"expected docker stop for build container, got {calls}"


# ---------------------------------------------------------------------------
# 6. Power-scale (--power-scale) tests
# ---------------------------------------------------------------------------

def test_scale_power_maps_unit_and_exact():
    dyn = np.array([1.25e-3, 0.0, 2.5e-3, 3.75e-3], dtype=np.float64)
    leak = np.array([1.0e-6, 2.0e-6, 0.0, 4.0e-6], dtype=np.float64)
    dyn_orig = dyn.copy()
    leak_orig = leak.copy()

    # S=1 leaves arrays completely unchanged (bit-identical and untouched).
    d1, l1 = m2i.scale_power_maps(dyn, leak, 1.0)
    assert d1 is dyn and l1 is leak
    assert np.array_equal(d1, dyn_orig)
    assert np.array_equal(l1, leak_orig)

    # S=2.5 scales both arrays exactly without mutating inputs.
    d25, l25 = m2i.scale_power_maps(dyn, leak, 2.5)
    assert np.array_equal(dyn, dyn_orig)
    assert np.array_equal(leak, leak_orig)
    assert np.array_equal(d25, dyn_orig * 2.5)
    assert np.array_equal(l25, leak_orig * 2.5)


@pytest.mark.parametrize(
    "bad_s",
    [0, 0.0, -0.0, -1.0, -2.5, 1e-4, 0.01, 0.09, 10.01, 100.0, float("nan"), float("inf"), float("-inf")],
)
def test_power_scale_refuses_out_of_range_or_nonfinite(tmp_path, bad_s):
    dyn = np.array([1.0e-3, 2.0e-3], dtype=np.float64)
    leak = np.array([1.0e-6, 2.0e-6], dtype=np.float64)
    with pytest.raises(ValueError, match=r"\[0\.1, 10\]"):
        m2i.validate_power_scale(bad_s)
    with pytest.raises(ValueError, match=r"\[0\.1, 10\]"):
        m2i.scale_power_maps(dyn, leak, bad_s)
    with pytest.raises(SystemExit):
        m2i.parse_args(["--layout", "g1b", "--out", str(tmp_path / "o"), "--power-scale", str(bad_s)])


@pytest.mark.parametrize("good_s", [0.1, 1.0, 2.5, 10.0])
def test_power_scale_accepts_bounds(tmp_path, good_s):
    assert m2i.validate_power_scale(good_s) == good_s
    args = m2i.parse_args(["--layout", "g1b", "--out", str(tmp_path / "o"), "--power-scale", str(good_s)])
    assert args.power_scale == good_s


def test_power_scale_refuses_bool_and_ss_corner(tmp_path):
    with pytest.raises(ValueError, match=r"\[0\.1, 10\]"):
        m2i.validate_power_scale(True)
    with pytest.raises(ValueError, match=r"\[0\.1, 10\]"):
        m2i.validate_power_scale(False)
    with pytest.raises(SystemExit):
        m2i.parse_args(["--layout", "g1b", "--out", str(tmp_path / "o"), "--corner", "ss", "--power-scale", "2.5"])
    with pytest.raises(SystemExit):
        m2i.parse_args(["--layout", "g1b", "--out", str(tmp_path / "o"), "--corner", "ss", "--power-scale", "1.0"])
    args = m2i.parse_args(["--layout", "g1b", "--out", str(tmp_path / "o"), "--power-scale", "2.5"])
    assert args.power_scale == 2.5


def test_tt_settings_hash_differs_with_power_scale(tmp_path):
    base_ctx = {
        "layout": "g1b",
        "upper_derate": 1.10,
        "node_counts": m2i.NODE_COUNTS["g1b"],
        "pins": {"stage": {"6_final.odb": "abc"}},
    }
    s1, h1 = m2i.build_tt_settings({**base_ctx, "power_scale": 1.0})
    s25, h25 = m2i.build_tt_settings({**base_ctx, "power_scale": 2.5})
    assert s1["power_scale"] == 1.0
    assert s25["power_scale"] == 2.5
    assert h1 != h25

    out = tmp_path / "tt_run"
    out.mkdir()
    m2i.write_json_atomic(out / "manifest.json", {"settings_hash": h1, "settings": s1})
    assert m2i.check_out_dir(out, {"settings_hash": h1, "settings": s1}) == "resume"
    with pytest.raises(ValueError, match="other settings"):
        m2i.check_out_dir(out, {"settings_hash": h25, "settings": s25})


class _FakeLeak:
    """Table-driven log-linear leakage model matching et.LeakModel (constant when all columns equal)."""

    def __init__(self, temps_c, leak_w, tile, n, scale):
        self.temps_c = np.asarray(temps_c, dtype=float)
        self.leak_w = np.asarray(leak_w, dtype=float) * float(scale)

    def tiles(self, t_k):
        tc = np.asarray(t_k, dtype=float) - 273.15
        k = np.clip(np.searchsorted(self.temps_c, tc) - 1, 0, len(self.temps_c) - 2)
        w = (tc - self.temps_c[k]) / (self.temps_c[k + 1] - self.temps_c[k])
        rows = np.arange(len(self.leak_w))
        lo = self.leak_w[rows, k]
        hi = self.leak_w[rows, k + 1]
        pos = (lo > 0) & (hi > 0)
        out = np.zeros(len(rows), dtype=float)
        with np.errstate(over="ignore", invalid="ignore"):
            out[pos] = np.exp(np.log(lo[pos]) + w[pos] * (np.log(hi[pos]) - np.log(lo[pos])))
        return out


class _FakeClassifyRes:
    def __init__(self, t, status):
        self.T = t
        self.status = status


def _fake_classify(r_op, dyn, leak, t_amb, max_it=400, T_cap=1000.0):
    t = np.full(len(dyn), t_amb, dtype=float)
    for _ in range(max_it):
        with np.errstate(over="ignore", invalid="ignore"):
            tn = t_amb + r_op @ (dyn + leak.tiles(t))
        if not np.all(np.isfinite(tn)) or float(np.max(tn)) > T_cap:
            return _FakeClassifyRes(tn, "runaway")
        if float(np.abs(tn - t).max()) < 1e-11:
            return _FakeClassifyRes(tn, "converged")
        t = tn
    return _FakeClassifyRes(t, "not_converged")


def _fake_solve_direct(rm, dyn, leak_anchor, crv, temps_c, t_amb=300.0):
    leak_w = np.asarray(leak_anchor, dtype=float)[:, None] * np.asarray(crv, dtype=float)[None, :]
    n = len(dyn)
    lk = _FakeLeak(temps_c, leak_w, np.arange(n), n, 1.0)
    res = _fake_classify(rm, np.asarray(dyn, dtype=float), lk, t_amb)
    return res.T, res.status


def _fake_bracket(rm, dyn, leak_anchor, crv, temps_c, mask, lo=1e-2, hi=1e6, rtol=1e-4):
    def probe(s):
        la = np.where(mask, leak_anchor * s, leak_anchor)
        _, st = _fake_solve_direct(rm, dyn, la, crv, temps_c)
        return st

    if probe(lo) != "converged" or probe(hi) != "runaway":
        raise RuntimeError(f"bracket [{lo:g}, {hi:g}] does not contain the boundary")
    a, b = float(lo), float(hi)
    while b / a - 1.0 > rtol:
        m = math.sqrt(a * b)
        if probe(m) == "converged":
            a = m
        else:
            b = m
    return {"s_lo": a, "s_hi": b, "s_star": math.sqrt(a * b)}


def _make_fake_tt_harness(
    tmp_path,
    real_grid,
    *,
    layout="m2g",
    r_mat=None,
    dyn_base=None,
    leak_base=None,
    curve=None,
    margin_maps_override=None,
):
    unit = "matmult-int/w000"
    node_counts = m2i.NODE_COUNTS[layout]
    anchor_ps = m2i.ANCHORS_25C_PS[layout]
    vcd_dir = tmp_path / f"vcd_{layout}"
    vcd_file = vcd_dir / "matmult-int/w000.vcd"
    vcd_file.parent.mkdir(parents=True, exist_ok=True)
    vcd_file.write_text("$timescale 1ps $end\n", encoding="utf-8")
    vcd_sha = _sha256_file(vcd_file)

    g3_dir = tmp_path / f"g3_{layout}"
    rec_dir = g3_dir / "results" / unit
    rec_dir.mkdir(parents=True, exist_ok=True)
    n_inst = node_counts["BOT_VDD"] + node_counts["TOP_VDD"]
    (rec_dir / "receipt.json").write_text(
        json.dumps({
            "meta": {
                "instance_count": n_inst,
                "design_total_W": {"total": 0.006},
                "annotation": {"vcd_pins": 50000},
            },
            "tier_totals_W": {"bottom": {"total": 0.004}, "upper": {"total": 0.002}},
        }),
        encoding="utf-8",
    )

    r_mat = np.array([[4000.0, 500.0], [500.0, 3000.0]], dtype=float) if r_mat is None else np.asarray(r_mat, float)
    dyn_base = np.array([3.5e-3, 2.0e-3], dtype=float) if dyn_base is None else np.asarray(dyn_base, float)
    leak_base = np.array([1.0e-6, 1.0e-6], dtype=float) if leak_base is None else np.asarray(leak_base, float)
    curve = np.array([1.0, 2.0, 4.0, 8.0, 16.0], dtype=float) if curve is None else np.asarray(curve, float)
    temps_c = np.array([25.0, 50.0, 75.0, 100.0, 125.0], dtype=float)

    class FakeG4:
        TEMPS_C = temps_c

        @staticmethod
        def load_g3_unit_power(g3_power_dir, u, expected_manifest_sha=None):
            return dyn_base.copy(), leak_base.copy(), {"maps_sha256": "maps_sha"}

        @staticmethod
        def compute_mesh_margins(rm, dyn, leak_anchor, crv, ambients):
            m_dyn, m_leak = margin_maps_override if margin_maps_override is not None else (dyn, leak_anchor)
            t, st_nom = _fake_solve_direct(rm, m_dyn, m_leak, crv, temps_c)
            all_mask = np.ones(len(m_dyn), dtype=bool)
            half = len(m_dyn) // 2
            bot_mask = np.arange(len(m_dyn)) < half
            up_mask = ~bot_mask
            stack_b = _fake_bracket(rm, m_dyn, m_leak, crv, temps_c, all_mask)
            bot_b = _fake_bracket(rm, m_dyn, m_leak, crv, temps_c, bot_mask)
            up_b = _fake_bracket(rm, m_dyn, m_leak, crv, temps_c, up_mask)
            st = cp.tier_stats(t)
            return {
                m2i.AMBIENT_NAME: {
                    "nominal": {
                        "status": st_nom,
                        "bottom_peak_K": st["bot_peak_K"],
                        "upper_peak_K": st["up_peak_K"],
                        "bottom_mean_K": st["bot_mean_K"],
                        "upper_mean_K": st["up_mean_K"],
                        "newton_picard_max_abs_K": 0.0 if st_nom == "converged" else None,
                        "upper_solution_certified": st_nom == "converged",
                    },
                    "stack": stack_b,
                    "bottom": bot_b,
                    "upper": up_b,
                    "certificates": {"all_converged_have_upper_solution": st_nom == "converged"},
                }
            }

    class FakeDP:
        @staticmethod
        def _tagged(ev, prefix):
            c = {"n": 0}

            def call(state, tag=None):
                c["n"] += 1
                name = tag or f"k{c['n'] - 1}"
                return ev(state, tag=f"{prefix}_{name}")

            return call

    class FakeET:
        LeakModel = _FakeLeak

    class FakeRunaway:
        classify = staticmethod(_fake_classify)

    calls = []

    def fake_runner(stage_dir, tcl_path, call_dir, vcd_path=None):
        calls.append(Path(call_dir).name)
        tcl_txt = Path(tcl_path).read_text(encoding="utf-8")
        wf_bot = float(tcl_txt.split("M7} ")[1].splitlines()[0])
        wf_up = float(tcl_txt.split("M3_add} ")[1].splitlines()[0])
        out = Path(call_dir)
        for net, vnom in si.NETS.items():
            wf = wf_bot if net.startswith("BOT_") else wf_up
            base_drop = 0.001 if net.startswith("BOT_") else 0.0005
            drop = base_drop * wf if "VDD" in net else -base_drop * wf
            with open(out / f"v_{net}.csv", "w", encoding="utf-8", newline="\n") as fh:
                fh.write("Voltage\n")
                fh.write(f"{vnom - drop:.6f}\n" * node_counts[net])
        is_anchor = Path(call_dir).name in ("anchor_25C", "base")
        per = anchor_ps if is_anchor else anchor_ps + 20.0 * (wf_bot - 1.0)
        vcd_pins = None if vcd_path is None else 50000
        return _fake_openroad_log(per, power_w=0.006, vcd_pins=vcd_pins), 0.1, 1024

    def make_ctx(power_scale):
        return {
            "layout": layout,
            "upper_derate": 1.10,
            "power_scale": power_scale,
            "node_counts": node_counts,
            "tt_stage_dir": tmp_path,
            "g3_power_dir": g3_dir,
            "vcd_dir": vcd_dir,
            "power_manifest": {
                "vcd_units": {unit: {"program": "matmult-int", "window_index": 0, "vcd_sha256": vcd_sha}}
            },
            "power_manifest_sha": "pm_sha",
            "r_mat": r_mat,
            "r_op": r_mat,
            "curve": curve,
            "grid": real_grid,
            "g4": FakeG4,
            "dp": FakeDP,
            "et": FakeET,
            "runaway": FakeRunaway,
            "pins": {"stage": {"6_final.odb": "abc"}},
        }

    return unit, make_ctx, fake_runner, calls


def test_power_scale_ir_arm_and_c5_check(real_grid):
    # Verify coupled.current_scale cancels S when dyn/leak are scaled, so arm = ARM * S restores S-scaled IR,
    # and _c5_check still verifies per-tier resistance isolation at S != 1.
    r_mat = np.array([[4000.0, 500.0], [500.0, 3000.0]], dtype=float)
    dyn = np.array([3.5e-3, 2.0e-3], dtype=float)
    leak = np.array([1.0e-6, 1.0e-6], dtype=float)
    curve = np.array([1.0, 2.0, 4.0, 8.0, 16.0], dtype=float)
    temps_c = np.array([25.0, 50.0, 75.0, 100.0, 125.0], dtype=float)

    def eval_state(state):
        return {
            "ir_raw": {
                "bot": {
                    "vdd_avg": 5e-4 * state["wf_bot"],
                    "vss_avg": 4e-4 * state["wf_bot"],
                    "vdd_max": 2e-3 * state["wf_bot"],
                    "vss_max": 1.5e-3 * state["wf_bot"],
                },
                "up": {
                    "vdd_avg": 3e-4 * state["wf_up"],
                    "vss_avg": 2.5e-4 * state["wf_up"],
                    "vdd_max": 6e-4 * state["wf_up"],
                    "vss_max": 5e-4 * state["wf_up"],
                },
            },
            "timing": {"period_min_ps": 1600.0, "wns_ps": -400.0, "tns_ps": -1000.0, "fmax_MHz": 625.0},
            "composed_state": m2i.compose_state(state, upper_derate=1.10),
        }

    d25, l25 = m2i.scale_power_maps(dyn, leak, 2.5)
    case1 = cp.ThermalCase(r_mat, dyn, leak, curve, temps_c, 300.0, _fake_classify, _FakeLeak)
    case25 = cp.ThermalCase(r_mat, d25, l25, curve, temps_c, 300.0, _fake_classify, _FakeLeak)

    loop1 = cp.coupled_loop(case1, eval_state, real_grid, arm=m2i.ARM)
    loop25 = cp.coupled_loop(case25, eval_state, real_grid, arm=m2i.ARM * 2.5)
    assert loop1["status"] == "converged" and loop25["status"] == "converged"
    # At S=2.5, scaled IR must be > 2.5x unscaled IR (2.5x current + hotter wire resistance & leakage).
    assert loop25["final"]["ir"]["bot"]["avg_V"] > 2.5 * loop1["final"]["ir"]["bot"]["avg_V"]
    assert loop25["final"]["ir"]["up"]["avg_V"] > 2.5 * loop1["final"]["ir"]["up"]["avg_V"]
    # And _c5_check passes at S=2.5 with uniform bounds.
    bnd25 = m2i._bounds(lambda st, tag=None: eval_state(st), loop25["single_pass"], real_grid)
    c5 = m2i._c5_check(loop25, bnd25)
    assert all(v["ok"] for v in c5.values())


def test_run_tt_mode_power_scale_controls_and_picard_check(tmp_path, real_grid):
    unit, make_ctx, fake_runner, _ = _make_fake_tt_harness(tmp_path, real_grid, layout="m2g")

    out1 = tmp_path / "out_x1"
    summ1, rc1 = m2i.run_tt_mode(make_ctx(1.0), out1, (unit,), runner=fake_runner, skip_controls=True)
    assert rc1 == 0
    assert summ1["verdict"] == "COMPLETE"
    assert summ1["c0_all_ok"] is True
    assert summ1["c_scale_all_ok"] is True
    assert summ1["c_scale"]["ok"] is True
    assert summ1["c_scale"]["max_abs_K"] <= m2i.C_SCALE_TOL_K
    assert "power_scale" not in summ1

    out25 = tmp_path / "out_x25"
    summ25, rc25 = m2i.run_tt_mode(make_ctx(2.5), out25, (unit,), runner=fake_runner, skip_controls=True)
    assert rc25 == 0
    assert summ25["verdict"] == "COMPLETE"
    assert summ25["anchor_ok"] is True
    assert summ25["c1_all_ok"] is True
    assert summ25["c5_all_ok"] is True
    assert summ25["c0_all_ok"] is True
    assert summ25["c_scale_all_ok"] is True
    assert summ25["c_scale"]["ok"] is True
    assert summ25["c_scale"]["max_abs_K"] <= m2i.C_SCALE_TOL_K
    assert summ25["power_scale"] == 2.5
    assert summ25["cases"][unit]["c0_ok"] is True
    assert summ25["cases"][unit]["c_scale_ok"] is True
    nom1 = json.loads((out1 / "results" / unit / f"{m2i.AMBIENT_NAME}.json").read_bytes())
    nom25 = json.loads((out25 / "results" / unit / f"{m2i.AMBIENT_NAME}.json").read_bytes())
    assert nom25["c0"]["mode"] == "picard_self_check" and nom25["c0"]["ok"] is True
    assert nom25["c_scale"]["ok"] is True and nom25["c_scale"]["power_scale"] == 2.5
    assert math.isclose(nom25["p0_W"]["bot"], 2.5 * nom1["p0_W"]["bot"], rel_tol=1e-12)
    assert summ25["cases"][unit]["ir_avg_V"]["bot"] > 2.5 * summ1["cases"][unit]["ir_avg_V"]["bot"]
    assert summ25["cases"][unit]["final_T"]["bot_mean_K"] > summ1["cases"][unit]["final_T"]["bot_mean_K"]
    assert summ25["cases"][unit]["s_crit_stack"] < summ1["cases"][unit]["s_crit_stack"]
    assert summ1["settings_hash"] != summ25["settings_hash"]

    # G1b at S != 1.0 also uses Picard self-check (does not read unscaled G4 reference files) and passes c_scale.
    _, make_g1b_ctx, g1b_runner, _ = _make_fake_tt_harness(tmp_path, real_grid, layout="g1b")
    out_g1b = tmp_path / "out_g1b_x25"
    summ_g1b, rc_g1b = m2i.run_tt_mode(make_g1b_ctx(2.5), out_g1b, (unit,), runner=g1b_runner, skip_controls=True)
    assert rc_g1b == 0 and summ_g1b["verdict"] == "COMPLETE"
    assert summ_g1b["c0_all_ok"] is True and summ_g1b["c_scale"]["ok"] is True
    nom_g1b = json.loads((out_g1b / "results" / unit / f"{m2i.AMBIENT_NAME}.json").read_bytes())
    assert nom_g1b["c0"]["mode"] == "picard_self_check"

    # Resume refuses mixing scales in the same out dir.
    with pytest.raises(ValueError, match="other settings"):
        m2i.run_tt_mode(make_ctx(2.5), out1, (unit,), runner=fake_runner, skip_controls=True)


def test_power_scale_mutation_unscaled_maps_fails(tmp_path, real_grid, monkeypatch):
    # Mutation 1: both margin and ThermalCase receive the unscaled maps (scale_power_maps made a no-op).
    # Picard self-check alone would pass because both agree on the unscaled maps, so c_scale must catch it.
    unit, make_ctx, fake_runner, _ = _make_fake_tt_harness(tmp_path, real_grid, layout="m2g")
    with monkeypatch.context() as mp:
        mp.setattr(m2i, "scale_power_maps", lambda dyn, leak, s=1.0: (dyn, leak))
        summ_both, rc_both = m2i.run_tt_mode(
            make_ctx(2.5), tmp_path / "mut_both", (unit,), runner=fake_runner, skip_controls=True
        )
    assert rc_both == 1
    assert summ_both["verdict"] == "INVALID"
    assert summ_both["c_scale"]["ok"] is False
    assert summ_both["c_scale_all_ok"] is False
    assert summ_both["cases"][unit]["c_scale_ok"] is False
    assert summ_both["c_scale"]["max_abs_K"] > 1.0

    # Mutation 2: only ThermalCase receives the unscaled maps while margin receives scaled maps.
    orig_tc = cp.ThermalCase

    def unscaled_main_tc(r_op, dyn, leak_anchor, rel_curve, temps_c, t_amb, classify, leak_model):
        if not np.allclose(rel_curve, 1.0):
            return orig_tc(r_op, dyn / 2.5, leak_anchor / 2.5, rel_curve, temps_c, t_amb, classify, leak_model)
        return orig_tc(r_op, dyn, leak_anchor, rel_curve, temps_c, t_amb, classify, leak_model)

    with monkeypatch.context() as mp:
        mp.setattr(cp, "ThermalCase", unscaled_main_tc)
        summ_tc, rc_tc = m2i.run_tt_mode(
            make_ctx(2.5), tmp_path / "mut_tc", (unit,), runner=fake_runner, skip_controls=True
        )
    assert rc_tc == 1
    assert summ_tc["verdict"] == "INVALID"
    assert summ_tc["c_scale"]["ok"] is False
    assert summ_tc["c0_all_ok"] is False

    # Mutation 3: only margin receives the unscaled maps while ThermalCase receives scaled maps.
    # c_scale passes for ThermalCase, and Picard self-check (c0) catches the unscaled margin.
    dyn_unscaled = np.array([3.5e-3, 2.0e-3], dtype=float)
    leak_unscaled = np.array([1.0e-6, 1.0e-6], dtype=float)
    unit_m, make_ctx_m, runner_m, _ = _make_fake_tt_harness(
        tmp_path, real_grid, layout="m2g", margin_maps_override=(dyn_unscaled, leak_unscaled)
    )
    summ_m, rc_m = m2i.run_tt_mode(
        make_ctx_m(2.5), tmp_path / "mut_margin", (unit_m,), runner=runner_m, skip_controls=True
    )
    assert rc_m == 1
    assert summ_m["verdict"] == "INVALID"
    assert summ_m["c_scale"]["ok"] is True
    assert summ_m["c0_all_ok"] is False
    assert summ_m["cases"][unit_m]["c0_ok"] is False


def test_power_scale_runaway_records_thermal_runaway_without_exception(tmp_path, real_grid):
    # Synthetic high-S runaway case: frozen 25 C linear rise stays below T_cap (c_scale passes),
    # while temperature-dependent leakage drives runaway even at the 0.01 bracket probe.
    unit, make_ctx, fake_runner, calls = _make_fake_tt_harness(
        tmp_path,
        real_grid,
        layout="m2g",
        r_mat=[[20000.0, 2000.0], [2000.0, 15000.0]],
        dyn_base=[3.5e-3, 2.0e-3],
        leak_base=[2.0e-4, 2.0e-4],
        curve=[1.0, 4.0, 16.0, 64.0, 256.0],
    )
    out_run = tmp_path / "out_runaway"
    summ, rc = m2i.run_tt_mode(make_ctx(5.0), out_run, (unit,), runner=fake_runner, skip_controls=True)
    assert rc == 1
    assert summ["failures"] == {}
    assert summ["missing"] == []
    assert summ["complete"] is True
    assert summ["c_scale"]["ok"] is True
    assert summ["cases"][unit]["status"] == "thermal_runaway"
    assert summ["cases"][unit]["iterations"] == 0
    assert summ["cases"][unit]["s_crit_stack"] is None
    assert summ["cases"][unit]["s_crit_bottom"] is None
    assert summ["cases"][unit]["s_crit_upper"] is None
    assert summ["all_converged"] is False
    assert summ["verdict"] == "INVALID"
    assert calls == ["anchor_25C", "base"]  # Zero coupled-loop or bound OpenROAD calls on runaway.
    nom = json.loads((out_run / "results" / unit / f"{m2i.AMBIENT_NAME}.json").read_bytes())
    assert nom["arms"]["x1"]["status"] == "thermal_runaway"
    assert nom["s_crit_certificates"]["bracket_unavailable"] == "thermal_runaway"
    assert nom["c_scale"]["ok"] is True


def test_run_tt_density_sh_syntax():
    script = HERE / "runs/run_tt_density.sh"
    txt = script.read_text(encoding="utf-8")
    assert "--power-scale 2.5" in txt
    assert "g4c_g1b_tt_x2.5" in txt
    assert "g4c_m2g_tt_x2.5" in txt
    assert "--m2g-g3-dir gates/m2/m2i/runs/g3_m2g_b" in txt
    assert "PYTHONPATH=D:/Work/FYP-search/fyp/opentsense" in txt
    bash = Path(r"C:\Program Files\Git\bin\bash.exe")
    if bash.is_file():
        syn = subprocess.run([str(bash), "-n", str(script)], capture_output=True, text=True, check=False)
        assert syn.returncode == 0, syn.stderr


def test_compare_power_gap_and_refusals(tmp_path):
    cmp_mod = _load("m2i_compare_power_under_test", HERE / "compare_power.py")
    ok = {k: True for k in ("complete", *cmp_mod.CHECKS, "c_scale_all_ok")}

    def write(lay, tag, period, scale, verdict="COMPLETE"):
        case = {"unit": "u/w0", "period_min_ps": period, "base_period_min_ps": period - 30.0,
                "final_T": {"bot_peak_K": 320.0, "up_peak_K": 315.0}, "ir_max_V": {},
                "s_crit_stack": 80.0, "s_crit_bottom": 120.0, "s_crit_upper": 200.0}
        doc = {**ok, "verdict": verdict, "cases": [case], **({"power_scale": scale} if scale != 1.0 else {})}
        d = tmp_path / f"g4c_{lay}_{tag}"
        d.mkdir()
        (d / "summary.json").write_text(json.dumps(doc), encoding="utf-8")

    write("g1b", "a", 1800.0, 2.5)
    write("m2g", "a", 1650.0, 2.5)
    good = cmp_mod.compare(tmp_path, "a")
    assert good["failed_checks"] == [] and good["gap_ps"]["min"] == -150.0 and good["power_scale"] == 2.5
    write("g1b", "mix", 1760.0, 1.0)   # a x1 G1b beside a x2.5 M2g must not be compared
    write("m2g", "mix", 1650.0, 2.5)
    assert any("power_scale mismatch" in b for b in cmp_mod.compare(tmp_path, "mix")["failed_checks"])
    write("g1b", "inv", 1800.0, 2.5, verdict="INVALID")   # flags true but verdict INVALID
    write("m2g", "inv", 1650.0, 2.5)
    out = cmp_mod.compare(tmp_path, "inv")
    assert "g1b:verdict=INVALID" in out["failed_checks"] and "gap_ps" not in out
