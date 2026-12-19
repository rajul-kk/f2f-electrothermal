"""Tests for C7f factor resampling, orientation, full-vs-D4 3D-ICE operator, and summarizer.

Run: PYTHONPATH=gates/c7:dry/c6:dry/c7 python -B -m pytest dry/c7/test_c7f.py
"""
import json
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

import c7c
import c7f
import summarize_c7d

REPO = Path(__file__).resolve().parents[2]
G6_H_EFF = REPO / "gates" / "g6" / "runs" / "coarse_v3" / "h_eff_n16.npy"


def _screened_poisson_solver(grid, top_htc):
    """Exact 2D discrete thermal kernel (L + diag(top_htc))^-1 on a grid x grid die with ambient 300 K."""
    n = grid * grid
    A = np.zeros((n, n), dtype=float)
    h = np.asarray(top_htc, dtype=float)
    for r in range(grid):
        for c in range(grid):
            i = r * grid + c
            A[i, i] = h[r, c]
            for dr, dc in ((-1, 0), (1, 0), (0, -1), (0, 1)):
                nr, nc = r + dr, c + dc
                if 0 <= nr < grid and 0 <= nc < grid:
                    A[i, i] += 1.0
                    A[i, nr * grid + nc] -= 1.0
    A_inv = np.linalg.inv(A)
    calls = []

    def fake_run_3dice(stack, power, wd):
        calls.append(wd)
        P = power["die"].ravel()
        return {"die": stack.ambient_K + (A_inv @ P).reshape(grid, grid)}

    return fake_run_3dice, A_inv, calls


def test_resample_factor_keeps_mean_one_and_orientation():
    # Asymmetric ramp: increasing along +x (col) and +y (row 0 = lower edge)
    y = np.linspace(1.0, 3.0, 16)[:, None]
    x = np.linspace(2.0, 8.0, 16)[None, :]
    h_map = y * x

    for shape in ((16, 16), (32, 32), (8, 8), (12, 20), (16, 24)):
        f = c7f.resample_factor(h_map, shape)
        assert f.shape == shape
        assert np.all(np.isfinite(f) & (f > 0))
        assert f.mean() == pytest.approx(1.0, rel=1e-14, abs=1e-14)
        # Orientation preserved: row 0 stays lower (smaller), col 0 stays left (smaller)
        assert np.all(np.diff(f.mean(axis=1)) >= -1e-15) and f[-1, :].mean() > f[0, :].mean()
        assert np.all(np.diff(f.mean(axis=0)) >= -1e-15) and f[:, -1].mean() > f[:, 0].mean()
        assert f[0, 0] < f[0, -1] < f[-1, -1]
        assert f[0, 0] < f[-1, 0] < f[-1, -1]

    # Exact identity at (16, 16), exact np.repeat at (32, 32), exact 2x2 block average at (8, 8)
    base = h_map / h_map.mean()
    assert np.array_equal(c7f.resample_factor(h_map, (16, 16)), base)
    assert np.allclose(c7f.resample_factor(h_map, (32, 32)), np.repeat(np.repeat(base, 2, axis=0), 2, axis=1))
    assert np.allclose(c7f.resample_factor(h_map, (8, 8)), base.reshape(8, 2, 8, 2).mean(axis=(1, 3)))


def test_resample_factor_on_g6_map_and_post_gate(tmp_path):
    if G6_H_EFF.is_file():
        f16 = c7f.load_g6_factor(G6_H_EFF, (16, 16), check_post=True)
        assert f16.shape == (16, 16)
        assert f16.mean() == pytest.approx(1.0, rel=1e-14)
        assert f16.max() / f16.min() == pytest.approx(46.7725, rel=1e-3)
        # Flow along +x: upstream col 0 has higher cooling than downstream col -1
        assert f16[:, 0].mean() > f16[:, -1].mean()
        # Resampled to 48x48 matches compare_screen's 3x3 tiling
        f48 = c7f.load_g6_factor(G6_H_EFF, (48, 48), check_post=True)
        assert np.allclose(f48, np.repeat(np.repeat(f16, 3, axis=0), 3, axis=1))

    # Refuses missing or failed post.json when check_post=True
    npy = tmp_path / "h.npy"
    np.save(npy, np.ones((4, 4)) * 1000.0)
    with pytest.raises(ValueError, match="missing"):
        c7f.load_g6_factor(npy, (4, 4), check_post=True)
    (tmp_path / "post.json").write_text(json.dumps({"ok": False}), encoding="utf-8")
    with pytest.raises(ValueError, match="ok=False"):
        c7f.load_g6_factor(npy, (4, 4), check_post=True)
    (tmp_path / "post.json").write_text(json.dumps({"ok": True}), encoding="utf-8")
    assert np.allclose(c7f.load_g6_factor(npy, (4, 4), check_post=True), 1.0)


