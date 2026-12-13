import importlib.util
from pathlib import Path

import pytest

_spec = importlib.util.spec_from_file_location("cone_census", Path(__file__).with_name("cone_census.py"))
cc = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(cc)

REPORT = """\
== PATHS
Startpoint: r1 (rising edge-triggered flip-flop clocked by core_clock)
Endpoint: r3 (rising edge-triggered flip-flop clocked by core_clock)
  Delay    Time   Description
---------------------------------------------------------
   0.000   0.000   clock core_clock (rise edge)
  40.000  40.000   clock network delay (propagated)
  30.000  70.000 ^ r1/QN (DFFHQNx1_ASAP7_75t_R_bottom)
  20.000  90.000 v g1/Y (INVx1_ASAP7_75t_R_upper)
  10.000 100.000 ^ g2/A (NAND2x1_ASAP7_75t_R_bottom)
  15.000 115.000 v g2/Y (NAND2x1_ASAP7_75t_R_bottom)
   5.000 120.000 ^ r3/D (DFFHQNx1_ASAP7_75t_R_bottom)
         120.000   data arrival time
 100.000 100.000   clock core_clock (rise edge)
  40.000 140.000 ^ r3/CLK (DFFHQNx1_ASAP7_75t_R_bottom)
         -20.000   slack (VIOLATED)

Startpoint: r4 (rising edge-triggered flip-flop clocked by core_clock)
Endpoint: r5 (rising edge-triggered flip-flop clocked by core_clock)
   0.000  10.000 v w_valid (in)
  30.000  70.000 ^ r4/QN (DFFHQNx1_ASAP7_75t_R_upper)
  20.000  90.000 ^ r5/D (DFFHQNx1_ASAP7_75t_R_upper)
         90.000   data arrival time
          -5.000   slack (VIOLATED)
== PATHS END
"""


def test_paths_are_split_and_tagged_by_tier_from_the_data_path_only():
    paths = cc.parse_paths(REPORT)
    assert [p["slack"] for p in paths] == [-20.0, -5.0]
    assert paths[0]["cells"] == [("r1", "bot"), ("g1", "up"), ("g2", "bot"), ("r3", "bot")]
    s = cc.summarize(paths)
    assert s["kind"] == {"mixed": 1, "up": 1}
    assert s["crossings_max"] == 2
    assert s["cells_on_paths"] == {"bot": 3, "up": 3}
    assert s["pes_by_worst_path_kind"] == {}


def test_truncated_report_is_refused():
    with pytest.raises(ValueError):
        cc.parse_paths(REPORT.split("Startpoint: r4")[0])


def test_untiered_master_is_refused():
    with pytest.raises(ValueError):
        cc.parse_paths(REPORT.replace("INVx1_ASAP7_75t_R_upper", "INVx1_ASAP7_75t_R"))
