"""G5 evaluator: validity, then the registered bars, from fields.json/fields.npz and scores.json only.

    python -B gates/g5/evaluate.py RUN_DIR [dry|gated]      -> RUN_DIR/verdict.json

Recomputes what it can (L108): the warning sites from the train fields, the leads from the alarm scales, every
bar from the per-program RMSEs. A missing or failed validity item makes a question INCONCLUSIVE (L59/L94), as does a
can-fail control that does not fail.
"""
import importlib.util
import json
import math
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
_SPEC = importlib.util.spec_from_file_location("g5_core", HERE / "g5.py")
g5 = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(g5)

BARS = {
    "a_estimator": "field_cal",     # dry: field_cal 0.067/0.056 K, uncalibrated field 0.278/0.250 K (ring_osc)
    "a_min_share": 0.8,             # of chip x fold runs: mean over the run's programs below the average's, per tier
    "a_rmse_max_K": 0.5,            # per tier, mean over runs and programs; dry v2 leave-one-compute-program-out:
                                    # largest single chip 0.342 K (lopo/aha-mont64, upper), 5-chip mean 0.324 K
    "b_practical": 2 * math.sqrt(2) * 0.01,   # two independent 1% gain errors, 2 sigma (ring_osc)
    "b_practical_min_windows": 14,  # of 16
    "c_stuck_detect_min": 0.99,     # pooled over chips, sensors and test windows (binding)
    "d_beat_arms": ("leak50", "leak90", "hotspot", "tier_shift"),   # field_cal below the average, per tier
    "d_min_share": 0.8,             # of primary runs
    "d_rmse_max_K": 1.0,            # every arm, mean over runs, per tier (ring_osc offset sigma): a no-blow-up bar;
                                    # level-matched pattern arms get only this bar
    "d_ood_arms": ("leak50", "leak90", "hotspot", "tier_shift"),   # the readings must flag these regime shifts
    "d_ood_min": 0.1,               # mean mahal2/m per run; dry v2 nominal cal rows 0.006-0.026
}
TIERS = ("bottom", "upper")


def _load(run):
    run = Path(run)
    f = json.loads((run / "fields.json").read_bytes())
    s = json.loads((run / "scores.json").read_bytes())
    with np.load(run / "fields.npz", allow_pickle=False) as z:
        T, x, T_shift = z["T"], z["x"], z["T_shift"]
    return f, s, T, x, T_shift


def shift_arms(mode):
    return ("leak50", "leak90", "tier_shift", "hotspot") + tuple(f"pattern/{d}" for d in g5.PATTERN_WINDOWS[mode])


