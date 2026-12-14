"""o3dt.partition counts Pin-3D's cut and balance and rewrites only moved labels."""
import pytest

from o3dt import partition as P

NETLIST = """module top (a, y);
  input a;
  output y;
  wire n1;
  wire n2;
  INVx1_ASAP7_75t_R u1 (.A(a), .Y(n1));
  INVx1_ASAP7_75t_R \\u2[0]  (.A(n1), .Y(n2));
  BUFx2_ASAP7_75t_R u3 (.A(n2), .Y(y));
endmodule
"""
PART = "a  0  \nu1  0  \nu2\\[0\\]  1  \nu3  1  \ny  0  \n"
LEF = ("MACRO INVx1_ASAP7_75t_R_bottom\n  SIZE 1.0 BY 1.0 ;\nEND\n"
       "MACRO BUFx2_ASAP7_75t_R_bottom\n  SIZE 2.0 BY 1.0 ;\nEND\n")


def test_stats_counts_ports_on_partition_0_and_write_changes_only_moved_labels(tmp_path):
    parsed, labels = P.read_partition(PART)
    masters, nets, ports = P.read_netlist(NETLIST, labels)
    assert ports == {"a", "y"} and masters["u2[0]"] == "INVx1_ASAP7_75t_R"
    (tmp_path / "x.lef").write_text(LEF)
    area = P.lef_areas(tmp_path)
    s = P.stats(labels, masters, nets, area)
    assert s["cut"] == 2                      # n1 (u1 | u2) and y (u3 | port on 0)
    assert s["ratio0"] == pytest.approx(1 / 4)
    P.write(parsed, {"u3": "0"}, tmp_path / "out.txt")
    assert (tmp_path / "out.txt").read_text() == PART.replace("u3  1", "u3  0")


def test_a_netlist_naming_other_instances_is_refused():
    _, labels = P.read_partition(PART.replace("u3", "u9"))
    with pytest.raises(ValueError, match="different instances"):
        P.read_netlist(NETLIST, labels)
