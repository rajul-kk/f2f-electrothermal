"""Unit tests for M2l hybrid-bond per-net connectivity checker."""
import csv
import io
import json
import subprocess
import sys
import tarfile
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import check_bonds as cb  # noqa: E402

BASE_V = """module tiny (clk, outp);
 input clk;
 output outp;
 BUFx2_bottom u_b0 (.A(clk), .Y(n_join));
 BUFx2_bottom \\u_b[1] (.A(n_same), .Y(n_unjoin));
 BUFx2_upper u_u0 (.A(n_join), .Y(n_unjoin));
 BUFx2_upper u_u1 (.A(n_unjoin), .Y(outp));
endmodule
"""

BASE_DEF = """VERSION 5.8 ;
DESIGN tiny ;
COMPONENTS 4 ;
    - u_b0 BUFx2_bottom + PLACED ( 0 0 ) N ;
    - u_b\\[1\\] BUFx2_bottom + PLACED ( 100 0 ) N ;
    - u_u0 BUFx2_upper + PLACED ( 0 0 ) N ;
    - u_u1 BUFx2_upper + PLACED ( 100 0 ) N ;
END COMPONENTS
PINS 2 ;
    - clk + NET clk + DIRECTION INPUT + USE SIGNAL
      + PORT + LAYER M4_m ( 0 0 ) ( 10 10 ) + PLACED ( 0 0 ) N ;
    - outp + NET outp + DIRECTION OUTPUT + USE SIGNAL
      + PORT + LAYER M4_m ( 0 0 ) ( 10 10 ) + PLACED ( 100 0 ) N ;
END PINS
NETS 5 ;
    - clk ( PIN clk ) ( u_b0 A ) + USE SIGNAL
      + ROUTED M7 ( 0 0 ) hb_layer_0 ;
    - outp ( PIN outp ) ( u_u1 Y ) + USE SIGNAL
      + ROUTED M4_m ( 100 0 ) ( 200 * ) ;
    - n_join ( u_b0 Y ) ( u_u0 A ) + USE SIGNAL
      + ROUTED M7 ( 10 10 ) hb_layer_0
      NEW M6_m ( 10 10 ) ( 20 * ) ;
    - n_unjoin ( u_b\\[1\\] Y ) ( u_u0 Y ) ( u_u1 A ) + USE SIGNAL
      + ROUTED M2 ( 50 50 ) ( 60 * ) VIA23 ;
    - n_same ( u_b0 A ) ( u_b\\[1\\] A ) + USE SIGNAL
      + ROUTED M7 ( 20 20 ) hb_layer_0
      NEW M7 ( 40 40 ) hb_layer_0 ;
END NETS
END DESIGN
"""


def make_tgz(path, def_text, v_text):
    with tarfile.open(path, "w:gz") as tf:
        for member, text in ((cb.DEF_MEMBER, def_text), (cb.V_MEMBER, v_text)):
            raw = text.encode("utf-8")
            info = tarfile.TarInfo(member)
            info.size = len(raw)
            tf.addfile(info, io.BytesIO(raw))


def test_joined_unjoined_same_tier_and_ports():
    rows, summary = cb.check_layout(BASE_DEF.splitlines(), BASE_V)
    by_net = {r["net"]: r for r in rows}

    # Cross-tier nets: clk (bottom cell + upper port), n_join (has bond via), n_unjoin (no bond via).
    # Same-tier nets: outp (upper cell + upper port, 0 bond vias -> omitted from rows),
    #                 n_same (bottom-only, 2 bond vias -> listed as non-cross-tier with bond vias).
    assert summary["cross_tier_nets"] == 3
    assert summary["cross_tier_with_bond_via"] == 2
    assert summary["cross_tier_without_bond_via"] == 1
    assert summary["cross_tier_nets_without_bond_via"] == ["n_unjoin"]
    assert "joined" not in summary and "not_joined" not in summary and "unjoined_cross_tier_nets" not in summary
    assert summary["bond_vias_total"] == 4
    assert summary["bond_vias_on_cross_tier_nets"] == 2
    assert summary["bond_vias_on_non_cross_tier_nets"] == 2
    assert summary["non_cross_tier_nets_with_bond_vias_count"] == 1
    assert summary["non_cross_tier_nets_with_bond_vias"] == [{
        "net": "n_same", "bottom_inst_pins": 2, "upper_inst_pins": 0,
        "bottom_ports": 0, "upper_ports": 0, "bond_vias": 2,
    }]

    assert set(by_net) == {"clk", "n_join", "n_unjoin", "n_same"}
    assert by_net["clk"] == {
        "net": "clk", "bottom_inst_pins": 1, "upper_inst_pins": 0,
        "bottom_ports": 0, "upper_ports": 1, "cross_tier": "yes", "bond_vias": 1, "has_bond_via": "yes",
    }
    assert by_net["n_join"]["cross_tier"] == "yes" and by_net["n_join"]["has_bond_via"] == "yes"
    assert by_net["n_unjoin"]["cross_tier"] == "yes" and by_net["n_unjoin"]["has_bond_via"] == "no"
    assert by_net["n_same"]["cross_tier"] == "no" and by_net["n_same"]["bond_vias"] == 2
    assert all("joined" not in r for r in rows)


def test_def_defined_bond_via_in_vias_section():
    def_text = BASE_DEF.replace(
        "COMPONENTS 4 ;",
        "VIAS 1 ;\n    - custom_hb + LAYERS M7 hb_layer M6_m ;\nEND VIAS\nCOMPONENTS 4 ;",
    ).replace("hb_layer_0", "custom_hb")
    _, summary = cb.check_layout(def_text.splitlines(), BASE_V)
    assert summary["bond_vias_total"] == 4
    assert summary["cross_tier_with_bond_via"] == 2
    assert summary["coverage"]["vias_declared"] == 1
    assert summary["coverage"]["vias_parsed"] == 1


