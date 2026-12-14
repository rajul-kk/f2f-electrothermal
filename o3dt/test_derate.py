"""o3dt.derate equals G4c's frozen df at the nominal supply, inside and outside the table."""
import importlib.util
import json
from pathlib import Path

import pytest

from o3dt import derate

COUPLED = Path(__file__).resolve().parents[1] / "gates" / "g4c" / "coupled.py"


@pytest.mark.parametrize("t_c", [-10.0, 0.0, 25.0, 37.5, 60.0, 100.0, 149.9, 150.0, 170.0])
def test_delay_factor_equals_g4c_df(t_c):
    spec = importlib.util.spec_from_file_location("g4c_coupled", COUPLED)
    cp = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(cp)
    grid = cp.derate_grid_from_json(json.loads(derate.TABLE.read_bytes()))
    assert derate.delay_factor(t_c) == pytest.approx(cp.df(grid, t_c, 0.7)[0], abs=1e-12)


def test_one_at_25_c_and_rising():
    table = derate.curve()
    assert derate.delay_factor(25.0, table) == pytest.approx(1.0, abs=1e-12)
    assert derate.delay_factor(85.0, table) > derate.delay_factor(45.0, table) > 1.0
