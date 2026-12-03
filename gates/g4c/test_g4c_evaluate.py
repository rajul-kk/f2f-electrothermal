"""G4c evaluator: controls, validity and bars on synthetic cases (no OpenROAD, no run directory beyond tmp)."""
import copy
import hashlib
import importlib.util
import json
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("g4c_evaluate_test", HERE / "evaluate.py")
ev = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ev)

RAW = {"vdd_avg": 1e-3, "vss_avg": 1e-3, "vdd_max": 2e-3, "vss_max": 2e-3}
CONTROLS_OK = {"c2_ok": True, "c3": {"ok": True}, "linearity": {"ok": True}}


def _raw(f):
    return {t: {k: v * f[t] for k, v in RAW.items()} for t in ev.TIERS}


def _state(oob=False):
    return {"out_of_grid": oob}


def _point(amb_i, arm, period, wf):
    """One loop iteration: wf per tier sets the raw IR (current scale 1.1), T rises with ambient."""
    s = 1.1
    ir = {t: {"avg_V": (RAW["vdd_avg"] + RAW["vss_avg"]) * wf[t] * s * arm,
              "vdd_max_V": RAW["vdd_max"] * wf[t] * s * arm, "vss_max_V": RAW["vss_max"] * wf[t] * s * arm,
              "max_V": (RAW["vdd_max"] + RAW["vss_max"]) * wf[t] * s * arm} for t in ev.TIERS}
    t_bot, t_up = 317.0 + 58 * amb_i, 315.0 + 58 * amb_i
    return {"T": {"bot_mean_K": t_bot, "up_mean_K": t_up, "bot_peak_K": t_bot + 0.1, "up_peak_K": t_up + 0.1},
            "V": {t: 0.69 for t in ev.TIERS}, "state": _state(), "current_scale": {t: s for t in ev.TIERS}, "ir": ir,
            "timing": {"period_min_ps": period}}


def _case(amb_i):
    wf = {"bot": 1.10 + 0.2 * amb_i, "up": 1.09 + 0.2 * amb_i}
    arms = {}
    for name, arm in (("x1", 1.0), ("x10", 10.0)):
        sp = _point(amb_i, arm, 1600.0 + 100 * amb_i + (arm - 1), wf)
        fin = _point(amb_i, arm, 1601.0 + 100 * amb_i + (arm - 1), wf)
        arms[name] = {"status": "converged", "iterations": [sp, fin], "single_pass": sp, "final": fin}
    bounds = {"uniform_up": {"state": _state(), "timing": {"period_min_ps": 1599.0 + 100 * amb_i},
                             "ir_raw": _raw({"bot": wf["up"], "up": wf["up"]})},
              "uniform_bot": {"state": _state(), "timing": {"period_min_ps": 1603.0 + 100 * amb_i},
                              "ir_raw": _raw({"bot": wf["bot"], "up": wf["bot"]})}}
    return {"c0": {"ok": True, "max_abs_K": 0.0}, "arms": arms, "bounds": bounds}


def _cases():
    out = {}
    for u in ev.UNITS:
        out[(u, "base")] = {"c1_ok": True, "timing": dict(ev.TIMING_REF), "ir_raw": _raw({"bot": 1, "up": 1})}
        for i, amb in enumerate(ev.AMBIENTS):
            doc = _case(i)
            if u in ev.REPORTED_UNITS:
                del doc["arms"]["x10"]
            out[(u, amb)] = doc
    return out


def test_clean_cases_pass_every_bar():
    body = ev.score(_cases(), CONTROLS_OK, 1)
    assert body["verdict"] == "PASS" and body["x10_reported_only"] == []
    assert len(body["gated_arms"]) == 32 and len(body["B3"]) == 32


def test_c5_deviation_or_a_bound_that_tests_nothing_is_inconclusive():
    cases = _cases()
    cases[("md5sum/w000", "hot")]["bounds"]["uniform_bot"]["ir_raw"]["bot"]["vdd_max"] *= 1.001
    with pytest.raises(ev.Invalid, match="C5"):
        ev.score(cases, CONTROLS_OK, 1)
    cases = _cases()
    bd = cases[("md5sum/w000", "hot")]["bounds"]
    bd["uniform_up"]["ir_raw"] = copy.deepcopy(bd["uniform_bot"]["ir_raw"])
    with pytest.raises(ev.Invalid, match="C5"):
        ev.score(cases, CONTROLS_OK, 1)


