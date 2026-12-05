"""scale_lib: delay and setup/hold tables scale, everything else stays, factor 1 is byte-identical."""
import re
from pathlib import Path

import pytest
import scale_lib as sl

LIB = """cell (X_upper) {
  pin (Q) {
    timing () {
      timing_type : rising_edge;
      cell_rise (t) {
        index_1 ("5, 10");
        values ( \\
          "1.5, 2", \\
          "3, -4e-1" \\
        );
      }
      rise_transition (t) {
        index_1 ("5, 10");
        values ("7, 8");
      }
    }
    timing () {
      timing_type : setup_rising;
      rise_constraint (c) {
        index_1 ("5, 10");
        values ("10, 0");
      }
    }
    timing () {
      timing_type : non_seq_hold_rising;
      fall_constraint (c) {
        values ("2");
      }
    }
    timing () {
      timing_type : min_pulse_width;
      fall_constraint (m) {
        values ("30.5176");
      }
    }
  }
}
"""
PLATFORM = Path("D:/Work/open3d-thermal-ext/pin3d/platforms/asap7_3D/lib_upper/NLDM")


def test_scales_only_delay_and_check_tables():
    text, counts = sl.scale(LIB, 1.1)
    assert counts == {"delay": 1, "check": 2, "kept": 1}
    assert '"1.65, 2.2"' in text and '"3.3, -0.44"' in text
    assert '"11, 0"' in text and 'values ("2.2")' in text
    assert 'values ("7, 8")' in text and 'values ("30.5176")' in text
    assert text.count('index_1 ("5, 10")') == 3


def test_factor_one_rewrites_nothing():
    assert sl.scale(LIB, 1.0)[0] == LIB


def test_constraint_before_timing_type_is_an_error():
    bad = LIB.replace("      timing_type : setup_rising;\n", "")
    with pytest.raises(ValueError, match="before its group's timing_type"):
        sl.scale(bad, 1.1)


@pytest.mark.skipif(not PLATFORM.is_dir(), reason="pinned Pin-3D clone not present")
@pytest.mark.parametrize("lib", sorted(p.name for p in PLATFORM.glob("*_FF_*.upper.lib")))
def test_real_upper_libs(lib):
    """Factor 1 is byte-identical; at 1.1 only numbers inside scaled tables change, each by exactly the factor."""
    orig = (PLATFORM / lib).read_bytes().decode("utf-8")
    assert sl.scale(orig, 1.0)[0] == orig
    new, counts = sl.scale(orig, 1.1)
    assert counts["delay"] > 0
    num = re.compile(sl.NUMBER.pattern)
    assert num.sub("#", orig) == num.sub("#", new)
    a, b = num.findall(orig), num.findall(new)
    changed = [(float(x), float(y)) for x, y in zip(a, b) if x != y]
    assert changed and all(abs(y - 1.1 * x) <= 1e-8 * abs(y) for x, y in changed)
