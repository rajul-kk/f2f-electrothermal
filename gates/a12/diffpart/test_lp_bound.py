"""lp_bound: path parsing undoes the report's derate, and the LP keeps every path inside the target."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import lp_bound as lb  # noqa: E402

REPORT = """== PATHS
Startpoint: a (rising edge-triggered flip-flop clocked by core_clock)
Endpoint: b (rising edge-triggered flip-flop clocked by core_clock)
   Delay     Time   Description
   0.000    0.000   clock core_clock (rise edge)
   0.000    0.000 ^ ff1/CLK (DFFHQNx2_ASAP7_75t_R_upper)
 110.000  110.000 v ff1/QN (DFFHQNx2_ASAP7_75t_R_upper)
  20.000  130.000 v g1/Y (INVx1_ASAP7_75t_R_bottom)
   1.000  131.000 v ff2/D (DFFHQNx1_ASAP7_75t_R_bottom)
         131.000   data arrival time
 -10.000   slack (VIOLATED)
== PATHS END
"""


def test_parse_undoes_the_derate_on_cell_arcs_only():
    ((slack, delays, masters),) = lb.parse_paths(REPORT, lambda i, m: 1.1 if m.endswith("_upper") else 1.0)
    assert delays == pytest.approx({"ff1": 100.0, "g1": 20.0, "ff2": 0.0})   # capture: its tier sets a crossing
    assert list(delays) == ["ff1", "g1", "ff2"]
    assert slack == pytest.approx(0.0)              # -10 plus the 10 ps the upper arc lost
    assert masters["g1"] == "INVx1_ASAP7_75t_R_bottom"


@pytest.fixture
def scale(monkeypatch):
    monkeypatch.setattr(lb, "P_BASE", 1000.0)
    monkeypatch.setattr(lb, "P_DERATE", 1100.0)
    monkeypatch.setattr(lb, "CLOCK_PS", 1000.0)


def test_milp_puts_on_the_slow_tier_only_what_the_target_allows(scale):
    # one path with zero slack when all fast: cells x (100 ps) then y (50 ps); area x 1, y 3
    paths = [(0.0, {"x": 100.0, "y": 50.0}, {})]
    area = {"x": 1.0, "y": 3.0}
    z, slow, bound = lb.solve(paths, area, target=0.95, crossing_ps=0.0)   # P_t = 1005: 5 ps of slow-down
    assert z == {"x": 0, "y": 1} and slow == pytest.approx(3.0) and bound >= slow - 1e-6
    assert lb.solve(paths, area, target=1.0, crossing_ps=0.0)[0] == {"x": 0, "y": 0}
    assert lb.solve([(-1.0, {"x": 1.0}, {})], {"x": 1.0}, target=1.0, crossing_ps=0.0) is None


def test_a_crossing_cost_keeps_a_path_on_one_tier(scale):
    paths = [(0.0, {"x": 100.0, "y": 50.0}, {})]
    # y slow costs 5 ps of derate plus one crossing: with c = 10 the 5 ps budget no longer allows it
    z, slow, _ = lb.solve(paths, {"x": 1.0, "y": 3.0}, target=0.95, crossing_ps=10.0)
    assert z == {"x": 0, "y": 0} and slow == pytest.approx(0.0)


def test_cut_capped_milp_trades_a_neighbour_to_keep_balance():
    import lp_cut
    labels = {"a": "1", "b": "0", "c": "0", "d": "1"}
    masters = dict.fromkeys(labels, "X")
    nets = [{"a", "b"}, {"c", "d"}]
    paths = [(lb.CLOCK_PS - 1000.0, {"a": 100.0}, {"a": "X_upper"})]   # 1000 ps all fast; a slow adds 10
    new, info = lp_cut.solve(paths, labels, masters, nets, {"X": 1.0}, {}, cap=2, crossing_ps=0.0, time_limit_s=10,
                             neighbours=True)
    assert new == {"a": "0", "b": "1", "c": "0", "d": "1"}
    assert info["model_period_ps"] == pytest.approx(1000.0)
    assert lp_cut.solve(paths, labels, masters, nets, {"X": 1.0}, {}, cap=1, crossing_ps=0.0,
                        time_limit_s=10) is None     # both nets are already cut


def test_cut_capped_milp_without_neighbours_cannot_rebalance():
    import lp_cut
    labels = {"a": "1", "b": "0", "c": "0", "d": "1"}
    paths = [(lb.CLOCK_PS - 1000.0, {"a": 100.0}, {"a": "X_upper"})]
    new, info = lp_cut.solve(paths, labels, dict.fromkeys(labels, "X"), [{"a", "b"}, {"c", "d"}], {"X": 1.0}, {},
                             cap=2, crossing_ps=0.0, time_limit_s=10)
    assert new == labels and info["model_period_ps"] == pytest.approx(1010.0)   # a alone cannot move: balance


def test_free_buffers_lets_a_layout_only_buffer_change_tier():
    import lp_cut
    labels = {"a": "1", "b": "0"}
    args = (labels, dict.fromkeys(labels, "X"), [{"a", "b"}], {"X": 1.0}, {"buf": 1})
    paths = [(lb.CLOCK_PS - 1000.0, {"a": 100.0, "buf": 50.0}, {})]
    _, fixed = lp_cut.solve(paths, *args, cap=1, crossing_ps=0.0, time_limit_s=10, neighbours=True)
    new, free = lp_cut.solve(paths, *args, cap=1, crossing_ps=0.0, time_limit_s=10, neighbours=True,
                             free_buffers=True)
    assert fixed["model_period_ps"] == pytest.approx(1005.0) and free["model_period_ps"] == pytest.approx(1000.0)
    assert new["buf"] == "0" and "buf" not in labels


def test_solve_starts_from_a_given_split():
    import lp_cut
    labels = {"a": "1", "b": "0", "c": "0", "d": "1"}
    paths = [(lb.CLOCK_PS - 1000.0, {"a": 100.0}, {"a": "X_upper"})]
    start = {"a": "0", "b": "1", "c": "0", "d": "1"}          # already optimal, so a 0 s limit must keep it
    new, info = lp_cut.solve(paths, labels, dict.fromkeys(labels, "X"), [{"a", "b"}, {"c", "d"}], {"X": 1.0}, {},
                             cap=2, crossing_ps=0.0, time_limit_s=0.0, neighbours=True, start=start)
    assert new == start and info["start_period_ps"] == pytest.approx(1000.0)