def test_design_control_failure_is_inconclusive():
    with pytest.raises(ev.Invalid, match="design-level"):
        ev.score(_cases(), {**CONTROLS_OK, "c2_ok": False}, 1)


def test_x10_arm_above_70_mv_is_reported_only_at_both_ambients():
    cases = _cases()
    it = cases[("qrduino/w003", "hot")]["arms"]["x10"]["iterations"][0]
    it["ir"]["bot"]["vss_max_V"] = 0.0701
    # the excluded arm's bars would fail, but it is no longer read
    cases[("qrduino/w003", "nominal")]["arms"]["x10"]["status"] = "not_converged"
    body = ev.score(cases, CONTROLS_OK, 1)
    assert body["verdict"] == "PASS" and body["x10_reported_only"] == ["qrduino/w003"]
    assert "qrduino/w003|x10" not in body["gated_arms"] and "qrduino/w003|x1" in body["gated_arms"]


def test_b1_fails_on_cap_or_divergence_and_thermal_failure_is_inconclusive():
    for status in ("not_converged", "diverged_v"):
        cases = _cases()
        cases[("nsichneu/w001", "nominal")]["arms"]["x1"]["status"] = status
        body = ev.score(cases, CONTROLS_OK, 1)
        assert body["verdict"] == "FAIL" and not body["bars"]["B1"]
    cases = _cases()
    cases[("nsichneu/w001", "nominal")]["arms"]["x1"]["status"] = "thermal_runaway"
    with pytest.raises(ev.Invalid, match="thermal"):
        ev.score(cases, CONTROLS_OK, 1)


def test_b2_reads_the_single_pass_as_well_as_the_final_state():
    cases = _cases()
    cases[("md5sum/w002", "hot")]["arms"]["x1"]["single_pass"]["timing"]["period_min_ps"] = 1500.0
    body = ev.score(cases, CONTROLS_OK, 1)
    assert body["verdict"] == "FAIL" and not body["B2"]["md5sum/w002|x1"]["single_pass"]["timing_ok"]
    assert body["B2"]["md5sum/w002|x1"]["final"]["timing_ok"]


def test_b2_follows_the_pinned_delay_sign():
    body = ev.score(_cases(), CONTROLS_OK, -1)
    assert body["verdict"] == "FAIL" and not body["bars"]["B2"]


def test_b3_needs_more_than_0_1_ps_between_single_pass_and_hotter_bound():
    cases = _cases()
    doc = cases[("matmult-int/w000", "nominal")]
    doc["bounds"]["uniform_bot"]["timing"]["period_min_ps"] = doc["arms"]["x1"]["single_pass"]["timing"]["period_min_ps"] + 0.05
    body = ev.score(cases, CONTROLS_OK, 1)
    assert body["verdict"] == "FAIL" and not body["B3"]["matmult-int/w000|nominal"]["ok"]


def test_out_of_grid_or_leakage_table_voids_gated_cases_only():
    cases = _cases()
    cases[("default", "hot")]["arms"]["x1"]["iterations"][0]["state"]["out_of_grid"] = True
    cases[("default", "hot")]["arms"]["x1"]["iterations"][0]["T"]["bot_peak_K"] = 403.2
    assert ev.score(cases, CONTROLS_OK, 1)["verdict"] == "PASS"
    cases[("md5sum/w000", "hot")]["bounds"]["uniform_bot"]["state"]["out_of_grid"] = True
    with pytest.raises(ev.Invalid, match="derate grid"):
        ev.score(cases, CONTROLS_OK, 1)
    cases = _cases()
    cases[("md5sum/w000", "hot")]["arms"]["x10"]["iterations"][1]["T"]["up_peak_K"] = 398.2
    with pytest.raises(ev.Invalid, match="leakage table"):
        ev.score(cases, CONTROLS_OK, 1)


