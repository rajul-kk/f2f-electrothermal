"""make_partition: the orientation check refuses a flipped partition; rebalancing restores the share by cut gain."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import make_partition as mp  # noqa: E402

CENSUS = ("  10.000  10.000 v u1/Y (INVx1_ASAP7_75t_R_bottom)\n"
          "  10.000  20.000 v u2/Y (INVx1_ASAP7_75t_R_upper)\n")


def test_orientation_check_passes_and_refuses_a_flip():
    assert mp.check_orientation({"u1": "0", "u2": "1"}, CENSUS) == 2
    with pytest.raises(ValueError, match="disagree"):
        mp.check_orientation({"u1": "1", "u2": "0"}, CENSUS)


def test_rebalance_moves_the_best_gain_non_fast_cell_first():
    labels = {"f": "0", "b1": "0", "b2": "0", "c": "1"}
    masters = dict.fromkeys(labels, "X")
    nets = [{"b2", "c"}, {"b1", "f"}]       # b2 joins only upper c (gain +1); b1 joins only bottom f (gain -1)
    moves = mp.rebalance(labels, masters, nets, {"X": 1.0}, fast={"f"}, ratio0=0.5)
    assert moves == {"b2": "1"}
