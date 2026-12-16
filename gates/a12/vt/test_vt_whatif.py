"""vt_whatif's Liberty reader and master mapping."""
import pytest

import vt_whatif as vw

LIB = """library (x) {
  cell (INVx1_ASAP7_75t_L) {
    leakage_power () { when : "A"; value : 10; }
    leakage_power () { when : "!A"; value : 30; }
    pin (Y) { timing () {
      cell_rise (delay_template_7x7) { index_1 ("1, 2"); values ( "4, 6", \\
        "8, 10" ); }
      rise_transition (delay_template_7x7) { values ( "100, 100" ); }
      cell_fall (delay_template_7x7) { values ( "2, 2" ); }
    } }
  }
  cell (TAPCELL_ASAP7_75t_L) { area : 1; }
}
"""


def test_lib_cells_means_delay_tables_and_leakage_states(tmp_path):
    p = tmp_path / "a.lib"
    p.write_text(LIB)
    assert vw.lib_cells([p]) == {"INVx1_ASAP7_75t_L": (pytest.approx(32 / 6), 20.0)}


def test_lvt_of_maps_tiered_rvt_masters_only():
    assert vw.lvt_of("NAND2x1_ASAP7_75t_R_upper") == "NAND2x1_ASAP7_75t_L"
    with pytest.raises(ValueError):
        vw.lvt_of("NAND2x1_ASAP7_75t_L_upper")
