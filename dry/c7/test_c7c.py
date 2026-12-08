"""Unit and integration tests for dry/c7/c7c.py (fast host fixtures, no Docker)."""
import json
import math
import sys
import tarfile
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pytest
from scipy.optimize import brentq

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "c6"), str(HERE.parent.parent / "gates" / "g4c")]

import c6
import c7c
import coupled as g4c

PKG_TGZ = HERE.parent / "c6" / "record" / "2026-11-20_c6_v3" / "opentsense_pkg.tgz"


@dataclass
class _Outcome:
    status: str
    T: np.ndarray
    rho: float


class _ExpLeak:
    """Minimal exact log-linear LeakModel fixture for pure host unit tests."""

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
    """Monotone Picard thermal fixed point for unit fixtures (detects runaway at T_cap)."""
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


def test_hand_solved_one_tile_coupled_fixed_point():
    """Coupled (P, T, V) loop matches an independently solved 1-tile scalar fixed point to < 1e-9."""
    r_kw, dyn0, c0, a, t_amb = 40.0, 0.5, 1e-3, 0.05, 300.0
    pdn = {"j_ref_a_per_mm2": 1.0, "vdd_avg_V": 0.01, "vss_avg_V": 0.01, "vdd_max_V": 0.02, "vss_max_V": 0.02}

    def solve_t_given_v(v):
        def f(t):
            p = dyn0 * (v / g4c.V_NOM) ** 2 + c0 * math.exp(a * (t - 273.15)) * (v / g4c.V_NOM)
            return t_amb + r_kw * p - t
        return brentq(f, t_amb, 360.0, xtol=1e-13)

    def v_residual(v):
        t = solve_t_given_v(v)
        p = dyn0 * (v / g4c.V_NOM) ** 2 + c0 * math.exp(a * (t - 273.15)) * (v / g4c.V_NOM)
        ir_avg = (pdn["vdd_avg_V"] + pdn["vss_avg_V"]) * g4c.wf(t - 273.15) * (p / v)
        return g4c.V_NOM - ir_avg - v

    v_exact = brentq(v_residual, 0.55, g4c.V_NOM, xtol=1e-13)
    t_exact = solve_t_given_v(v_exact)
    p_exact = dyn0 * (v_exact / g4c.V_NOM) ** 2 + c0 * math.exp(a * (t_exact - 273.15)) * (v_exact / g4c.V_NOM)
    ir_max_exact = (pdn["vdd_max_V"] + pdn["vss_max_V"]) * g4c.wf(t_exact - 273.15) * (p_exact / v_exact)

    temps = np.array([0.0, 200.0])
    leak_w = np.array([[c0 * math.exp(a * t) for t in temps]])
    case = c7c.SingleDieCase(np.array([[r_kw]]), np.array([dyn0]), leak_w, temps, t_amb, 1.0,
                             _picard_classify, _ExpLeak)
    rec = c7c.coupled_loop(case, pdn, arm=1.0, tol_t=1e-10, tol_v=1e-10, k_max=30)
    assert rec["status"] == "converged"
    assert rec["single_pass"]["V"] == g4c.V_NOM
    assert rec["final"]["mean_T_K"] == pytest.approx(t_exact, abs=1e-9)
    assert rec["final"]["V_next"] == pytest.approx(v_exact, abs=1e-9)
    assert rec["final"]["ir"]["max_V"] == pytest.approx(ir_max_exact, abs=1e-9)

    chk = c7c.check_coupled_1tile(_picard_classify, _ExpLeak)
    assert chk["ok"]
    assert chk["T_K"] == pytest.approx(t_exact, abs=1e-9)
    assert chk["V"] == pytest.approx(v_exact, abs=1e-9)


