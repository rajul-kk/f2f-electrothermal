"""Netlist inventory: tier masters map to base models, and unknown pins or statements are refused."""

import importlib.util
from pathlib import Path

import pytest

spec = importlib.util.spec_from_file_location("inspect_netlist", Path(__file__).with_name("inspect_netlist.py"))
netlist = importlib.util.module_from_spec(spec)
spec.loader.exec_module(netlist)

MODELS = "module INVx1 (A, Y);\nendmodule\nmodule DFF (CLK, D, QN);\nendmodule\n"


def flat(*cells):
    return "module top (a, y);\n input a;\n output y;\n wire n1;\n" + "".join(f" {c};\n" for c in cells) + "endmodule\n"


GOOD = (
    "INVx1_bottom u1 (.A(a), .Y(n1))",
    "INVx1_upper \\u2[0]  (.A(n1))",
    "DFF_upper u3__SPLITBUF__x (.CLK(a), .D(n1), .QN(y))",
)


def test_tier_masters_resolve_to_base_models():
    result = netlist.inspect(flat(*GOOD), MODELS)
    assert result["instances_by_tier"] == {"bottom": 1, "upper": 2}
    assert result["missing_exact_module_counts"] == {"INVx1_bottom": 1, "INVx1_upper": 1, "DFF_upper": 1}
    assert result["missing_base_module_counts"] == {}
    assert result["split_buffer_instances_by_tier"] == {"upper": 1}
    assert result["instances_with_omitted_model_pins"] == {"u2[0]": ["Y"]}


def test_untiered_or_unknown_master_is_reported():
    result = netlist.inspect(flat(*GOOD, "NAND2_bottom u4 (.A(a))", "INVx1 u5 (.A(a))"), MODELS)
    assert result["missing_base_module_counts"] == {"NAND2_bottom": 1}
    assert result["instances_by_tier"]["unassigned"] == 1


def test_unknown_model_pin_is_reported():
    result = netlist.inspect(flat(*GOOD, "INVx1_upper u4 (.B(a))"), MODELS)
    assert result["instances_with_unknown_model_pins"] == {"u4": ["B"]}


@pytest.mark.parametrize("cells", [
    GOOD + ("INVx1_upper u1 (.A(a))",),  # duplicate instance
    GOOD + ("INVx1_upper u4 (.A(a), .A(n1))",),  # repeated pin
    GOOD + ("always @(posedge a) y <= n1",),  # behavioural statement
    GOOD + ("INVx1_upper u4 (.A(a)), u5 (.Y(y))",),  # two instances in one statement
])
def test_malformed_netlists_are_refused(cells):
    with pytest.raises(ValueError):
        netlist.inspect(flat(*cells), MODELS)
