"""Mesh band: power at grid n matches the network's tiles and keeps its total; the band formula."""
import importlib.util
from pathlib import Path

import numpy as np
import pytest
from f2fet import _g4 as g4
from f2fet import network as nw
from f2fet import stack_power as sp

spec = importlib.util.spec_from_file_location("mesh_band", Path(__file__).with_name("mesh_band.py"))
mb = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mb)


def test_power_matches_tiles_and_total():
    unit = g4.G3_POWER_SOURCES[mb.SOURCE][3][0]
    d16, a16 = mb.unit_power(unit, 16)
    d32, a32 = mb.unit_power(unit, 32)
    assert d16.size == nw.Network(sp._f2f_stack(n=16)[0]).tiles().size
    assert d32.size == 4 * d16.size
    assert d32.sum() == pytest.approx(d16.sum()) and a32.sum() == pytest.approx(a16.sum())


def test_band():
    r = {"top": 10.0}
    b = mb.band(100.0, 101.0, r, {"top": 9.0}, {"top": 8.5})  # ratio 0.5: band = 1% * 0.5 / 0.5
    assert b["rise_ratio"] == pytest.approx(0.5) and b["band_rel"] == pytest.approx(1 / 101)
    assert mb.band(100.0, 101.0, r, {"top": 9.0}, {"top": 7.0})["band_rel"] is None  # ratio 2: no convergence
    assert np.isfinite(mb.band(1.0, 1.0, r, r, r)["rise_ratio"])
