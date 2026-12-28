"""Unit and L76 evaluator tests for a18 rack-sched-gate."""
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import rack_gate as rg


def test_hydraulics_and_3n_schur_parity():
    k_b, rcp_b = rg.fault_params(4, "valve_fault_asymm")
    q_b, dp_pa = rg.solve_manifold_hydraulics(k_b, 4.0)
    assert abs(np.sum(q_b) - 4.0) < 1e-12
    assert np.max(np.abs(k_b * q_b ** 2 - dp_pa)) / dp_pa < 1e-12
    # Branch 0 has 4x K, so it must carry half the flow of healthy branches 1..3
    assert abs(q_b[0] / q_b[1] - 0.5) < 1e-12
    R_schur = rg.build_multinode_rack_R(4, 4, q_b, rcp_b)
    R_full = rg.build_full_3n_matrix_check(4, 4, q_b, rcp_b)
    assert np.max(np.abs(R_schur - R_full)) / np.max(np.abs(R_full)) < 1e-12


def _mock_doc(gain_up=8.0, gain_cool=2.0, gain_rr=10.0, cert=True):
    cell = {
        "id": "rack_16gpu/fouled_25pct/flow_60pct", "fault": "fouled_25pct",
        "schedules": {
            "z_guided": {"certified": cert}, "round_robin": {"certified": True},
            "upstream_heavy": {"certified": True}, "coolest_first": {"certified": True},
            "random_30": {"certified_count": 30},
        },
        "gain_vs_rr_pct": gain_rr, "gain_vs_rand_med_pct": 15.0,
        "gain_vs_upstream_pct": gain_up, "gain_vs_coolest_pct": gain_cool,
    }
    return {
        "hydraulic_parity_err": 0.0, "schur_3n_parity_err": 1e-15,
        "cells": [cell],
        "beta_sensitivity": [{"gamma": 1.0, "z_s_star": 1.2, "upstream_s_star": 1.0, "certified": True}],
    }


def test_evaluator_pass_fail_invalid():
    assert rg.evaluate_gate(_mock_doc())["verdict"] == "PASS"
    assert rg.evaluate_gate(_mock_doc(gain_up=1.0))["verdict"] == "FAIL"
    assert rg.evaluate_gate(_mock_doc(gain_rr=2.0))["verdict"] == "FAIL"
    assert rg.evaluate_gate(_mock_doc(cert=False))["verdict"] == "INVALID"