def validity(f, s, T, x, T_shift, mode, run):
    """Every check the bars rest on, from the files themselves (L108): hash chain, pins, populations, coverage."""
    issues = []
    if f.get("complete") is not True or f.get("mode") != mode:
        issues.append("fields.json incomplete or another mode")
    if s.get("complete") is not True or s.get("mode") != mode:
        issues.append("scores.json incomplete or another mode")
    npz_sha = g5.g4.digest_file(Path(run) / "fields.npz")
    if npz_sha != f.get("fields_sha256") or s.get("fields_sha256") != f.get("fields_sha256"):
        issues.append("fields.npz hash chain broken")
    want_set = {"T_amb_K": g5.T_AMB, "rtol": g5.RTOL, "delta_K": g5.DELTA_K,
                "R_sha256": g5.g4.G4_DRY_V1_OPERATOR_PINS["n16"]["R_sha256"],
                "g92e_result_sha256": g5.g4.G92E_ASAP7_RESULT_SHA}
    if f.get("settings") != want_set:
        issues.append(f"settings {f.get('settings')} != pinned {want_set}")
    if s.get("salt") != g5.SALT or s.get("chips") != list(g5.CHIPS[mode]):
        issues.append("salt or chip list differs from the registered one")
    got_rows = [(u["split"], u["unit"], u["power_manifest_sha256"]) for u in f["units"]]
    if got_rows != [(sp, unit, sha) for sp, _, unit, _, sha in g5.population(mode)]:
        issues.append("units, their order or their power manifests differ from population(mode)")
    scored = g5.SCORED[mode]
    want_alarms = {(u["unit"], amb) for u in f["units"] if u["split"] == scored for amb in ("nominal", "hot")}
    if {(a["unit"], a["ambient"]) for a in f["alarms"]} != want_alarms or len(f["alarms"]) != len(want_alarms):
        issues.append("alarms do not cover every scored unit at both ambients exactly once")
    fl = g5.folds(f["units"], mode)
    want_runs = sorted((p, lay, c, fo) for p in g5.PROFILES for lay in ("both", "bottom", "upper")
                       for c in g5.CHIPS[mode] for fo in fl)
    if sorted((r["profile"], r["layout"], r["chip"], r["fold"]) for r in s["runs"]) != want_runs:
        issues.append(f"score runs are not exactly profiles x layouts x chips x folds ({len(want_runs)})")
    progs = {fo: {f["units"][i]["program"] for i in ev} for fo, (_, ev) in fl.items()}
    if any(set(r["rmse_K"][e]) != progs.get(r["fold"]) for r in s["runs"] for e in r["rmse_K"]):
        issues.append("a run's scored programs differ from its fold's programs")
    tr = np.array([u["split"] == "train" for u in f["units"]])
    if g5.warning_sites(T[tr], x[tr]) != f.get("warning_sites"):
        issues.append("warning sites do not recompute from the train fields")
    gf = g5.GaussianField(energy=g5.ENERGY).fit(T[tr])
    S = g5.sites(gf, g5.sensor.PROFILES[g5.PROFILE].total_sigma(T[tr]), "both").tolist()
    if any(r["sites"] != S for r in _runs(s, g5.PROFILE, "both")):
        issues.append("primary sensor sites do not recompute from the train fields")
    if len(T) != len(f["units"]) or len(T_shift) != len(f["shifts"]):
        issues.append("fields.npz rows differ from the units or shifts in fields.json")
    if not (np.isfinite(T).all() and np.isfinite(x).all() and np.isfinite(T_shift).all()):
        issues.append("non-finite fields")
    want_ext = {f"{d}/{w}" for d, ws in g5.PATTERN_WINDOWS[mode].items() for w in ws}
    ext = f.get("external_sha256", {})
    if set(ext) != want_ext or any(v.get("unlocated_power_share", 0) > 0.01 for v in ext.values()):
        issues.append("external pattern sources differ from PATTERN_WINDOWS or lose more than 1% of power")
    for r in _runs(s, g5.PROFILE, "both"):
        n_ev = len(fl[r["fold"]][1]) if r["fold"] in fl else -1
        want_n = {**dict.fromkeys(shift_arms(mode)[:4], n_ev),
                  **{f"pattern/{d}": len(ws) for d, ws in g5.PATTERN_WINDOWS[mode].items()}}
        if {a: q["n"] for a, q in r.get("shifts", {}).items()} != want_n:
            issues.append(f"run {r['chip']}/{r['fold']}: shift arms or their row counts differ from {want_n}")
    groups = {"sleep"} | {f"lopo/{p}" for p in dict.fromkeys(u["program"] for u in f["units"] if u["split"] == "train")}
    if sorted(h["chip"] for h in s.get("holdouts", [])) != list(g5.CHIPS[mode]) or any(
            set(h) - {"chip"} != groups for h in s["holdouts"]):
        issues.append("holdouts do not cover every chip and group once")
    return issues


def _runs(s, profile, layout):
    return [r for r in s["runs"] if r["profile"] == profile and r["layout"] == layout]