def test_verilog_escaped_identifiers_with_comment_and_semicolon_chars():
    v_text = (
        "/* leading block comment; not a statement */\n"
        "module esc (clk, outp); // line comment\n"
        " input clk;\n"
        " output outp;\n"
        " wire \\n//wire ;\n"
        " wire \\n;semi ;\n"
        " BUFx2_bottom \\u//leaf (.A(clk), .Y(\\n//wire )); // trailing comment\n"
        " BUFx2_bottom \\u/*blk*/leaf (.A(\\n//wire ), .Y(\\n;semi ));\n"
        " BUFx2_upper \\u;semi (.A(\\n;semi ), .Y(outp));\n"
        "endmodule\n"
    )
    insts = cb.parse_verilog_instances(v_text)
    assert insts == {
        "u//leaf": "BUFx2_bottom",
        "u/*blk*/leaf": "BUFx2_bottom",
        "u;semi": "BUFx2_upper",
    }


def test_readme_wording_has_bond_via_and_continuity_limit():
    readme = (HERE / "README.md").read_text(encoding="utf-8")
    assert "has a bond via" in readme.lower()
    assert "joined" not in readme.lower()
    assert "route continuity" in readme.lower()


@pytest.mark.parametrize("old,new,err", [
    ("NETS 5 ;", "NETS 6 ;", "NETS count mismatch"),
    ("COMPONENTS 4 ;", "COMPONENTS 3 ;", "COMPONENTS count mismatch"),
    ("PINS 2 ;", "PINS 3 ;", "PINS count mismatch"),
])
def test_declared_count_mismatch_fails(old, new, err):
    bad_def = BASE_DEF.replace(old, new)
    with pytest.raises(ValueError, match=err):
        cb.check_layout(bad_def.splitlines(), BASE_V)


def test_no_bond_layer_vias_fails():
    no_hb = BASE_DEF.replace("hb_layer_0", "VIA67")
    with pytest.raises(ValueError, match="no bond-layer"):
        cb.check_layout(no_hb.splitlines(), BASE_V)


def test_component_mismatch_def_vs_verilog_fails():
    v_missing = BASE_V.replace(" BUFx2_upper u_u1 (.A(n_unjoin), .Y(outp));\n", "")
    with pytest.raises(ValueError, match="component mismatch"):
        cb.check_layout(BASE_DEF.splitlines(), v_missing)

    v_extra = BASE_V.replace("endmodule", " BUFx2_bottom u_extra (.A(n_same), .Y(n_join));\nendmodule")
    with pytest.raises(ValueError, match="component mismatch"):
        cb.check_layout(BASE_DEF.splitlines(), v_extra)

    v_wrong_master = BASE_V.replace("BUFx2_upper u_u1", "BUFx2_bottom u_u1")
    with pytest.raises(ValueError, match="master mismatch"):
        cb.check_layout(BASE_DEF.splitlines(), v_wrong_master)


def test_cli_roundtrip_and_nonzero_exit(tmp_path):
    tgz = tmp_path / "flow_results.tgz"
    out = tmp_path / "out"
    make_tgz(tgz, BASE_DEF, BASE_V)
    res = subprocess.run([sys.executable, "-B", str(HERE / "check_bonds.py"), str(tgz), str(out)],
                         capture_output=True, text=True)
    assert res.returncode == 0, res.stderr
    summary = json.loads((out / "summary.json").read_text(encoding="utf-8"))
    assert summary["cross_tier_nets"] == 3
    assert summary["cross_tier_with_bond_via"] == 2
    assert summary["cross_tier_without_bond_via"] == 1
    with (out / "nets.csv").open(encoding="utf-8") as f:
        csv_rows = list(csv.DictReader(f))
    assert len(csv_rows) == 4
    assert csv_rows[0]["net"] == "n_unjoin"   # cross-tier without bond via sorted first
    assert "has_bond_via" in csv_rows[0] and "joined" not in csv_rows[0]

    bad_tgz = tmp_path / "no_hb.tgz"
    make_tgz(bad_tgz, BASE_DEF.replace("hb_layer_0", "VIA67"), BASE_V)
    bad_res = subprocess.run([sys.executable, "-B", str(HERE / "check_bonds.py"), str(bad_tgz), str(tmp_path / "bad")],
                             capture_output=True, text=True)
    assert bad_res.returncode != 0
    assert "no bond-layer" in bad_res.stderr


def test_port_policy_derived_from_layer_sets(monkeypatch):
    _, base_summary = cb.check_layout(BASE_DEF.splitlines(), BASE_V)
    assert base_summary["port_policy"] == (
        "top-level DEF PINS classified by port metal layer "
        "(M1-M7 bottom; M1_m-M6_m, M2_add, M3_add upper)"
    )

    monkeypatch.setattr(cb, "BOTTOM_LAYERS", cb.BOTTOM_LAYERS | {"M8"})
    monkeypatch.setattr(cb, "UPPER_LAYERS", cb.UPPER_LAYERS | {"M7_m", "M4_add"})
    _, updated_summary = cb.check_layout(BASE_DEF.splitlines(), BASE_V)
    assert "M1-M8 bottom" in updated_summary["port_policy"]
    assert "M1_m-M7_m" in updated_summary["port_policy"]
    assert "M2_add-M4_add" in updated_summary["port_policy"]
