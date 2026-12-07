"""split_path on a hand-made path: tiers, crossings, kinds and the data-path total add up."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import diag

R = "_ASAP7_75t_R_"
PTS = [("ff1/QN", 10.0, f"DFFHQNx1{R}upper"),
       ("n1__SPLITBUF__SRC_upper/A", 10.5, f"BUFx2{R}upper"), ("n1__SPLITBUF__SRC_upper/Y", 30.5, f"BUFx2{R}upper"),
       ("n1__SPLITBUF__DST_bottom/A", 31.0, f"BUFx2{R}bottom"), ("n1__SPLITBUF__DST_bottom/Y", 50.0, f"BUFx2{R}bottom"),
       ("_1_/A", 51.0, f"NAND2x1{R}bottom"), ("_1_/Y", 60.0, f"NAND2x1{R}bottom"),
       ("place7/A", 61.0, f"BUFx6f{R}bottom"), ("place7/Y", 70.0, f"BUFx6f{R}bottom"),
       ("ff2/D", 75.0, f"DFFHQNx1{R}upper")]


def test_split_path():
    d = diag.split_path(PTS)
    assert d["launch_ps"] == 10.0 and d["data_ps"] == 65.0
    assert (d["cell_up"], d["cell_bot"]) == (20.0, 37.0)
    assert (d["wire_same"], d["wire_cross"], d["crossings"]) == (2.5, 5.5, 2)
    assert (d["kind_splitbuf"], d["splitbuf_cells"], d["kind_logic"], d["kind_place"]) == (39.0, 2, 9.0, 9.0)
    assert d["cell_up"] + d["cell_bot"] + d["wire_same"] + d["wire_cross"] == d["data_ps"]
