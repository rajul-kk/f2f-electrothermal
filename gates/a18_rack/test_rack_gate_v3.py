"""Unit test for a18 rack-sched-gate v3 (2-in-series OCP trays + hetero leakage workloads)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import rack_gate_v3 as rg3


def test_hetero_leak_job_pool():
    d, a = rg3.make_hetero_leak_jobs(16)
    assert len(d) == 16 and len(a) == 16
    # 8x contrast in leakage-to-dynamic ratio
    ratios = sorted({round(ai / di, 6) for ai, di in zip(a, d)})
    assert abs(ratios[-1] / ratios[0] - 8.0) < 1e-6
