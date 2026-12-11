"""Tests for the G6 reference case writer (PYTHONPATH=<G4 stage pkg>)."""
import re
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import make_ref as mr  # noqa: E402

mc = mr.mc


def test_lateral_grid_carries_tile_and_fin_edges():
    xe, ye = mr.lateral_edges()
    assert (len(xe) - 1, len(ye) - 1) == (126, 70)
    tiles = mc.X_DIE_0 + mr.TILE_M * np.arange(17)
    fins = [e for pair in mc.fin_y_ranges() for e in pair]
    for e in tiles:
        assert np.isclose(xe, e, atol=1e-12).any() and np.isclose(ye, e - mc.X_DIE_0 + mc.Y_DIE_0, atol=1e-12).any()
    for e in fins:
        assert np.isclose(ye, e, atol=1e-12).any()
    assert np.diff(ye).min() == pytest.approx(0.0625e-3) and np.diff(xe).max() == pytest.approx(mc.DX_M)
    assert (xe[0], xe[-1], ye[0], ye[-1]) == (mc.X_DUCT_0, mc.X_DUCT_1, mc.Y_DUCT_0, mc.Y_DUCT_1)


def test_grading_sections_rebuild_the_edges():
    xe, _ = mr.lateral_edges()
    secs = [(float(a), int(b)) for a, b, _ in re.findall(r"\(([0-9.e-]+) (\d+) (1)\)", mr._grading(np.diff(xe)))]
    widths = np.concatenate([[a / n] * n for a, n in secs])
    assert sum(n for _, n in secs) == len(xe) - 1
    assert np.allclose(np.cumsum(widths), xe[1:] - xe[0], atol=1e-12)


def test_tile_sources_write_every_watt_once():
    dies, _, _, _ = mr.stack()
    zsrc = mr.source_z(dies, -dies["upper"][0])
    maps = mr.die_maps("v3-tt", "crc32/w000")
    assert sum(m.sum() for m in maps.values()) == pytest.approx(mc.POWER_W, rel=1e-12)
    for die, m in maps.items():
        topo, fvo = mr._tile_sources(die, m, zsrc[die])
        watts = [float(w) for w in re.findall(r"h \(([0-9.e-]+) 0\)", fvo)]
        assert len(watts) == np.count_nonzero(m) == topo.count("boxToCell")
        assert sum(watts) == pytest.approx(m.sum(), rel=1e-11)
    assert zsrc["upper"][0] == zsrc["bottom"][1] == -dies["upper"][0]


def test_tile_means_weight_by_volume():
    # two cells per tile in y with volumes 1 and 3: the mean is (1 a + 3 b) / 4
    xs = mc.X_DIE_0 + mr.TILE_M * (np.arange(16) + 0.5)
    ys = mc.Y_DIE_0 + mr.TILE_M * np.arange(16)
    cx, cy = np.meshgrid(xs, ys)
    c = np.concatenate([np.stack([cx.ravel(), cy.ravel() + d, np.full(cx.size, 1e-6)], 1) for d in (0.1e-3, 0.2e-3)])
    t = np.concatenate([np.full(cx.size, 300.0), np.full(cx.size, 304.0)])
    v = np.concatenate([np.full(cx.size, 1.0), np.full(cx.size, 3.0)])
    assert np.allclose(mr.tile_means(t, c, v, (0.0, 2e-6)), 303.0)
    c[0, 0] = mc.X_DIE_1 + 1e-4
    with pytest.raises(ValueError):
        mr.tile_means(t, c, v, (0.0, 2e-6))


def test_guards_refuse_bad_inputs(tmp_path):
    with pytest.raises(ValueError):
        mr.write(tmp_path / "c", "full", "v3-tt", "crc32/w000", refine=0)
    base = tmp_path / "out" / "case"
    (base / "1500").mkdir(parents=True)
    (base / "ref_meta.json").write_text('{"kind": "full"}', encoding="utf-8")
    with pytest.raises(ValueError):   # no ok post result for the latest time
        mr.window(base, tmp_path / "w", "v3-tt", "crc32/w000")
    (base.parent / "ref.json").write_text('{"ok": true, "time": "1000"}', encoding="utf-8")
    with pytest.raises(ValueError):   # post result is for an older checkpoint
        mr.window(base, tmp_path / "w", "v3-tt", "crc32/w000")
    assert not (tmp_path / "w").exists()
