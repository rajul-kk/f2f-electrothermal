"""Unit tests for gates/a18_rack/rack_model.py."""
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import rack_model as rm


def test_analytical_1d_parity():
    p = np.array([1200.0, 400.0, 800.0, 1000.0])
    R = rm.build_rack_R(1, 4, flow_scale=0.5, g_chassis=0.0)
    t_num = R @ p
    t_ana = rm.analytical_series_rise(p, rm.R_CP_NOM / (0.5 ** 0.8), rm.MCP_BRANCH_NOM * 0.5)
    assert np.allclose(t_num, t_ana, rtol=1e-12, atol=1e-12)


def test_parallel_branches_symmetric():
    R = rm.build_rack_R(4, 4, flow_scale=1.0, g_chassis=1e-4)
    assert R.shape == (16, 16)
    assert np.allclose(R[:4, :4], R[4:8, 4:8])
    assert R[3, 0] > R[0, 3]
