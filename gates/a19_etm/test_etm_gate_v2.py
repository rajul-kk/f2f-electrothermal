"""Unit and L76 evaluator tests for a19 etm-pareto-gate v2."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import etm_gate_v2 as eg2


def _mock_v2(warp_j=45.0, s_j=0.12, wl_j=55.0, cert=True):
    rows = [
        {"mode": "wirelength_only", "wirelength_mm": 30.0, "warpage_max_um": 100.0,
         "s_star_fixed": 0.004, "certified_fixed": True, "s_star_kt": 0.001, "certified_kt": True, "grad_rel_err": 1e-8},
        {"mode": "peakT_only", "wirelength_mm": 55.0, "warpage_max_um": 60.0,
         "s_star_fixed": 0.18, "certified_fixed": True, "s_star_kt": 0.037, "certified_kt": True, "grad_rel_err": 1e-8},
        {"mode": "warpage_only", "wirelength_mm": 85.0, "warpage_max_um": 33.0,
         "s_star_fixed": 0.01, "certified_fixed": True, "s_star_kt": 0.002, "certified_kt": True, "grad_rel_err": 1e-8},
        {"mode": "joint_warpage_sstar", "wirelength_mm": wl_j, "warpage_max_um": warp_j,
         "s_star_fixed": s_j, "certified_fixed": cert, "s_star_kt": 0.025, "certified_kt": cert, "grad_rel_err": 1e-8},
    ]
    return {
        "validations": {"fv_1d_rel_err": 0.0, "timoshenko_rel_err": 1e-16, "kirchhoff_navier_rel_err": 0.003},
        "benchmarks": {"interposer_6ch": rows},
    }


def test_evaluator_v2_pass_fail_invalid():
    assert eg2.evaluate_gate_v2(_mock_v2())["verdict"] == "PASS"
    assert eg2.evaluate_gate_v2(_mock_v2(warp_j=58.0))["verdict"] == "FAIL"
    assert eg2.evaluate_gate_v2(_mock_v2(wl_j=65.0))["verdict"] == "FAIL"
    assert eg2.evaluate_gate_v2(_mock_v2(cert=False))["verdict"] == "INVALID"
