"""Unit tests for Stage-1 non-rectangular 3D FV geometry module (tools/f2fet/geom.py)."""
import numpy as np

from f2fet import geom


def test_all_shapes_nonnegative_and_expected_tile_counts():
    for shape in geom.SHAPES:
        m = geom.make_mask(shape, nx=8)
        assert m.shape == (8, 8) and m.sum() > 0
        R, nb, nt = geom.build_masked_stack_R(shape, nx=8, spacer_k=130.0)
        assert nb == 64 and nt == int(m.sum()) and R.shape == (nb + nt, nb + nt)
        assert float(np.min(R)) >= -1e-12
