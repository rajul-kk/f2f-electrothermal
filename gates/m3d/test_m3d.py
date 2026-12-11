"""Tests for the a9 M3D dry comparison."""
import importlib.util
import json
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("m3d_compare", HERE / "compare.py")
cmp = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cmp)


def _margin(out, stack, unit, s_star, peak, status="status=COMPLETE rc=0"):
    d = out / f"margin_{stack}__{unit}"
    d.mkdir(parents=True)
    (d / "status.txt").write_text(status + "\n")
    amb = {"T_amb_K": 300.0, "stack": {"s_star": s_star}, "bottom": {"s_star": s_star}, "upper": {"s_star": s_star},
           "nominal": {"bottom_peak_K": 300.0 + peak, "upper_peak_K": 300.0 + peak / 2, "rho": 0.1,
                       "newton_picard_max_abs_K": 0.0},
           "certificates": {"all_converged_have_upper_solution": True, "all_runaway_have_tarski": True,
                            "not_converged_probes": 0}}
    (d / "margin.json").write_text(json.dumps({"ambients": {"nominal": amb}}))


def test_ratios_and_peak_against_f2f(tmp_path):
    for unit, (s, p) in {"default": (100.0, 10.0), "crc32__w000": (80.0, 12.0)}.items():
        _margin(tmp_path, "f2f", unit, s, p)
        _margin(tmp_path, "m3d_f0", unit, s * 1.5, p * 0.5)
        _margin(tmp_path, "m3d_f6e-4", unit, s * 2.0, p * 0.4)
    res = cmp.summarise(cmp.load(tmp_path))["summary"]
    assert res["m3d_f0/nominal"]["s_star_vs_f2f_min"] == pytest.approx(1.5)
    assert res["f2f/nominal"]["max_peak_rise_K"] == pytest.approx(12.0)
    assert res["m3d_f6e-4/nominal"]["min_s_star"] == pytest.approx(160.0)


def test_incomplete_or_unmatched_runs_refused(tmp_path):
    _margin(tmp_path, "f2f", "default", 100.0, 10.0, status="status=FAILED rc=1")
    with pytest.raises(SystemExit):
        cmp.load(tmp_path)
    other = tmp_path / "o"
    _margin(other, "f2f", "default", 100.0, 10.0)
    _margin(other, "m3d_f0", "crc32__w000", 100.0, 10.0)
    with pytest.raises(SystemExit):
        cmp.summarise(cmp.load(other))
