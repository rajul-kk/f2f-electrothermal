"""G4b probe on a small two-tier operator: the first-order laws size the measured drops, and top z wins under equal
power. Run: PYTHONPATH=<opentsense repo> pytest gates/g4b/test_g4b_dry_perron.py"""
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import dry_perron as dp


@pytest.fixture
def case(monkeypatch):
    monkeypatch.setattr(dp, "K", 3)
    n = 16                                   # two tiers of 8 tiles
    i = np.arange(n)
    tier, pos = i // 8, i % 8
    dist = np.abs(pos[:, None] - pos[None, :]) + 2.0 * (tier[:, None] != tier[None, :])
    R = 40.0 * np.exp(-dist) + 5.0 * (tier[:, None] + tier[None, :] == 0)   # bottom tier sits further from the sink
    rng = np.random.default_rng(0)
    dyn = 0.02 * rng.uniform(0.5, 1.5, n)
    anchor = 1e-4 * rng.uniform(0.2, 3.0, n)   # leakage spread so that the leak and z rankings can differ
    curve = np.array([1.0, 1.8, 3.1, 5.0, 7.6])
    return R, dyn, anchor, curve


def test_first_order_and_ranking(case):
    R, dyn, anchor, curve = case
    out = dp.unit(R, dyn, anchor, curve, 300.0)
    sets = out["sets"]
    for name, row in sets.items():
        assert row["power"]["certified"] and row["leak"]["certified"], name
        for kind in ("power", "leak"):
            p = row[kind]
            assert p["drop"] > 2 * dp.RTOL and abs(p["drop"] - p["pred"]) <= 0.25 * p["drop"], (name, kind, p)
    assert out["D_min"] >= 0
    tie = 2 * dp.RTOL
    assert all(sets["z"]["power"]["drop"] >= r["power"]["drop"] - tie for r in sets.values())
    assert all(sets["w"]["leak"]["drop"] >= r["leak"]["drop"] - tie for r in sets.values())


def test_refuses_test_windows(tmp_path):
    with pytest.raises(ValueError, match="not G3 v3-tt dry units"):
        dp.main(tmp_path, ["matmult-int/w000"])
