"""Unit tests for a18 rack_gate_v5: L4 nominal scale parity and L200 named permutation pinning."""
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import rack_gate as rg
import rack_gate_v5 as rg5


def test_fault_params_v5_nominal_matches_v1_units():
    k1, r1 = rg.fault_params(12, "nominal_sym")
    k5, r5 = rg5.fault_params_v5(12, "nominal_sym")
    assert np.allclose(k1, k5)
    assert np.allclose(r1, r5)
    assert np.allclose(r5, 1.0)


def test_cyclic_round_robin_and_alt_leaky_upstream_pinned():
    # First 4 are heavy (H=10), last 4 are leaky (L=1)
    d = np.array([10, 10, 10, 10, 1, 1, 1, 1], dtype=float)
    a = np.array([1, 1, 1, 1, 8, 8, 8, 8], dtype=float)
    rr_d, rr_a = rg5.cyclic_round_robin(d, a)
    alt_d, alt_a = rg5.alt_leaky_upstream(d, a)
    assert rr_d.tolist() == [10, 1, 10, 1, 10, 1, 10, 1]
    assert rr_a.tolist() == [1, 8, 1, 8, 1, 8, 1, 8]
    assert alt_d.tolist() == [1, 10, 1, 10, 1, 10, 1, 10]
    assert alt_a.tolist() == [8, 1, 8, 1, 8, 1, 8, 1]
