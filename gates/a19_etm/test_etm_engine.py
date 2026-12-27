"""Unit tests for gates/a19_etm/etm_engine.py."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import etm_engine as etm


def test_timoshenko_exact_parity():
    k1 = etm.timoshenko_curvature(130e9, 25e9, 2.6e-6, 17.0e-6, 100e-6, 500e-6, 60.0)
    k2 = etm.bimetal_matrix_curvature(130e9, 25e9, 2.6e-6, 17.0e-6, 100e-6, 500e-6, 60.0)
    assert abs(k1 - k2) / abs(k1) < 1e-12


def test_suhir_shear_positive_and_monotone_in_dt():
    t1 = etm.suhir_max_shear(130e9, 25e9, 2.6e-6, 17.0e-6, 100e-6, 500e-6, 1.5e9, 25e-6, 5e-3, 30.0)
    t2 = etm.suhir_max_shear(130e9, 25e9, 2.6e-6, 17.0e-6, 100e-6, 500e-6, 1.5e9, 25e-6, 5e-3, 60.0)
    assert t1 > 0 and abs(t2 / t1 - 2.0) < 1e-12
