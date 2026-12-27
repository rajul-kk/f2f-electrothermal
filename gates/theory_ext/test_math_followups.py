"""Unit tests for Theorem 7b (mode-aligned conformal) and non-rectangular 3D FV geometry probe."""
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import math_followups as mf


def test_masked_2tier_fv_nonnegative_and_shape():
    m = np.ones((8, 8), dtype=bool)
    m[:4, 4:] = False  # L-shaped upper tier (48 active top tiles)
    R, nb, nt = mf.build_masked_2tier_fv(m, nx=8, spacer_k=0.026)
    assert nb == 64 and nt == 48 and R.shape == (112, 112)
    assert np.min(R) >= -1e-12
