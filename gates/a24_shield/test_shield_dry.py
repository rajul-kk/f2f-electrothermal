"""Unit tests for #4 conformal thermal-safety shield dry run."""
import numpy as np

from gates.a24_shield.shield_dry import g_superharmonic_envelope


def test_g_superharmonic_majorant_property():
    G = np.array([[4.0, -1.0, 0.0], [-1.0, 4.0, -1.0], [0.0, -1.0, 4.0]])
    R = np.linalg.inv(G)
    dT_sup, dp_pos, _ = g_superharmonic_envelope(R, 1.35)
    assert np.all(dp_pos >= -1e-12)
    assert np.all(G @ dT_sup >= -1e-12)
    assert np.all(dT_sup >= 1.35 - 1e-12)
