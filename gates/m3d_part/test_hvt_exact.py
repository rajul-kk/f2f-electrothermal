import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import hvt_exact as h


def test_tiered_names_follow_pin3d():
    lib = "library (asap7sc7p5t_SIMPLE_SRAM_FF_nldm_211120) {\n  cell (NAND2x1_ASAP7_75t_SRAM) {\n"
    assert h.tier_liberty(lib, "upper") == ("library (asap7sc7p5t_SIMPLE_SRAM_FF_nldm_211120_upper) {\n"
                                            "  cell (NAND2x1_ASAP7_75t_SRAM_upper) {\n")
    lef = "MACRO NAND2x1_ASAP7_75t_R_upper\n  FOREIGN NAND2x1_ASAP7_75t_R_upper 0 0 ;\nEND NAND2x1_ASAP7_75t_R_upper\n"
    assert "_R_" not in h.tier_lef(lef, "upper") and h.tier_lef(lef, "upper").count("_SRAM_upper") == 3
    assert h.sram_of("DFFHQNx1_ASAP7_75t_R_bottom") == "DFFHQNx1_ASAP7_75t_SRAM_bottom"


def test_swap_tcl_swaps_escaped_names_and_labels_the_count():
    tcl = h.swap_tcl([r"a\[0\]"], {r"a\[0\]": "INVx1_ASAP7_75t_R_upper"}, True, "t.x")
    assert r"replace_cell [get_cells {a\[0\]}] INVx1_ASAP7_75t_SRAM_upper" in tcl
    assert 'puts "NSRAM t.x [llength [get_cells -filter {ref_name =~ *_SRAM_*} *]]"' in tcl


def test_sections_split_per_arm_and_clock_cells_match():
    head, parts = h.sections("pre\nARM control\nA\nARM leak\nB\n")
    assert head == "pre\n" and parts == {"control": "\nA\n", "leak": "\nB\n"}
    assert h.CLOCK_CELL.search("clkbuf_2_0__f_clk_i_regs") and h.CLOCK_CELL.search("ICGx1_ASAP7_75t_R_upper")
    assert h.CLOCK_CELL.search("delaybuf_0_core_clock") and not h.CLOCK_CELL.search("_21172_")


def test_session_scripts_cover_control_and_every_arm():
    masters = {"u": "INVx1_ASAP7_75t_R_upper", "b": "INVx1_ASAP7_75t_R_bottom"}
    t = h.timing_tcl({"a": ["u", "b"]}, masters, {"u"})
    assert t.count("report_clock_skew") == 2 and "der 1.100000 [get_cells {u}]" in t and "NSRAM t.a.back" in t
    p = h.power_tcl({"a": ["u"]}, masters, ["/stage/libs/x.lib"])
    assert p.count("report_power -instances") == 2 and "ARM control" in p and "NSRAM p.a.back" in p
    assert p.index("read_lef") < p.index("read_liberty") and 'puts "ARM control"\nreport_power -digits 8' in p


def test_noise_zeroes_only_tiny_negatives():
    text = " -5.08519514e-31 0.0 2.5e-11 2.5e-11 _36967_\n -1.0e-12 0.0 1.0e-12 1.0e-12 x\n--------\n"
    out, n = h.NOISE.subn("0.0", text)
    assert n == 1 and out.startswith(" 0.0 0.0") and "-1.0e-12" in out and "--------" in out
