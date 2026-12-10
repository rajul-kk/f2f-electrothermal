"""Tests for c7d's map conversion (run: PYTHONPATH=gates/c7:dry/c6:dry/c7 python -B -m pytest dry/c7/test_c7d.py)."""
import numpy as np
import pytest

import c7d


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


def test_bad_config_rejected():
    for bad in ("spread@1", "tile@", "tile@-1", "tile@inf", "stretch@1e309", "tile@nan"):
        with pytest.raises(ValueError):
            c7d.parse_config(bad)
