"""Tests for the G4c dry probe: pure models (coupled.py), log parsing and guards (sta_ir.py), summary (dry_probe.py).

Log fixtures are lines copied from the real smoke/pre-flight logs (gates/g4c/runs/smoke, record/2026-11-25_preflight).
"""
import importlib.util
import json
import sys
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

HERE = Path(__file__).resolve().parent


def _load(name, path):
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


cp = _load("g4c_coupled", HERE / "coupled.py")
si = _load("g4c_sta_ir", HERE / "sta_ir.py")


# ---------- coupled.py ----------

def _grid_doc(scale_v=0.07, scale_t=0.001):
    """A derate_probe --vdd shaped document: ratio = 1 + scale_t*(T-25) + scale_v*(0.7-V)/0.035 per cell."""
    vdds, temps = [0.63, 0.665, 0.7], [0, 25, 50, 75, 100, 125]
    cells = {c: {str(v): {str(t): {"ratio": 1 + scale_t * (t - 25) + scale_v * (0.7 - v) / 0.035} for t in temps}
                 for v in vdds} for c in cp.DERATE_CELLS}
    return {"vdd_nominal": 0.7, "vdds": vdds, "temps_c": temps, "corner": "TT", "cells": cells}


def test_wf_is_one_at_25c_and_linear():
    assert cp.wf(25.0) == 1.0
    assert cp.wf(125.0) == pytest.approx(1.39)


def test_df_exact_on_grid_and_bilinear_between():
    g = cp.derate_grid_from_json(_grid_doc())
    assert cp.df(g, 25.0, 0.7) == (pytest.approx(1.0), False)
    assert cp.df(g, 50.0, 0.665)[0] == pytest.approx(1 + 0.025 + 0.07)
    assert cp.df(g, 37.5, 0.6825)[0] == pytest.approx(1 + 0.0125 + 0.035)


def test_df_extrapolates_linearly_and_flags_out_of_grid():
    g = cp.derate_grid_from_json(_grid_doc())
    val, out = cp.df(g, 130.0, 0.7)
    assert out is True
    assert val == pytest.approx(1 + 0.105)


def test_derate_grid_refuses_unnormalised_table():
    doc = _grid_doc()
    for c in cp.DERATE_CELLS:
        doc["cells"][c]["0.7"]["25"]["ratio"] = 1.01
    with pytest.raises(ValueError, match="normalised"):
        cp.derate_grid_from_json(doc)


def test_derate_grid_reads_the_real_record():
    doc = json.loads((HERE / "record/2026-11-25_derate_tv/derate_tv.json").read_bytes())
    g = cp.derate_grid_from_json(doc)
    assert cp.df(g, 125.0, 0.7)[0] == pytest.approx((1.0832 + 1.0905) / 2, abs=1e-3)
    assert cp.df(g, 25.0, 0.63)[0] > 1.15


def test_pinned_derate_table_covers_150_c():
    dp = _dp()
    assert dp.sha256(dp.DERATE_TV) == dp.DERATE_TV_SHA
    g = cp.derate_grid_from_json(json.loads(dp.DERATE_TV.read_bytes()))
    assert cp.df(g, 140.0, 0.7)[1] is False and cp.df(g, 150.0, 0.7)[0] == pytest.approx((1.0993 + 1.1052) / 2, abs=1e-3)


def test_tier_ir_keeps_worst_vdd_and_vss_apart():
    raw = {t: {"vdd_avg": 1.0, "vss_avg": 2.0, "vdd_max": 3.0, "vss_max": 4.0} for t in cp.TIERS}
    ir = cp.tier_ir(raw, dict.fromkeys(cp.TIERS, 0.5), 10.0)
    assert ir["up"] == {"avg_V": 15.0, "max_V": 35.0, "vdd_max_V": 15.0, "vss_max_V": 20.0}


class FakeLeak:
    """LeakModel stand-in: leakage per tile = first table column times exp(0.03 (T - 25 C))."""

    def __init__(self, temps_c, leak_w, tile, n, scale):
        self.base = np.asarray(leak_w)[:, 0] * scale

    def tiles(self, t_k):
        return self.base * np.exp(0.03 * (np.asarray(t_k) - 298.15))


