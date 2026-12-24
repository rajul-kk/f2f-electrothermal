import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).parent))
import margin_assign as ma


def test_gain_is_negative_where_the_upper_tier_is_more_sensitive():
    m = ma.N * ma.N
    z, c = np.zeros(2 * m), np.zeros(2 * m)
    z[0], z[m] = 1.0, 3.0                      # tile (0, 0): upper three times as sensitive as bottom
    c[0], c[m] = 0.5, 0.5
    rows = [{"name": r"a\[0\]", "tier": "bottom", "rect_um": [0.1, 0.1, 0.2, 0.2],
             "power_W": {"internal": 1e-6, "switching": 1e-6, "leakage": 1e-9}}]
    g = ma.gains(rows, 64.8, z, c, s0=100.0, zl=2.0)
    assert set(g) == {"a[0]"}
    assert np.isclose(g["a[0]"], -100.0 * ((3.0 - 1.0) / 100.0 * 2e-6 + (1.5 - 0.5) * 1e-9) / 2.0)


def test_tile_uses_the_cell_centre_on_the_die():
    assert ma.tile({"rect_um": [64.0, 4.0, 0.5, 0.2]}, 64.8) == (1, 15)
