"""Unit tests for multi-corner PVT x cooling tier_wall_pvt.py."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "gates/rq9")]
import tier_wall_pvt as twp


def test_fold_geometry_preserves_area_order():
    s2, l2 = twp.fold_geometry(52.352, 2)
    s6, l6 = twp.fold_geometry(52.352, 6)
    assert s2 > s6 > 0.0
    assert l6 > l2


def test_wall_crossing_detection():
    by = {
        2: {"s_lo": 10.0, "s_hi": 10.1},
        3: {"s_lo": 2.5, "s_hi": 2.51},
        4: {"s_lo": 0.99, "s_hi": 1.01},
        5: {"s_lo": 0.40, "s_hi": 0.41},
    }
    w = twp.wall(by)
    assert w == {"last_safe": 3, "first_runaway": 5}


def test_walls_grouping():
    rows = [
        {
            "tiers": 2,
            "design": "ibex",
            "cooling": "frontside",
            "margins": {"default@358.15K": {"corners": {"TT": {"s_lo": 5.0, "s_hi": 5.1}, "FF": {"s_lo": 1.1, "s_hi": 1.12}}}},
        },
        {
            "tiers": 3,
            "design": "ibex",
            "cooling": "frontside",
            "margins": {"default@358.15K": {"corners": {"TT": {"s_lo": 2.0, "s_hi": 2.05}, "FF": {"s_lo": 0.44, "s_hi": 0.46}}}},
        },
    ]
    ws = twp.walls(rows)
    assert ws["ibex/frontside/default@358.15K/TT"] == {"last_safe": 3, "first_runaway": None}
    assert ws["ibex/frontside/default@358.15K/FF"] == {"last_safe": 2, "first_runaway": 3}
