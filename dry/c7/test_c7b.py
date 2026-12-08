import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import c7b_def  # noqa: E402
import c7b_sources  # noqa: E402
import c7b_unlump  # noqa: E402

LOG = ("  BPR: 4.1 Ohm per square\n  BSM1: 0.5 Ohm per square\n  BSM2: 0.2 Ohm per square\n"
       "  BSM3: 0.1 Ohm per square\n  BSV1@VBSV1_0: 0.231 Ohm per cut\n  BSV2@VBSV2_0: 0.037 Ohm per cut\n"
       "  TSV@ViaTSVArray: 23.1 Ohm per cut\n")


def test_placement_n_and_fs_rows():
    assert c7b_def.placement((0, 60, 390, 84), (0, -12, 390, 12)) == (0, 0, "N")
    # a flipped row at y 72: VDD at local 72-84..72-60 -> 60..84, VSS at local 60..84 -> 132..156
    assert c7b_def.placement((0, 60, 390, 84), (0, 132, 390, 156)) == (0, 72, "FS")


def test_resistances_refuses_a_missing_layer():
    assert c7b_def.resistances(LOG)[0]["BSM3"] == 0.1
    with pytest.raises(SystemExit, match="squares"):
        c7b_def.resistances(LOG.replace("  BSM3: 0.1 Ohm per square\n", ""))


def case(tmp_path, vss_box, cells=1):
    d = tmp_path / "gen" / "caseA"
    d.mkdir(parents=True)
    (d / "export.log").write_text(LOG, encoding="utf-8")
    for net in ("VDD", "VSS"):
        (d / f"geom_{net}.tsv").write_text("kind\n", encoding="utf-8")
    (d / "inst_power.tsv").write_text("inst\tpower_w\nu1\t0.7\n", encoding="utf-8")
    head = "inst\txlo\tylo\txhi\tyhi\n"
    (d / "iterms_VDD.tsv").write_text(head + "u1\t0\t60\t390\t84\n", encoding="utf-8")
    (d / "iterms_VSS.tsv").write_text(head + "u1\t" + "\t".join(map(str, vss_box)) + "\n", encoding="utf-8")
    rec = tmp_path / "rec.json"
    rec.write_text(json.dumps({"cases": [{"case": "caseA", "grid": {"cells": cells, "total_current_a": 1.0}}]}))
    return d, rec


def test_write_refuses_a_vss_pin_that_fits_no_orientation(tmp_path):
    d, rec = case(tmp_path, (0, 100, 390, 124))
    with pytest.raises(SystemExit, match="does not match"):
        c7b_def.write(d, tmp_path / "out", rec)


def test_write_refuses_gen_files_that_differ_from_the_record(tmp_path):
    d, rec = case(tmp_path, (0, -12, 390, 12), cells=2)
    with pytest.raises(SystemExit, match="record has 2"):
        c7b_def.write(d, tmp_path / "out", rec)


def test_unlump_lands_the_tsv_at_its_own_y(tmp_path):
    # source at the stripe's y 0, TSV (1 ohm) to a BPR node at y 500 lumped onto the stripe's y 1000 node
    sp = tmp_path / "pg.sp"
    sp.write_text("R0 Node_BSM1_0_0 Node_BSM1_0_1000 R=9\nR1 Node_BSM1_0_1000 Node_BPR_0_500 R=1\n"
                  "I0 Node_BPR_0_500 0 DC 1e-3\nV0 Node_BSM1_0_0 0 DC 0.7\n", encoding="utf-8")
    names, v, moved = c7b_unlump.unlump(sp, r_sq=2.0, width_um=1.0, dbu=1000)
    assert moved == 1
    # stripe 0 -> 500 is 2 ohm/sq x 0.5 um / 1 um = 1 ohm, then the 1 ohm TSV: 0.7 - 1 mA x 2 ohm
    assert v[names.index("Node_BPR_0_500")] == pytest.approx(0.698)


def test_compare_refuses_a_voltage_file_missing_instances(tmp_path):
    rec = tmp_path / "rec.json"
    rec.write_text(json.dumps({"cases": [{"case": "caseA", "grid": {"cells": 2}, "nets": {}}]}))
    for net in ("VDD", "VSS"):
        (tmp_path / f"v_{net}.csv").write_text("Instance,Voltage\nu1,0.7\n", encoding="utf-8")
    with pytest.raises(SystemExit, match="1 instances"):
        c7b_def.compare(tmp_path, rec, "caseA", tmp_path / "cmp.json")


def test_bump_nodes_picks_only_nodes_inside_a_bump_on_its_layer():
    names = ["Node_BSM2_20200_18100", "Node_BSM2_60000_18100", "Node_BSM1_20200_18100", "ITermNode_BSM2_20100_18200",
             "BPinNode_BSM2_20100_18000"]
    bump = {"layer": "BSM2", "xlo": "10000", "ylo": "8800", "xhi": "10200", "yhi": "9300"}   # c5 DBU (x2 = PDNSim)
    assert c7b_sources.bump_nodes(names, [bump]) == {0, 4}


def test_unlump_refuses_a_horizontal_bsm1_edge(tmp_path):
    sp = tmp_path / "pg.sp"
    sp.write_text("R0 Node_BSM1_0_0 Node_BSM1_100_0 R=1\nI0 Node_BSM1_100_0 0 DC 1e-3\nV0 Node_BSM1_0_0 0 DC 0.7\n",
                  encoding="utf-8")
    with pytest.raises(ValueError, match="across x"):
        c7b_unlump.unlump(sp, 2.0, 1.0, 1000)
