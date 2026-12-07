"""Host checks for scale_screen.py (no solver):  PYTHONPATH=gates/g5/runs/otsnap python -m pytest gates/g6/dry"""
import numpy as np
import pytest

import scale_screen as ss


def test_scaled_stack_has_a_5_mm_die_and_unchanged_layers():
    from opentsense.stack import model
    st, g2 = ss.scaled(), model.load(ss.pc.STACK)
    assert st.size_um == pytest.approx((15000.0, 15000.0))
    assert [x.thickness_um for x in st.layers] == [x.thickness_um for x in g2.layers]
    rects = [r.rect_um for layer in st.layers for r in layer.regions]
    assert rects and all(r == pytest.approx((5000.0,) * 4) for r in rects)


def test_htc_spreads_the_cooler_over_the_lid():
    side_um = 15000.0
    assert ss.htc(3.0, side_um) * (side_um * 1e-6) ** 2 * 3.0 == pytest.approx(1.0)


def test_power_is_10_W_on_the_die_cells_only():
    st = ss.scaled()
    p = ss.power(st)
    n = st.grid[0] // 3
    assert sum(m.sum() for m in p.values()) == pytest.approx(10.0)
    for m in p.values():
        outside = m.copy()
        outside[n:2 * n, n:2 * n] = 0
        assert not outside.any()


def test_maps_keep_the_total_conductance_and_stay_positive():
    m = ss.maps(32, 48)   # (ny, nx): rows first, as patch_check's factor files
    for name, f in m.items():
        assert f.shape == (32, 48) and f.mean() == pytest.approx(1.0) and f.min() > 0, name
    assert m["centre"][16, 24] > m["centre"][0, 0]
    t = m["tilt"]   # exp(0.8 x' - 0.6 y'): highest at the right and at row 0 (the lower edge)
    assert t[:, -1].mean() > t[:, 0].mean() and t[0].mean() > t[-1].mean()


def grids(key=None, delta=0.0, off_die=None):
    """48 x 48 fields at a 100 K die rise everywhere; one key changed by delta K inside its die window."""
    r = {}
    for rc in ss.COOLER_R:
        for c in ("plain", *ss.MAPS):
            for s in ss.pc.SOLVERS:
                for d in ss.g4.DIES:
                    T = np.full((48, 48), 300.0)
                    T[16:32, 16:32] = 400.0
                    r[f"r{rc:g}_{c}/{s}/{d}"] = T
    if key:
        r[key] = r[key].copy()
        r[key][20, 20] += delta
        if off_die is not None:
            r[key][0, 0] = off_die
    return r


def test_summarise_flags_void_only_within_the_line():
    key = "r3_tilt/pact/upper"   # the second R_c, the second map, one solver, the upper die
    assert ss.summarise(grids(key, 4.0), 300.0)["predicted_void"]        # +4%
    out = ss.summarise(grids(key, 6.0), 300.0)
    assert not out["predicted_void"] and out["max_abs_rel"] == pytest.approx(0.06)
    assert out["cases"]["r3/pact"]["tilt_rel"] == pytest.approx(0.06)


def test_summarise_reads_the_die_window_and_refuses_bad_solves():
    # a hotter cell outside the die must not change the verdict
    assert ss.summarise(grids("r1_centre/ice/bottom", 0.0, off_die=900.0), 300.0)["max_abs_rel"] == 0.0
    with pytest.raises(ValueError, match="non-finite"):
        ss.summarise(grids("r1_tilt/hotspot/bottom", np.nan), 300.0)
    with pytest.raises(ValueError, match="not positive"):
        ss.summarise(grids(), 400.0)   # ambient at the die temperature: a zero uniform rise