def test_runaway_and_supply_collapse_stop_without_looping():
    """Thermal runaway and supply collapse both report explicit failure states immediately."""
    r_kw, dyn0, c0, a, t_amb = 40.0, 0.5, 1e-3, 0.05, 300.0
    temps = np.array([0.0, 200.0])
    leak_w = np.array([[c0 * math.exp(a * t) for t in temps]])
    pdn = {"j_ref_a_per_mm2": 1.0, "vdd_avg_V": 0.01, "vss_avg_V": 0.01, "vdd_max_V": 0.02, "vss_max_V": 0.02}
    calls = {"n": 0}

    def counted(R, dyn, leak, amb, **kw):
        calls["n"] += 1
        return _picard_classify(R, dyn, leak, amb, **kw)

    case = c7c.SingleDieCase(np.array([[r_kw]]), np.array([dyn0]), leak_w, temps, t_amb, 1.0, counted, _ExpLeak)
    # (a) Thermal runaway at huge leakage scale stops on k=0
    rec_ra = c7c.coupled_loop(case, pdn, scale=100.0, k_max=10)
    assert rec_ra["status"] == "thermal_runaway"
    assert rec_ra["iterations"] == 0
    assert rec_ra["final"] is None
    assert calls["n"] == 1

    # (b) Supply collapse below V_FLOOR (0.5 V) stops on k=0 with diverged_v
    rec_dv = c7c.coupled_loop(case, pdn, scale=1.0, arm=20.0, k_max=10)
    assert rec_dv["status"] == "diverged_v"
    assert rec_dv["iterations"] == 1
    assert rec_dv["final"]["V_next"] < g4c.V_FLOOR


def test_coupled_critical_scale_thermal_and_supply_modes():
    """Bisection locates both thermal-runaway and supply-collapse coupled margins."""
    r_kw, dyn0, c0, a, t_amb = 40.0, 0.5, 1e-3, 0.05, 300.0
    temps = np.array([0.0, 200.0])
    leak_w = np.array([[c0 * math.exp(a * t) for t in temps]])
    case = c7c.SingleDieCase(np.array([[r_kw]]), np.array([dyn0]), leak_w, temps, t_amb, 1.0,
                             _picard_classify, _ExpLeak)

    # Analytic 1-tile thermal runaway boundary at V_nom
    tc = t_amb + r_kw * dyn0 + 1.0 / a
    s_exact = math.exp(-a * (tc - 273.15)) / (r_kw * a * c0)

    pdn_tiny = {"j_ref_a_per_mm2": 1.0, "vdd_avg_V": 1e-5, "vss_avg_V": 1e-5, "vdd_max_V": 2e-5, "vss_max_V": 2e-5}
    m_th = c7c.coupled_critical_scale(case, pdn_tiny, arm=1.0, lo=1e-2, hi=1e2, rtol=1e-4)
    assert "error" not in m_th
    assert m_th["failure_mode"] == "thermal_runaway"
    assert m_th["s_lo"] == pytest.approx(s_exact, rel=1e-3)

    # Heavy PDN resistance causes V < V_FLOOR before thermal runaway -> smaller coupled s_crit
    pdn_heavy = {"j_ref_a_per_mm2": 1.0, "vdd_avg_V": 0.08, "vss_avg_V": 0.08, "vdd_max_V": 0.10, "vss_max_V": 0.10}
    m_dv = c7c.coupled_critical_scale(case, pdn_heavy, arm=1.0, lo=1e-2, hi=1e2, rtol=1e-4)
    assert "error" not in m_dv
    assert m_dv["failure_mode"] == "diverged_v"
    assert m_dv["s_lo"] < m_th["s_lo"]

    # Thermal-bracket reuse matches full bisection in both modes (and uses 1 probe when thermal-limited)
    br = (m_th["s_lo"], m_th["s_hi"])
    m_th_fast = c7c.coupled_critical_scale(case, pdn_tiny, arm=1.0, lo=1e-2, hi=1e2, rtol=1e-4, thermal_bracket=br)
    assert m_th_fast["probes"] == 1
    assert m_th_fast["s_lo"] == pytest.approx(m_th["s_lo"], rel=1e-6)
    m_dv_fast = c7c.coupled_critical_scale(case, pdn_heavy, arm=1.0, lo=1e-2, hi=1e2, rtol=1e-4, thermal_bracket=br)
    assert m_dv_fast["failure_mode"] == "diverged_v"
    assert m_dv_fast["s_lo"] == pytest.approx(m_dv["s_lo"], rel=2e-4)

    # Bad bracket reports an error instead of hanging
    bad = c7c.coupled_critical_scale(case, pdn_tiny, lo=1e-4, hi=1e-2)
    assert "error" in bad


