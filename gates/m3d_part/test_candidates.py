import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import candidates as c


def _row(name, tier, x, y):
    return {"name": name, "tier": tier, "rect_um": [x, y, 0.1, 0.1]}


def test_moved_cells_takes_both_tiers_at_the_positions_and_keeps_critical_and_unpartitioned_cells():
    rows = [_row("a", "upper", 0, 0), _row("b", "bottom", 0, 0), _row("crit", "bottom", 0, 0),
            _row("buf", "upper", 0, 0), _row("far", "upper", 40, 40)]
    labels = {"a": "0", "b": "1", "crit": "1", "far": "0"}
    slack = {"a": 100.0, "b": 100.0, "crit": -1.0, "far": 100.0, "buf": 100.0}
    assert c.moved_cells(rows, labels, [0], slack, -1.0, 10.0) == {"a", "b"}


def test_derate_tcl_slows_the_upper_tier_after_the_moves_and_resets():
    tier = {"u": "bottom", "d": "upper", "stay": "upper", "low": "bottom"}
    tcl = c.derate_tcl({"control": set(), "k": {"u", "d"}}, tier)
    assert "der 1.100000 [get_cells {d stay}]" in tcl
    assert "der 1.100000 [get_cells {stay u}]" in tcl
    assert tcl.rstrip().endswith("der 1.0 [get_cells {stay u}]")
