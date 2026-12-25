"""Tests for the self-heating bound."""
import importlib.util
from pathlib import Path

import numpy as np
import pytest

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("she_bound", HERE / "she_bound.py")
she = importlib.util.module_from_spec(spec)
spec.loader.exec_module(she)


def test_bound_is_power_times_rth(tmp_path):
    f = tmp_path / "maps_32x32.npz"
    b, u = np.zeros((32, 32)), np.zeros((32, 32))
    b[0, 0], u[1, 1] = 3e-5, 1e-5
    np.savez(f, bottom_total_W=b, upper_total_W=u)
    out = she.bound([f])
    assert out["hot_cell_W"] == 3e-5
    assert out["avg_cell_W"] == pytest.approx(4e-5 / she.N_CELLS)
    assert out["dT_K"]["bulk_tcad_7nm"]["hot_cell"] == pytest.approx(3e-5 * 1.05e3)


def test_no_maps_refused():
    with pytest.raises(ValueError):
        she.bound([])


_cs = importlib.util.spec_from_file_location("cell_spice", HERE / "cell_spice.py")
cs = importlib.util.module_from_spec(_cs)
_cs.loader.exec_module(cs)
CELLS = """.SUBCKT INVx1_ASAP7_75t_R A VDD VSS Y
NM0 Y A VSS VSS nmos_rvt l=20n nfin=3
NM1 Y A VDD VDD pmos_rvt l=20n nfin=3
.ENDS
"""


def test_every_transistor_gets_its_thermal_node():
    sub, devs = cs.with_thermal(cs.subckt(CELLS, "INVx1"))
    assert devs == ["nm0", "nm1"]
    assert "NM0 Y A VSS VSS t_nm0 nmos_rvt l=20n nfin=3" in sub and "NM1 Y A VDD VDD t_nm1 pmos_rvt" in sub


def test_deck_probes_each_thermal_node_and_settles():
    sub, devs = cs.with_thermal(cs.subckt(CELLS, "INVx1"))
    d = cs.deck("INVx1", sub, cs.TYPES["INVx1"], 0.5, "she.lib", devs)
    assert "x1 A VDD VSS Y INVx1_ASAP7_75t_R" in d and "cY Y 0 2.4e-15" in d
    assert "tavg_nm1 avg v(x1.t_nm1)" in d and "save i(vdd) v(x1.t_nm0) v(x1.t_nm1)" in d
    assert f"tran 2p {4800 * 1000:.1f}p" in d
