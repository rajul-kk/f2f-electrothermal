import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))
import vt_margin as v


def test_base_of_strips_tier_and_vt():
    assert v.base_of("NAND2x1_ASAP7_75t_R_upper") == "NAND2x1_ASAP7_75t"
    with pytest.raises(ValueError):
        v.base_of("NAND2x1_ASAP7_75t_L_upper")


def test_derate_tcl_stacks_the_vt_ratio_on_the_tier_and_resets_to_the_tier():
    tcl = v.derate_tcl({"a": ["u1"], "b": ["u2"]}, {"u1": "X_ASAP7_75t_R_upper", "u2": "Y_ASAP7_75t_R_bottom"},
                       {"X_ASAP7_75t": (1.3, 0.2), "Y_ASAP7_75t": (1.2, 0.3)}).splitlines()
    assert "der 1.430000 [get_cells {u1}]" in tcl
    assert "der 1.200000 [get_cells {u2}]" in tcl
    assert tcl.index("der 1.100000 [get_cells {u1}]") < tcl.index('puts "P b [sta::find_clk_min_period [sta::find_clock core_clock] 0]"')
    assert tcl[-1] == "der 1.000000 [get_cells {u2}]"


def test_tile_of_offsets_upper_tier_and_uses_the_centre():
    p = v.g3.dry_stack.PAD_UM / v.N
    assert v.tile_of({"tier": "bottom", "rect_um": [0.0, 0.0, 0.1, 0.1]}) == 0
    assert v.tile_of({"tier": "upper", "rect_um": [p * 1.5, p * 2.5, 0.1, 0.1]}) == 256 + 2 * 16 + 1


def test_slack_of_keys_by_the_escaped_row_names():
    text = "SL a.rf_reg[3]$_DFF_ -1.5\nSL b 2.0\nSL c INF\n"
    rows = [r"a.rf_reg\[3\]$_DFF_", "b", "c", "gone"]
    assert v.slack_of(text, rows) == {r"a.rf_reg\[3\]$_DFF_": -1.5, "b": 2.0}


def test_upper_tcl_defines_der_for_early_and_late_before_using_it():
    tcl = v.upper_tcl({"b", "a"})
    assert tcl.index("proc der") < tcl.index("der 1.100000 [get_cells {a b}]")
    assert "foreach e {-early -late}" in tcl
