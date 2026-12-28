"""Unit and L76 evaluator tests for a20 gs3d-stack-gate."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gs3d_gate as gg


def test_rtl_q15_verification():
    v = gg.verify_tile_blend_rtl(n_seqs=40)
    assert v["rtl_structure_ok"] is True
    assert v["max_abs_err"] < 2e-3
    assert v["early_stop_matches"] >= 38


def _mock_doc(fpw_3d=300.0, cert=True, rtl_ok=True):
    archs = {
        "planar_2d": {"fps_per_W": 100.0, "certified": True},
        "f2f_lol": {"fps_per_W": 120.0, "certified": True},
        "f2f_sram_on_logic": {"fps_per_W": fpw_3d, "certified": cert},
        "f2f_logic_on_sram": {"fps_per_W": fpw_3d, "certified": True},
        "m3d_sram_on_logic": {"fps_per_W": fpw_3d * 1.1, "certified": True},
    }
    scenes = {f"s{i}": archs for i in range(3)}
    return {
        "rtl_verification": {"rtl_structure_ok": rtl_ok, "n_seqs": 100, "max_abs_err": 0.0005, "early_stop_matches": 100},
        "regimes": {"active_edge_358K": scenes, "passive_ar_leaky_358K": scenes},
    }


def test_evaluator_pass_fail_invalid():
    assert gg.evaluate_gate(_mock_doc())["verdict"] == "PASS"
    assert gg.evaluate_gate(_mock_doc(fpw_3d=180.0))["verdict"] == "FAIL"
    assert gg.evaluate_gate(_mock_doc(cert=False))["verdict"] == "INVALID"
    assert gg.evaluate_gate(_mock_doc(rtl_ok=False))["verdict"] == "INVALID"
