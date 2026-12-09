"""Unit tests for gates/c7 (run_c7.py, evaluate.py, run_c7.sh). Fast host fixtures, no Docker, no power_v4."""
import importlib.util
import json
import math
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pytest

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
for _p in reversed((HERE, ROOT / "dry" / "c7", ROOT / "dry" / "c6", ROOT / "gates" / "g4c")):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import c6
import c7c
import run_c7


def _load_local(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


c7_eval = _load_local(HERE / "evaluate.py", "c7_evaluate")

POWER_V5 = ROOT / "gates" / "g3" / "record" / "2026-11-26_power_v5"


# ---- Minimal pure-host thermal fixtures (matching dry/c7/test_c7c.py) ----

@dataclass
class _Outcome:
    status: str
    T: np.ndarray
    rho: float


class _ExpLeak:
    def __init__(self, temps_c, leak_w, tile, n_tiles, scale=1.0):
        self.t = np.asarray(temps_c, dtype=float)
        self.ln = np.log(np.asarray(leak_w, dtype=float) * float(scale))
        self.tile = np.asarray(tile)
        self.n = int(n_tiles)

    def tiles(self, t_k):
        tc = np.asarray(t_k, dtype=float)[self.tile] - 273.15
        k = np.clip(np.searchsorted(self.t, tc) - 1, 0, len(self.t) - 2)
        w = (tc - self.t[k]) / (self.t[k + 1] - self.t[k])
        rows = np.arange(len(self.ln))
        p = np.exp(self.ln[rows, k] + w * (self.ln[rows, k + 1] - self.ln[rows, k]))
        return np.bincount(self.tile, weights=p, minlength=self.n)


def _picard_classify(R, dyn, leak, t_amb, *, max_it=400, T_cap=1000.0):
    T = np.full(len(dyn), float(t_amb))
    limit = max(max_it, 20_000)
    with np.errstate(over="ignore", invalid="ignore"):
        for _ in range(limit):
            Tn = t_amb + R @ (dyn + leak.tiles(T))
            if not np.all(np.isfinite(Tn)) or float(Tn.max()) > T_cap:
                return _Outcome("runaway", Tn, float("inf"))
            if float(np.abs(Tn - T).max()) < 1e-10:
                h = 0.5
                d = (leak.tiles(Tn + h) - leak.tiles(Tn - h)) / (2.0 * h)
                rho = float(np.abs(np.linalg.eigvals(R * d[None, :])).max())
                return _Outcome("converged", Tn, rho)
            T = Tn
    return _Outcome("not_converged", T, float("nan"))


def _bisect_critical_scale(R, dyn, make_leak, t_amb, lo=1e-3, hi=1e3, rtol=1e-4):
    st_lo = _picard_classify(R, dyn, make_leak(lo), t_amb).status
    st_hi = _picard_classify(R, dyn, make_leak(hi), t_amb).status
    if st_lo != "converged" or st_hi != "runaway":
        raise RuntimeError(f"bracket [{lo:g}, {hi:g}] does not contain the boundary")
    n = 2
    while hi / lo - 1.0 > rtol:
        mid = math.sqrt(lo * hi)
        if _picard_classify(R, dyn, make_leak(mid), t_amb).status == "converged":
            lo = mid
        else:
            hi = mid
        n += 1
    return lo, hi, n


# ---- 1. Power map conversion tests (sum, orientation, normalisation) ----

def test_map_conversion_sums_dynamic_only_and_ignores_leakage_and_total():
    """Only bottom/upper internal+switching are summed; leakage and total arrays are ignored."""
    bi = np.zeros((32, 32))
    bs = np.zeros((32, 32))
    ui = np.zeros((32, 32))
    us = np.zeros((32, 32))
    # Put distinct weights in two 2x2 blocks: coarse (0, 0) and coarse (1, 2)
    bi[0, 0] = 1.0
    bs[0, 1] = 2.0
    ui[1, 0] = 3.0
    us[1, 1] = 4.0        # coarse block (0, 0) sum = 10.0
    bi[2, 4] = 15.0
    us[3, 5] = 25.0       # coarse block (1, 2) sum = 40.0
    arrays = {
        "bottom_internal_W": bi,
        "bottom_switching_W": bs,
        "upper_internal_W": ui,
        "upper_switching_W": us,
        "bottom_leakage_W": np.full((32, 32), 999.0),
        "upper_leakage_W": np.full((32, 32), 888.0),
        "bottom_total_W": np.full((32, 32), 777.0),
        "upper_total_W": np.full((32, 32), 666.0),
    }
    vec = run_c7.g3_dynamic_map_to_tiles(arrays, grid=16)
    assert vec.shape == (256,)
    assert vec.sum() == pytest.approx(c6.DYN_W_MM2 * (c6.SIZE_UM / 1000.0) ** 2, rel=1e-12)
    # 10 / 50 = 0.2 of 0.5 W = 0.1 W at (0, 0); 40 / 50 = 0.8 of 0.5 W = 0.4 W at (1, 2)
    assert vec[0 * 16 + 0] == pytest.approx(0.1, rel=1e-12)
    assert vec[1 * 16 + 2] == pytest.approx(0.4, rel=1e-12)
    assert vec.sum() - vec[0] - vec[1 * 16 + 2] == pytest.approx(0.0, abs=1e-15)


def test_map_conversion_row_major_orientation_matches_dyn_tiles():
    """Row-major layout matches c7c.dyn_tiles identically on uniform, hotspot, and asymmetric impulse."""
    # (a) Uniform 32x32 -> matches c7c.dyn_tiles("uniform", 16)
    uni = {k: np.full((32, 32), 0.25e-5) for k in run_c7.DYN_KEYS}
    assert np.allclose(run_c7.g3_dynamic_map_to_tiles(uni, grid=16), c7c.dyn_tiles("uniform", 16), atol=1e-15)

    # (b) 4x4 centre hotspot [14:18, 14:18] at HOT_X -> matches c7c.dyn_tiles("hotspot", 16)
    w = np.ones((32, 32), dtype=float)
    w[14:18, 14:18] = c6.HOT_X
    hot = {
        "bottom_internal_W": 0.4 * w,
        "bottom_switching_W": 0.2 * w,
        "upper_internal_W": 0.3 * w,
        "upper_switching_W": 0.1 * w,
    }
    assert np.allclose(run_c7.g3_dynamic_map_to_tiles(hot, grid=16), c7c.dyn_tiles("hotspot", 16), atol=1e-15)

    # (c) Asymmetric impulse at coarse (r=3, c=11) lands at row-major r*16+c=59, NOT transposed c*16+r=179
    r, c = 3, 11
    imp = {k: np.zeros((32, 32), dtype=float) for k in run_c7.DYN_KEYS}
    imp["upper_switching_W"][2 * r + 1, 2 * c] = 7.3e-6
    vec = run_c7.g3_dynamic_map_to_tiles(imp, grid=16)
    assert vec[r * 16 + c] == pytest.approx(0.5, rel=1e-12)
    assert vec[c * 16 + r] == 0.0
    assert int(np.argmax(vec)) == r * 16 + c


def test_map_conversion_normalisation_invariance_and_validation():
    """Output is invariant to positive scaling and rejects invalid/zero/negative/missing maps."""
    rng = np.random.default_rng(42)
    base = {k: rng.uniform(0.0, 1e-5, size=(32, 32)) for k in run_c7.DYN_KEYS}
    v1 = run_c7.g3_dynamic_map_to_tiles(base, grid=16)
    scaled = {k: a * 1234.5 for k, a in base.items()}
    v2 = run_c7.g3_dynamic_map_to_tiles(scaled, grid=16)
    assert np.allclose(v1, v2, atol=1e-15)
    assert v1.sum() == pytest.approx(0.5, rel=1e-12)

    with pytest.raises(ValueError, match="missing required"):
        run_c7.g3_dynamic_map_to_tiles({"bottom_internal_W": np.ones((32, 32))}, grid=16)
    with pytest.raises(ValueError, match="sums to zero"):
        run_c7.g3_dynamic_map_to_tiles({k: np.zeros((32, 32)) for k in run_c7.DYN_KEYS}, grid=16)
    bad_neg = {k: np.ones((32, 32)) for k in run_c7.DYN_KEYS}
    bad_neg["bottom_internal_W"][0, 0] = -1e-9
    with pytest.raises(ValueError, match="negative"):
        run_c7.g3_dynamic_map_to_tiles(bad_neg, grid=16)
    bad_shape = {k: np.ones((30, 30)) for k in run_c7.DYN_KEYS}
    with pytest.raises(ValueError, match="invalid shape"):
        run_c7.g3_dynamic_map_to_tiles(bad_shape, grid=16)


def test_load_g3_windows_from_power_v5_and_tamper_detection(tmp_path):
    """Loads real power_v5 window with sha verification and rejects tampered maps_32x32.npz."""
    if not POWER_V5.is_dir():
        pytest.skip("power_v5 record not present")
    wmaps, meta = run_c7.load_g3_windows(POWER_V5, max_windows=1)
    assert len(wmaps) == 1
    uid, dyn = wmaps[0]
    assert dyn.shape == (256,)
    assert np.all(np.isfinite(dyn)) and np.all(dyn >= 0)
    assert dyn.sum() == pytest.approx(0.5, rel=1e-12)
    assert len(meta["power_manifest_sha256"]) == 64

    # Copy one unit to tmp_path and corrupt maps_32x32.npz -> sha check must raise
    fake = tmp_path / "g3"
    (fake / "results" / uid).mkdir(parents=True)
    shutil.copy2(POWER_V5 / "power_manifest.json", fake / "power_manifest.json")
    shutil.copy2(POWER_V5 / "results" / uid / "receipt.json", fake / "results" / uid / "receipt.json")
    (fake / "results" / uid / "maps_32x32.npz").write_bytes(b"corrupted")
    with pytest.raises(ValueError, match="sha256 mismatch"):
        run_c7.load_g3_windows(fake, windows=[uid])


# ---- 2. Evaluator verdict rules (PASS, FAIL, INVALID) and exclusion rule ----

def _make_row(stack, window, vt, amb, solver, s_th, *, s_hi=None, err=None, status="converged", ir_v=1e-3):
    return {
        "stack": stack, "solver": solver, "window": window, "vt": vt, "ambient_K": float(amb),
        "pdn": "area_L50_p20", "arm": 1.0, "status": status, "iterations": 2,
        "final": {"peak_T_K": float(amb) + 10.0, "ir": {"max_V": ir_v}} if status == "converged" else None,
        "s_crit_thermal": s_th,
        "s_crit_thermal_hi": (s_th * 1.00005 if (s_th is not None and s_hi is None) else s_hi),
        "s_crit_thermal_err": err,
    }


def _synth_doc(cases, *, complete=True, repro_rel=0.0, include_repro=True):
    stacks = list(dict.fromkeys(c["stack"] for c in cases))
    solvers = list(dict.fromkeys(c["solver"] for c in cases))
    windows = list(dict.fromkeys(c["window"] for c in cases))
    vts = list(dict.fromkeys(c["vt"] for c in cases))
    ambients = list(dict.fromkeys(float(c["ambient_K"]) for c in cases))
    r_stack = c7c.C4_REF_STACK if c7c.C4_REF_STACK in stacks else stacks[0]
    repro_cases = [
        {"stack": r_stack, "solver": sv, "vt": vt, "ambient_K": amb,
         "s_crit_thermal": 100.0 * (1.0 + repro_rel), "ref_s_crit_thermal": 100.0,
         "rel_diff": abs(repro_rel), "ok": abs(repro_rel) <= 1e-9}
        for sv in solvers for vt in vts for amb in ambients
    ]
    doc = _build_valid_doc(
        stacks, solvers, windows, vts, ambients, cases,
        complete=complete, repro_cases=repro_cases, repro_stack=r_stack,
    )
    if not include_repro:
        del doc["reproduction"]
    return doc


def test_evaluate_pass_at_exact_bar_and_stats():
    """PASS (DIAGNOSTIC_PASS on partial grid) when every BS stack max <= 0.90 (including exact 0.90)."""
    cases = [
        _make_row("fs_kbeol0.6", "w0", "svt", 300.0, "pact", 100.0),
        _make_row("fs_kbeol0.6", "w1", "svt", 300.0, "pact", 100.0),
        _make_row("bs_kbeol0.6_tc50_kbs71", "w0", "svt", 300.0, "pact", 60.0),   # 0.60
        _make_row("bs_kbeol0.6_tc50_kbs71", "w1", "svt", 300.0, "pact", 75.0),   # 0.75
        _make_row("fs_kbeol3.0", "w0", "svt", 300.0, "pact", 100.0),
        _make_row("fs_kbeol3.0", "w1", "svt", 300.0, "pact", 100.0),
        _make_row("bs_kbeol3.0_tc50_kbs71", "w0", "svt", 300.0, "pact", 85.0),   # 0.85
        _make_row("bs_kbeol3.0_tc50_kbs71", "w1", "svt", 300.0, "pact", 90.0),   # 0.90 exact bar
    ]
    res = c7_eval.evaluate_doc(_synth_doc(cases))
    assert res["kind"] == "diagnostic"
    assert res["verdict"] == "DIAGNOSTIC_PASS"
    assert res["problems"] == []
    assert res["excluded_cells"] == 0
    st3 = res["per_stack"]["bs_kbeol3.0_tc50_kbs71"]
    assert st3["max"] == pytest.approx(0.90)
    assert st3["min"] == pytest.approx(0.85)
    assert st3["spread"] == pytest.approx(0.05)
    assert st3["max_cell"]["window"] == "w1"
    assert st3["passes_bar"] is True


def test_evaluate_fail_when_any_bs_stack_exceeds_bar():
    """FAIL (DIAGNOSTIC_FAIL on partial grid) when valid and at least one BS stack max > 0.90."""
    cases = [
        _make_row("fs_kbeol0.6", "w0", "svt", 300.0, "pact", 100.0),
        _make_row("bs_kbeol0.6_tc50_kbs71", "w0", "svt", 300.0, "pact", 65.0),   # 0.65
        _make_row("fs_kbeol3.0", "w0", "svt", 300.0, "pact", 100.0),
        _make_row("bs_kbeol3.0_tc50_kbs71", "w0", "svt", 300.0, "pact", 90.5),   # 0.905 > 0.90
    ]
    res = c7_eval.evaluate_doc(_synth_doc(cases))
    assert res["kind"] == "diagnostic"
    assert res["verdict"] == "DIAGNOSTIC_FAIL"
    assert res["problems"] == []
    assert res["per_stack"]["bs_kbeol0.6_tc50_kbs71"]["passes_bar"] is True
    assert res["per_stack"]["bs_kbeol3.0_tc50_kbs71"]["passes_bar"] is False
    assert res["per_stack"]["bs_kbeol3.0_tc50_kbs71"]["max"] == pytest.approx(0.905)


def test_evaluate_exclusion_rule_bracket_error_and_upper_end():
    """Excludes bracket errors and s_lo >= BRACKET[1]*(1-rtol) on either side without contaminating max/min."""
    # Build 20 cells for one BS/FS pair so we can test 1/20 = 5% (valid) and 2/20 = 10% (INVALID)
    def build_20(bad_specs):
        rows = []
        for i in range(20):
            w = f"w{i:02d}"
            bs_kw, fs_kw = {}, {}
            bs_s, fs_s = 70.0 + i * 0.5, 100.0
            if i in bad_specs:
                side, kind = bad_specs[i]
                if kind == "err":
                    (bs_kw if side == "bs" else fs_kw)["err"] = "bracket failed"
                    if side == "bs":
                        bs_s = None
                    else:
                        fs_s = None
                elif kind == "upper_s":
                    if side == "bs":
                        bs_s = c6.BRACKET[1]
                    else:
                        fs_s = c6.BRACKET[1]
                elif kind == "upper_ceiling":
                    ceil = c6.BRACKET[1] * (1.0 - c7_eval.BRACKET_RTOL)
                    if side == "bs":
                        bs_s = ceil
                    else:
                        fs_s = ceil
            rows.append(_make_row("fs_kbeol1.2", w, "svt", 300.0, "pact", fs_s, **fs_kw))
            rows.append(_make_row("bs_kbeol1.2_tc50_kbs71", w, "svt", 300.0, "pact", bs_s, **bs_kw))
        return rows

    # Exactly 5% excluded (1 of 20: BS hits upper bracket 1e3, which would be ratio 10.0 if not excluded) -> valid
    r_5pct = c7_eval.evaluate_doc(_synth_doc(build_20({0: ("bs", "upper_s")})))
    assert r_5pct["verdict"] == "DIAGNOSTIC_PASS"
    assert r_5pct["excluded_cells"] == 1
    assert r_5pct["excluded_fraction"] == pytest.approx(0.05)
    assert r_5pct["exclusions"][0]["reason"] == "ceiling"
    assert r_5pct["exclusions"][0]["side"] == "bs"
    assert r_5pct["per_stack"]["bs_kbeol1.2_tc50_kbs71"]["max"] == pytest.approx(79.5 / 100.0)

    # 10% excluded (2 of 20: one FS bracket error, one FS s_lo at ceiling) -> INVALID (> 5%)
    r_10pct = c7_eval.evaluate_doc(_synth_doc(build_20({0: ("fs", "err"), 1: ("fs", "upper_ceiling")})))
    assert r_10pct["verdict"] == "INVALID"
    assert r_10pct["excluded_cells"] == 2
    assert {e["reason"] for e in r_10pct["exclusions"]} == {"bracket_miss", "ceiling"}
    assert all(e["side"] == "fs" for e in r_10pct["exclusions"])
    assert any("exceeds 5%" in p for p in r_10pct["problems"])


def test_evaluate_invalid_cases_no_valid_cell_repro_fail_incomplete():
    """INVALID if any BS stack has 0 valid cells, reproduction fails (>1e-9) or missing, or incomplete."""
    # (a) One BS stack has 0 valid cells (even though another BS stack is fine)
    cases_zero = [
        _make_row("fs_kbeol0.6", "w0", "svt", 300.0, "pact", 100.0),
        _make_row("bs_kbeol0.6_tc50_kbs71", "w0", "svt", 300.0, "pact", None, err="no bracket"),
        _make_row("fs_kbeol1.2", "w0", "svt", 300.0, "pact", 100.0),
        _make_row("bs_kbeol1.2_tc50_kbs71", "w0", "svt", 300.0, "pact", 75.0),
    ]
    r_zero = c7_eval.evaluate_doc(_synth_doc(cases_zero))
    assert r_zero["verdict"] == "INVALID"
    assert any("bs_kbeol0.6_tc50_kbs71: no valid cell" in p for p in r_zero["problems"])

    # (b) Reproduction exceeds 1e-9 relative
    good = [
        _make_row("fs_kbeol1.2", "w0", "svt", 300.0, "pact", 100.0),
        _make_row("bs_kbeol1.2_tc50_kbs71", "w0", "svt", 300.0, "pact", 75.0),
    ]
    r_repro_bad = c7_eval.evaluate_doc(_synth_doc(good, repro_rel=2e-9))
    assert r_repro_bad["verdict"] == "INVALID"
    assert any("reproduction failed" in p for p in r_repro_bad["problems"])

    # (c) Reproduction missing
    r_repro_miss = c7_eval.evaluate_doc(_synth_doc(good, include_repro=False))
    assert r_repro_miss["verdict"] == "INVALID"
    assert any("reproduction check missing" in p for p in r_repro_miss["problems"])

    # (d) Incomplete run
    r_inc = c7_eval.evaluate_doc(_synth_doc(good, complete=False))
    assert r_inc["verdict"] == "INVALID"
    assert any("incomplete" in p for p in r_inc["problems"])


# ---- 3. Runner wrapper, reproduction helper, flat-stage & launcher checks ----

def test_runner_window_loop_and_repro_check_synthetic():
    """run_stack_solver_windows records s_crit_thermal + reported IR; repro_check_uniform matches to 1e-9."""
    fake_runaway = type("R", (), {
        "classify": staticmethod(_picard_classify),
        "critical_scale": staticmethod(_bisect_critical_scale),
    })()
    fake_et = type("E", (), {"LeakModel": _ExpLeak})()
    temps = [0.0, 200.0]
    leak = {vt: {"temps_c": temps, "w_mm2": [1e-3, 1e-3 * math.exp(10.0)]} for vt in c6.VTS}
    pdn = {"j_ref_a_per_mm2": 1.0, "vdd_avg_V": 1e-4, "vss_avg_V": 1e-4, "vdd_max_V": 2e-4, "vss_max_V": 2e-4}
    R = np.eye(4) * 40.0
    dyn_u = c7c.dyn_tiles("uniform", grid=2)
    cases, dp = run_c7.run_stack_solver_windows(
        "fs_kbeol1.2", "pact", R, [("w0", dyn_u)], leak, pdn, 2, fake_et, fake_runaway,
        ambients=(300.0,), direct_check_window="w0",
    )
    assert len(cases) == 3  # 1 window x 3 Vts x 1 ambient
    assert dp is not None and dp.shape == (4,)
    assert all(c["pdn"] == "area_L50_p20" and c["arm"] == 1.0 and c["status"] == "converged" for c in cases)
    assert all(c["s_crit_thermal"] is not None and c["final"]["ir"]["max_V"] > 0 for c in cases)

    # Feed those uniform s_crit_thermal values as c7c_ref -> repro_check_uniform must match to 0.0
    ref_doc = {"cases": [{**c, "workload": "uniform"} for c in cases]}
    repro = run_c7.repro_check_uniform("fs_kbeol1.2", "pact", R, leak, ref_doc, 2, fake_et, fake_runaway,
                                       ambients=(300.0,))
    assert len(repro) == 3
    assert all(r["ok"] and r["rel_diff"] == 0.0 for r in repro)


def test_flat_stage_import_and_launcher_hygiene(tmp_path):
    """run_c7.py and evaluate.py import cleanly from a flat /stage directory; run_c7.sh obeys staging rules."""
    stage = tmp_path / "stage"
    stage.mkdir()
    for src in (HERE / "run_c7.py", HERE / "evaluate.py",
                ROOT / "dry" / "c7" / "c7c.py", ROOT / "dry" / "c7" / "c7a.py",
                ROOT / "dry" / "c6" / "c6.py", ROOT / "gates" / "g4c" / "coupled.py"):
        shutil.copy2(src, stage / src.name)
    assert ".parents[" not in (stage / "run_c7.py").read_text(encoding="utf-8")
    assert ".parents[" not in (stage / "evaluate.py").read_text(encoding="utf-8")
    r = subprocess.run(
        [sys.executable, "-I", "-c",
         (f"import sys; sys.path.insert(0, {str(stage)!r}); import run_c7, evaluate; "
          "assert run_c7.GRID == 16 and evaluate.BAR_MAX_RATIO == 0.90")],
        cwd=str(stage), capture_output=True, text=True, check=False,
    )
    assert r.returncode == 0, r.stderr

    sh = (HERE / "run_c7.sh").read_text(encoding="utf-8")
    assert 'mkdir "$OUT"' in sh
    assert "power_manifest.json" in sh
    assert "host_inputs.sha256" in sh
    assert "stage.sha256" in sh
    assert "power_v4" not in sh


# ---- 4. Regression tests for review findings 1-8 (fail before fix, pass after) ----

def _build_valid_doc(stacks, solvers, windows, vts, ambients, cases, *,
                     complete=True, repro_cases=None, repro_stack=None,
                     g3_meta=None, inputs=None):
    st_meta = {}
    for st in stacks:
        sv_map = {}
        for sv in solvers:
            info = {"mean_rise_k_per_w": 28.0, "check_1d_rel": 0.0, "r_diag_max": 200.0}
            if sv == "pact":
                info["d4_sym_max_abs_k"] = 0.0
            sv_map[sv] = info
        st_meta[st] = {"one_d_k_per_w": 28.0, "solvers": sv_map}
    r_stack = repro_stack or (c7c.C4_REF_STACK if c7c.C4_REF_STACK in stacks else stacks[0])
    if repro_cases is None:
        repro_cases = [
            {"stack": r_stack, "solver": sv, "vt": vt, "ambient_K": float(amb),
             "s_crit_thermal": 100.0, "ref_s_crit_thermal": 100.0, "rel_diff": 0.0, "ok": True}
            for sv in solvers for vt in vts for amb in ambients
        ]
    doc = {
        "complete": complete,
        "planned_stacks": list(stacks),
        "planned_solvers": list(solvers),
        "windows": list(windows),
        "vts": list(vts),
        "ambients_K": [float(a) for a in ambients],
        "stacks": st_meta,
        "cases": list(cases),
        "reproduction": {
            "stack": r_stack,
            "tol_rel": 1e-9,
            "cases": repro_cases,
            "max_rel_diff": max((c["rel_diff"] for c in repro_cases if c.get("rel_diff") is not None), default=None),
            "ok": bool(repro_cases and all(c.get("ok") for c in repro_cases)),
        },
    }
    if g3_meta is not None:
        doc["g3"] = g3_meta
    if inputs is not None:
        doc["inputs"] = inputs
    return doc


def test_fix1_missing_or_malformed_row_is_invalid_not_excluded():
    """Fix 1: deleting or corrupting a failing BS row (1/20 = 5%) must be INVALID, never an exclusion."""
    stacks = ["fs_kbeol1.2", "bs_kbeol1.2_tc50_kbs71"]
    windows = [f"w{i:02d}" for i in range(20)]

    def make_cases():
        rows = []
        for i, w in enumerate(windows):
            rows.append(_make_row("fs_kbeol1.2", w, "svt", 300.0, "pact", 100.0))
            bs_s = 95.0 if i == 0 else 75.0  # w00 fails the 0.90 bar
            rows.append(_make_row("bs_kbeol1.2_tc50_kbs71", w, "svt", 300.0, "pact", bs_s))
        return rows

    # (a) Delete the only failing BS row -> must be INVALID with 0 exclusions, not PASS
    cases_del = [r for r in make_cases() if not (r["stack"].startswith("bs_") and r["window"] == "w00")]
    r_del = c7_eval.evaluate_doc(_build_valid_doc(stacks, ["pact"], windows, ["svt"], [300.0], cases_del))
    assert r_del["verdict"] == "INVALID"
    assert r_del["excluded_cells"] == 0

    # (b) Malformed BS row (s_crit_thermal=None and no bracket error) -> INVALID with 0 exclusions
    cases_none = make_cases()
    for r in cases_none:
        if r["stack"].startswith("bs_") and r["window"] == "w00":
            r["s_crit_thermal"] = None
            r["s_crit_thermal_hi"] = None
            r["s_crit_thermal_err"] = None
    r_none = c7_eval.evaluate_doc(_build_valid_doc(stacks, ["pact"], windows, ["svt"], [300.0], cases_none))
    assert r_none["verdict"] == "INVALID"
    assert r_none["excluded_cells"] == 0

    # (c) Non-positive s_crit_thermal with no bracket error -> INVALID with 0 exclusions
    cases_neg = make_cases()
    for r in cases_neg:
        if r["stack"].startswith("bs_") and r["window"] == "w00":
            r["s_crit_thermal"] = -5.0
            r["s_crit_thermal_err"] = None
    r_neg = c7_eval.evaluate_doc(_build_valid_doc(stacks, ["pact"], windows, ["svt"], [300.0], cases_neg))
    assert r_neg["verdict"] == "INVALID"
    assert r_neg["excluded_cells"] == 0


def test_fix2_explicit_unique_plan_axes_cartesian_product_and_empty_stacks():
    """Fix 2: require explicit unique plan axes, exact Cartesian product of rows, and non-empty stacks."""
    stacks = ["fs_kbeol1.2", "bs_kbeol1.2_tc50_kbs71"]
    windows = ["w0", "w1"]
    cases = [
        _make_row("fs_kbeol1.2", "w0", "svt", 300.0, "pact", 100.0),
        _make_row("bs_kbeol1.2_tc50_kbs71", "w0", "svt", 300.0, "pact", 75.0),
        _make_row("fs_kbeol1.2", "w1", "svt", 300.0, "pact", 100.0),
        _make_row("bs_kbeol1.2_tc50_kbs71", "w1", "svt", 300.0, "pact", 75.0),
    ]

    # (a) Missing explicit plan axis -> INVALID
    doc_no_win = _build_valid_doc(stacks, ["pact"], windows, ["svt"], [300.0], cases)
    del doc_no_win["windows"]
    assert c7_eval.evaluate_doc(doc_no_win)["verdict"] == "INVALID"

    # (b) Removing a window from 'windows' leaves extra rows in 'cases' -> INVALID
    doc_extra = _build_valid_doc(stacks, ["pact"], ["w0"], ["svt"], [300.0], cases)
    r_extra = c7_eval.evaluate_doc(doc_extra)
    assert r_extra["verdict"] == "INVALID"
    assert any("extra" in p for p in r_extra["problems"])

    # (c) Duplicate entry in 'windows' -> INVALID
    doc_dup = _build_valid_doc(stacks, ["pact"], ["w0", "w1", "w1"], ["svt"], [300.0], cases)
    r_dup = c7_eval.evaluate_doc(doc_dup)
    assert r_dup["verdict"] == "INVALID"
    assert any("duplicate" in p for p in r_dup["problems"])

    # (d) Empty 'stacks' dict must not skip planned-solver check -> INVALID
    doc_empty_st = _build_valid_doc(stacks, ["pact"], windows, ["svt"], [300.0], cases)
    doc_empty_st["stacks"] = {}
    assert c7_eval.evaluate_doc(doc_empty_st)["verdict"] == "INVALID"


def test_fix3_ceiling_applies_to_s_lo_only_not_s_hi():
    """Fix 3: ceiling rule excludes iff s_lo >= BRACKET[1] * (1 - rtol); s_hi is diagnostic only."""
    stacks = ["fs_kbeol1.2", "bs_kbeol1.2_tc50_kbs71"]
    windows = [f"w{i:02d}" for i in range(20)]

    def build(w0_bs_s, w0_bs_hi):
        rows = []
        for i, w in enumerate(windows):
            rows.append(_make_row("fs_kbeol1.2", w, "svt", 300.0, "pact", 100.0))
            if i == 0:
                rows.append(_make_row("bs_kbeol1.2_tc50_kbs71", w, "svt", 300.0, "pact", w0_bs_s, s_hi=w0_bs_hi))
            else:
                rows.append(_make_row("bs_kbeol1.2_tc50_kbs71", w, "svt", 300.0, "pact", 75.0))
        return _build_valid_doc(stacks, ["pact"], windows, ["svt"], [300.0], rows)

    # (a) s_lo well below ceiling with s_hi = BRACKET[1] (1000) -> NOT excluded (s_hi is diagnostic only)
    r_diag_hi = c7_eval.evaluate_doc(build(80.0, c6.BRACKET[1]))
    assert r_diag_hi["excluded_cells"] == 0
    assert r_diag_hi["verdict"] in ("PASS", "DIAGNOSTIC_PASS")

    # (b) s_lo at ceiling BRACKET[1] * (1 - 1e-4) = 999.9 (even with s_hi < 1000) -> EXCLUDED
    r_ceil = c7_eval.evaluate_doc(build(c6.BRACKET[1] * (1.0 - 1e-4), 999.95))
    assert r_ceil["excluded_cells"] == 1
    assert r_ceil["exclusions"][0]["reason"] == "ceiling"
    assert r_ceil["exclusions"][0]["side"] == "bs"

    # (c) s_lo strictly below ceiling (999.89) with s_hi = 1000 -> NOT excluded
    r_below = c7_eval.evaluate_doc(build(999.89, c6.BRACKET[1]))
    assert r_below["excluded_cells"] == 0


def test_fix4_slice_emits_diagnostic_and_full_grid_emits_gate():
    """Fix 4: slices emit kind='diagnostic' and DIAGNOSTIC_<PASS|FAIL>; only full registered grid emits gate='C7'."""
    # (a) Slice (2 stacks, pact only, 1 window) -> DIAGNOSTIC_PASS / DIAGNOSTIC_FAIL, no 'gate': 'C7'
    slice_pass_cases = [
        _make_row("fs_kbeol1.2", "w0", "svt", 300.0, "pact", 100.0),
        _make_row("bs_kbeol1.2_tc50_kbs71", "w0", "svt", 300.0, "pact", 75.0),
    ]
    r_sp = c7_eval.evaluate_doc(_build_valid_doc(
        ["fs_kbeol1.2", "bs_kbeol1.2_tc50_kbs71"], ["pact"], ["w0"], ["svt"], [300.0], slice_pass_cases
    ))
    assert r_sp["kind"] == "diagnostic"
    assert "gate" not in r_sp
    assert r_sp["verdict"] == "DIAGNOSTIC_PASS"

    slice_fail_cases = [
        _make_row("fs_kbeol1.2", "w0", "svt", 300.0, "pact", 100.0),
        _make_row("bs_kbeol1.2_tc50_kbs71", "w0", "svt", 300.0, "pact", 95.0),
    ]
    r_sf = c7_eval.evaluate_doc(_build_valid_doc(
        ["fs_kbeol1.2", "bs_kbeol1.2_tc50_kbs71"], ["pact"], ["w0"], ["svt"], [300.0], slice_fail_cases
    ))
    assert r_sf["kind"] == "diagnostic"
    assert "gate" not in r_sf
    assert r_sf["verdict"] == "DIAGNOSTIC_FAIL"

    # (b) Full registered gated grid (8 C7c stacks, 2 solvers, 3 vts, 2 ambients, grid=16, gated sha, +default) -> gate
    gated_sha = c7_eval.GATED_POWER_MANIFEST_SHA256
    exp_gated = c7_eval.registered_plan(["w0", "w1"], include_default=True, power_manifest_sha256=gated_sha)
    r_gp = c7_eval.evaluate_doc(_make_gated_full_doc(["w0", "w1", "default"], bs_ratio=0.75, manifest_sha=gated_sha),
                                expected_plan=exp_gated)
    assert r_gp["kind"] == "gate"
    assert r_gp["gate"] == "C7"
    assert r_gp["verdict"] == "PASS"

    r_gf = c7_eval.evaluate_doc(_make_gated_full_doc(["w0", "w1", "default"], bs_ratio=0.95, manifest_sha=gated_sha),
                                expected_plan=exp_gated)
    assert r_gf["kind"] == "gate"
    assert r_gf["gate"] == "C7"
    assert r_gf["verdict"] == "FAIL"

    # (c) Missing one manifest window on otherwise full gated grid -> diagnostic
    r_sub = c7_eval.evaluate_doc(_make_gated_full_doc(["w0", "default"], bs_ratio=0.75, manifest_sha=gated_sha),
                                 expected_plan=exp_gated)
    assert r_sub["kind"] == "diagnostic"
    assert r_sub["verdict"] == "DIAGNOSTIC_PASS"

    # (d) Missing 'default' window -> diagnostic (even if expected_plan omits default)
    exp_no_def = c7_eval.registered_plan(["w0", "w1"], include_default=False, power_manifest_sha256=gated_sha)
    r_nodef = c7_eval.evaluate_doc(_make_gated_full_doc(["w0", "w1"], bs_ratio=0.75, manifest_sha=gated_sha),
                                   expected_plan=exp_no_def)
    assert r_nodef["kind"] == "diagnostic"
    assert r_nodef["verdict"] == "DIAGNOSTIC_PASS"


def test_fix5_run_c7_sh_evaluates_on_runner_failure_and_exits_nonzero(tmp_path):
    """Fix 5: run_c7.sh must run evaluate.py after integrity checks even when docker rc != 0, then exit rc."""
    bash = Path(r"C:\Program Files\Git\bin\bash.exe") if sys.platform == "win32" else Path(shutil.which("bash") or "")
    if not bash.is_file():
        pytest.skip("bash not available")
    sh_text = (HERE / "run_c7.sh").read_text(encoding="utf-8")
    marker = 'if ! manifest | cmp -s - "$OUT/stage.sha256"; then'
    assert marker in sh_text
    tail = sh_text[sh_text.index(marker):]

    out = tmp_path / "out"
    (out / "stage" / "g3").mkdir(parents=True)
    (out / "stage" / "g3" / "power_manifest.json").write_text(
        json.dumps({"vcd_units": {"w0": {"vcd_sha256": "0" * 64}}}), encoding="utf-8"
    )
    (out / "stage.sha256").write_text("ok\n", encoding="utf-8", newline="\n")
    (out / "host_inputs.sha256").write_text("ok\n", encoding="utf-8", newline="\n")
    # Failed planned solver c7.json (complete=False)
    failed_doc = _build_valid_doc(
        ["fs_kbeol1.2", "bs_kbeol1.2_tc50_kbs71"], ["pact", "ice"], ["w0"], ["svt"], [300.0],
        [_make_row("fs_kbeol1.2", "w0", "svt", 300.0, "pact", 100.0)],
        complete=False,
    )
    failed_doc["stacks"]["bs_kbeol1.2_tc50_kbs71"]["solvers"]["ice"] = {"error": "RuntimeError: boom"}
    (out / "c7.json").write_text(json.dumps(failed_doc), encoding="utf-8")

    harness = (
        "set -euo pipefail\n"
        f'cd "{HERE.as_posix()}"\n'
        f'OUT="{out.as_posix()}"\n'
        'TAG="test_fail"\n'
        "drc=7\n"
        "eval_extra=()\n"
        'manifest() { printf "ok\\n"; }\n'
        'host_inputs() { printf "ok\\n"; }\n'
        + tail
    )
    script = tmp_path / "run_tail.sh"
    script.write_text(harness, encoding="utf-8", newline="\n")
    r = subprocess.run([str(bash), str(script)], capture_output=True, text=True, check=False)
    assert r.returncode == 7, f"expected runner rc 7, got {r.returncode}: {r.stderr}"
    res_path = out / "result.json"
    assert res_path.is_file(), "result.json was not written when runner failed"
    result = json.loads(res_path.read_text(encoding="utf-8"))
    assert result["verdict"] == "INVALID"


def test_fix6_reproduction_requires_all_planned_solver_vt_ambient_rows():
    """Fix 6: reproduction must contain exactly one row per planned solver x vt x ambient on designated stack."""
    stacks = ["fs_kbeol1.2", "bs_kbeol1.2_tc50_kbs71"]
    solvers = ["pact", "ice"]
    vts = list(c6.VTS)
    ambients = list(c7c.AMBIENTS_K)
    cases = [
        _make_row(st, "w0", vt, amb, sv, 75.0 if st.startswith("bs_") else 100.0)
        for st in stacks for sv in solvers for vt in vts for amb in ambients
    ]

    # (a) Only one PACT reproduction row (missing 11 of 12) -> INVALID
    one_row = [{"stack": "fs_kbeol1.2", "solver": "pact", "vt": "svt", "ambient_K": 300.0,
                "s_crit_thermal": 100.0, "ref_s_crit_thermal": 100.0, "rel_diff": 0.0, "ok": True}]
    r_one = c7_eval.evaluate_doc(_build_valid_doc(stacks, solvers, ["w0"], vts, ambients, cases, repro_cases=one_row))
    assert r_one["verdict"] == "INVALID"
    assert any("reproduction" in p for p in r_one["problems"])

    # (b) All 12 rows on the wrong stack -> INVALID
    wrong_stack_rows = [
        {"stack": "bs_kbeol1.2_tc50_kbs71", "solver": sv, "vt": vt, "ambient_K": float(amb),
         "s_crit_thermal": 100.0, "ref_s_crit_thermal": 100.0, "rel_diff": 0.0, "ok": True}
        for sv in solvers for vt in vts for amb in ambients
    ]
    r_ws = c7_eval.evaluate_doc(_build_valid_doc(
        stacks, solvers, ["w0"], vts, ambients, cases,
        repro_cases=wrong_stack_rows, repro_stack="bs_kbeol1.2_tc50_kbs71",
    ))
    assert r_ws["verdict"] == "INVALID"

    # (c) Duplicate reproduction row (12 entries, 1 duplicated, 1 missing) -> INVALID
    full_rows = [
        {"stack": "fs_kbeol1.2", "solver": sv, "vt": vt, "ambient_K": float(amb),
         "s_crit_thermal": 100.0, "ref_s_crit_thermal": 100.0, "rel_diff": 0.0, "ok": True}
        for sv in solvers for vt in vts for amb in ambients
    ]
    dup_rows = full_rows[:-1] + [dict(full_rows[0])]
    r_dup = c7_eval.evaluate_doc(_build_valid_doc(stacks, solvers, ["w0"], vts, ambients, cases, repro_cases=dup_rows))
    assert r_dup["verdict"] == "INVALID"

    # (d) Exact 12 rows on designated stack -> passes reproduction
    r_ok = c7_eval.evaluate_doc(_build_valid_doc(stacks, solvers, ["w0"], vts, ambients, cases, repro_cases=full_rows))
    assert r_ok["reproduction"]["ok"] is True
    assert r_ok["problems"] == []


def test_fix7_g3_maps_and_receipts_sha256_and_combined_digest(tmp_path):
    """Fix 7: record sha256 of every selected maps_32x32.npz and receipt.json plus combined sorted digest."""
    if not POWER_V5.is_dir():
        pytest.skip("power_v5 record not present")
    wmaps, meta = run_c7.load_g3_windows(POWER_V5, max_windows=2)
    uids = [u for u, _ in wmaps]
    assert "maps_sha256" in meta
    assert "receipts_sha256" in meta
    assert "files_sha256" in meta
    assert set(meta["maps_sha256"]) == set(uids)
    assert set(meta["receipts_sha256"]) == set(uids)
    for uid in uids:
        assert meta["maps_sha256"][uid] == run_c7.sha256_file(POWER_V5 / "results" / uid / "maps_32x32.npz")
        assert meta["receipts_sha256"][uid] == run_c7.sha256_file(POWER_V5 / "results" / uid / "receipt.json")
    assert len(meta["files_sha256"]) == 64
    assert meta["files_sha256"] == run_c7.g3_files_digest(meta["maps_sha256"], meta["receipts_sha256"])

    # Carried into result.json via evaluate_doc, and tampering combined digest -> INVALID
    inputs = {
        "power_manifest_sha256": meta["power_manifest_sha256"],
        "g3_files_sha256": meta["files_sha256"],
        "g3_maps_sha256": meta["maps_sha256"],
        "g3_receipts_sha256": meta["receipts_sha256"],
    }
    cases = [
        _make_row(st, w, "svt", 300.0, "pact", 75.0 if st.startswith("bs_") else 100.0)
        for st in ("fs_kbeol1.2", "bs_kbeol1.2_tc50_kbs71") for w in uids
    ]
    doc = _build_valid_doc(
        ["fs_kbeol1.2", "bs_kbeol1.2_tc50_kbs71"], ["pact"], uids, ["svt"], [300.0], cases,
        g3_meta=meta, inputs=inputs,
    )
    res = c7_eval.evaluate_doc(doc)
    assert res["inputs"]["g3_files_sha256"] == meta["files_sha256"]
    assert res["inputs"]["g3_maps_sha256"] == meta["maps_sha256"]
    assert res["inputs"]["g3_receipts_sha256"] == meta["receipts_sha256"]

    doc_bad = dict(doc, inputs={**inputs, "g3_files_sha256": "0" * 64})
    assert c7_eval.evaluate_doc(doc_bad)["verdict"] == "INVALID"


def test_fix8_include_default_with_windows_and_reject_explicit_default():
    """Fix 8: --include-default works with --windows; explicit 'default' in --windows is rejected."""
    if not POWER_V5.is_dir():
        pytest.skip("power_v5 record not present")
    wmaps, meta = run_c7.load_g3_windows(POWER_V5, windows=["aha-mont64/w000"], include_default=True)
    assert [u for u, _ in wmaps] == ["aha-mont64/w000", "default"]
    assert meta["windows"] == ["aha-mont64/w000", "default"]

    with pytest.raises(ValueError, match="default"):
        run_c7.load_g3_windows(POWER_V5, windows=["default"], include_default=False)
    with pytest.raises(ValueError, match="default"):
        run_c7.load_g3_windows(POWER_V5, windows=["default"], include_default=True)


# ---- 5. Round-2 regression tests (fixes 1-5: fail before fix, pass after) ----

def _make_provenance_inputs(windows, manifest_sha):
    maps = {w: f"{i:064x}" for i, w in enumerate(windows, start=1)}
    recs = {w: f"{i + 1000:064x}" for i, w in enumerate(windows, start=1)}
    return {
        "power_manifest_sha256": manifest_sha,
        "g3_maps_sha256": maps,
        "g3_receipts_sha256": recs,
        "g3_files_sha256": c7_eval._g3_files_digest(maps, recs),
    }


def _make_gated_full_doc(win_list, *, bs_ratio=0.75, grid=16, manifest_sha=None,
                         inputs=None, stacks=None, solvers=None, vts=None, ambients=None):
    stacks = list(c7c.DEFAULT_STACKS) if stacks is None else list(stacks)
    solvers = list(c7c.SOLVERS) if solvers is None else list(solvers)
    vts = list(c6.VTS) if vts is None else list(vts)
    ambients = list(c7c.AMBIENTS_K) if ambients is None else list(ambients)
    sha = getattr(c7_eval, "GATED_POWER_MANIFEST_SHA256", "0" * 64) if manifest_sha is None else manifest_sha
    rows = []
    for st in stacks:
        s_val = 100.0 * bs_ratio if st.startswith("bs_") else 100.0
        for sv in solvers:
            for w in win_list:
                for vt in vts:
                    for amb in ambients:
                        rows.append(_make_row(st, w, vt, amb, sv, s_val))
    inp = _make_provenance_inputs(win_list, sha) if inputs is None else inputs
    doc = _build_valid_doc(stacks, solvers, win_list, vts, ambients, rows, inputs=inp)
    if grid is not None:
        doc["grid"] = grid
    return doc


def test_r2_fix1_contradictory_err_and_s_is_invalid_not_excluded():
    """R2 Fix 1: row with BOTH non-empty s_crit_thermal_err AND populated s_crit_thermal is INVALID, not excluded."""
    stacks = ["fs_kbeol1.2", "bs_kbeol1.2_tc50_kbs71"]
    windows = [f"w{i:02d}" for i in range(20)]

    def make_cases(side, solvers=("pact",)):
        rows = []
        for sv in solvers:
            for i, w in enumerate(windows):
                fs_row = _make_row("fs_kbeol1.2", w, "svt", 300.0, sv, 100.0)
                bs_row = _make_row("bs_kbeol1.2_tc50_kbs71", w, "svt", 300.0, sv, 75.0)
                if i == 0 and sv == "pact":
                    target = bs_row if side == "bs" else fs_row
                    target["s_crit_thermal_err"] = "scale 133.0: not converged; raise max_it (Newton) or picard_it"
                    # s_crit_thermal stays populated -> contradictory!
                rows.extend([fs_row, bs_row])
        return rows

    for side in ("bs", "fs"):
        doc = _build_valid_doc(stacks, ["pact"], windows, ["svt"], [300.0], make_cases(side))
        r = c7_eval.evaluate_doc(doc)
        assert r["verdict"] == "INVALID"
        assert r["excluded_cells"] == 0
        assert any("contradictory" in p for p in r["problems"])

    # Also with both solvers present: contradictory row must be INVALID, never twin-substituted
    doc_both = _build_valid_doc(
        stacks, ["pact", "ice"], windows, ["svt"], [300.0], make_cases("bs", solvers=("pact", "ice"))
    )
    r_both = c7_eval.evaluate_doc(doc_both)
    assert r_both["verdict"] == "INVALID"
    assert r_both["excluded_cells"] == 0
    assert r_both.get("twin_substituted_cells", 0) == 0


def test_r2_fix2_gate_eligibility_requires_gated_manifest_default_grid16():
    """R2 Fix 2: 'gate' requires gated manifest sha, 'default' window, 8 stacks, 2 solvers, 3 Vts, 2 ambients, grid=16."""
    gated_sha = "bb25013aa2dee34294f772afbd39897d5d777a27f4d28df3823e24de19c32b9b"
    assert c7_eval.GATED_POWER_MANIFEST_SHA256 == gated_sha
    exp_gated = c7_eval.registered_plan(["w0", "w1"], include_default=True, power_manifest_sha256=gated_sha)

    # (a) All requirements satisfied -> gate PASS
    r_ok = c7_eval.evaluate_doc(_make_gated_full_doc(["w0", "w1", "default"], manifest_sha=gated_sha),
                                expected_plan=exp_gated)
    assert r_ok["kind"] == "gate"
    assert r_ok["gate"] == "C7"
    assert r_ok["verdict"] == "PASS"

    # (b) Dry-run manifest sha (power_v5-like) -> diagnostic, even with default & full grid
    dry_sha = "a" * 64
    exp_dry = c7_eval.registered_plan(["w0", "w1"], include_default=True, power_manifest_sha256=dry_sha)
    r_dry = c7_eval.evaluate_doc(_make_gated_full_doc(["w0", "w1", "default"], manifest_sha=dry_sha),
                                 expected_plan=exp_dry)
    assert r_dry["kind"] == "diagnostic"
    assert "gate" not in r_dry
    assert r_dry["verdict"] == "DIAGNOSTIC_PASS"

    # (c) Missing 'default' window even with gated manifest sha -> diagnostic
    exp_no_def = c7_eval.registered_plan(["w0", "w1"], include_default=False, power_manifest_sha256=gated_sha)
    r_nodef = c7_eval.evaluate_doc(_make_gated_full_doc(["w0", "w1"], manifest_sha=gated_sha),
                                   expected_plan=exp_no_def)
    assert r_nodef["kind"] == "diagnostic"
    assert "gate" not in r_nodef
    assert r_nodef["verdict"] == "DIAGNOSTIC_PASS"

    # (d) Wrong grid (grid=8) or missing grid -> diagnostic
    r_grid8 = c7_eval.evaluate_doc(_make_gated_full_doc(["w0", "w1", "default"], grid=8, manifest_sha=gated_sha),
                                   expected_plan=exp_gated)
    assert r_grid8["kind"] == "diagnostic"
    assert r_grid8["verdict"] == "DIAGNOSTIC_PASS"
    r_nogrid = c7_eval.evaluate_doc(_make_gated_full_doc(["w0", "w1", "default"], grid=None, manifest_sha=gated_sha),
                                    expected_plan=exp_gated)
    assert r_nogrid["kind"] == "diagnostic"
    assert r_nogrid["verdict"] == "DIAGNOSTIC_PASS"


def test_r2_fix3_launcher_verifies_host_inputs_before_eval_and_passes_runner_rc(tmp_path):
    """R2 Fix 3: nonzero runner rc or host-input mismatch -> INVALID in result.json and nonzero launcher exit."""
    bash = Path(r"C:\Program Files\Git\bin\bash.exe") if sys.platform == "win32" else Path(shutil.which("bash") or "")
    if not bash.is_file():
        pytest.skip("bash not available")
    sh_text = (HERE / "run_c7.sh").read_text(encoding="utf-8")
    marker = 'if ! manifest | cmp -s - "$OUT/stage.sha256"; then'
    tail = sh_text[sh_text.index(marker):]

    def run_tail_case(name, drc, host_changed_before=False):
        out = tmp_path / name
        (out / "stage" / "g3").mkdir(parents=True)
        man_path = out / "stage" / "g3" / "power_manifest.json"
        man_path.write_text(json.dumps({"vcd_units": {"w0": {"vcd_sha256": "0" * 64}}}), encoding="utf-8")
        (out / "stage.sha256").write_text("ok\n", encoding="utf-8", newline="\n")
        (out / "host_inputs.sha256").write_text("ok\n", encoding="utf-8", newline="\n")
        # Passing, complete c7.json (would be DIAGNOSTIC_PASS if runner_rc / host mismatch were ignored)
        passing_doc = _build_valid_doc(
            ["fs_kbeol1.2", "bs_kbeol1.2_tc50_kbs71"], ["pact"], ["w0"], ["svt"], [300.0],
            [
                _make_row("fs_kbeol1.2", "w0", "svt", 300.0, "pact", 100.0),
                _make_row("bs_kbeol1.2_tc50_kbs71", "w0", "svt", 300.0, "pact", 75.0),
            ],
            complete=True,
        )
        (out / "c7.json").write_text(json.dumps(passing_doc), encoding="utf-8")
        host_out = "CHANGED" if host_changed_before else "ok"
        harness = (
            "set -euo pipefail\n"
            f'cd "{HERE.as_posix()}"\n'
            f'OUT="{out.as_posix()}"\n'
            f'TAG="{name}"\n'
            f"drc={drc}\n"
            "eval_extra=()\n"
            'manifest() { printf "ok\\n"; }\n'
            f'host_inputs() {{ printf "{host_out}\\n"; }}\n'
            + tail
        )
        script = tmp_path / f"{name}.sh"
        script.write_text(harness, encoding="utf-8", newline="\n")
        proc = subprocess.run([str(bash), str(script)], capture_output=True, text=True, check=False)
        res = json.loads((out / "result.json").read_text(encoding="utf-8"))
        return proc.returncode, res

    # (a) Nonzero runner rc on otherwise passing c7.json -> INVALID in result.json + nonzero exit
    rc_nz, res_nz = run_tail_case("nonzero_rc", drc=137, host_changed_before=False)
    assert rc_nz == 137
    assert res_nz["verdict"] == "INVALID"
    assert any("137" in p and "runner" in p.lower() for p in res_nz["problems"])

    # (b) Host inputs changed BEFORE evaluate on otherwise passing c7.json -> INVALID in result.json + exit 3
    rc_hm, res_hm = run_tail_case("host_mismatch", drc=0, host_changed_before=True)
    assert rc_hm == 3
    assert res_hm["verdict"] == "INVALID"
    assert any("host input" in p.lower() for p in res_hm["problems"])


def test_r2_fix4_gate_provenance_required_with_exact_window_keys():
    """R2 Fix 4: gate verdict requires power_manifest_sha256, g3_files_sha256, and per-window digests matching windows."""
    gated_sha = c7_eval.GATED_POWER_MANIFEST_SHA256
    wins = ["w0", "w1", "default"]
    exp = c7_eval.registered_plan(["w0", "w1"], include_default=True, power_manifest_sha256=gated_sha)

    # (a) Missing power_manifest_sha256 -> INVALID
    inp_no_man = _make_provenance_inputs(wins, gated_sha)
    del inp_no_man["power_manifest_sha256"]
    r_no_man = c7_eval.evaluate_doc(_make_gated_full_doc(wins, inputs=inp_no_man), expected_plan=exp)
    assert r_no_man["verdict"] == "INVALID"

    # (b) Missing g3_files_sha256 -> INVALID
    inp_no_files = _make_provenance_inputs(wins, gated_sha)
    del inp_no_files["g3_files_sha256"]
    r_no_files = c7_eval.evaluate_doc(_make_gated_full_doc(wins, inputs=inp_no_files), expected_plan=exp)
    assert r_no_files["verdict"] == "INVALID"

    # (c) Missing per-window map/receipt digests -> INVALID
    inp_no_maps = _make_provenance_inputs(wins, gated_sha)
    del inp_no_maps["g3_maps_sha256"]
    r_no_maps = c7_eval.evaluate_doc(_make_gated_full_doc(wins, inputs=inp_no_maps), expected_plan=exp)
    assert r_no_maps["verdict"] == "INVALID"

    # (d) Per-window digests missing one planned window (even with matching combined digest) -> INVALID
    inp_subset = _make_provenance_inputs(["w0", "default"], gated_sha)
    r_sub = c7_eval.evaluate_doc(_make_gated_full_doc(wins, inputs=inp_subset), expected_plan=exp)
    assert r_sub["verdict"] == "INVALID"

    # (e) Per-window digests with an extra window key -> INVALID
    inp_extra = _make_provenance_inputs(wins + ["w_extra"], gated_sha)
    r_ext = c7_eval.evaluate_doc(_make_gated_full_doc(wins, inputs=inp_extra), expected_plan=exp)
    assert r_ext["verdict"] == "INVALID"

    # (f) Complete provenance with exact keys -> gate PASS
    r_ok = c7_eval.evaluate_doc(_make_gated_full_doc(wins, manifest_sha=gated_sha), expected_plan=exp)
    assert r_ok["kind"] == "gate"
    assert r_ok["verdict"] == "PASS"


def test_r2_fix5_nonconvergence_retry_reasons_and_twin_substitution():
    """R2 Fix 5: runner 4x retry + separate reasons ('nonconverged'/'bracket_miss'/'ceiling') + twin substitution."""
    # (a) Runner retry behavior
    calls = []

    def fake_classify(R, dyn, leak, T_amb, tol=1e-9, max_it=100, h=0.5, picard_it=100_000, T_cap=1000.0):
        return _Outcome("converged", np.full(len(dyn), float(T_amb)), 0.1)

    def make_fake_runaway(mode):
        def crit(R, dyn, make_leak, T_amb, lo=1e-3, hi=1e3, rtol=1e-4, **kw):
            calls.append((mode, dict(kw)))
            if mode == "recover_on_retry":
                if kw.get("max_it", 100) >= 400 and kw.get("picard_it", 100_000) >= 400_000:
                    return 42.0, 42.004, 15
                raise RuntimeError("scale 42: not converged; raise max_it (Newton) or picard_it")
            if mode == "still_nonconverged":
                raise RuntimeError(f"scale 42: not converged (max_it={kw.get('max_it', 100)})")
            if mode == "bracket_miss":
                raise RuntimeError("bracket [0.001, 1000] does not contain the boundary")
            if mode == "ceiling":
                return 999.95, 1000.0, 10
            raise AssertionError(mode)

        return type("R", (), {"classify": staticmethod(fake_classify), "critical_scale": staticmethod(crit)})()

    fake_et = type("E", (), {"LeakModel": _ExpLeak})()
    leak_vt = {"temps_c": [0.0, 200.0], "w_mm2": [1e-3, 1e-1]}
    R = np.eye(4) * 40.0
    dyn = np.full(4, 0.125)

    # Recover on 4x retry
    calls.clear()
    m_rec, _ = run_c7._thermal_margin(R, dyn, leak_vt, 0.25, 300.0, 4, fake_et, make_fake_runaway("recover_on_retry"))
    assert len(calls) == 2
    assert calls[1][1] == {"max_it": 400, "picard_it": 400_000}
    assert m_rec["s_lo"] == pytest.approx(42.0)
    assert m_rec["retried"] is True
    assert m_rec.get("error") is None
    assert m_rec.get("reason") is None

    # Still fails after 4x retry -> retried=True, final error, reason='nonconverged'
    calls.clear()
    m_nc, _ = run_c7._thermal_margin(R, dyn, leak_vt, 0.25, 300.0, 4, fake_et, make_fake_runaway("still_nonconverged"))
    assert len(calls) == 2
    assert m_nc["retried"] is True
    assert "max_it=400" in m_nc["error"]
    assert m_nc["reason"] == "nonconverged"

    # Bracket miss -> NOT retried, reason='bracket_miss'
    calls.clear()
    m_bm, _ = run_c7._thermal_margin(R, dyn, leak_vt, 0.25, 300.0, 4, fake_et, make_fake_runaway("bracket_miss"))
    assert len(calls) == 1
    assert m_bm["retried"] is False
    assert m_bm["reason"] == "bracket_miss"

    # Ceiling -> NOT retried, reason='ceiling'
    calls.clear()
    m_cl, _ = run_c7._thermal_margin(R, dyn, leak_vt, 0.25, 300.0, 4, fake_et, make_fake_runaway("ceiling"))
    assert len(calls) == 1
    assert m_cl["retried"] is False
    assert m_cl["reason"] == "ceiling"

    # (b) Evaluator: separate reasons + twin substitution + 5% budget on both-solver failures
    stacks = ["fs_kbeol1.2", "bs_kbeol1.2_tc50_kbs71"]
    windows = [f"w{i:02d}" for i in range(10)]  # 10 windows x 2 solvers = 20 cells

    def build_pair_cases(both_fail=False, w0_twin_bs=88.0):
        rows = []
        for sv in ("pact", "ice"):
            for i, w in enumerate(windows):
                fs_s, bs_s = 100.0, 75.0
                fs_kw, bs_kw = {}, {}
                if i == 0 and sv == "pact":
                    bs_s = None
                    bs_kw["err"] = "scale 133: not converged; raise max_it (Newton) or picard_it"
                elif i == 0 and sv == "ice":
                    bs_s = w0_twin_bs  # twin ratio = w0_twin_bs / 100
                elif i == 1 and sv == "ice":
                    bs_s = None
                    bs_kw["err"] = "bracket [0.001, 1000] does not contain the boundary"
                elif i == 2 and sv == "pact":
                    bs_s = 999.95  # ceiling
                elif i == 3 and both_fail:
                    bs_s = None
                    bs_kw["err"] = "scale 133: not converged; raise max_it (Newton) or picard_it"
                rows.append(_make_row("fs_kbeol1.2", w, "svt", 300.0, sv, fs_s, **fs_kw))
                rows.append(_make_row("bs_kbeol1.2_tc50_kbs71", w, "svt", 300.0, sv, bs_s, **bs_kw))
        return rows

    # 3/20 (15%) single-solver failures (one each of nonconverged, bracket_miss, ceiling) -> ALL twin-substituted!
    r_sub = c7_eval.evaluate_doc(_build_valid_doc(stacks, ["pact", "ice"], windows, ["svt"], [300.0],
                                                  build_pair_cases(both_fail=False, w0_twin_bs=88.0)))
    assert r_sub["verdict"] == "DIAGNOSTIC_PASS"
    assert r_sub["excluded_cells"] == 0
    assert r_sub["twin_substituted_cells"] == 3
    assert {t["reason"] for t in r_sub["twin_substitutions"]} == {"nonconverged", "bracket_miss", "ceiling"}
    assert r_sub["per_stack"]["bs_kbeol1.2_tc50_kbs71"]["max"] == pytest.approx(0.88)

    # Twin ratio > 0.90 still fails the bar
    r_fail = c7_eval.evaluate_doc(_build_valid_doc(stacks, ["pact", "ice"], windows, ["svt"], [300.0],
                                                   build_pair_cases(both_fail=False, w0_twin_bs=92.0)))
    assert r_fail["verdict"] == "DIAGNOSTIC_FAIL"
    assert r_fail["per_stack"]["bs_kbeol1.2_tc50_kbs71"]["max"] == pytest.approx(0.92)

    # Both solvers fail on w03 -> 2/20 = 10% excluded (> 5%) -> INVALID
    r_both = c7_eval.evaluate_doc(_build_valid_doc(stacks, ["pact", "ice"], windows, ["svt"], [300.0],
                                                   build_pair_cases(both_fail=True)))
    assert r_both["verdict"] == "INVALID"
    assert r_both["excluded_cells"] == 2
    assert r_both["twin_substituted_cells"] == 3
    assert all(e["reason"] == "nonconverged" for e in r_both["exclusions"])
    assert any("exceeds 5%" in p for p in r_both["problems"])

