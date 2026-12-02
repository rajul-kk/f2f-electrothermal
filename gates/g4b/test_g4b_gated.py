"""Tests for G4b gated runner and evaluator on synthetic 16-tile two-tier fixtures (L91: never reads live records).

Run: PYTHONPATH=<opentsense repo> pytest gates/g4b/test_g4b_gated.py
"""
import copy
import importlib.util
import json
import shutil
import sys
from pathlib import Path

import numpy as np
import pytest

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]


def _load_unique(mod_name, path):
    if mod_name in sys.modules:
        return sys.modules[mod_name]
    spec = importlib.util.spec_from_file_location(mod_name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[mod_name] = mod
    spec.loader.exec_module(mod)
    return mod


g4 = _load_unique("g4b_dry_loop", ROOT / "gates" / "g4" / "dry_loop.py")
dp = _load_unique("g4b_dry_perron", HERE / "dry_perron.py")
rg = _load_unique("g4b_run_gated", HERE / "run_gated.py")
ev = _load_unique("g4b_evaluate", HERE / "evaluate.py")

SYN_SOURCE = "syn-test"
SYN_UNITS = ("default", "prog_a/w000", "prog_b/w000")
SYN_MANIFEST_SHA = "1" * 64
SYN_STACK_SHA = "2" * 64
SYN_R_SHA = "3" * 64
SYN_G92E_SHA = "4" * 64
SYN_K = 3
SYN_OP_PINS = {rg.MESH: {"stack_sha256": SYN_STACK_SHA, "R_sha256": SYN_R_SHA}}
SYN_SOURCES = {
    SYN_SOURCE: (SYN_MANIFEST_SHA, "synthetic TT corner", "synthetic test maps", SYN_UNITS),
}
SYN_AMBIENTS = {"nominal": 300.0, "hot": 358.15}
TIE = ev.REG_TIE


def _make_two_tier_operator():
    n = 16  # two 8-tile tiers: bottom (0..7) conducts through top (8..15) to the heatsink
    i = np.arange(n)
    tier, pos = i // 8, i % 8
    lateral = np.exp(-0.5 * np.abs(pos[:, None] - pos[None, :]))
    r_top = 25.0 * lateral
    r_via = 12.0 * lateral * ((tier[:, None] == 0) & (tier[None, :] == 0))
    return r_top + r_via


def _make_power_map(seed):
    rng = np.random.default_rng(seed)
    n = 16
    dyn = 0.02 * rng.uniform(0.6, 1.4, n)
    # Concentrating high anchor leakage on 3 central upper-tier tiles (9..11) makes leak & w pick them
    # cleanly while bottom-tier tiles behind R_via dominate z.
    anchor = np.empty(n, dtype=float)
    anchor[:8] = 1e-4 * rng.uniform(0.6, 1.0, 8)
    anchor[8:] = 1e-4 * rng.uniform(0.8, 1.3, 8)
    anchor[9:12] = 1e-4 * rng.uniform(4.5, 5.5, 3)
    return dyn, anchor


def _build_env():
    R = _make_two_tier_operator()
    curve = np.exp(0.032 * (np.asarray(g4.TEMPS_C, dtype=float) - 25.0))
    maps = {u: _make_power_map(idx) for idx, u in enumerate(SYN_UNITS)}
    maps_sha = {u: f"{idx:064x}" for idx, u in enumerate(SYN_UNITS, start=10)}
    calls = []

    def fake_op_loader(ops_dir, mesh, expected_stack_sha, expected_r_sha):
        assert expected_stack_sha == SYN_STACK_SHA and expected_r_sha == SYN_R_SHA
        return R, None, {"stack_sha256": SYN_STACK_SHA, "R_sha256": SYN_R_SHA}

    def fake_power_loader(g3_dir, u, expected_manifest_sha):
        assert expected_manifest_sha == SYN_MANIFEST_SHA
        dyn, anchor = maps[u]
        return dyn, anchor, {"maps_sha256": maps_sha[u]}

    def fake_curve_loader(path, expected_sha=None):
        assert expected_sha == SYN_G92E_SHA
        return curve, None, SYN_G92E_SHA

    def counting_unit(r_op, dyn, anchor, crv, t_amb):
        calls.append(t_amb)
        return dp.unit(r_op, dyn, anchor, crv, t_amb)

    return {
        "calls": calls,
        "maps_sha": maps_sha,
        "run_kwargs": {
            "source": SYN_SOURCE,
            "operator_loader": fake_op_loader,
            "power_loader": fake_power_loader,
            "curve_loader": fake_curve_loader,
            "power_sources": SYN_SOURCES,
            "operator_pins": SYN_OP_PINS,
            "expected_g92e_sha": SYN_G92E_SHA,
            "ambients_k": SYN_AMBIENTS,
            "unit_fn": counting_unit,
            "k": SYN_K,
        },
        "eval_kwargs": {
            "source": SYN_SOURCE,
            "power_sources": SYN_SOURCES,
            "operator_pins": SYN_OP_PINS,
            "expected_g92e_sha": SYN_G92E_SHA,
            "expected_k": SYN_K,
            "ambients_k": SYN_AMBIENTS,
        },
    }


@pytest.fixture(scope="module")
def golden_run(tmp_path_factory):
    """Run the real 16-tile solver once per module and reuse copies across mutation tests."""
    old_k = dp.K
    dp.K = SYN_K
    try:
        env = _build_env()
        base_dir = tmp_path_factory.mktemp("g4b_golden") / "run_v1"
        summary = rg.run(base_dir, **env["run_kwargs"])
        return base_dir, summary, env
    finally:
        dp.K = old_k


@pytest.fixture
def cloned_run(tmp_path, golden_run):
    base_dir, _, env = golden_run
    out_dir = tmp_path / "run_copy"
    shutil.copytree(base_dir, out_dir)
    return out_dir, env


def _rewrite_unit_and_summary(run_dir, unit_id, ambient, mutator):
    fpath = run_dir / rg.unit_filename(unit_id, ambient)
    doc = json.loads(fpath.read_text(encoding="utf-8"))
    mutator(doc)
    rg.write_json_lf(fpath, doc)
    spath = run_dir / "summary.json"
    summary = json.loads(spath.read_text(encoding="utf-8"))
    summary["units"][f"{unit_id}|{ambient}"] = doc
    rg.write_json_lf(spath, summary)


def _rewrite_summary(run_dir, mutator):
    spath = run_dir / "summary.json"
    summary = json.loads(spath.read_text(encoding="utf-8"))
    mutator(summary)
    rg.write_json_lf(spath, summary)


def _make_external_inputs(root, run_dir):
    """Build real-shaped external G3 receipts/maps, operator receipt/R.npz, and G92e result.json matching run_dir."""
    g3_dir = root / "g3"
    ops_dir = root / "ops"
    g92e_path = root / "g92e_result.json"
    g3_dir.mkdir(parents=True)
    (ops_dir / rg.MESH).mkdir(parents=True)

    man_path = g3_dir / "power_manifest.json"
    rg.write_json_lf(man_path, {"corner": "tt", "units": list(SYN_UNITS)})
    man_sha = rg.sha256_file(man_path)

    r_npz = ops_dir / rg.MESH / "R.npz"
    np.savez_compressed(r_npz, R=_make_two_tier_operator())
    r_sha = rg.sha256_file(r_npz)
    rg.write_json_lf(ops_dir / rg.MESH / "receipt.json", {"stack_sha256": SYN_STACK_SHA, "R_sha256": r_sha})

    rg.write_json_lf(g92e_path, {"corner": "tt", "temps_C": list(g4.TEMPS_C)})
    g92e_sha = rg.sha256_file(g92e_path)

    unit_maps_sha = {}
    for idx, u in enumerate(SYN_UNITS):
        udir = g3_dir / "results" / u
        udir.mkdir(parents=True)
        mp = udir / "maps_32x32.npz"
        np.savez_compressed(mp, bottom_total_W=np.full((4, 4), 1e-3 * (idx + 1)))
        msha = rg.sha256_file(mp)
        unit_maps_sha[u] = msha
        rg.write_json_lf(udir / "receipt.json", {
            "stage": "power",
            "unit_id": u,
            "status": "ok",
            "ok": True,
            "maps_sha256": msha,
        })

    spath = run_dir / "summary.json"
    summary = json.loads(spath.read_text(encoding="utf-8"))
    summary["power_manifest_sha256"] = man_sha
    summary["R_sha256"] = r_sha
    summary["g92e_result_sha256"] = g92e_sha
    for u in SYN_UNITS:
        for amb in SYN_AMBIENTS:
            key = f"{u}|{amb}"
            fpath = run_dir / rg.unit_filename(u, amb)
            doc = json.loads(fpath.read_text(encoding="utf-8"))
            doc["maps_sha256"] = unit_maps_sha[u]
            doc["settings"]["power_manifest_sha256"] = man_sha
            doc["settings"]["R_sha256"] = r_sha
            doc["settings"]["g92e_result_sha256"] = g92e_sha
            rg.write_json_lf(fpath, doc)
            summary["units"][key] = doc
    rg.write_json_lf(spath, summary)

    eval_kwargs = {
        "source": SYN_SOURCE,
        "g3_dir": g3_dir,
        "ops_dir": ops_dir,
        "g92e_path": g92e_path,
        "power_sources": {SYN_SOURCE: (man_sha, "synthetic TT", "synthetic maps", SYN_UNITS)},
        "operator_pins": {rg.MESH: {"stack_sha256": SYN_STACK_SHA, "R_sha256": r_sha}},
        "expected_g92e_sha": g92e_sha,
        "expected_k": SYN_K,
        "ambients_k": SYN_AMBIENTS,
    }
    return g3_dir, ops_dir, g92e_path, eval_kwargs


def test_registered_constants_match_live_solver_and_files():
    """Confirm evaluate.py's hard-coded registration constants match dry_perron.py, dry_loop.py, and opentsense."""
    assert ev.REG_K == dp.K
    assert ev.REG_SCALE == dp.SCALE
    assert ev.REG_POWER_FRAC == dp.POWER_FRAC
    assert ev.REG_RTOL == dp.RTOL
    assert ev.REG_TIE == 2e-5
    assert ev.REG_MAX_IT == dp.MAX_IT
    assert ev.REG_T_CAP == dp.T_CAP
    assert ev.REG_DRY_PERRON_SHA == rg.sha256_file(rg.DRY_PERRON_PATH)
    assert ev.REG_DRY_LOOP_SHA == rg.sha256_file(rg.DRY_LOOP_PATH)
    assert ev.REG_OPENTSENSE_SOLVER_SHA == rg.opentsense_solver_sha256()


def test_end_to_end_run_and_evaluate_pass(golden_run, tmp_path):
    out_dir, summary, env = golden_run
    assert summary["complete"] is True
    assert summary["end_marker"] == rg.END_MARKER
    assert len(env["calls"]) == len(SYN_UNITS) * len(SYN_AMBIENTS)
    assert b"\r\n" not in (out_dir / "summary.json").read_bytes()
    assert (out_dir / "manifest.json").is_file()
    assert summary["dry_perron_sha256"] == ev.REG_DRY_PERRON_SHA
    assert summary["dry_loop_sha256"] == ev.REG_DRY_LOOP_SHA
    assert summary["opentsense_solver_sha256"] == ev.REG_OPENTSENSE_SOLVER_SHA

    res_path = tmp_path / "result.json"
    res = ev.evaluate(out_dir, out_path=res_path, **env["eval_kwargs"])
    assert res["verdict"] == "PASS", res
    assert res["complete"] is True
    assert res["validity"]["pass"] is True
    assert res["gated_case_count"] == 2
    assert res["scored_gated_count"] == 2
    assert all(b["pass"] for b in res["bars"].values())
    assert len(res["evaluator_sha256"]) == 64
    assert "prog_a/w000|hot" in res["reported_only_cases"]
    assert "default|nominal" in res["reported_only_cases"]
    assert b"\r\n" not in res_path.read_bytes()


def test_resume_skips_cached_and_refuses_drifted_settings_solver_or_opentsense_sha(cloned_run, monkeypatch):
    out_dir, _ = cloned_run
    monkeypatch.setattr(dp, "K", SYN_K)
    env = _build_env()

    # Re-running on an existing complete dir reuses all cached units without recomputing.
    rg.run(out_dir, **env["run_kwargs"])
    assert len(env["calls"]) == 0

    # Passing solver settings that disagree with dry_perron globals must raise (L93).
    with pytest.raises(ValueError, match="dry_perron module globals"):
        rg.run(out_dir, **{**env["run_kwargs"], "rtol": 2e-5})

    # Changed dry_perron_sha256 must refuse cached units on resume (L93).
    with pytest.raises(ValueError, match="other settings or maps"):
        rg.run(out_dir, **{**env["run_kwargs"], "dry_perron_sha": "e" * 64})

    # Changed opentsense_solver_sha256 or opentsense_git_head must refuse cached units on resume (L93).
    with pytest.raises(ValueError, match="other settings or maps"):
        rg.run(out_dir, **{**env["run_kwargs"], "opentsense_sha": "d" * 64})
    with pytest.raises(ValueError, match="other settings or maps"):
        rg.run(out_dir, **{**env["run_kwargs"], "opentsense_head": "c" * 40})

    # Drifted settings on a cached unit must raise (A14 / L93).
    fpath = out_dir / rg.unit_filename("prog_a/w000", "nominal")
    doc = json.loads(fpath.read_text(encoding="utf-8"))
    bad_settings = copy.deepcopy(doc)
    bad_settings["settings"]["rtol"] = 2e-5
    rg.write_json_lf(fpath, bad_settings)
    with pytest.raises(ValueError, match="other settings or maps"):
        rg.run(out_dir, **env["run_kwargs"])

    # Drifted maps_sha256 must also raise (L93).
    bad_maps = copy.deepcopy(doc)
    bad_maps["maps_sha256"] = "f" * 64
    rg.write_json_lf(fpath, bad_maps)
    with pytest.raises(ValueError, match="other settings or maps"):
        rg.run(out_dir, **env["run_kwargs"])


def test_evaluator_catches_registered_settings_and_opentsense_sha_drift(cloned_run):
    out_dir, env = cloned_run

    # Default expected_k is REG_K=26, whereas cloned_run used K=3 -> INCONCLUSIVE (A9 hard-coded check).
    no_k_override = {k: v for k, v in env["eval_kwargs"].items() if k != "expected_k"}
    res_k = ev.evaluate(out_dir, **no_k_override)
    assert res_k["verdict"] == "INCONCLUSIVE"
    assert res_k["validity"]["pass"] is False

    # Drifted opentsense_solver_sha256 in summary/units -> INCONCLUSIVE.
    res_ots = ev.evaluate(out_dir, **{**env["eval_kwargs"], "expected_opentsense_sha": "0" * 64})
    assert res_ots["verdict"] == "INCONCLUSIVE"
    assert any("opentsense_solver_sha256" in m for m in res_ots["validity"]["issues"])

    # Unit opentsense_git_head disagrees with summary -> INCONCLUSIVE.
    _rewrite_unit_and_summary(
        out_dir, "prog_a/w000", "nominal",
        lambda d: d["settings"].__setitem__("opentsense_git_head", "b" * 40),
    )
    res_head = ev.evaluate(out_dir, **env["eval_kwargs"])
    assert res_head["verdict"] == "INCONCLUSIVE"
    assert res_head["validity"]["pass"] is False


@pytest.mark.parametrize("label,mutator", [
    ("summary_complete_false", lambda s: s.__setitem__("complete", False)),
    ("summary_end_marker_none", lambda s: s.__setitem__("end_marker", None)),
    ("summary_R_min_negative", lambda s: s.__setitem__("R_min", -1e-6)),
    ("summary_tie_mismatch", lambda s: s.__setitem__("tie", 9e-5)),
    ("summary_units_not_dict", lambda s: s.__setitem__("units", [])),
    ("summary_units_extra_key", lambda s: s["units"].__setitem__("bogus|nominal", {})),
    ("summary_vs_disk_mismatch", lambda s: s["units"]["prog_a/w000|nominal"].__setitem__("wall_s", 999.9)),
])
def test_evaluator_inconclusive_on_each_summary_validity_conjunct(cloned_run, label, mutator):
    out_dir, env = cloned_run
    _rewrite_summary(out_dir, mutator)
    res = ev.evaluate(out_dir, **env["eval_kwargs"])
    assert res["verdict"] == "INCONCLUSIVE", label
    assert res["complete"] is False
    assert res["validity"]["pass"] is False
    assert len(res["evaluator_sha256"]) == 64


def test_evaluator_inconclusive_on_missing_unit_or_pin_mismatch(cloned_run):
    out_dir, env = cloned_run

    # Pin mismatch (R_sha256 changed) -> INCONCLUSIVE (L91).
    bad_pins = {rg.MESH: {"stack_sha256": SYN_STACK_SHA, "R_sha256": "9" * 64}}
    res = ev.evaluate(out_dir, **{**env["eval_kwargs"], "operator_pins": bad_pins})
    assert res["verdict"] == "INCONCLUSIVE"
    assert res["validity"]["pass"] is False

    # Missing unit file on disk -> INCONCLUSIVE (L29).
    (out_dir / rg.unit_filename("prog_b/w000", "nominal")).unlink()
    res2 = ev.evaluate(out_dir, **env["eval_kwargs"])
    assert res2["verdict"] == "INCONCLUSIVE"
    assert res2["complete"] is False


@pytest.mark.parametrize("label,mutator", [
    ("negative_D_min", lambda d: d.__setitem__("D_min", -1e-6)),
    ("table_domain_exceeded_300K", lambda d: d.__setitem__("peak_T_K", 405.0)),
    ("malformed_maps_sha256", lambda d: d.__setitem__("maps_sha256", "not-a-hex-sha")),
    ("wrong_tile_count", lambda d: d["sets"]["z"].__setitem__("tiles", [0, 1])),
    ("delta_W_mismatch", lambda d: d.__setitem__("delta_W", d["delta_W"] * 1.5)),
    ("missing_base_object", lambda d: d.pop("base")),
    ("base_s_lo_uncertified", lambda d: d["base"].__setitem__("s_lo_upper_solution_certified", False)),
    ("base_s_hi_uncertified", lambda d: d["base"].__setitem__("s_hi_tarski_runaway_certified", False)),
    ("base_unconverged_probe", lambda d: d["base"].__setitem__("not_converged_probes", 1)),
    ("perturbed_bracket_uncertified", lambda d: d["sets"]["z"]["power"].__setitem__("certified", False)),
])
def test_evaluator_inconclusive_on_each_unit_validity_conjunct(cloned_run, label, mutator):
    out_dir, env = cloned_run
    _rewrite_unit_and_summary(out_dir, "prog_a/w000", "nominal", mutator)
    res = ev.evaluate(out_dir, **env["eval_kwargs"])
    assert res["verdict"] == "INCONCLUSIVE", label
    assert res["validity"]["pass"] is False
    assert res["complete"] is False


def test_evaluator_inconclusive_on_nan(cloned_run):
    out_dir, env = cloned_run
    fpath = out_dir / rg.unit_filename("prog_a/w000", "nominal")
    doc = json.loads(fpath.read_text(encoding="utf-8"))
    doc["sets"]["z"]["power"]["drop"] = float("nan")
    fpath.write_text(json.dumps(doc, indent=1, allow_nan=True) + "\n", encoding="utf-8", newline="\n")
    spath = out_dir / "summary.json"
    summary = json.loads(spath.read_text(encoding="utf-8"))
    summary["units"]["prog_a/w000|nominal"] = doc
    spath.write_text(json.dumps(summary, indent=1, allow_nan=True) + "\n", encoding="utf-8", newline="\n")
    res_nan = ev.evaluate(out_dir, out_path=out_dir / "result_nan.json", **env["eval_kwargs"])
    assert res_nan["verdict"] == "INCONCLUSIVE"
    assert res_nan["complete"] is False


def test_external_inputs_real_receipt_shape_and_tampering(cloned_run, tmp_path):
    out_dir, _ = cloned_run
    g3_dir, ops_dir, g92e_path, ext_kwargs = _make_external_inputs(tmp_path / "ext", out_dir)

    res_ok = ev.evaluate(out_dir, **ext_kwargs)
    assert res_ok["verdict"] == "PASS", res_ok["validity"]

    # Missing maps_sha256 in G3 receipt -> INCONCLUSIVE (must never be silently skipped).
    rec_path = g3_dir / "results" / "prog_a/w000" / "receipt.json"
    orig_rec = json.loads(rec_path.read_text(encoding="utf-8"))
    no_sha_rec = {k: v for k, v in orig_rec.items() if k != "maps_sha256"}
    rg.write_json_lf(rec_path, no_sha_rec)
    res_missing = ev.evaluate(out_dir, **ext_kwargs)
    assert res_missing["verdict"] == "INCONCLUSIVE"
    assert any("missing or invalid maps_sha256" in m for m in res_missing["validity"]["issues"])
    rg.write_json_lf(rec_path, orig_rec)

    # Tampered maps_32x32.npz bytes -> INCONCLUSIVE.
    mp = g3_dir / "results" / "prog_a/w000" / "maps_32x32.npz"
    orig_mp = mp.read_bytes()
    mp.write_bytes(orig_mp + b"tamper")
    res_mp = ev.evaluate(out_dir, **ext_kwargs)
    assert res_mp["verdict"] == "INCONCLUSIVE"
    assert any("maps_32x32.npz SHA-256 differs" in m for m in res_mp["validity"]["issues"])
    mp.write_bytes(orig_mp)

    # Unit JSON maps_sha256 differs from G3 receipt -> INCONCLUSIVE.
    bad_rec = {**orig_rec, "maps_sha256": "a" * 64}
    rg.write_json_lf(rec_path, bad_rec)
    res_mismatch = ev.evaluate(out_dir, **ext_kwargs)
    assert res_mismatch["verdict"] == "INCONCLUSIVE"
    assert any("differs from G3 receipt" in m for m in res_mismatch["validity"]["issues"])
    rg.write_json_lf(rec_path, orig_rec)

    # Tampered R.npz -> INCONCLUSIVE.
    r_npz = ops_dir / rg.MESH / "R.npz"
    orig_r = r_npz.read_bytes()
    r_npz.write_bytes(orig_r + b"x")
    res_r = ev.evaluate(out_dir, **ext_kwargs)
    assert res_r["verdict"] == "INCONCLUSIVE"
    assert any("R.npz" in m for m in res_r["validity"]["issues"])
    r_npz.write_bytes(orig_r)

    # Tampered G92e result.json -> INCONCLUSIVE.
    orig_g92e = g92e_path.read_bytes()
    g92e_path.write_bytes(orig_g92e + b" ")
    res_g = ev.evaluate(out_dir, **ext_kwargs)
    assert res_g["verdict"] == "INCONCLUSIVE"
    assert any("G92e" in m for m in res_g["validity"]["issues"])


@pytest.mark.parametrize("bar_key,mutator", [
    ("a1_z_beats_leak", lambda d: d["sets"]["leak"]["power"].__setitem__("drop", d["sets"]["z"]["power"]["drop"])),
    ("a2_z_non_inferior", lambda d: d["sets"]["hot"]["power"].__setitem__("drop", d["sets"]["z"]["power"]["drop"] + 1e-4)),
    ("a2_z_non_inferior", lambda d: d["sets"]["w"]["power"].__setitem__("drop", d["sets"]["z"]["power"]["drop"] + 1e-4)),
    ("a2_z_non_inferior", lambda d: d["sets"]["slope"]["power"].__setitem__("drop", d["sets"]["z"]["power"]["drop"] + 1e-4)),
    ("a2_z_non_inferior", lambda d: d["sets"]["leak"]["power"].__setitem__("drop", d["sets"]["z"]["power"]["drop"] + 1e-4)),
    ("b_first_order_law", lambda d: d["sets"]["z"]["power"].__setitem__("pred", d["sets"]["z"]["power"]["drop"] * 1.15)),
    ("b_first_order_law", lambda d: (
        d["sets"]["z"]["power"].__setitem__("drop", 1e-5),
        d["sets"]["z"]["power"].__setitem__("pred", 1e-5),
    )),
    ("c_g101_leak_replication", lambda d: d["sets"]["z"]["leak"].__setitem__("drop", d["sets"]["w"]["leak"]["drop"] + 1e-4)),
    ("c_g101_leak_replication", lambda d: d["sets"]["leak"]["leak"].__setitem__("drop", d["sets"]["w"]["leak"]["drop"] + 1e-4)),
    ("c_g101_leak_replication", lambda d: d["sets"]["hot"]["leak"].__setitem__("drop", d["sets"]["w"]["leak"]["drop"] + 1e-4)),
    ("c_g101_leak_replication", lambda d: d["sets"]["slope"]["leak"].__setitem__("drop", d["sets"]["w"]["leak"]["drop"] + 1e-4)),
])
def test_evaluator_fails_each_bar_and_baseline_individually(cloned_run, bar_key, mutator):
    out_dir, env = cloned_run
    _rewrite_unit_and_summary(out_dir, "prog_a/w000", "nominal", mutator)
    res = ev.evaluate(out_dir, **env["eval_kwargs"])
    assert res["validity"]["pass"] is True
    assert res["complete"] is True
    assert res["verdict"] == "FAIL"
    assert res["bars"][bar_key]["pass"] is False


def _set_a1_exact(d, eps):
    dl = d["sets"]["leak"]["power"]["drop"]
    dz = dl + TIE + eps
    d["sets"]["z"]["power"]["drop"] = dz
    d["sets"]["z"]["power"]["pred"] = dz
    for b in ("hot", "w", "slope"):
        d["sets"][b]["power"]["drop"] = min(d["sets"][b]["power"]["drop"], dz)


def _set_b_drop(d, dz):
    d["sets"]["z"]["power"]["drop"] = dz
    d["sets"]["z"]["power"]["pred"] = dz
    d["sets"]["leak"]["power"]["drop"] = dz - TIE - 1e-6
    for b in ("hot", "w", "slope"):
        d["sets"][b]["power"]["drop"] = dz - TIE - 1e-6
    d["sets"]["zlow"]["power"]["drop"] = 0.0


@pytest.mark.parametrize("label,mutator,expected_verdict,bar_key,expected_bar_pass", [
    ("a1_at_exact_tie", lambda d: _set_a1_exact(d, 0.0), "PASS", "a1_z_beats_leak", True),
    ("a1_just_below_tie", lambda d: _set_a1_exact(d, -1e-9), "FAIL", "a1_z_beats_leak", False),
    ("a2_just_inside_minus_tie", lambda d: d["sets"]["hot"]["power"].__setitem__("drop", d["sets"]["z"]["power"]["drop"] + TIE - 1e-9), "PASS", "a2_z_non_inferior", True),
    ("a2_beyond_minus_tie", lambda d: d["sets"]["hot"]["power"].__setitem__("drop", d["sets"]["z"]["power"]["drop"] + TIE + 1e-9), "FAIL", "a2_z_non_inferior", False),
    ("c_just_inside_minus_tie", lambda d: d["sets"]["leak"]["leak"].__setitem__("drop", d["sets"]["w"]["leak"]["drop"] + TIE - 1e-9), "PASS", "c_g101_leak_replication", True),
    ("c_beyond_minus_tie", lambda d: d["sets"]["leak"]["leak"].__setitem__("drop", d["sets"]["w"]["leak"]["drop"] + TIE + 1e-9), "FAIL", "c_g101_leak_replication", False),
    ("b_drop_just_above_tie", lambda d: _set_b_drop(d, TIE + 1e-9), "PASS", "b_first_order_law", True),
    ("b_drop_at_tie_fails", lambda d: _set_b_drop(d, TIE), "FAIL", "b_first_order_law", False),
    ("b_err_just_below_0p10", lambda d: d["sets"]["z"]["power"].__setitem__("pred", d["sets"]["z"]["power"]["drop"] * (1.10 - 1e-6)), "PASS", "b_first_order_law", True),
    ("b_err_just_above_0p10", lambda d: d["sets"]["z"]["power"].__setitem__("pred", d["sets"]["z"]["power"]["drop"] * (1.10 + 1e-6)), "FAIL", "b_first_order_law", False),
    ("zlow_just_below_dl_plus_tie", lambda d: d["sets"]["zlow"]["power"].__setitem__("drop", d["sets"]["leak"]["power"]["drop"] + TIE - 1e-9), "PASS", "zlow_can_fail_control", True),
    ("zlow_at_dl_plus_tie_inconclusive", lambda d: d["sets"]["zlow"]["power"].__setitem__("drop", d["sets"]["leak"]["power"]["drop"] + TIE), "INCONCLUSIVE", "zlow_can_fail_control", False),
])
def test_threshold_boundaries(cloned_run, label, mutator, expected_verdict, bar_key, expected_bar_pass):
    out_dir, env = cloned_run
    _rewrite_unit_and_summary(out_dir, "prog_a/w000", "nominal", mutator)
    res = ev.evaluate(out_dir, **env["eval_kwargs"])
    assert res["validity"]["pass"] is True, label
    assert res["bars"][bar_key]["pass"] is expected_bar_pass, label
    assert res["verdict"] == expected_verdict, label


def test_zlow_control_not_failing_gives_inconclusive_even_when_bar_fails(cloned_run):
    """Owner, 25 Nov: a can-fail control that does not fail gives INCONCLUSIVE and takes precedence over FAIL."""
    out_dir, env = cloned_run

    def _break_zlow_only(d):
        d["sets"]["zlow"]["power"]["drop"] = d["sets"]["leak"]["power"]["drop"] + 1e-4

    _rewrite_unit_and_summary(out_dir, "prog_a/w000", "nominal", _break_zlow_only)
    res = ev.evaluate(out_dir, **env["eval_kwargs"])
    assert res["validity"]["pass"] is True
    assert res["complete"] is True
    assert res["bars"]["zlow_can_fail_control"]["pass"] is False
    assert res["verdict"] == "INCONCLUSIVE"

    # Also break bar (b): zlow miss must still yield INCONCLUSIVE, not FAIL.
    _rewrite_unit_and_summary(
        out_dir, "prog_a/w000", "nominal",
        lambda d: d["sets"]["z"]["power"].__setitem__("pred", d["sets"]["z"]["power"]["drop"] * 1.25),
    )
    res_both = ev.evaluate(out_dir, **env["eval_kwargs"])
    assert res_both["bars"]["b_first_order_law"]["pass"] is False
    assert res_both["bars"]["zlow_can_fail_control"]["pass"] is False
    assert res_both["verdict"] == "INCONCLUSIVE"


def test_hot_ambient_reported_only_not_gated_including_negative_D_min(cloned_run):
    out_dir, env = cloned_run

    def _break_hot(d):
        d["D_min"] = -1e-4
        d["peak_T_K"] = 435.0
        d["sets"]["z"]["power"]["certified"] = False
        d["sets"]["leak"]["power"]["drop"] = d["sets"]["z"]["power"]["drop"] + 1e-3

    _rewrite_unit_and_summary(out_dir, "prog_a/w000", "hot", _break_hot)
    res = ev.evaluate(out_dir, **env["eval_kwargs"])
    assert res["verdict"] == "PASS"
    assert res["validity"]["pass"] is True
    hot_rep = res["reported_only_cases"]["prog_a/w000|hot"]
    assert hot_rep["exceeds_g92e_table_398_15K"] is True
    assert hot_rep["a1_pass"] is False
    assert hot_rep["certified"] is False
    assert any("D_min" in m for m in hot_rep["issues"])


def test_cli_main_parsers(cloned_run, monkeypatch):
    out_dir, env = cloned_run
    orig_eval = ev.evaluate
    monkeypatch.setattr(
        ev, "evaluate",
        lambda rd, **kw: orig_eval(rd, **{**kw, **env["eval_kwargs"]}),
    )
    rc = ev.main([str(out_dir), "--source", SYN_SOURCE])
    assert rc == 0
    assert (out_dir / "result.json").is_file()