def question_a(s, est):
    """Per tier: runs whose `est` RMSE, mean over the run's programs, is below the average's; mean RMSE."""
    runs = _runs(s, g5.PROFILE, "both")
    out = {}
    def wins(name, t):   # a program on the train mean favours the average (dry v2 lopo/tarfind), so per-run means
        return sum(bool(np.mean([v[t] for v in r["rmse_K"][name].values()])
                        < np.mean([v[t] for v in r["rmse_K"]["average"].values()])) for r in runs)

    def mean(name, t):
        v = [p[t] for r in runs for p in r["rmse_K"][name].values()]
        return float(np.mean(v)) if v else None

    for t, tier in enumerate(TIERS):
        out[tier] = {"chips_below_average": wins(est, t), "control_chips_below_average": wins("mirrored", t),
                     "mean_rmse_K": mean(est, t), "mean_rmse_average_K": mean("average", t), "n_runs": len(runs)}
    return out


def question_b(f):
    """Lead in margin above nominal, m = s - 1 (a sensor's gain error shifts the alarm in m, not in s):
    lead = 1 - m(x_peak) / m(T_peak). A site that never alarms below the boundary counts as alarming at infinity;
    a missing x_peak alarm leaves the row without a lead (INCONCLUSIVE, not FAIL). tie = the bisection's two RTOLs
    on s, carried into m."""
    rows = []
    for a in f["alarms"]:
        s_a = a["alarm_s"]
        row = {"unit": a["unit"], "ambient": a["ambient"], "lead": None, "control_lead": None, "tie": None,
               "control_alarmed": s_a["x_min"] is not None}
        if s_a["x_peak"] is not None:
            m_x = s_a["x_peak"] - 1
            m_t = math.inf if s_a["T_peak"] is None else s_a["T_peak"] - 1
            m_c = math.inf if s_a["x_min"] is None else s_a["x_min"] - 1
            row["lead"] = 1 - m_x / m_t                       # 1.0 when T_peak never alarms
            if m_c != math.inf and m_t != math.inf:      # a control that never alarms fails, as it should
                row["control_lead"] = 1 - m_c / m_t
            row["tie"] = 2 * g5.RTOL * s_a["x_peak"] / m_x
        rows.append(row)
    return rows


def question_c(s):
    runs = [r for r in _runs(s, g5.PROFILE, "both") if "faults" in r]
    healthy = float(np.mean([r["faults"]["healthy_drop_rate"] for r in runs])) if runs else None
    stuck = float(np.mean([f["detected"] for r in runs for f in r["faults"]["stuck"]])) if runs else None
    frozen = float(np.mean([f["detected"] for r in runs for f in r["faults"]["frozen"]])) if runs else None
    full = all(len(r["faults"][k]) == 2 * g5.M_PER_TIER for r in runs for k in ("stuck", "frozen"))
    return {"healthy_drop_rate": healthy, "stuck_detected": stuck, "frozen_detected_reported": frozen,
            "n_runs": len(runs), "complete_sensors": bool(runs) and full}


def question_d(s, arms):
    """Per shift arm, primary runs: runs where field_cal is below the average per tier, mean field_cal RMSE per tier,
    and the runs' mean OOD score."""
    runs = _runs(s, g5.PROFILE, "both")
    out = {}
    for arm in arms:
        rows = [r["shifts"][arm] for r in runs if arm in r.get("shifts", {})]
        out[arm] = {"n_runs": len(rows),
                    "runs_below_average": [sum(q["rmse_K"]["field_cal"][t] < q["rmse_K"]["average"][t] for q in rows)
                                           for t in range(2)],
                    "mean_rmse_field_cal_K": (np.mean([q["rmse_K"]["field_cal"] for q in rows], 0).tolist()
                                              if rows else None),
                    "mean_rmse_average_K": (np.mean([q["rmse_K"]["average"] for q in rows], 0).tolist()
                                            if rows else None),
                    "ood_per_run": [q["ood_mahal2_per_m"] for q in rows]}
    return out


