"""Tests for c7d/c7e map conversion, caching, and summary (run: PYTHONPATH=gates/c7:dry/c6:dry/c7 python -B -m pytest dry/c7/test_c7d.py)."""
import json
from types import SimpleNamespace

import numpy as np
import pytest

import c7d
import summarize_c7d


def _arrays(fine):
    z = np.zeros_like(fine)
    return {"bottom_internal_W": fine, "bottom_switching_W": z, "upper_internal_W": z, "upper_switching_W": z}


def test_overlap_rows_cover_each_coarse_tile():
    m = c7d.overlap_matrix(16, 32, 62.5, c7d.MAP_UM)
    assert np.allclose(m.sum(axis=1), 62.5)


def test_stretch_at_half_is_c7_input_exactly():
    rng = np.random.default_rng(1)
    fine = rng.random((32, 32)) * 1e-5
    assert np.array_equal(c7d.make_converter("stretch", "0.5")(_arrays(fine)), c7d.STRETCH(_arrays(fine)))


def test_own_density_and_tiling_flatten_a_hotspot():
    fine = np.full((32, 32), 1e-6)
    fine[0, 0] = 1e-3
    tile_mm2 = (1000.0 / 16 / 1000.0) ** 2
    own = fine.sum() / (c7d.MAP_UM / 1000.0) ** 2
    for pattern in ("stretch", "tile"):
        w = c7d.make_converter(pattern, "own")(_arrays(fine))
        assert w.mean() == pytest.approx(own * tile_mm2)
    tiled = c7d.make_converter("tile", "own")(_arrays(fine))
    stretched = c7d.make_converter("stretch", "own")(_arrays(fine))
    assert tiled.max() / tiled.mean() < 2 < 100 < stretched.max() / stretched.mean()


def test_uniform_and_cluster_properties():
    rng = np.random.default_rng(2)
    a1 = _arrays(rng.random((32, 32)) * 1e-5 + 1e-6)
    a2 = _arrays(rng.random((32, 32)) * 1e-4 + 1e-6)
    tile_mm2 = (1000.0 / 16 / 1000.0) ** 2

    u = c7d.make_converter("uniform", "2.0")(a1)
    assert np.allclose(u, 2.0 * tile_mm2)
    assert np.array_equal(u, c7d.make_converter("uniform", "2.0")(a2))

    for c in (2, 5, 10, 20):
        for f in (5, 15, 50):
            for d in (0.5, 2.0, 5.0):
                pat, dens = c7d.parse_config(f"cluster-c{c}-f{f}@{d}")
                w = c7d.make_converter(pat, dens)(a1)
                assert w.mean() == pytest.approx(d * tile_mm2)
                assert w.max() / w.min() == pytest.approx(c)
                area_frac = ((w - w.min()) / (w.max() - w.min())).mean()
                assert area_frac == pytest.approx(f / 100.0)
                assert w.max() / w.mean() == pytest.approx(c / (1.0 + (c - 1.0) * f / 100.0))
                g = w.reshape(16, 16)
                assert np.allclose(g, g.T)
                assert np.allclose(g, g[::-1])
                assert np.allclose(g, g[:, ::-1])
                assert np.array_equal(w, c7d.make_converter(pat, dens)(a2))


def test_bad_config_rejected():
    for bad in (
        "spread@1", "tile@", "tile@-1", "tile@inf", "stretch@1e309", "tile@nan",
        "uniform@", "uniform@0", "uniform@-1",
        "cluster@2", "cluster-c1-f15@2", "cluster-c21-f15@2",
        "cluster-c10-f4@2", "cluster-c10-f51@2", "cluster-c10@2", "cluster-c10-f15@0",
    ):
        with pytest.raises(ValueError):
            c7d.parse_config(bad)


def test_cache_op_reuses_operator_and_isolates_copies():
    calls = []

    def build(stack, grid, wd, extra):
        calls.append((stack.name, grid))
        return np.full((grid, grid), float(len(calls)))

    cached = c7d._cache_op(build)
    st = SimpleNamespace(name="bs_kbeol0.6_tc50_kbs71")
    r1 = cached(st, 4, "/w1", None)
    r1[0, 0] = -99.0
    r2 = cached(st, 4, "/w2", None)
    assert calls == [("bs_kbeol0.6_tc50_kbs71", 4)]
    assert np.all(r2 == 1.0)


