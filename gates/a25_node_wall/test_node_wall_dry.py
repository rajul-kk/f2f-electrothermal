"""Unit tests for the tier-wall law dry run."""
import gzip
import json
import sys
from pathlib import Path

import numpy as np
import pytest
from f2fet import _g4 as g4

sys.path.insert(0, str(Path(__file__).resolve().parent))
import node_wall_dry as nw

RECORD = Path(__file__).parent / "record/2026-12-21_dry_v1/result.json"
CURVE = np.array([1.0, 3.0547, 8.9127, 23.4089, 55.4631])


def test_log_phi_hits_table_points_and_extends_end_segments():
    assert nw.log_phi(np.array(g4.TEMPS_C), CURVE) == pytest.approx(np.log(CURVE))
    slope = np.log(CURVE[1] / CURVE[0]) / 25.0
    assert float(nw.log_phi(0.0, CURVE)) == pytest.approx(-25.0 * slope)


def test_read_corner_keeps_oldest_dated_file_and_checks_nominals(tmp_path):
    lib = 'nom_temperature : {t}; nom_voltage : 0.77;\ncell (A_R) {{ leakage_power () {{ value : {v}; }} }}'
    (tmp_path / "asap7sc7p5t_SIMPLE_RVT_FF_nldm_211120.lib").write_text(lib.format(t=0, v=2.0))
    (tmp_path / "asap7sc7p5t_SIMPLE_RVT_FF_nldm_250407.lib").write_text(lib.format(t=0, v=9.0))
    assert nw.read_corner(tmp_path, "RVT", "FF") == (0.0, 0.77, {"A_R": 2.0})
    (tmp_path / "asap7sc7p5t_INVBUF_RVT_FF_nldm_220122.lib").write_text(lib.format(t=25, v=1.0))
    with pytest.raises(ValueError):
        nw.read_corner(tmp_path, "RVT", "FF")


def test_corner_ratios_weight_by_leakage_and_refer_to_25c():
    cells = [("A", 0, 3.0), ("B", 1, 1.0), ("C", 1, 5.0)]   # C has no library entry
    libs = {vt: {"TT": (25.0, 0.7, {f"A_{s}": 1.0, f"B_{s}": 2.0}),
                 "FF": (25.0, 0.77, {f"A_{s}": 2.0, f"B_{s}": 8.0}),
                 "SS": (100.0, 0.63, {f"A_{s}": 1.0, f"B_{s}": 2.0})} for vt, s in nw.VTS.items()}
    r = nw.corner_ratios(cells, libs, dict.fromkeys(nw.VTS, CURVE))["RVT"]
    assert r["FF"]["ratio_raw"] == pytest.approx((3 * 2 + 1 * 4) / 4) == r["FF"]["ratio_25C"]
    assert r["FF"]["coverage_instances"] == pytest.approx(2 / 3)
    assert r["FF"]["coverage_leakage"] == pytest.approx(4 / 9)
    assert (r["FF"]["ratio_25C_tile_min"], r["FF"]["ratio_25C_tile_max"]) == pytest.approx((2.0, 4.0))
    assert r["SS"]["ratio_25C"] == pytest.approx(1 / CURVE[3])


def test_lumped_s_star_is_the_edge_of_existence():
    r, p, l0, ta = 50.0, 0.5, 0.01, 300.0
    s = nw.lumped_s_star(r, p, l0, ta, CURVE)
    t = np.linspace(ta, 1000.0, 200001)
    gap = lambda k: np.max(t - ta - r * (p + k * l0 * np.exp(nw.log_phi(t - 273.15, CURVE))))
    assert gap(0.999 * s) > 0 > gap(1.001 * s)


def test_record_meets_dry_bars():
    d = json.loads(RECORD.read_text(encoding="utf-8"))
    assert d["complete"] and max(d["pvt_wall_parity_max_rel"].values()) == 0.0
    cov = [c[k] for v in d["corner_ratios"].values() for x in v.values() for c in x.values()
           for k in ("coverage_instances", "coverage_leakage")]
    assert min(cov) >= 0.99
    assert d["leak_curve_sha256"]["asap7"] == g4.G92E_ASAP7_RESULT_SHA


def test_cfet_swaps_every_ild_for_the_mdi_film(tmp_path):
    import node_wall_gate as gate
    from f2fet.stack_power import build_m3d_stack
    from opentsense.stack import model
    build_m3d_stack(tmp_path, n=16, die_side_um=52.352, lid_widths=3)
    front = gate.ntier.ntier(model.load(str(tmp_path / "stack.yaml")), 3)
    st = gate.cfet(front, "sin")
    ild = [lay for lay in st.layers if lay.name.startswith("ild")]
    assert len(ild) == 2 and all(lay.thickness_um == gate.MDI_UM and lay.regions[0].material == "mdi" for lay in ild)
    assert st.materials["mdi"].k == 3.0
    assert [lay.name for lay in st.layers] == [lay.name for lay in front.layers]


def test_crossing_and_2nm_scale():
    import node_wall_gate as gate
    assert gate.crossing({2: 3.0, 3: 1.2, 4: 0.9, 5: 0.6}) == 3 and gate.crossing({2: 0.5}) is None
    assert gate.N2_SCALE == pytest.approx(1.17659, abs=1e-5)


def test_gate_record_verdict():
    d = json.loads(gzip.decompress((Path(__file__).parent / "record/2026-12-21_gate_v1/result.json.gz").read_bytes()))
    e = d["evaluation"]
    assert d["fv_complete"] and len(d["rows"]) == 60 and e["B1"]["pvt_parity_max"] <= 1e-9
    assert e["B1"]["pass"] and e["B3"]["pass"] is False and e["verdict"] == "FAIL"
    assert e["B1"]["single_sided"]["cells"] == 576 and e["B3"]["single_sided_cells"] == 1440
