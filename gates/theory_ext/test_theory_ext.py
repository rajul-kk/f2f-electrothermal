"""Unit tests for Theorems 5-7 proof-of-concept (gates/theory_ext/theory_ext.py)."""
import sys
from pathlib import Path

import numpy as np
from f2fet import default_opentsense_root
from f2fet.margin import load_leak_curve

sys.path.insert(0, str(Path(__file__).resolve().parent))
import theory_ext as te


def test_theorem5_monotone_escape_time_and_theorem7_conformal_bound():
    _, curve, _ = load_leak_curve(str(default_opentsense_root() / "gates/g92e/record/asap7/result.json"))
    R = np.array([[0.06, 0.02], [0.02, 0.09]])
    dyn = np.array([350.0, 250.0])
    an = np.array([3.0, 4.0])
    # Escape time must strictly decrease as overdrive s/s* grows
    rows = te.run_theorem5_transient(R, dyn, an, curve, s_star=3.5, c_node=np.array([2.0, 2.0]), t_max_s=10.0)
    times = [r["t_escape_s"] for r in rows if r["t_escape_s"] is not None]
    assert len(times) >= 2 and all(times[i] > times[i + 1] for i in range(len(times) - 1))
    # Conformal safe margin must be strictly below true s* when q_conf > 0
    c = te.run_theorem7_conformal_runtime(R, dyn, an, curve, s_star=3.5, q_conf=1.354)
    assert 0.0 < c["conformal_safe_s_max"] < c["true_s_star"]