def test_resample_factor_rejects_bad_inputs():
    for bad in (
        np.ones(4),
        np.ones((2, 2, 2)),
        np.array([[1.0, 0.0], [1.0, 1.0]]),
        np.array([[1.0, -1.0], [1.0, 1.0]]),
        np.array([[1.0, np.nan], [1.0, 1.0]]),
        np.array([[1.0, np.inf], [1.0, 1.0]]),
    ):
        with pytest.raises(ValueError):
            c7f.resample_factor(bad, (4, 4))
    with pytest.raises(ValueError):
        c7f.resample_factor(np.ones((4, 4)), (0, 4))


def test_write_factor_files_format_and_lf(tmp_path):
    npy = tmp_path / "h_eff.npy"
    arr = np.arange(1.0, 17.0).reshape(4, 4)
    np.save(npy, arr)
    (tmp_path / "post.json").write_text(json.dumps({"ok": True}), encoding="utf-8")

    p_u, p_g, g6 = c7f.write_factor_files(npy, tmp_path / "out", grid=8)
    assert b"\r" not in p_u.read_bytes()
    assert b"\r" not in p_g.read_bytes()
    u_loaded = np.loadtxt(p_u, ndmin=2)
    g_loaded = np.loadtxt(p_g, ndmin=2)
    assert u_loaded.shape == (8, 8) and np.all(u_loaded == 1.0)
    assert g_loaded.shape == (8, 8) and np.allclose(g_loaded, g6) and g_loaded.mean() == pytest.approx(1.0)