def _case(t_amb=300.0, r=10.0, classify=None):
    """Two tiles per tier, R = r * I, so T = T_amb + r * P per tile (solved by fixed-point in the fake classify)."""
    def fake_classify(r_op, dyn, leak, t_amb, max_it, T_cap):
        t = np.full(len(dyn), t_amb)
        for _ in range(200):
            t = t_amb + r_op @ (dyn + leak.tiles(t))
        return SimpleNamespace(T=t, status="converged")

    n = 4
    return cp.ThermalCase(r * np.eye(n), np.array([1.0, 1.0, 0.5, 0.5]), np.full(n, 0.01),
                          np.ones(5), (25.0, 50.0, 75.0, 100.0, 125.0), t_amb, classify or fake_classify, FakeLeak)


def _ir_eval(per_amp=1e-3):
    """Fake OpenROAD state: raw IR proportional to the tier's wf (linear grid), timing from df."""
    calls = []

    def evaluate(state):
        calls.append(state)
        raw = {t: {"vdd_avg": per_amp * state[f"wf_{t}"], "vss_avg": per_amp * state[f"wf_{t}"],
                   "vdd_max": 3 * per_amp, "vss_max": 3 * per_amp} for t in cp.TIERS}
        return {"ir_raw": raw, "timing": {"period_min_ps": 1500 * max(state["df_bot"], state["df_up"])}}

    return evaluate, calls


def test_current_scale_is_one_at_nominal_supply_and_25c():
    case = _case()
    s = cp.current_scale(case, np.full(4, 298.15), {"bot": cp.V_NOM, "up": cp.V_NOM})
    assert s["bot"] == pytest.approx(1.0) and s["up"] == pytest.approx(1.0)


def test_current_scale_is_power_over_supply():
    case = _case()
    s = cp.current_scale(case, np.full(4, 298.15), {"bot": 0.63, "up": cp.V_NOM})
    dyn, leak = 2.0, 0.02
    # current = P/V: dynamic current goes as V (0.9), first-order leakage current stays (1.0)
    assert s["bot"] == pytest.approx((dyn * 0.9 + leak * 1.0) / (dyn + leak))
    assert s["up"] == pytest.approx(1.0)


def test_coupled_loop_converges_and_keeps_the_single_pass_apart():
    grid = cp.derate_grid_from_json(_grid_doc())
    evaluate, calls = _ir_eval()
    rec = cp.coupled_loop(_case(), evaluate, grid)
    assert rec["status"] == "converged"
    assert rec["single_pass"]["k"] == 0 and rec["single_pass"]["V"] == {"bot": cp.V_NOM, "up": cp.V_NOM}
    assert rec["final"]["max_dV"] <= cp.TOL_V and rec["final"]["max_dT_K"] <= cp.TOL_T_K
    assert len(calls) == len(rec["iterations"]) >= 2


def test_coupled_loop_arm_scales_ir():
    grid = cp.derate_grid_from_json(_grid_doc())
    e1, _ = _ir_eval()
    e10, _ = _ir_eval()
    r1 = cp.coupled_loop(_case(), e1, grid, arm=1.0)["single_pass"]["ir"]["bot"]["avg_V"]
    r10 = cp.coupled_loop(_case(), e10, grid, arm=10.0)["single_pass"]["ir"]["bot"]["avg_V"]
    assert r10 == pytest.approx(10 * r1)


def test_coupled_loop_stops_on_supply_divergence():
    grid = cp.derate_grid_from_json(_grid_doc())
    evaluate, _ = _ir_eval(per_amp=0.15)
    assert cp.coupled_loop(_case(), evaluate, grid)["status"] == "diverged_v"


def test_coupled_loop_reports_thermal_failure_without_calling_openroad():
    grid = cp.derate_grid_from_json(_grid_doc())
    evaluate, calls = _ir_eval()

    def runaway_classify(*a, **k):
        return SimpleNamespace(T=np.full(4, np.inf), status="runaway")

    rec = cp.coupled_loop(_case(classify=runaway_classify), evaluate, grid)
    assert rec["status"] == "thermal_runaway" and calls == [] and rec["single_pass"] is None