def test_summarize_c7e_table_and_threshold(tmp_path):
    def write_res(dirname, stack_max):
        d = tmp_path / dirname
        d.mkdir()
        doc = {
            "kind": "diagnostic",
            "verdict": "DIAGNOSTIC_PASS",
            "reproduction": {"ok": True}, "problems": [], "max_excluded_fraction": 0.05,
            "per_stack": {
                st: {"fs_stack": "fs_" + st.split("_")[1], "max": val, "min": val,
                     "twin_substituted_cells": 0, "excluded_cells": 0, "total_cells": 12}
                for st, val in stack_max.items()
            },
        }
        (d / "result.json").write_text(json.dumps(doc), encoding="utf-8")

    s_bad, s_good = "bs_kbeol0.6_tc50_kbs71", "bs_kbeol3.0_tc50_kbs71"
    write_res("uniform_2", {s_bad: 0.400, s_good: 0.760})
    write_res("cluster-c2-f15_2.0", {s_bad: 0.370, s_good: 0.750})
    write_res("cluster-c5-f15_2.0", {s_bad: 0.330, s_good: 0.730})
    write_res("cluster-c10-f5_2.0", {s_bad: None, s_good: 0.700})

    out = summarize_c7d.summarize_c7e(tmp_path)
    assert "| `bs_kbeol0.6_tc50_kbs71` | 2 | 5 | 15 | 0.330 | 0.400 | -0.070 | 0 / 0 | DIAGNOSTIC_PASS |" in out
    assert "| `bs_kbeol0.6_tc50_kbs71` | 2 | 10 | 5 | - | 0.400 | - | 0 / 0 | DIAGNOSTIC_PASS |" in out
    assert "`bs_kbeol0.6_tc50_kbs71`, 2 W/mm^2: first observed, 10 of 12 configs without a comparison at c=5 " \
           "(f=15% (-0.070))" in out
    assert "`bs_kbeol3.0_tc50_kbs71`, 2 W/mm^2: first observed, 9 of 12 configs without a comparison at c=10 " \
           "(f=5% (-0.060))" in out
    assert "Overall: first at c=5, f=15%, 2 W/mm^2 on `bs_kbeol0.6_tc50_kbs71` (-0.070)" in out


def test_summarize_c7e_invalid_baseline_spelling_and_cutoff(tmp_path):
    def write_res(dirname, per_stack, problems=()):
        d = tmp_path / dirname
        d.mkdir()
        doc = {"kind": "diagnostic", "verdict": "INVALID" if problems else "DIAGNOSTIC_PASS",
               "reproduction": {"ok": True}, "problems": list(problems), "max_excluded_fraction": 0.05,
               "per_stack": {st: {"fs_stack": "fs_x", "max": val, "min": val, "twin_substituted_cells": 0,
                                  "excluded_cells": excl, "total_cells": 12} for st, (val, excl) in per_stack.items()}}
        (d / "result.json").write_text(json.dumps(doc), encoding="utf-8")

    bad, good = "bs_kbeol0.6_tc50_kbs71", "bs_kbeol3.0_tc50_kbs71"
    write_res("uniform_2e0", {bad: (0.40, 0)})            # another spelling of 2 still pairs with clusters at 2.0
    write_res("cluster-c2-f5_2.0", {bad: (0.45, 0)})      # exactly 0.05 after rounding: not over the cutoff
    # the run is INVALID because the bad stack lost 2 of its 12 cells; the good stack lost none and stays comparable
    write_res("uniform_5", {bad: (0.30, 2), good: (0.50, 0)}, ["excluded cells 2/24 (8.33%) exceeds 5%"])
    write_res("cluster-c2-f5_5", {bad: (0.10, 0), good: (0.40, 0)})
    write_res("cluster-c5-f5_5", {good: (0.30, 0)}, ["reproduction failed"])   # any other problem: no comparison
    out = summarize_c7d.summarize_c7e(tmp_path)
    assert "| 2 | 2 | 5 | 0.450 | 0.400 | +0.050 |" in out
    assert f"`{bad}`, 2 W/mm^2: none observed" in out
    assert f"| `{bad}` | 5 | 2 | 5 | 0.100 | 0.300 | - |" in out
    assert f"`{bad}`, 5 W/mm^2: no valid comparison" in out
    assert f"| `{good}` | 5 | 2 | 5 | 0.400 | 0.500 | -0.100 | 0 / 0 | DIAGNOSTIC_PASS |" in out
    assert f"| `{good}` | 5 | 1 | - | 0.500 | 0.500 | +0.000 | 0 / 0 | valid (this stack) |" in out
    assert f"| `{good}` | 5 | 5 | 5 | 0.300 | 0.500 | - | 0 / 0 | INVALID |" in out
