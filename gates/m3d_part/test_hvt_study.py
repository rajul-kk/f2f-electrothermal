"""Unit tests for gates/m3d_part/hvt_study.py."""
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import hvt_study as hs


def test_select_arms_matched_budgets_and_ranking():
    pool = [f"c{i}" for i in range(20)]
    slack = {c: 150.0 for c in pool}
    # c0 has high leak_drop on tile 0 (low z, low T); c1 has moderate leak_drop on tile 1 (high z); c2 on tile 2 (high T)
    leak_drop = {c: 1.0 for c in pool}
    leak_drop["c0"] = 10.0
    leak_drop["c1"] = 5.0
    leak_drop["c2"] = 2.0
    tile_of = {c: 0 for c in pool}
    tile_of["c1"] = 1
    tile_of["c2"] = 2
    z_vec = np.array([1.0, 10.0, 0.5])
    t_nom = np.array([10.0, 15.0, 90.0])

    arms = hs.select_arms(pool, slack, leak_drop, tile_of, z_vec, t_nom)
    assert len(arms["all_g100"]) == 20
    assert len(arms["z_leak_p05"]) == len(arms["own_leak_p05"]) == len(arms["temp_p05"]) == 1
    assert arms["z_leak_p05"] == ["c1"]
    assert arms["own_leak_p05"] == ["c0"]
    assert arms["temp_p05"] == ["c2"]


def test_parse_erc_violators():
    sample = "pin1 0.1 0.2 (VIOLATED)\npin2 0.2 0.1 (MET)\npin3 0.3 0.4 (VIOLATED)\n"
    assert hs.parse_erc_violators(sample) == 2


def test_cell_tile_xywh():
    row = {"tier": "upper", "rect_um": [60.0, 60.0, 0.4, 0.27]}
    assert hs.cell_tile(row, 64.8, n=16) == 256 + 14 * 16 + 14
