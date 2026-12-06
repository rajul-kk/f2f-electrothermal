import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import probe

DUMP = """junk
== PATHS
PATH -525.6
PT r0/QN 10.0 DFF_upper
PT u0/A 12.0 INV_upper
PT u0/Y 42.0 INV_upper
PT u1/A 43.0 NAND2_upper
PT u1/Y 54.0 NAND2_upper
PT b1/A 55.0 INV_bottom
PT b1/Y 62.0 INV_bottom
PT out 63.0 -
PATH -500.0
PT u1/A 5.0 NAND2_upper
PT u1/Y 16.0 NAND2_upper
== PATHS END
"""


def test_scores_only_upper_cell_arcs_summed_over_paths():
    s = probe.score_cells(probe.parse_paths(DUMP), factor=1.10)
    k = 1 - 1 / 1.10
    assert set(s) == {"u0", "u1"}                       # the launch flop starts the path (no arc); b1 is bottom
    assert s["u0"] == pytest.approx(30.0 * k)
    assert s["u1"] == pytest.approx(22.0 * k)           # 11 ps on each of two paths
    assert probe.pick(s, {"u0", "u1"}, set(), 2)[0] == ["u0", "u1"]


def test_pick_skips_unmovable_and_moved_cells_and_reports_the_blocked_share():
    score = {"a": 5.0, "buf": 3.0, "b": 1.0, "c": 1.0}
    new, blocked = probe.pick(score, movable={"a", "b", "c"}, moved={"a"}, n=2)
    assert new == ["b", "c"]                            # buf is not a partition instance; ties by name
    assert blocked == pytest.approx(3.0 / 5.0)          # a is moved: lifted, so out of the total


def test_partition_must_be_the_pinned_file(tmp_path):
    p = tmp_path / "partition.txt"
    p.write_text("x 1\n")
    with pytest.raises(ValueError):
        probe.read_partition(p)


def test_empty_dump_is_an_error():
    with pytest.raises(ValueError):
        probe.parse_paths("== PATHS\n== PATHS END\n")


def test_lift_goes_between_the_derates_and_the_reports():
    body = probe.si.TIMING_BODY % {**probe.STATE, "tiers": probe.si.TIERS_TCL}
    out = probe.lift_body(body)
    assert out.index("set_timing_derate -cell_delay $e 1.1 $up_cells") < out.index("/out/moved.txt") \
        < out.index('puts "== TIMING"')