def test_coupled_loop_not_converged_at_k_max():
    grid = cp.derate_grid_from_json(_grid_doc())
    evaluate, calls = _ir_eval()
    rec = cp.coupled_loop(_case(), evaluate, grid, tol_t=0.0, tol_v=0.0, k_max=3)
    assert rec["status"] == "not_converged" and len(calls) == 4


# ---------- sta_ir.py ----------

POWER = """\
Annotated 73145 pin activities.
vcd         73145
unannotated     0
Group                  Internal  Switching    Leakage      Total
Total                4.02190397e-03 2.05540215e-03 2.61378659e-06 6.07992010e-03 100.0%
"""
TIMING = """\
== TIMING
worst slack max -374.8321
tns max -449279.9062
core_clock period_min = 1574.83 fmax = 634.99
G4C_STATE_DONE
"""


def test_parse_log_reads_power_annotation_timing_and_marker():
    p = si.parse_log(POWER + TIMING)
    assert p["end_marker"] and p["errors"] == []
    assert p["power_total_W"] == 6.0799201e-3
    assert p["annotation"] == {"annotated": 73145, "vcd": 73145, "unannotated": 0}
    assert p["timing"] == {"wns_ps": -374.8321, "tns_ps": -449279.9062, "period_min_ps": 1574.83, "fmax_MHz": 634.99}


def test_parse_log_fails_loud_without_power():
    with pytest.raises(ValueError, match="Total power"):
        si.parse_log(TIMING)


def test_guard_passes_on_a_good_call():
    assert si.guard_issues(si.parse_log(POWER + TIMING), 6.0799201e-3, 73145, {"a": 1}, {"a": 1}) == []


@pytest.mark.parametrize("text,ref_power,vcd_pins,counts,needle", [
    (POWER + TIMING.replace("G4C_STATE_DONE", ""), 6.0799201e-3, 73145, None, "end marker"),
    (POWER + "[ERROR PSM-0025] x\n" + TIMING, 6.0799201e-3, 73145, None, "ERROR"),
    (POWER + TIMING, 5.451e-3, 73145, None, "power"),
    (POWER.replace("unannotated     0", "unannotated     12"), 6.0799201e-3, 73145, None, "annotation"),
    (POWER + TIMING, 6.0799201e-3, 73145, {"a": 2}, "node counts"),
])
def test_guard_fails_each_condition_alone(text, ref_power, vcd_pins, counts, needle):
    text = text if "G4C_STATE_DONE" in text or needle == "end marker" else text + "G4C_STATE_DONE\n"
    issues = si.guard_issues(si.parse_log(text), ref_power, vcd_pins, counts, {"a": 1} if counts else None)
    assert len(issues) == 1 and needle in issues[0]


def test_guard_requires_annotation_for_vcd_units_only():
    no_ann = POWER.split("Group", 1)[1] + TIMING
    assert si.guard_issues(si.parse_log("Group" + no_ann), 6.0799201e-3, None) == []
    assert "annotation" in si.guard_issues(si.parse_log("Group" + no_ann), 6.0799201e-3, 73145)[0]


