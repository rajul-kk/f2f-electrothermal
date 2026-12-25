from sim_netlist import convert

NET = """ DFFHQNx1_ASAP7_75t_R_upper \\a[0]$_SDFFE_  (.D(_1_),
    .QN(_2_));
 DFFHQNx1_ASAP7_75t_R_bottom b (.CLK(clknet_1),
    .D(_3_),
    .QN(_4_));
 INVx1_ASAP7_75t_R_upper c (.A(_2_),
    .Y(_5_));
"""


def test_ties_only_unclocked_flops_and_drops_tiers():
    out, tied = convert(NET)
    assert tied == ["\\a[0]$_SDFFE_"]
    assert "(.CLK(clk),\n    .D(_1_)" in out and out.count(".CLK(") == 2
    assert "_upper" not in out and "_bottom" not in out and "INVx1_ASAP7_75t_R c" in out