def test_full_operator_equals_d4_on_uniform_factor_and_fixes_asymmetric(tmp_path):
    stack = SimpleNamespace(ambient_K=300.0)
    grid = 6

    # Uniform top HTC: full operator must equal D4 operator exactly
    solve_u, A_inv_u, calls_u = _screened_poisson_solver(grid, np.full((grid, grid), 2.0))
    r_d4 = c7c.build_ice_operator(stack, grid, str(tmp_path / "d4_u"), solve_u)
    n_d4 = len(calls_u)
    calls_u.clear()
    r_full = c7f.build_ice_operator_full(stack, grid, str(tmp_path / "full_u"), solve_u)
    assert n_d4 == (grid // 2) * (grid // 2 + 1) // 2
    assert len(calls_u) == grid * grid
    assert np.allclose(r_full, r_d4, atol=1e-14, rtol=1e-14)
    assert np.allclose(r_full, A_inv_u, atol=1e-12, rtol=1e-12)

    # Uneven top HTC (breaks D4): full operator matches exact kernel, D4 fails badly
    y, x = np.meshgrid(np.linspace(0.5, 2.0, grid), np.linspace(0.3, 4.0, grid), indexing="ij")
    htc_uneven = 2.0 * (x * y) / float((x * y).mean())
    solve_a, A_inv_a, _ = _screened_poisson_solver(grid, htc_uneven)
    r_full_a = c7f.build_ice_operator_full(stack, grid, str(tmp_path / "full_a"), solve_a)
    r_d4_a = c7c.build_ice_operator(stack, grid, str(tmp_path / "d4_a"), solve_a)
    assert np.allclose(r_full_a, A_inv_a, atol=1e-12, rtol=1e-12)
    assert np.abs(r_d4_a - A_inv_a).max() > 0.05


def test_ice_operator_dispatches_on_factor_env(tmp_path, monkeypatch):
    stack = SimpleNamespace(ambient_K=300.0)
    grid = 4
    solve_u, _, calls = _screened_poisson_solver(grid, np.full((grid, grid), 2.0))

    for v in c7f.VARS:
        monkeypatch.delenv(v, raising=False)
    c7f.ice_operator(stack, grid, str(tmp_path / "none"), solve_u)
    assert len(calls) == 3   # D4 wedge on grid=4

    # Empty string is dormant
    calls.clear()
    monkeypatch.setenv("TDICE_TOP_HTC_FACTOR", "")
    c7f.ice_operator(stack, grid, str(tmp_path / "empty"), solve_u)
    assert len(calls) == 3

    # Any factor var set triggers full n-solve operator
    calls.clear()
    monkeypatch.setenv("TDICE_TOP_HTC_FACTOR", "/out/factor.txt")
    c7f.ice_operator(stack, grid, str(tmp_path / "set"), solve_u)
    assert len(calls) == grid * grid

    # Monkeypatching c7c.build_ice_operator to ice_operator must not recurse when factor env is unset
    calls.clear()
    monkeypatch.delenv("TDICE_TOP_HTC_FACTOR", raising=False)
    monkeypatch.setattr(c7c, "build_ice_operator", c7f.ice_operator)
    c7c.build_ice_operator(stack, grid, str(tmp_path / "patched"), solve_u)
    assert len(calls) == 3


def test_parse_arm_spec():
    assert c7f.parse_arm_spec("control=stretch@0.5") == ("control", "stretch", "0.5")
    assert c7f.parse_arm_spec("g6_own=stretch@own") == ("g6_own", "stretch", "own")
    for bad in ("stretch@0.5", "=stretch@0.5", "a/b=stretch@0.5", "..=stretch@0.5", "arm=bad@0.5"):
        with pytest.raises(ValueError):
            c7f.parse_arm_spec(bad)


def _make_c7f_fixture(tmp_path):
    """Build a minimal complete valid C7f run + matching gated C7 and C7d own-density baseline."""
    bs, fs = "bs_kbeol1.2_tc50_kbs71", "fs_kbeol1.2"
    inputs = {
        "leak_sha256": "a" * 64, "pdn_sha256": "b" * 64, "c7c_ref_sha256": "c" * 64,
        "power_manifest_sha256": "d" * 64, "g3_files_sha256": "e" * 64,
        "g3_maps_sha256": {"md5sum/w000": "1" * 64}, "g3_receipts_sha256": {"md5sum/w000": "2" * 64},
    }

    def write_arm(
        parent, arm, ratio, *, verdict="DIAGNOSTIC_PASS", repro_ok=True, problems=(),
        s_bs=3.69, s_fs=4.77, repro_cases=None, pact_err=0.0049, write_check=True,
        windows=("md5sum/w000",), arm_inputs=None,
    ):
        d = parent / arm
        d.mkdir(parents=True, exist_ok=True)
        res = {
            "kind": "diagnostic",
            "verdict": verdict,
            "reproduction": {"ok": repro_ok, "max_rel_diff": 0.0 if repro_ok else 0.04},
            "problems": list(problems),
            "solver_gaps": {"s_crit_thermal": 0.001},
            "per_stack": {
                bs: {
                    "fs_stack": fs, "max": ratio, "min": ratio - 0.01,
                    "twin_substituted_cells": 0, "excluded_cells": 0, "total_cells": len(windows),
                }
            },
        }
        if repro_cases is None:
            repro_cases = [{
                "stack": fs, "solver": "pact", "vt": "ulvt", "ambient_K": 300.0,
                "s_crit_thermal": s_fs if repro_ok else s_fs * 0.96, "ref_s_crit_thermal": s_fs,
                "rel_diff": 0.0 if repro_ok else 0.04, "ok": repro_ok,
            }]
        c7 = {
            "grid": 16,
            "planned_stacks": [fs, bs],
            "planned_solvers": ["pact"],
            "windows": list(windows),
            "vts": ["ulvt"],
            "ambients_K": [300.0],
            "inputs": dict(inputs if arm_inputs is None else arm_inputs),
            "stacks": {
                fs: {"solvers": {"pact": {"d4_sym_max_abs_k": 0.0 if repro_ok else 0.036}}},
                bs: {"solvers": {"pact": {"d4_sym_max_abs_k": 0.0 if repro_ok else 0.035}}},
            },
            "cases": [
                {"stack": bs, "window": w, "vt": "ulvt", "ambient_K": 300.0, "solver": "pact", "s_crit_thermal": s_bs}
                for w in windows
            ] + [
                {"stack": fs, "window": w, "vt": "ulvt", "ambient_K": 300.0, "solver": "pact", "s_crit_thermal": s_fs}
                for w in windows
            ],
            "reproduction": {"stack": fs, "cases": repro_cases, "ok": repro_ok},
            "checks": {"d4_and_direct": {bs: {"off_wedge_max_abs_k": 0.0001, "g3_map_max_abs_k": 0.0002}}},
        }
        (d / "result.json").write_text(json.dumps(res), encoding="utf-8")
        (d / "c7.json").write_text(json.dumps(c7), encoding="utf-8")
        if write_check and arm != "control":
            chk = {"stacks": {
                fs: {"pact_off_wedge_max_abs_k": pact_err, "uniform_1w_pact_vs_ice_max_abs_k": 0.1, "uniform_1w_pact_vs_ice_corr": 0.9999},
                bs: {"pact_off_wedge_max_abs_k": pact_err, "uniform_1w_pact_vs_ice_max_abs_k": 0.1, "uniform_1w_pact_vs_ice_corr": 0.9999},
            }}
            (d / "c7f_check.json").write_text(json.dumps(chk), encoding="utf-8")
        return d

    run_dir = tmp_path / "c7f_run"
    run_dir.mkdir()
    write_arm(run_dir, "control", 0.774)
    write_arm(run_dir, "unit", 0.774)
    write_arm(
        run_dir, "g6_0.5", 0.777, verdict="INVALID", repro_ok=False,
        problems=["reproduction failed (tol 1e-09): fs_kbeol1.2/pact/ulvt/300.0: rel=4.0e-02",
                  "PACT D4 symmetry exceeded 0.0001 K: fs_kbeol1.2 (3.6e-02)"],
    )
    write_arm(
        run_dir, "g6_own", 0.503, verdict="INVALID", repro_ok=False, s_bs=0.302, s_fs=0.600,
        problems=["reproduction failed (tol 1e-09): fs_kbeol1.2/pact/ulvt/300.0: rel=4.0e-02",
                  "PACT D4 symmetry exceeded 0.0001 K: fs_kbeol1.2 (3.6e-02)"],
    )
    gated_dir = write_arm(tmp_path / "gated", "c7_gated", 0.774)
    own_dir = write_arm(tmp_path / "c7d", "stretch_own", 0.500, s_bs=0.335, s_fs=0.670, write_check=False)
    return run_dir, own_dir, gated_dir / "c7.json", write_arm


def test_summarize_c7f_own_baseline_match_and_refusal(tmp_path):
    run_dir, own_dir, gated_c7, write_arm = _make_c7f_fixture(tmp_path)
    out = summarize_c7d.summarize_c7f(run_dir, own_baseline=own_dir, gated_c7=gated_c7)
    # g6_0.5 compares against 0.5 W/mm2 control (+0.003); g6_own compares against c7d stretch_own (+0.003, not -0.271)
    assert "| `g6_0.5` | `bs_kbeol1.2_tc50_kbs71` | 0.777 | control | +0.003 |" in out
    assert "| `g6_own` | `bs_kbeol1.2_tc50_kbs71` | 0.503 | c7d stretch_own | +0.003 |" in out
    assert "-0.271" not in out

    # Mismatched windows or staged inputs in own_baseline must refuse the g6_own delta
    bad_own = write_arm(
        tmp_path / "c7d_bad", "stretch_own", 0.500, s_bs=0.335, s_fs=0.670,
        write_check=False, windows=("md5sum/w000", "md5sum/w001"),
    )
    out_bad = summarize_c7d.summarize_c7f(run_dir, own_baseline=bad_own, gated_c7=gated_c7)
    assert "| `g6_own` | `bs_kbeol1.2_tc50_kbs71` | 0.503 | c7d stretch_own | - |" in out_bad
    assert "REFUSED" in out_bad and "windows mismatch" in out_bad


def test_summarize_c7f_reproduction_structural_checks_not_hidden(tmp_path):
    run_dir, own_dir, gated_c7, write_arm = _make_c7f_fixture(tmp_path)
    fs = "fs_kbeol1.2"
    # Missing reproduction row, duplicate row, and non-finite margin must each invalidate g6_0.5
    bad_cases = [
        [],
        [
            {"stack": fs, "solver": "pact", "vt": "ulvt", "ambient_K": 300.0, "s_crit_thermal": 4.5, "ref_s_crit_thermal": 4.77},
            {"stack": fs, "solver": "pact", "vt": "ulvt", "ambient_K": 300.0, "s_crit_thermal": 4.5, "ref_s_crit_thermal": 4.77},
        ],
        [
            {"stack": fs, "solver": "pact", "vt": "ulvt", "ambient_K": 300.0, "s_crit_thermal": None, "ref_s_crit_thermal": 4.77},
        ],
    ]
    for cases in bad_cases:
        write_arm(
            run_dir, "g6_0.5", 0.777, verdict="INVALID", repro_ok=False, repro_cases=cases,
            problems=["reproduction failed (tol 1e-09): hidden failure"],
        )
        out = summarize_c7d.summarize_c7f(run_dir, own_baseline=own_dir, gated_c7=gated_c7)
        assert "| `g6_0.5` | `bs_kbeol1.2_tc50_kbs71` | 0.777 | control | - |" in out
        assert "INVALID (" in out


def test_summarize_c7f_parity_gates_block_publishing(tmp_path):
    run_dir, own_dir, gated_c7, write_arm = _make_c7f_fixture(tmp_path)
    # 1. unit != control blocks publishing of cooling deltas
    write_arm(run_dir, "unit", 0.774, s_bs=3.68)
    out = summarize_c7d.summarize_c7f(run_dir, own_baseline=own_dir, gated_c7=gated_c7)
    assert "| `g6_0.5` | `bs_kbeol1.2_tc50_kbs71` | 0.777 | control | - |" in out
    assert "| `g6_own` | `bs_kbeol1.2_tc50_kbs71` | 0.503 | c7d stretch_own | - |" in out
    assert "INVALID (parity gate failed)" in out

    # 2. Restore unit == control, break control == gated C7 -> still blocks publishing
    write_arm(run_dir, "unit", 0.774, s_bs=3.69)
    bad_gated = write_arm(tmp_path / "gated_bad", "c7_gated", 0.774, s_bs=3.65)
    out2 = summarize_c7d.summarize_c7f(run_dir, own_baseline=own_dir, gated_c7=bad_gated / "c7.json")
    assert "| `g6_0.5` | `bs_kbeol1.2_tc50_kbs71` | 0.777 | control | - |" in out2
    assert "control` vs gated C7" in out2 and "FAIL" in out2


def test_assembled_top_conductance_shift_reported(tmp_path):
    mean_u, shift_u = summarize_c7d.assembled_top_conductance_shift([1.0] * 16)
    assert mean_u == pytest.approx(1.0)
    assert shift_u == pytest.approx(0.0, abs=1e-15)

    if G6_H_EFF.is_file():
        f16 = c7f.load_g6_factor(G6_H_EFF, (16, 16), check_post=True)
        mean_g, shift_g = summarize_c7d.assembled_top_conductance_shift(f16.ravel())
        assert mean_g == pytest.approx(1.0, rel=1e-14)
        assert shift_g == pytest.approx(-0.007417, abs=1e-5)

        run_dir, own_dir, gated_c7, _ = _make_c7f_fixture(tmp_path)
        c7f.write_factor_txt(f16, run_dir / "factor_g6.txt")
        out = summarize_c7d.summarize_c7f(run_dir, own_baseline=own_dir, gated_c7=gated_c7)
        assert "fixed area-integrated HTC (mean factor = 1.000000)" in out
        assert "3D-ICE assembled top conductance shift = -0.74%" in out


def test_summarize_c7f_pact_direct_validity_check(tmp_path):
    run_dir, own_dir, gated_c7, write_arm = _make_c7f_fixture(tmp_path)
    # PACT direct error above half of PACT's 0.01 K output step (0.005 K) must invalidate g6_0.5
    write_arm(
        run_dir, "g6_0.5", 0.777, verdict="INVALID", repro_ok=False, pact_err=0.012,
        problems=["reproduction failed (tol 1e-09): rel=4.0e-02", "PACT D4 symmetry exceeded 0.0001 K: fs (3.6e-02)"],
    )
    out = summarize_c7d.summarize_c7f(run_dir, own_baseline=own_dir, gated_c7=gated_c7)
    assert "| `g6_0.5` | `bs_kbeol1.2_tc50_kbs71` | 0.777 | control | - |" in out
    assert "PACT direct off-wedge 0.0120 K >" in out

    # Missing c7f_check.json on unit also fails unit and blocks cooling deltas via parity gate
    (run_dir / "unit" / "c7f_check.json").unlink()
    out2 = summarize_c7d.summarize_c7f(run_dir, own_baseline=own_dir, gated_c7=gated_c7)
    assert "missing or unreadable c7f_check.json" in out2
    assert "| `g6_own` | `bs_kbeol1.2_tc50_kbs71` | 0.503 | c7d stretch_own | - |" in out2