# A full_clock_expanded path in the shape of the smoke log: (section, pin, master, base increment, kind, tier).
# Launch clock through a bottom clock buffer, data path upper -> hb -> bottom nets, capture clock through the same
# buffer. Clock-path wires have no NETTIER line; data-path wires do.
C3_ROWS = [
    ("arrival", "clk", "in", 0.0, "port", None),
    ("arrival", "cb1/Y", "BUFx4_ASAP7_75t_R_bottom", 20.0, "cell", "bot"),
    ("arrival", "r1/CLK", "DFFHQNx3_ASAP7_75t_R_upper", 1.5, "clkwire", None),
    ("arrival", "r1/QN", "DFFHQNx3_ASAP7_75t_R_upper", 85.5664, "cell", "up"),
    ("arrival", "u0/A", "BUFx3_ASAP7_75t_R_upper", 1.1023, "wire", "up"),
    ("arrival", "u0/Y", "BUFx3_ASAP7_75t_R_upper", 30.0277, "cell", "up"),
    ("arrival", "u1/A", "INVx6_ASAP7_75t_R_bottom", 1.3986, "wire", "hb"),
    ("arrival", "u1/Y", "INVx6_ASAP7_75t_R_bottom", 18.4804, "cell", "bot"),
    ("arrival", "u2/A", "INVx2_ASAP7_75t_R_bottom", 0.8123, "wire", "bot"),
    ("arrival", "u2/Y", "INVx2_ASAP7_75t_R_bottom", 12.3456, "cell", "bot"),
    ("arrival", "r2/D", "DFFHQNx3_ASAP7_75t_R_bottom", 0.4321, "wire", "bot"),
    ("required", "clk", "in", 0.0, "port", None),
    ("required", "cb1/Y", "BUFx4_ASAP7_75t_R_bottom", 20.0, "cell", "bot"),
    ("required", "r2/CLK", "DFFHQNx3_ASAP7_75t_R_bottom", 1.7, "clkwire", None),
]
C3_DERATES = {"base": {}, "bot110": {"cell": "bot"}, "up110": {"cell": "up"},
              "botnet110": {"net": "bot"}, "upnet110": {"net": "up"}}


def _c3_block(tag, cell=None, net=None, f=1.10, capture=True):
    out = [f"== PATH {tag}", "   0.0000    0.0000   clock core_clock (rise edge)"]
    prev = "arrival"
    for sec, pin, master, inc, kind, tier in C3_ROWS:
        if sec != prev:
            out += ["          302.6153   data arrival time", "", " 1574.0000 1574.0000   clock core_clock (rise edge)"]
            prev = sec
        if (kind == "cell" and tier == cell and (sec == "arrival" or capture)) or (kind == "wire" and tier == net):
            inc *= f
        out.append(f"  {inc:.4f}    0.0000 ^ {pin} ({master})")
    return "\n".join([*out, "  -10.0000 1585.7000   library setup time", "          1585.7000   data required time",
                      "          -302.6153   data arrival time", "            1283.0847   slack (MET)", ""])


def _c3_text(**override):
    tiers = "".join(f"NETTIER {pin} {tier}\n" for _, pin, _, _, kind, tier in C3_ROWS if kind == "wire")
    return "C3_PATH from=r1 to=r2\n" + tiers + "".join(
        _c3_block(tag, **{**derate, **override.get(tag, {})}) for tag, derate in C3_DERATES.items())


def test_c3_passes_when_each_derate_lands_on_its_tier_only():
    res = si.c3_check(_c3_text())
    assert res["ok"] and res["nettier_pins"] == 4
    # bottom cell arcs: clock buffer on launch and capture, u1/Y, u2/Y; upper: r1/QN, u0/Y
    assert [res[t]["moved_rows"] for t in ("bot110", "up110", "botnet110", "upnet110")] == [4, 2, 2, 1]


@pytest.mark.parametrize("override", [
    {"bot110": {"capture": False}},  # the cell derate misses the capture clock (one edge only)
    {"up110": {"f": 1.05}},  # wrong factor
    {"botnet110": {"net": "hb"}},  # the net derate lands on cross-tier nets instead
    {"upnet110": {"net": None}},  # the net derate does not land at all
])
def test_c3_fails_when_a_derate_misses_or_leaks(override):
    assert not si.c3_check(_c3_text(**override))["ok"]


def test_c3_fails_without_a_cross_tier_path():
    assert si.c3_check("C3_NO_PATH\n")["ok"] is False


def test_parse_tier_power_sums_each_section():
    row = " 6.00e-06 2.14e-05 5.11e-10 {t:.8e} cell{i}\n"
    text = ("== TIERPOWER bot\n" + row.format(t=1e-3, i=1) + row.format(t=2e-3, i=2)
            + "== TIERPOWER up\n" + row.format(t=4e-3, i=3) + "== TIERPOWER end\n")
    assert si.parse_tier_power(text) == pytest.approx({"bot": 3e-3, "up": 4e-3})


