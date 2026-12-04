import importlib.util
import json
from pathlib import Path

import numpy as np
import pytest

_SPEC = importlib.util.spec_from_file_location("g5_core", Path(__file__).with_name("g5.py"))
g5 = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(g5)


def _rec(splits_progs):
    return [{"split": s, "program": p} for s, p in splits_progs]


def test_folds_never_score_train_or_test_in_dry_and_split_cal_by_program():
    rec = _rec([("train", "crc32")] * 3 + [("cal", p) for p in g5.CAL for _ in range(4)] + [("test", "md5sum")] * 4)
    f = g5.folds(rec, "dry")
    assert set(f) == {"calA->calB", "calB->calA"}
    for cal, ev in f.values():
        progs_c = {rec[i]["program"] for i in cal}
        progs_e = {rec[i]["program"] for i in ev}
        assert not progs_c & progs_e and progs_c | progs_e == set(g5.CAL)
        assert all(rec[i]["split"] == "cal" for i in np.r_[cal, ev])
    cal, ev = g5.folds(rec, "gated")["test"]
    assert all(rec[i]["split"] == "cal" for i in cal) and all(rec[i]["split"] == "test" for i in ev)


def test_population_holds_test_only_when_gated():
    dry, gated = g5.population("dry"), g5.population("gated")
    assert [r[0] for r in dry].count("train") == 48 and [r[0] for r in dry].count("cal") == 16
    assert not any(r[0] == "test" for r in dry)
    test = [r for r in gated if r[0] == "test"]
    assert len(test) == 16 and not any(r[2] == "default" for r in gated)


def test_warning_sites_come_from_train_means():
    T = np.zeros((3, g5.N_TILE))
    x = np.ones((3, g5.N_TILE))
    T[:, 7] = [1, 2, 3]
    x[:, 9] = 2
    x[:, 300] = 0.1
    assert g5.warning_sites(T, x) == {"x_peak": 9, "T_peak": 7, "x_min": 300}


def test_alarm_scale_brackets_the_threshold():
    from opentsense.thermal import runaway
    r_op = runaway.operator(np.array([[20.0, 5.0], [5.0, 15.0]]))
    dyn = np.array([1e-3, 5e-4])
    anchor = np.array([1e-6, 1e-6])
    curve = np.array([1.0, 2.0, 4.0, 8.0, 16.0])
    T1 = g5.fixed_point(r_op, dyn, g5.leak_model(anchor, curve)(1.0), 300.0)
    s = g5.alarm_scale(r_op, dyn, anchor, curve, 300.0, 0, T1, 1e5, delta=0.5)
    rise = lambda q: g5.fixed_point(r_op, dyn, g5.leak_model(anchor, curve)(q), 300.0)[0] - T1[0]
    assert rise(s) >= 0.5 > rise(s / (1 + 2 * g5.RTOL))


def _ev():
    spec = importlib.util.spec_from_file_location("g5_eval", Path(__file__).with_name("evaluate.py"))
    ev = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(ev)
    return ev


def test_question_b_leads_in_margin_and_missing_alarms():
    ev = _ev()
    al = lambda u, x, t, c: {"unit": u, "ambient": "nominal", "alarm_s": {"x_peak": x, "T_peak": t, "x_min": c}}
    rows = ev.question_b({"alarms": [al("u", 99.0, 100.0, 101.0), al("v", None, 100.0, 101.0),
                                     al("w", 9.0, None, None), al("y", 9.0, 11.0, None)]})
    assert rows[0]["lead"] == pytest.approx(1 - 98 / 99) and rows[0]["control_lead"] == pytest.approx(1 - 100 / 99)
    assert rows[1]["lead"] is None                                     # no x_peak alarm: inconclusive, not fail
    assert rows[2]["lead"] == 1.0 and rows[2]["control_lead"] is None and not rows[2]["control_alarmed"]
    assert rows[3]["lead"] == pytest.approx(0.2) and not rows[3]["control_alarmed"]
    json.dumps(rows, allow_nan=False)   # verdict.json is written with allow_nan=False


def test_g5_split_is_the_one_g3_simulated():
    spec = importlib.util.spec_from_file_location("g3_smoke", Path(__file__).parents[1] / "g3" / "smoke.py")
    smoke = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(smoke)
    assert tuple(g5.TRAIN_V5) == smoke.TRAIN_PROGRAMS and tuple(g5.CAL) == smoke.CAL_PROGRAMS