def test_delay_sign_from_the_pinned_table(tmp_path):
    def table(rows):
        cells = {c: {str(v): {str(t): {"ratio": r} for t, r in zip((0, 25, 50), row)} for v, row in zip((0.65, 0.7), rows)}
                 for c in ("INVx1", "NAND2x1")}
        p = tmp_path / "d.json"
        p.write_text(json.dumps({"corner": "TT", "vdd_nominal": 0.7, "vdds": [0.65, 0.7], "temps_c": [0, 25, 50],
                                 "cells": cells}), encoding="utf-8")
        return p, hashlib.sha256(p.read_bytes()).hexdigest()
    p, h = table([(0.95, 1.05, 1.1), (0.97, 1.0, 1.04)])
    assert ev.delay_sign(p, h) == 1
    p, h = table([(1.05, 0.95, 0.9), (1.03, 1.0, 0.98)])
    assert ev.delay_sign(p, h) == -1
    p, h = table([(0.95, 1.05, 1.0), (0.97, 1.0, 1.04)])
    with pytest.raises(ev.Invalid, match="single delay sign"):
        ev.delay_sign(p, h)
    with pytest.raises(ev.Invalid, match="pin"):
        ev.delay_sign(p, "0" * 64)


@pytest.fixture(autouse=True)
def _registration(tmp_path_factory, monkeypatch):
    p = tmp_path_factory.mktemp("reg") / "registration.md"
    p.write_text("# G4c registration (test)\n", encoding="utf-8")
    monkeypatch.setattr(ev, "REGISTRATION", p)


def _write_run(tmp_path, settings, cases):
    h = ev.settings_hash(settings)
    (tmp_path / "manifest.json").write_text(json.dumps({"settings": settings, "settings_hash": h,
                                                        "registration_sha256": ev.sha256(ev.REGISTRATION)}), encoding="utf-8")
    for (u, n), doc in cases.items():
        p = tmp_path / "results" / u / f"{n}.json"
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps({**doc, "settings_hash": h}), encoding="utf-8")
    (tmp_path / "controls.json").write_text(json.dumps({**CONTROLS_OK, "settings_hash": h}), encoding="utf-8")
    summary = {"complete": True, "end_marker": ev.END_MARKER, "missing": [], "failures": {}, "settings_hash": h,
               "expected_cases": len(cases), "cases": {f"{u}|{n}": {} for u, n in cases}}
    (tmp_path / "summary.json").write_text(json.dumps(summary), encoding="utf-8")


def test_load_run_checks_settings_files_and_summary(tmp_path):
    reg = {"source": "v4-tt-test", "pins": {"x": 1}, "opentsense_head": "aaa"}
    _write_run(tmp_path, {**reg, "opentsense_head": "bbb"}, _cases())
    _, cases, _ = ev.load_run(tmp_path, reg)  # opentsense_head is provenance, not a pin
    assert len(cases) == 3 * len(ev.UNITS)
    with pytest.raises(ev.Invalid, match="settings differ"):
        ev.load_run(tmp_path, {**reg, "pins": {"x": 2}})
    (tmp_path / "results/md5sum/w001/hot.json").unlink()
    with pytest.raises(ev.Invalid, match="missing md5sum/w001"):
        ev.load_run(tmp_path, reg)


def test_load_run_refuses_a_10x_arm_on_default(tmp_path):
    reg = {"source": "v4-tt-test"}
    cases = _cases()
    cases[("default", "hot")]["arms"]["x10"] = cases[("md5sum/w000", "hot")]["arms"]["x10"]
    _write_run(tmp_path, reg, cases)
    with pytest.raises(ev.Invalid, match="arms"):
        ev.load_run(tmp_path, reg)


def test_evaluate_without_filled_registration_is_inconclusive(tmp_path):
    body = ev.evaluate(tmp_path, reg_settings=None)
    assert body["verdict"] == "INCONCLUSIVE" and "evaluator_sha256" in body


def test_run_under_another_registration_is_inconclusive(tmp_path):
    reg = {"source": "v4-tt-test"}
    _write_run(tmp_path, reg, _cases())
    ev.REGISTRATION.write_text("# amended after the run\n", encoding="utf-8")
    with pytest.raises(ev.Invalid, match="registration"):
        ev.load_run(tmp_path, reg)