def test_read_ir_means_and_maxima_per_tier(tmp_path):
    rows = {"BOT_VDD": [0.699, 0.697], "BOT_VSS": [0.001, 0.002], "TOP_VDD": [0.6995, 0.6995], "TOP_VSS": [0.0, 0.0005]}
    for net, vals in rows.items():
        body = "Instance,Terminal,Layer,X location,Y location,Voltage\n" + "".join(f"i{k},VDD,M1,0,0,{v}\n" for k, v in enumerate(vals))
        (tmp_path / f"v_{net}.csv").write_text(body, encoding="utf-8")
    ir, counts = si.read_ir(tmp_path)
    assert ir["bot"]["vdd_avg"] == pytest.approx(0.002) and ir["bot"]["vdd_max"] == pytest.approx(0.003)
    assert ir["up"]["vss_avg"] == pytest.approx(0.00025)
    assert counts == {"BOT_VDD": 2, "BOT_VSS": 2, "TOP_VDD": 2, "TOP_VSS": 2}


def _dp():
    return _load("g4c_dry_probe", HERE / "dry_probe.py")


def _raw(vdd=1e-3, vss=1e-3):
    return {t: {"vdd_avg": vdd, "vss_avg": vss, "vdd_max": 3 * vdd, "vss_max": 3 * vss} for t in cp.TIERS}


def test_c2_ratios_pass_on_tier_isolated_doubling():
    dp = _dp()
    base = _raw()
    doubled = {"bot": {k: 2 * v for k, v in base["bot"].items()}, "up": dict(base["up"])}
    assert dp._c2_ratios(base, doubled, {"bot": 2.0, "up": 1.0})["ok"]


def test_c2_ratios_fail_when_doubling_leaks_across_tiers():
    dp = _dp()
    base = _raw()
    leaky = {t: {k: 2 * v for k, v in base[t].items()} for t in cp.TIERS}
    assert not dp._c2_ratios(base, leaky, {"bot": 2.0, "up": 1.0})["ok"]


def _write_case(out, unit, name, settings_hash, **extra):
    p = out / "results" / unit / f"{name}.json"
    p.parent.mkdir(parents=True, exist_ok=True)
    if name == "base":
        doc = {"settings_hash": settings_hash, "c1_ok": True, "timing": {"period_min_ps": 1574.83}}
    else:
        arm = {"status": "converged", "iterations": [{"state": {"out_of_grid": False}}], "final": {"timing": {"period_min_ps": 1600.0},
                                                                   "ir": {t: {"avg_V": 1e-3, "max_V": 2e-3, "vdd_max_V": 1.2e-3, "vss_max_V": 0.8e-3} for t in cp.TIERS}}}
        arms = extra.pop("arms", ("x1", "x10"))
        doc = {"settings_hash": settings_hash, "c0": {"ok": True}, "arms": dict.fromkeys(arms, arm)}
    doc.update(extra)
    p.write_text(json.dumps(doc), encoding="utf-8")


CONTROLS_OK = {"c2_ok": True, "c3": {"ok": True}, "linearity": {"ok": True}}


def test_summary_complete_only_when_every_case_and_controls_exist(tmp_path):
    dp = _dp()
    for name in ("base", "nominal", "hot"):
        _write_case(tmp_path, "u", name, "h")
    s = dp.summarize(tmp_path, ("u",), ("nominal", "hot"), "h", CONTROLS_OK)
    assert s["complete"] and s["controls_ok"] and s["c0_all_ok"] and s["c1_all_ok"] and s["expected_cases"] == 3
    assert not dp.summarize(tmp_path, ("u",), ("nominal", "hot"), "h", None)["complete"]


def test_summary_counts_a_case_from_other_settings_as_missing(tmp_path):
    dp = _dp()
    _write_case(tmp_path, "u", "base", "h")
    _write_case(tmp_path, "u", "nominal", "other")
    s = dp.summarize(tmp_path, ("u",), ("nominal",), "h", CONTROLS_OK)
    assert not s["complete"] and s["missing"] == ["u|nominal"]