def test_d4_reconstruct_exact_on_isotropic_laplacian_and_arbitrary_power():
    """D4 wedge reconstruction reproduces the full operator and arbitrary asymmetric P @ R exactly."""
    g = 6
    n = g * g
    A = np.zeros((n, n), dtype=float)
    for r in range(g):
        for c in range(g):
            idx = r * g + c
            A[idx, idx] = 0.5  # sink conductance
            for dr, dc in ((-1, 0), (1, 0), (0, -1), (0, 1)):
                nr, nc = r + dr, c + dc
                if 0 <= nr < g and 0 <= nc < g:
                    A[idx, idx] += 1.0
                    A[idx, nr * g + nc] = -1.0
    R_exact = np.linalg.inv(A)
    wedge, _ = c7c.d4_orbits(g)
    assert len(wedge) == (g // 2) * (g // 2 + 1) // 2
    fields = {rc0: R_exact[:, rc0[0] * g + rc0[1]].reshape(g, g) for rc0 in wedge}
    R_d4 = c7c.d4_reconstruct(fields, g)
    assert np.allclose(R_d4, R_exact, atol=1e-13)
    assert c7c.d4_symmetry_error(R_exact, g) < 1e-13

    # Arbitrary non-D4-symmetric power map still gives exact temperatures via R_d4 @ P_asym
    rng = np.random.default_rng(7)
    p_asym = rng.uniform(0.0, 2.0, size=n)
    assert np.allclose(R_d4 @ p_asym, R_exact @ p_asym, atol=1e-13)

    # Symmetry error catches a broken operator loudly
    R_bad = R_exact.copy()
    R_bad[0, 5] += 0.25
    assert c7c.d4_symmetry_error(R_bad, g) == pytest.approx(0.25)


def test_dyn_tiles_preserves_c6_hotspot_geometry():
    """grid=32 matches c6.dyn_tiles identically; grid=16 preserves exact 125 um square and 0.5 W total."""
    for wl in c6.WORKLOADS:
        assert np.allclose(c7c.dyn_tiles(wl, grid=32), c6.dyn_tiles(wl, grid=32), atol=1e-15)
        d16 = c7c.dyn_tiles(wl, grid=16)
        assert d16.sum() == pytest.approx(0.5, rel=1e-12)
    h16 = c7c.dyn_tiles("hotspot", grid=16).reshape(16, 16)
    assert h16[7:9, 7:9].min() == pytest.approx(h16[0, 0] * c6.HOT_X)
    assert (h16 > h16[0, 0] * 1.1).sum() == 4  # 2 x 2 = 4 tiles = 125 x 125 um


def test_spice_pdn_and_verify_roundtrip(tmp_path):
    """eval_pdn_base + coupled_loop + spice_verify agree to < 1e-12 V and detect spatial rho(T) shift."""
    sp_dir = tmp_path / "sp"
    sp_dir.mkdir()
    # 2-segment ladder: source at x=0, loads at x=500 and x=1000 (two ITermNodes per net)
    vdd_sp = (
        "R0 Node_BSM2_0_0 Node_BSM2_500_0 R=10\n"
        "R1 Node_BSM2_500_0 Node_BSM2_1000_0 R=10\n"
        "R2 Node_BSM2_500_0 ITermNode_BPR_500_0 R=1\n"
        "R3 Node_BSM2_1000_0 ITermNode_BPR_1000_0 R=1\n"
        "I0 ITermNode_BPR_500_0 0 DC 1e-3\n"
        "I1 ITermNode_BPR_1000_0 0 DC 1e-3\n"
        "V0 Node_BSM2_0_0 0 DC 0.7\n"
    )
    vss_sp = vdd_sp.replace("DC 0.7", "DC 0.0")
    (sp_dir / "pg_VDD.sp").write_text(vdd_sp, encoding="utf-8")
    (sp_dir / "pg_VSS.sp").write_text(vss_sp, encoding="utf-8")

    pdn = c7c.eval_pdn_base(sp_dir, area_mm2=0.002)
    # Exact ladder drops: node 500 = 10*(2mA) + 1*(1mA) = 21 mV; node 1000 = 20 + 10*(1mA) + 1*(1mA) = 31 mV
    assert pdn["vdd_max_V"] == pytest.approx(0.031, abs=1e-12)
    assert pdn["vdd_avg_V"] == pytest.approx(0.026, abs=1e-12)
    assert pdn["j_ref_a_per_mm2"] == pytest.approx(1.0, abs=1e-12)

    pdn["sp_dir"] = "sp"
    # Hotter left side (x=0..500, where trunk R0 carries 2 mA = 20/31 of drop) -> spatial > uniform
    t_field = np.array([[360.0, 310.0], [360.0, 310.0]])
    t_mean_c = float(t_field.mean()) - 273.15
    ir = c7c.ir_at_state(pdn, t_mean_c, 0.7, 0.7, 1.0, arm=1.0)
    key_str = "|".join(map(str, c7c.VERIFY_CASE))
    doc = {
        "grid": 2, "complete": True, "pdns": {c7c.VERIFY_CASE[5]: pdn}, "stacks": {}, "checks": {},
        "cases": [{
            "stack": c7c.VERIFY_CASE[0], "solver": c7c.VERIFY_CASE[1], "workload": c7c.VERIFY_CASE[2],
            "vt": c7c.VERIFY_CASE[3], "ambient_K": c7c.VERIFY_CASE[4], "pdn": c7c.VERIFY_CASE[5],
            "arm": c7c.VERIFY_CASE[6], "status": "converged",
            "final": {"mean_T_K": float(t_field.mean()), "peak_T_K": float(t_field.max()), "V_next": 0.7 - ir["avg_V"],
                      "ir": ir},
        }],
        "fields": {key_str: {"T_K": t_field.ravel().tolist()}},
    }
    jpath = tmp_path / "c7c.json"
    jpath.write_text(json.dumps(doc), encoding="utf-8")
    out = c7c.spice_verify(jpath, root=tmp_path)
    for net in ("VDD", "VSS"):
        assert out["nets"][net]["uniform_avg_diff_V"] < 1e-12
        assert out["nets"][net]["uniform_max_diff_V"] < 1e-12
        assert out["nets"][net]["spatial_over_uniform"] > 1.0


def test_real_opentsense_pkg_one_tile_integration(tmp_path):
    """Unpack c6 v3's archived opentsense_pkg.tgz and verify c7c against real runaway.classify & LeakModel."""
    if not PKG_TGZ.is_file():
        pytest.skip("opentsense_pkg.tgz not present")
    with tarfile.open(PKG_TGZ, "r:gz") as tf:
        tf.extractall(tmp_path)
    sys.path.insert(0, str(tmp_path))
    try:
        from opentsense.thermal import electrothermal as et
        from opentsense.thermal import runaway
        chk = c7c.check_coupled_1tile(runaway.classify, et.LeakModel)
        assert chk["ok"]
        assert abs(c6.check_d(et, runaway)) <= c6.D_TOL
    finally:
        sys.path.remove(str(tmp_path))


def test_summary_md_marks_incomplete_and_computes_solver_gaps():
    """summary_md flags missing complete marker and solver_gaps reports exact PACT vs 3D-ICE spread."""
    def mk(st, sv, pk, ir, sc):
        return {
            "stack": st, "solver": sv, "workload": "uniform", "vt": "svt", "ambient_K": 300.0,
            "pdn": "area_L50_p20", "pdn_kind": "matrix_a5_backside", "arm": 1.0, "status": "converged",
            "final": {"peak_T_K": 300.0 + pk, "ir": {"max_V": ir}},
            "s_crit_thermal": sc, "s_crit_from_nominal": sc, "s_crit_from_nominal_mode": "thermal_runaway",
        }
    cases = [
        mk("fs_kbeol1.2", "pact", 10.0, 0.001, 100.0),
        mk("fs_kbeol1.2", "ice", 10.1, 0.00102, 99.0),
        mk("bs_kbeol1.2_tc50_kbs71", "pact", 15.0, 0.0012, 70.0),
        mk("bs_kbeol1.2_tc50_kbs71", "ice", 15.15, 0.00122, 69.3),
    ]
    gaps = c7c.solver_gaps(cases)
    assert gaps["peak_rise"] == pytest.approx(0.1 / 10.1)
    assert gaps["worst_ir"] == pytest.approx(0.00002 / 0.00102)
    assert gaps["s_crit_from_nominal"] == pytest.approx(1.0 / 100.0)
    md = c7c.summary_md({"stacks": {}, "cases": cases, "checks": {"d_1tile_thermal_rel": 0.0, "coupled_1tile": {}}})
    assert "Incomplete run" in md
    assert "1.200" in md  # BS/FS worst IR ratio 0.0012 / 0.0010


def test_s_crit_from_nominal_stops_at_nominal_fold_with_lower_v_branch(monkeypatch):
    """Item 1: s_crit_from_nominal stops at the V_nom thermal fold (~17.67) even though a lower-V
    stable coupled fixed point exists at s=20.24 (~0.66 V, ~333 K)."""
    r_kw, dyn0, c0, a, t_amb = 40.0, 0.5, 1e-3, 0.05, 300.0
    temps = np.array([0.0, 200.0])
    leak_w = np.array([[c0 * math.exp(a * t) for t in temps]])
    pdn = {"j_ref_a_per_mm2": 1.0, "vdd_avg_V": 0.014085, "vss_avg_V": 0.014085,
           "vdd_max_V": 0.02, "vss_max_V": 0.02}  # base avg drop = 28.17 mV
    case = c7c.SingleDieCase(np.array([[r_kw]]), np.array([dyn0]), leak_w, temps, t_amb, 1.0,
                             _picard_classify, _ExpLeak)

    # Confirm a genuine lower-V coupled fixed point exists at s=20.24 near V~0.66 V, T~333 K
    s_beyond = 20.24
    def t_of_v(v):
        tc_fold = t_amb + r_kw * dyn0 * (v / g4c.V_NOM) ** 2 + 1.0 / a
        def f(t):
            p = dyn0 * (v / g4c.V_NOM) ** 2 + s_beyond * c0 * math.exp(a * (t - 273.15)) * (v / g4c.V_NOM)
            return t_amb + r_kw * p - t
        return brentq(f, t_amb, tc_fold, xtol=1e-12)
    def v_res(v):
        t = t_of_v(v)
        p = dyn0 * (v / g4c.V_NOM) ** 2 + s_beyond * c0 * math.exp(a * (t - 273.15)) * (v / g4c.V_NOM)
        return g4c.V_NOM - 0.02817 * g4c.wf(t - 273.15) * (p / v) - v
    v_low = brentq(v_res, 0.60, 0.665, xtol=1e-12)
    t_low = t_of_v(v_low)
    assert 0.65 < v_low < 0.67
    assert 330.0 < t_low < 336.0

    # From V_0 = V_nom (G4c convention), s=20.24 hits thermal_runaway at k=0 and s_crit stops near 17.67
    rec = c7c.coupled_loop(case, pdn, scale=s_beyond, arm=1.0)
    assert rec["status"] == "thermal_runaway"
    m = c7c.coupled_critical_scale(case, pdn, arm=1.0, lo=1e-2, hi=1e2, rtol=1e-4)
    assert m["failure_mode"] == "thermal_runaway"
    assert m["s_lo"] == pytest.approx(17.67, rel=2e-3)

    # Row keys and summary name it explicitly as s_crit_from_nominal and note the lower-V branch caveat
    fake_runaway = type("R", (), {
        "classify": staticmethod(_picard_classify),
        "critical_scale": staticmethod(lambda *a, **kw: (17.67, 17.671, 10)),
    })()
    fake_et = type("E", (), {"LeakModel": _ExpLeak})()
    leak = {vt: {"temps_c": [0.0, 200.0], "w_mm2": [1e-3, 1e-3 * math.exp(10.0)]} for vt in c6.VTS}
    pdns = {"area_L50_p20": {**pdn, "kind": "matrix_a5_backside"},
            "ring_L50": {**pdn, "kind": "matrix_a5_backside"},
            "ring_L50_hotspot": {**pdn, "kind": "matrix_a5_backside"}}
    monkeypatch.setattr(c7c, "dyn_tiles", lambda wl, grid=2: np.full(grid * grid, 0.5 / (grid * grid)))
    cases, _ = c7c.run_stack_solver("fs_kbeol1.2", "pact", np.eye(4) * 40.0, leak, pdns, 2,
                                    fake_et, fake_runaway, ambients=(300.0,), arms=(1.0,))
    assert "s_crit_from_nominal" in cases[0]
    assert "s_crit_coupled" not in cases[0]
    md = c7c.summary_md({"complete": True, "stacks": {}, "cases": cases,
                         "checks": {"d_1tile_thermal_rel": 0.0, "coupled_1tile": {}}})
    assert "s_crit_from_nominal" in md
    assert "lower-V" in md or "lower-`V`" in md


def test_failed_planned_solver_is_incomplete_exits_nonzero_and_listed_in_summary(tmp_path, monkeypatch):
    """Item 2: a failed planned solver leaves complete=False, exits nonzero, keeps partial JSON, and appears in summary."""
    if not PKG_TGZ.is_file():
        pytest.skip("opentsense_pkg.tgz not present")
    pkg_dir = tmp_path / "pkg"
    with tarfile.open(PKG_TGZ, "r:gz") as tf:
        tf.extractall(pkg_dir)
    sys.path.insert(0, str(pkg_dir))
    try:
        import types
        leak = {vt: {"temps_c": [25.0, 125.0], "w_mm2": [1e-3, 1e-2]} for vt in c6.VTS}
        pdn = {"j_ref_a_per_mm2": 1.0, "vdd_avg_V": 1e-4, "vss_avg_V": 1e-4,
               "vdd_max_V": 2e-4, "vss_max_V": 2e-4, "kind": "matrix_a5_backside"}
        pdns = {"area_L50_p20": pdn, "ring_L50": pdn, "ring_L50_hotspot": pdn}
        leak_p, pdn_p = tmp_path / "leak.json", tmp_path / "pdn.json"
        leak_p.write_text(json.dumps(leak), encoding="utf-8")
        pdn_p.write_text(json.dumps(pdns), encoding="utf-8")
        monkeypatch.setattr(c6, "operator", lambda *a, **kw: np.eye(4) * 20.0)
        monkeypatch.setattr(c7c, "build_ice_operator", lambda *a, **kw: (_ for _ in ()).throw(RuntimeError("3D-ICE boom")))
        monkeypatch.setattr(c7c, "AMBIENTS_K", (300.0,))
        monkeypatch.setattr(c7c, "ARMS", (1.0,))
        monkeypatch.setattr(c7c, "DIRECT_CHECK_STACKS", ())
        monkeypatch.setattr(c7c, "dyn_tiles", lambda wl, grid=2: np.full(grid * grid, 0.5 / (grid * grid)))
        # Stub model.load so no external YAML/package dependencies break on grid=2
        import opentsense.stack.model as sm
        monkeypatch.setattr(sm, "load", lambda p: types.SimpleNamespace(ambient_K=300.0))
        out_dir = tmp_path / "out"
        with pytest.raises(SystemExit, match="failed"):
            c7c.run_container(str(leak_p), str(pdn_p), str(tmp_path / "work"), str(out_dir),
                              grid=2, stack_names=("fs_kbeol0.6",))
        doc = json.loads((out_dir / "c7c.json").read_text(encoding="utf-8"))
        assert doc["complete"] is False
        assert doc["cases"]  # surviving PACT cases preserved in partial JSON
        assert c7c.failed_planned_solvers(doc) == [("fs_kbeol0.6", "ice", "RuntimeError: 3D-ICE boom")]
        md = c7c.summary_md(doc)
        assert "Incomplete run" in md
        assert "fs_kbeol0.6/ice: RuntimeError: 3D-ICE boom" in md
    finally:
        sys.path.remove(str(pkg_dir))


def test_non_converged_row_excluded_from_summary_metrics_and_ratios():
    """Item 3: diverged_v rows keep their iterate in JSON, but summary omits their T/IR and BS/FS IR ratio."""
    cases = [
        {"stack": "fs_kbeol1.2", "solver": "pact", "workload": "uniform", "vt": "svt", "ambient_K": 300.0,
         "pdn": "area_L50_p20", "pdn_kind": "matrix_a5_backside", "arm": 1.0, "status": "converged",
         "final": {"peak_T_K": 310.0, "ir": {"max_V": 0.001}},
         "s_crit_thermal": 100.0, "s_crit_from_nominal": 100.0, "s_crit_from_nominal_mode": "thermal_runaway"},
        {"stack": "bs_kbeol1.2_tc50_kbs71", "solver": "pact", "workload": "uniform", "vt": "svt", "ambient_K": 300.0,
         "pdn": "area_L50_p20", "pdn_kind": "matrix_a5_backside", "arm": 1.0, "status": "diverged_v",
         "final": {"peak_T_K": 345.67, "ir": {"max_V": 0.25}},
         "s_crit_thermal": 50.0, "s_crit_from_nominal": 0.5, "s_crit_from_nominal_mode": "diverged_v"},
    ]
    md = c7c.summary_md({"complete": True, "stacks": {}, "cases": cases,
                         "checks": {"d_1tile_thermal_rel": 0.0, "coupled_1tile": {}}})
    bs_line = next(ln for ln in md.splitlines() if "bs_kbeol1.2_tc50_kbs71" in ln)
    assert "345.67" not in bs_line
    assert "250.000" not in bs_line
    # Columns: ... | Status | Peak T | Worst IR | s_crit (th) | s_crit (from V_nom) | Mode | BS/FS IR | BS/FS s_crit |
    cols = [x.strip() for x in bs_line.strip("|").split("|")]
    assert cols[6] == "diverged_v"
    assert cols[7] == "-"
    assert cols[8] == "-"
    assert cols[12] == "-"  # BS/FS IR must not be computed from non-converged iterate


def test_c4_fs_ref_excluded_from_main_table_and_headline_gaps():
    """Item 4: c4_fs_ref is excluded from headline solver_gaps and main FS-vs-BS table, shown under reference heading."""
    def mk(st, sv, pdn, kind, pk, ir, sc):
        return {
            "stack": st, "solver": sv, "workload": "uniform", "vt": "svt", "ambient_K": 300.0,
            "pdn": pdn, "pdn_kind": kind, "arm": 1.0, "status": "converged",
            "final": {"peak_T_K": 300.0 + pk, "ir": {"max_V": ir}},
            "s_crit_thermal": sc, "s_crit_from_nominal": sc, "s_crit_from_nominal_mode": "thermal_runaway",
        }
    cases = [
        mk("fs_kbeol1.2", "pact", "area_L50_p20", "matrix_a5_backside", 10.0, 0.001, 100.0),
        mk("fs_kbeol1.2", "ice", "area_L50_p20", "matrix_a5_backside", 10.1, 0.00101, 99.0),
        mk("fs_kbeol1.2", "pact", "c4_fs_ref", "asap7_frontside_reference", 10.0, 0.002, 100.0),
        mk("fs_kbeol1.2", "ice", "c4_fs_ref", "asap7_frontside_reference", 20.0, 0.004, 50.0),
    ]
    gaps = c7c.solver_gaps(cases)
    assert gaps["peak_rise"] == pytest.approx(0.1 / 10.1)
    assert gaps["s_crit_from_nominal"] == pytest.approx(1.0 / 100.0)

    md = c7c.summary_md({"complete": True, "stacks": {}, "cases": cases,
                         "checks": {"d_1tile_thermal_rel": 0.0, "coupled_1tile": {}}})
    main_sec, ref_sec = md.split("## Cross-PDK frontside PDN reference")
    assert "c4_fs_ref" not in main_sec
    assert "c4_fs_ref" in ref_sec


def test_run_c7c_sh_atomic_mkdir_and_host_input_manifest():
    """Items 5 & 6: run_c7c.sh reserves $OUT atomically with plain mkdir and hashes geom_*.tsv + c7b_def.py before/after."""
    txt = (HERE / "run_c7c.sh").read_text(encoding="utf-8")
    assert 'mkdir -p runs' in txt
    assert 'mkdir "$OUT"' in txt
    assert "c7b_def.py" in txt
    assert "../c5/gen/area_L50_p20/geom_VDD.tsv" in txt
    assert "../c5/gen/area_L50_p20/geom_VSS.tsv" in txt
    # Host manifest captured before `c7c.py pdn` and re-verified after
    i_before = txt.index("host_inputs.sha256")
    i_pdn = txt.index("c7c.py pdn")
    i_cmp = txt.index('cmp -s - "$OUT/host_inputs.sha256"')
    assert i_before < i_pdn < i_cmp


def test_flat_stage_directory_import(tmp_path):
    """Container layout check: c7c imports cleanly from a single flat directory containing only staged .py files."""
    import shutil
    import subprocess
    stage = tmp_path / "stage"
    stage.mkdir()
    for src in (HERE / "c7c.py", HERE / "c7a.py", HERE.parent / "c6" / "c6.py",
                HERE.parent.parent / "gates" / "g4c" / "coupled.py"):
        shutil.copy2(src, stage / src.name)
    # Also ensure no `.parents[1]` indexing remains anywhere in c7c.py (fails at /stage/c7c.py)
    assert ".parents[" not in (stage / "c7c.py").read_text(encoding="utf-8")
    r = subprocess.run([sys.executable, "-I", "-c",
                        f"import sys; sys.path.insert(0, {str(stage)!r}); import c7c; assert c7c.GRID == 16"],
                       cwd=str(stage), capture_output=True, text=True, check=False)
    assert r.returncode == 0, r.stderr

