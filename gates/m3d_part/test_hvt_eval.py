"""Unit tests for gates/m3d_part/hvt_eval.py (L76 synthetic PASS, FAIL, INVALID checks)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import hvt_eval as he


def _make_doc(wls, all_r=1.50, z_r=1.08, t_r=1.02, dp=0.1, hold=10.0, erc=0, cert=True):
    def wmap(r):
        return {u: {a: {"s_star": 100.0 * r, "s_ratio": r, "certified": cert} for a in he.AMBS} for u in wls}
    rows = [
        {"arm": "control", "period_change_ps": 0.0, "hold_wns_ps": 15.0, "erc_violators": erc, "workloads": wmap(1.0)},
        {"arm": "all_g100", "period_change_ps": dp, "hold_wns_ps": hold, "erc_violators": erc, "workloads": wmap(all_r)},
        {"arm": "z_leak_p10", "period_change_ps": dp, "hold_wns_ps": hold, "erc_violators": erc, "workloads": wmap(z_r)},
        {"arm": "own_leak_p10", "period_change_ps": dp, "hold_wns_ps": hold, "erc_violators": erc, "workloads": wmap(z_r)},
        {"arm": "temp_p10", "period_change_ps": dp, "hold_wns_ps": hold, "erc_violators": erc, "workloads": wmap(t_r)},
    ]
    return {"complete": True, "rows": rows}


def test_pass():
    res = he.evaluate(_make_doc(he.IBEX_WLS, 1.50, 1.08, 1.02), _make_doc(he.TPU_WLS, 1.20, 1.05, 1.01, erc=109))
    assert res["verdict"] == "PASS"


def test_fail_b3_rank_gap():
    res = he.evaluate(_make_doc(he.IBEX_WLS, 1.50, 1.03, 1.02), _make_doc(he.TPU_WLS, 1.20, 1.05, 1.01))
    assert res["verdict"] == "FAIL"
    assert not res["checks"]["B3_rank_gap"]


def test_fail_b1_hold():
    res = he.evaluate(_make_doc(he.IBEX_WLS, 1.50, 1.08, 1.02, hold=-1.0), _make_doc(he.TPU_WLS, 1.20, 1.05, 1.01))
    assert res["verdict"] == "FAIL"
    assert not res["checks"]["B1_signoff"]


def test_invalid_uncertified():
    res = he.evaluate(_make_doc(he.IBEX_WLS, 1.50, 1.08, 1.02, cert=False), _make_doc(he.TPU_WLS, 1.20, 1.05, 1.01))
    assert res["verdict"] == "INVALID"
    assert res["invalid_reasons"]