def test_summary_reports_a_failed_c1_or_c0(tmp_path):
    dp = _dp()
    _write_case(tmp_path, "u", "base", "h", c1_ok=False)
    _write_case(tmp_path, "u", "nominal", "h", c0={"ok": False})
    s = dp.summarize(tmp_path, ("u",), ("nominal",), "h", CONTROLS_OK)
    assert s["c1_all_ok"] is False and s["c0_all_ok"] is False


def test_summary_controls_over_no_cases_do_not_hold(tmp_path):
    s = _dp().summarize(tmp_path, ("u",), ("nominal",), "h", None)
    assert s["c0_all_ok"] is False and s["c1_all_ok"] is False and not s["complete"]


def test_summary_flags_need_every_expected_case(tmp_path):
    dp = _dp()
    _write_case(tmp_path, "u", "base", "h")
    _write_case(tmp_path, "u", "nominal", "h")
    s = dp.summarize(tmp_path, ("u",), ("nominal", "hot"), "h", CONTROLS_OK)
    assert s["c1_all_ok"] and s["c0_all_ok"] is False and s["missing"] == ["u|hot"]


def test_ten_x_arm_runs_only_with_real_activity():
    dp = _dp()
    assert dp.arms_for("default") == (1.0,)
    assert dp.arms_for("crc32/w000") == (1.0, 10.0)


@pytest.mark.parametrize(("unit", "arms"), [("u", ("x1",)), ("default", ("x1", "x10"))])
def test_summary_refuses_a_case_with_the_wrong_arms(tmp_path, unit, arms):
    dp = _dp()
    _write_case(tmp_path, unit, "base", "h")
    _write_case(tmp_path, unit, "nominal", "h", arms=arms)
    s = dp.summarize(tmp_path, (unit,), ("nominal",), "h", CONTROLS_OK)
    assert not s["complete"] and s["missing"] == [f"{unit}|nominal|arms"] and s["c0_all_ok"] is False


def test_summary_accepts_default_with_one_arm_and_reports_the_worst_node(tmp_path):
    dp = _dp()
    _write_case(tmp_path, "default", "base", "h")
    _write_case(tmp_path, "default", "nominal", "h", arms=("x1",))
    s = dp.summarize(tmp_path, ("default",), ("nominal",), "h", CONTROLS_OK)
    assert s["complete"] and s["cases"]["default|nominal"]["x1"]["ir_max_V"]["up"] == {"vdd_max_V": 1.2e-3, "vss_max_V": 0.8e-3, "max_V": 2e-3}


def _lin(power, ir):
    return {"power": {t: power for t in cp.TIERS}, "ir": {t: {"vdd_avg": ir, "vss_avg": ir} for t in cp.TIERS}}


def test_linearity_passes_when_ir_follows_tier_power():
    res = _dp()._linearity(_lin(1e-3, 2e-4), _lin(0.5002e-3, 1.0004e-4))
    assert res["ok"] and res["power_ratio"]["bot"] == pytest.approx(0.5002)


@pytest.mark.parametrize("hi", [_lin(0.5e-3, 1.1e-4), _lin(0.99e-3, 1.98e-4)])
def test_linearity_fails_when_ir_does_not_follow_or_power_did_not_move(hi):
    assert not _dp()._linearity(_lin(1e-3, 2e-4), hi)["ok"]


def _stage(tmp_path):
    files = {"6_final.odb": b"o", "6_final.sdc": b"s", "6_final.spef": b"p", "libs/a.bottom.lib": b"a"}
    for name, data in files.items():
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / name).write_bytes(data)
    lst = tmp_path / "stage.sha256"
    lst.write_text("".join(f"{_dp().sha256(tmp_path / n)} *./{n}\n" for n in files), encoding="utf-8")
    return lst


def test_verify_stage_pins_the_lib_set(tmp_path):
    dp = _dp()
    lst = _stage(tmp_path)
    assert "libs/a.bottom.lib" in dp.verify_stage(tmp_path, lst, dp.sha256(lst))
    (tmp_path / "libs/b.upper.lib").write_bytes(b"b")
    with pytest.raises(ValueError, match="libs on disk"):
        dp.verify_stage(tmp_path, lst, dp.sha256(lst))
    (tmp_path / "libs/b.upper.lib").unlink()
    (tmp_path / "libs/a.bottom.lib").unlink()
    with pytest.raises(ValueError, match="libs on disk"):
        dp.verify_stage(tmp_path, lst, dp.sha256(lst))


