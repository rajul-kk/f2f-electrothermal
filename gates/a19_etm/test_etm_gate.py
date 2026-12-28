"""Unit and L76 evaluator tests for a19 etm-pareto-gate."""
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import etm_gate as eg


def test_fv_1d_timoshenko_and_kirchhoff_parity():
    R_fv = eg.build_interposer_fv()
    p_unif = np.full(eg.NX * eg.NX, 1.0 / (eg.NX * eg.NX))
    r_num = float(np.mean(R_fv @ p_unif))
    r_ana = eg.analytical_1d_stack_R()
    assert abs(r_num - r_ana) / r_ana < 1e-12
    assert eg.timoshenko_parity() < 1e-12
    assert eg.navier_plate_parity(16) < 0.015
    assert eg.navier_plate_parity(32) < 0.005


def _mock_doc(warp_j=60.0, s_j=55.0, wl_j=150.0, cert=True):
    rows = [
        {"mode": "wirelength_only", "wirelength_mm": 100.0, "warpage_max_um": 90.0,
         "s_star_fixed": 50.0, "certified_fixed": True, "s_star_kt": 45.0, "certified_kt": True, "grad_rel_err": 1e-8},
        {"mode": "peakT_only", "wirelength_mm": 140.0, "warpage_max_um": 100.0,
         "s_star_fixed": 54.0, "certified_fixed": True, "s_star_kt": 48.0, "certified_kt": True, "grad_rel_err": 1e-8},
        {"mode": "warpage_only", "wirelength_mm": 130.0, "warpage_max_um": 55.0,
         "s_star_fixed": 51.0, "certified_fixed": True, "s_star_kt": 46.0, "certified_kt": True, "grad_rel_err": 1e-8},
        {"mode": "joint_warpage_sstar", "wirelength_mm": wl_j, "warpage_max_um": warp_j,
         "s_star_fixed": s_j, "certified_fixed": cert, "s_star_kt": 50.0, "certified_kt": cert, "grad_rel_err": 1e-8},
    ]
    return {
        "validations": {"fv_1d_rel_err": 0.0, "timoshenko_rel_err": 1e-16, "kirchhoff_navier_rel_err": 0.005},
        "benchmarks": {"interposer_6ch": rows},
    }


def test_evaluator_pass_fail_invalid():
    assert eg.evaluate_gate(_mock_doc())["verdict"] == "PASS"
    assert eg.evaluate_gate(_mock_doc(warp_j=95.0))["verdict"] == "FAIL"
    assert eg.evaluate_gate(_mock_doc(s_j=51.0))["verdict"] == "FAIL"
    assert eg.evaluate_gate(_mock_doc(cert=False))["verdict"] == "INVALID"