def test_missing_controls_or_partial_summary_is_inconclusive_not_a_crash(tmp_path):
    reg = {"source": "v4-tt-test", "pins": {"derate_tv_sha256": "x"}}
    _write_run(tmp_path, reg, _cases())
    (tmp_path / "controls.json").unlink()
    body = ev.evaluate(tmp_path, reg_settings=reg)
    assert body["verdict"] == "INCONCLUSIVE" and "controls.json" in body["reason"]
    _write_run(tmp_path, reg, _cases())
    s = json.loads((tmp_path / "summary.json").read_bytes())
    s["cases"] = dict(list(s["cases"].items())[:3])
    (tmp_path / "summary.json").write_text(json.dumps(s), encoding="utf-8")
    with pytest.raises(ev.Invalid, match="covers 3 of"):
        ev.load_run(tmp_path, reg)
    (tmp_path / "summary.json").write_text("{", encoding="utf-8")
    assert ev.evaluate(tmp_path, reg_settings=reg)["verdict"] == "INCONCLUSIVE"


def test_c0_and_c1_are_recomputed_not_read_from_flags():
    cases = _cases()
    cases[("md5sum/w000", "base")]["timing"]["period_min_ps"] = 1574.84  # c1_ok still says True
    with pytest.raises(ev.Invalid, match="C1"):
        ev.score(cases, CONTROLS_OK, 1)
    cases = _cases()
    cases[("md5sum/w000", "hot")]["c0"]["max_abs_K"] = 2e-6  # ok still says True
    with pytest.raises(ev.Invalid, match="C0"):
        ev.score(cases, CONTROLS_OK, 1)


def test_x10_supply_below_the_grid_is_reported_only_other_grid_exits_void():
    cases = _cases()
    it = cases[("md5sum/w003", "nominal")]["arms"]["x10"]["iterations"][1]
    it["V"]["up"], it["state"]["out_of_grid"] = 0.62, True
    body = ev.score(cases, CONTROLS_OK, 1)
    assert body["verdict"] == "PASS" and body["x10_reported_only"] == ["md5sum/w003"]
    cases = _cases()  # out of grid with the supply in range (V above V_NOM or T off the table): a validity failure
    cases[("md5sum/w003", "nominal")]["arms"]["x10"]["iterations"][1]["state"]["out_of_grid"] = True
    with pytest.raises(ev.Invalid, match="derate grid"):
        ev.score(cases, CONTROLS_OK, 1)


def test_v_grid_min_is_the_pinned_tables_lowest_supply():
    assert min(json.loads(ev.DERATE_TV.read_bytes())["vdds"]) == ev.V_GRID_MIN


def test_x10_arm_without_iterations_is_inconclusive():
    cases = _cases()
    cases[("md5sum/w003", "hot")]["arms"]["x10"]["iterations"] = []
    with pytest.raises(ev.Invalid, match="no iterations"):
        ev.score(cases, CONTROLS_OK, 1)


def test_b2_is_not_passed_from_an_unconverged_final_state():
    cases = _cases()
    cases[("nsichneu/w001", "hot")]["arms"]["x1"]["status"] = "not_converged"
    body = ev.score(cases, CONTROLS_OK, 1)
    row = body["B2"]["nsichneu/w001|x1"]
    assert not row["ok"] and not row["final_converged"] and not body["bars"]["B2"]


def test_reported_unit_without_a_single_pass_does_not_void_the_gate():
    cases = _cases()
    doc = cases[("default", "hot")]
    doc["bounds"] = None
    doc["arms"]["x1"] = {"status": "thermal_runaway", "iterations": [], "single_pass": None, "final": None}
    body = ev.score(cases, CONTROLS_OK, 1)
    assert body["verdict"] == "PASS" and body["reported"]["default|hot"]["b3"] is None
    cases[("md5sum/w000", "hot")]["bounds"] = None
    with pytest.raises(ev.Invalid, match="no single pass"):
        ev.score(cases, CONTROLS_OK, 1)