def test_done_refuses_a_case_written_under_other_settings(tmp_path):
    dp = _dp()
    _write_case(tmp_path, "u", "base", "other")
    with pytest.raises(ValueError, match="other settings"):
        dp._done(tmp_path / "results/u/base.json", "h")


def test_main_refuses_units_outside_v3_tt(tmp_path):
    with pytest.raises(SystemExit, match="other sources are refused"):
        _dp().main([str(tmp_path), "md5sum/w000"])


def test_gated_source_refuses_a_dry_unit(tmp_path):
    dp = _dp()
    with pytest.raises(SystemExit, match="v4-tt-test"):
        dp.main([str(tmp_path), "crc32/w000"], source=dp.GATED)


def test_gated_runner_refuses_to_start_without_registration(tmp_path, monkeypatch):
    spec = importlib.util.spec_from_file_location("g4c_run_gated_test", HERE / "run_gated.py")
    rg = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(rg)
    monkeypatch.setattr(rg, "REGISTRATION", tmp_path / "registration.md")
    with pytest.raises(SystemExit, match="registration.md is missing"):
        rg.main([str(tmp_path / "out")])
    assert not (tmp_path / "out").exists()
    (tmp_path / "registration.md").write_text("# reg\n", encoding="utf-8")
    with pytest.raises(SystemExit, match="registered directory"):
        rg.main([str(tmp_path / "out")])
    assert not (tmp_path / "out").exists()


def test_c0_reference_refuses_margins_on_other_power(tmp_path):
    dp = _dp()
    src = dp.Source("v4-tt-test", "gated", tmp_path, tmp_path, tmp_path, "M")
    (tmp_path / "u").mkdir()
    doc = {"power_manifest_sha256": src.manifest_sha, "maps_sha256": "m", "ambients": {}}
    (tmp_path / "u/margin_n16.json").write_text(json.dumps(doc), encoding="utf-8")
    assert dp.c0_reference(src, "u", "m") == doc
    with pytest.raises(ValueError, match="other power inputs"):
        dp.c0_reference(src, "u", "other maps")
    doc["power_manifest_sha256"] = dp.DRY.manifest_sha
    (tmp_path / "u/margin_n16.json").write_text(json.dumps(doc), encoding="utf-8")
    with pytest.raises(ValueError, match="other power inputs"):
        dp.c0_reference(src, "u", "m")


def test_gated_summary_carries_the_gated_end_marker(tmp_path):
    dp = _dp()
    _write_case(tmp_path, "u", "base", "h")
    _write_case(tmp_path, "u", "nominal", "h")
    s = dp.summarize(tmp_path, ("u",), ("nominal",), "h", CONTROLS_OK, dp.GATED)
    assert s["complete"] and s["stage"] == "gated" and s["end_marker"] == "G4C_GATED_COMPLETE"


def test_render_puts_every_odb_edit_before_sta_loads():
    tcl = si.render(si.vcd_activity(), si.state_body({"df_bot": 1.1, "df_up": 1.0, "wf_bot": 1.2, "wf_up": 1.1, "wf_hb": 1.15}))
    first_sta = tcl.index("read_liberty")
    assert tcl.index("dbBTerm_create") < first_sta and tcl.index("$it connect") < first_sta
    assert tcl.index("analyze_power_grid") < tcl.index("set_timing_derate")
    assert "-early" in tcl and "-late" in tcl and tcl.rstrip().endswith(f'puts "{si.END_MARKER}"')
    assert "empty tier list" in tcl and "%" not in tcl


def test_c3_and_linearity_tcl_render_their_states():
    c3 = si.render(si.vcd_activity(), si.c3_body())
    assert "full_clock_expanded" in c3 and "-net_delay $nets_bot" in c3 and "NETTIER" in c3 and "%" not in c3
    lin = si.linearity_activity(2.0)
    assert lin.index("create_clock") < lin.index("set_power_activity -global") and "CLOCK_STRETCH 2 " in lin