def ood_reference(s):
    """Per primary run: the nominal scored rows' mean OOD score (the can-fail control of the d OOD bar)."""
    return [float(np.mean(list(r["ood_mahal2_per_m"].values()))) for r in _runs(s, g5.PROFILE, "both")]


def evaluate(run, mode):
    f, s, T, x, T_shift = _load(run)
    issues = validity(f, s, T, x, T_shift, mode, run)
    B = BARS
    a = question_a(s, B["a_estimator"])
    n_chips = len(g5.CHIPS[mode])
    n_a = a["bottom"]["n_runs"]   # chip x fold runs: 10 gated (one fold), 10 dry (5 chips x 2 folds)
    a_min = math.ceil(B["a_min_share"] * n_a)
    a_valid = n_a > 0
    a_ok = a_valid and all(a[t]["chips_below_average"] >= a_min for t in TIERS)
    if B["a_rmse_max_K"] is not None:
        a_ok = a_ok and all(a[t]["mean_rmse_K"] <= B["a_rmse_max_K"] for t in TIERS)
    a_control_fails = a_valid and all(a[t]["control_chips_below_average"] < a_min for t in TIERS)
    b = question_b(f)
    nominal = [r for r in b if r["ambient"] == "nominal"]
    b_valid = bool(nominal) and all(r["lead"] is not None for r in nominal)
    b1 = b_valid and all(r["lead"] > r["tie"] for r in nominal)
    b_control_fails = b_valid and all(not r["control_alarmed"] or (r["control_lead"] is not None
                                                                   and r["control_lead"] < -r["tie"]) for r in nominal)
    b2 = b_valid and sum(r["lead"] >= B["b_practical"] for r in nominal) >= B["b_practical_min_windows"]
    c = question_c(s)
    n_primary = len(g5.CHIPS[mode]) * len(g5.folds(f["units"], mode))
    c_valid = c["n_runs"] == n_primary and c["complete_sensors"]
    c_ok = c_valid and c["stuck_detected"] >= B["c_stuck_detect_min"]

    d = question_d(s, shift_arms(mode))
    ood_ref = ood_reference(s)
    ood_control_fails = bool(ood_ref) and sum(v < B["d_ood_min"] for v in ood_ref) >= math.ceil(
        B["d_min_share"] * len(ood_ref))
    d_verdicts = {}
    for arm, q in d.items():
        need = math.ceil(B["d_min_share"] * q["n_runs"])
        ok = q["n_runs"] == n_primary
        if arm in B["d_beat_arms"]:
            ok = ok and all(k >= need for k in q["runs_below_average"])
        if B["d_rmse_max_K"] is not None:
            ok = ok and all(v <= B["d_rmse_max_K"] for v in q["mean_rmse_field_cal_K"])
        if arm in B["d_ood_arms"]:
            ok = ok and sum(v >= B["d_ood_min"] for v in q["ood_per_run"]) >= need
        d_verdicts[arm] = ok

    def verdict(ok, control=True, valid=True):
        if issues or not valid or not control:
            return "INCONCLUSIVE"
        return "PASS" if ok else "FAIL"

    out = {"mode": mode, "bars": B, "validity_issues": issues, "n_chips": n_chips,
           "verdicts": {"a": verdict(a_ok, a_control_fails, a_valid), "b1": verdict(b1, b_control_fails, b_valid),
                        "b2": verdict(b2, b_control_fails, b_valid), "c": verdict(c_ok, valid=c_valid),
                        **{f"d/{arm}": verdict(ok, ood_control_fails or arm not in B["d_ood_arms"], valid=d[arm]["n_runs"] == n_primary)
                           for arm, ok in d_verdicts.items()}},
           "a": a, "b": b, "c": c, "d": d, "d_ood_reference_per_run": ood_ref}
    g5.g4.write_json_atomic(Path(run) / "verdict.json", out)
    return out


if __name__ == "__main__":
    r = evaluate(sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else "gated")
    print(json.dumps(r["verdicts"]), r["validity_issues"])