def test_question_a_counts_runs_whose_program_mean_is_below_the_average():
    ev = _ev()
    run = lambda est: {"profile": g5.PROFILE, "layout": "both",
                       "rmse_K": {"average": {"p": [1.0, 1.0], "q": [1.0, 1.0]}, "field_cal": est,
                                  "mirrored": {"p": [2.0, 2.0], "q": [2.0, 2.0]}}}
    # run 2, upper: one program worse than the average (1.4) but the program mean (0.95) below it -> a win
    s = {"runs": [run({"p": [0.5, 0.5], "q": [0.5, 0.5]}), run({"p": [0.5, 1.4], "q": [0.5, 0.5]}),
                  run({"p": [0.5, 1.6], "q": [0.5, 0.5]})]}
    a = ev.question_a(s, "field_cal")
    assert a["bottom"]["chips_below_average"] == 3 and a["upper"]["chips_below_average"] == 2
    assert a["bottom"]["control_chips_below_average"] == 0


def _synthetic(n=64, seed=0):
    """Rank-2 fields on 512 tiles: a tier-level mode and a gradient, plus 300 K."""
    rng = np.random.default_rng(seed)
    base = np.r_[np.full(g5.H, 15.0), np.full(g5.H, 12.0)]
    grad = np.r_[np.linspace(0, 1, g5.H), np.linspace(0, 0.5, g5.H)]
    a, b = rng.normal(1, 0.3, n), rng.normal(0, 1, n)
    T = 300 + a[:, None] * base + b[:, None] * grad
    P = (T - 300) * 1e-4
    return T, P


def _chip_on_synthetic():
    """A ring_osc chip on the synthetic fields, 4 sites per tier; offsets from rows 40-51, scored rows 52-63.
    Told noise 0.3 K: at 1 K the cal residuals' common part is near the field's level mode and the synthetic offsets
    fail; the real stack's dry runs (v1-v3) choose the primary estimator on cal for this reason."""
    T, _ = _synthetic()
    tr, cal, ev = np.arange(40), np.arange(40, 52), np.arange(52, 64)
    gf = g5.GaussianField(energy=g5.ENERGY).fit(T[tr])
    S = g5.sites(gf, 1.0, "both")
    Y, _ = g5.read(T[:, S], "ring_osc", 3, "both")
    off = g5.fault.offsets(gf, S, Y[cal], 0.3)
    return T, tr, ev, gf, S, Y[ev], off


def test_sites_put_four_sensors_on_each_tier():
    _, _, _, _, S, _, _ = _chip_on_synthetic()
    assert (S[:g5.M_PER_TIER] < g5.H).all() and (S[g5.M_PER_TIER:] >= g5.H).all()


def test_score_fold_calibrated_field_beats_average_and_the_mirrored_control_loses():
    T, tr, ev, gf, S, Y_ev, off = _chip_on_synthetic()
    out = g5.score_fold(gf, T[tr].mean(0), S, Y_ev, off, 0.3, T[ev], np.array(["a"] * 6 + ["b"] * 6))
    for p in ("a", "b"):
        for t in (0, 1):
            for name in ("field", "field_cal"):
                assert out["rmse_K"][name][p][t] < out["rmse_K"]["average"][p][t]
            assert out["rmse_K"]["mirrored"][p][t] > out["rmse_K"]["average"][p][t]


def test_fault_check_drops_a_sensor_stuck_at_ambient():
    T, _, ev, gf, S, Y_ev, off = _chip_on_synthetic()
    f = g5.fault_check(gf, S, Y_ev - off, off, 0.3, T[ev])
    assert min(s["detected"] for s in f["stuck"]) == 1.0 and len(f["stuck"]) == 2 * g5.M_PER_TIER


def test_question_d_counts_runs_below_average_per_arm_and_keeps_ood():
    ev = _ev()
    arm = lambda fc, ood: {"n": 2, "rmse_K": {"average": [1.0, 1.0], "field": [2.0, 2.0], "field_cal": fc},
                           "ood_mahal2_per_m": ood}
    run = lambda fc, ood: {"profile": g5.PROFILE, "layout": "both", "shifts": {"leak90": arm(fc, ood)}}
    d = ev.question_d({"runs": [run([0.5, 1.5], 5.0), run([0.5, 0.5], 1.0)]}, ("leak90",))["leak90"]
    assert d["runs_below_average"] == [2, 1] and d["ood_per_run"] == [5.0, 1.0] and d["n_runs"] == 2
    assert d["mean_rmse_field_cal_K"] == [0.5, 1.0]
