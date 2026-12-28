"""Unit and L76 evaluator tests for a18 rack-sched-gate v2."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import rack_gate_v2 as rg2


def test_nondegen_job_pool():
    d16, _ = rg2.make_nondegen_jobs(16)
    d72, _ = rg2.make_nondegen_jobs(72)
    assert len(d16) == 16 and len(d72) == 72
    assert (d16 == 1200.0).sum() == 6 and (d16 == 600.0).sum() == 6 and (d16 == 150.0).sum() == 4


def _mock_v2(gain_rr=12.0, gain_up=200.0, gain_cool=1.2, cert=True):
    cell = {
        "id": "rack_16gpu/fouled_25pct/flow_60pct", "fault": "fouled_25pct",
        "schedules": {
            "z_swap": {"certified": cert}, "round_robin": {"certified": True},
            "upstream_heavy": {"certified": True}, "coolest_first": {"certified": True},
            "random_30": {"certified_count": 30},
        },
        "gain_vs_rr_pct": gain_rr, "gain_vs_rand_med_pct": 25.0,
        "gain_vs_upstream_pct": gain_up, "gain_vs_coolest_pct": gain_cool,
    }
    return {
        "hydraulic_parity_err": 0.0, "schur_3n_parity_err": 1e-15,
        "cells": [cell],
        "beta_sensitivity": [{"gamma": 1.0, "z_s_star": 1.2, "upstream_s_star": 0.5, "certified": True}],
    }


def test_evaluator_v2_pass_fail_invalid():
    assert rg2.evaluate_gate_v2(_mock_v2())["verdict"] == "PASS"
    assert rg2.evaluate_gate_v2(_mock_v2(gain_cool=-0.5))["verdict"] == "FAIL"
    assert rg2.evaluate_gate_v2(_mock_v2(gain_rr=2.0))["verdict"] == "FAIL"
    assert rg2.evaluate_gate_v2(_mock_v2(cert=False))["verdict"] == "INVALID"
