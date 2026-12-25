"""Unit tests for gates/rq1/mem_on_logic.py."""
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import mem_on_logic as mol


def test_make_maps_conservation_and_orientation():
    dyn = np.array([2.0, 4.0, 6.0, 8.0])
    an = np.array([1.0, 1.0, 3.0, 3.0])
    ld, la = mol.make_maps(dyn, an, "logic_on_logic")
    assert np.allclose(ld.sum(), dyn.sum())
    assert np.allclose(la.sum(), an.sum())
    assert np.allclose(ld[:2], ld[2:])

    sd, sa = mol.make_maps(dyn, an, "sram_on_logic", alpha_dyn=0.1, alpha_leak=2.0)
    assert np.allclose(sd[:2], ld[:2])
    assert np.allclose(sd[2:].sum(), 0.1 * ld[:2].sum())
    assert np.allclose(sa[2:].sum(), 2.0 * la[:2].sum())

    lsd, lsa = mol.make_maps(dyn, an, "logic_on_sram", alpha_dyn=0.25, alpha_leak=0.5)
    assert np.allclose(lsd[2:], ld[:2])
    assert np.allclose(lsd[:2].sum(), 0.25 * ld[:2].sum())
    assert np.allclose(lsa[:2].sum(), 0.5 * la[:2].sum())


def test_unknown_orientation_raises():
    with pytest.raises(ValueError, match="unknown orientation"):
        mol.make_maps(np.ones(4), np.ones(4), "invalid")
