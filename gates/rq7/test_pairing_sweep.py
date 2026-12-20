import importlib.util
from pathlib import Path

import numpy as np
import pytest

pytest.importorskip("opentsense")
spec = importlib.util.spec_from_file_location("ps", Path(__file__).with_name("pairing_sweep.py"))
ps = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ps)


def test_rot180_turns_the_upper_map_half_a_turn():
    b, u = np.zeros(4), np.arange(4.0)
    assert ps.place(b, u, "aligned")[4:].tolist() == [0, 1, 2, 3]
    assert ps.place(b, u, "rot180")[4:].reshape(2, 2).tolist() == np.rot90(u.reshape(2, 2), 2).tolist()


def test_op_dirs_pick_the_probe_operator_for_a_die_side():
    assert ps.op_dirs("r", None) == {"f2f": "r/op_f2f", "m3d_f0": "r/op_m3d_f0"}
    assert ps.op_dirs("r", "3200") == {"f2f": "r/op_f2f_3200", "m3d_f0": "r/op_m3d_3200"}


def test_predictors_split_tiers_and_count_leakage():
    dyn, anchor = np.array([1.0, 0, 0, 2]), np.array([0, 1.0, 0, 0])
    p = ps.predictors(dyn, anchor)
    assert p == {"total_W": 4.0, "column_max_W": 3.0, "overlap_W2": 2.0}
