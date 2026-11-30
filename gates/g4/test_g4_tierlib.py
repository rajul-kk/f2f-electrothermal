"""Host-only pure-Python tests for gates/g4/tierlib.py (no Docker/OpenSTA required).

L89: synthetic fixtures copy real ASAP7 NLDM Liberty syntax (comment headers, semicolon-free
INVBUF `area : ...`, multi-line SEQ `statetable`, escaped/quoted cell names, and .lib.gz).
L62: validate_file and build_record are tested in both directions (including planted missing r1 master).
"""

import gzip
import json
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import tierlib as tl

STOCK_LIB_TEMPLATE = """\
/*
BSD 3-Clause License
comment mentioning cell (FAKE_IN_COMMENT) {{ should not be touched }}
*/

library (asap7sc7p5t_INVBUF_RVT_{corner}_nldm_211120) {{
  /* Models written by Liberate 18.1.0.293 */
  nom_process : 1;
  nom_temperature : {temp};
  nom_voltage : {volt};
  cell (BUFx10_ASAP7_75t_R) {{
area : 0.20412
    leakage_power () {{
      value : {lk};
      when : "(A * Y)";
      related_pg_pin : VDD;
    }}
    statetable ("CLK ENA SE", "IQ") {{ \\
       table : "L L L : - : L , \\
                H - - : - : N "; }}
    pin (A) {{ direction : input; capacitance : 1.5; }}
    pin (Y) {{ direction : output; function : "A"; }}
  }}
  cell ("ESC_CELL\\[0\\]_ASAP7_75t_R") {{
    area : 0.1458;
    pin (A) {{ direction : input; }}
    pin (Y) {{ direction : output; function : "!A"; }}
  }}
}}
"""


def _make_stock(corner="FF"):
    if corner == "FF":
        return STOCK_LIB_TEMPLATE.format(corner="FF", temp="0", volt="0.77", lk="150.25")
    return STOCK_LIB_TEMPLATE.format(corner="TT", temp="25", volt="0.7", lk="653.232")


def _write_inv(path, masters_by_tier):
    rows = [{"name": f"u_{t}_{i}", "tier": t, "master": m} for t, ms in masters_by_tier.items() for i, m in enumerate(ms)]
    tl.write_json_atomic({"design": "ibex_core", "rectangles": rows}, path)
    return tl.digest_file(path)


@pytest.mark.parametrize("tier", tl.TIERS)
@pytest.mark.parametrize("gzipped", [False, True])
def test_convert_renames_library_and_cells_leaving_all_other_bytes_exact(tmp_path, tier, gzipped):
    stock_text = _make_stock("FF")
    stock_path = tmp_path / ("in.lib.gz" if gzipped else "in.lib")
    if gzipped:
        stock_path.write_bytes(gzip.compress(stock_text.encode("utf-8")))
    else:
        stock_path.write_text(stock_text, encoding="utf-8", newline="\n")

    out_path = tmp_path / f"out.{tier}.lib"
    meta = tl.convert_file(stock_path, tier, out_path)
    out_text = out_path.read_text(encoding="utf-8")

    assert f"library(asap7sc7p5t_INVBUF_RVT_FF_nldm_211120_{tier}) {{" in out_text
    assert f"  cell (BUFx10_ASAP7_75t_R_{tier}) {{" in out_text
    assert f'  cell ("ESC_CELL\\[0\\]_ASAP7_75t_R_{tier}") {{' in out_text
    assert "comment mentioning cell (FAKE_IN_COMMENT) { should not be touched }" in out_text
    assert meta["cell_count"] == 2

    in_lines, out_lines = stock_text.splitlines(), out_text.splitlines()
    assert len(in_lines) == len(out_lines)
    assert sum(a != b for a, b in zip(in_lines, out_lines, strict=True)) == 3

    with pytest.raises(FileExistsError):
        tl.convert_file(stock_path, tier, out_path)


def test_convert_refuses_double_suffix_or_invalid_inputs():
    stock_text = _make_stock("FF")
    once, _ = tl.convert_liberty_text(stock_text, "bottom")
    with pytest.raises(ValueError, match="already has a tier suffix"):
        tl.convert_liberty_text(once, "upper")
    with pytest.raises(ValueError, match="unsupported tier"):
        tl.convert_liberty_text(stock_text, "middle")
    with pytest.raises(ValueError, match="zero cell"):
        tl.convert_liberty_text("library (empty_lib) {\n  nom_temperature : 25;\n}\n", "bottom")
    with pytest.raises(ValueError, match="unbalanced braces"):
        tl.convert_liberty_text("library (bad) {\n  cell (A) {\n", "bottom")


def test_validate_file_passes_identical_and_reports_planted_diff(tmp_path):
    """L62: byte/SHA-256 validator tested in both directions."""
    ours_text, _ = tl.convert_liberty_text(_make_stock("FF"), "bottom")
    ours = tmp_path / "ours.bottom.lib"
    ref = tmp_path / "ref.bottom.lib"
    ours.write_text(ours_text, encoding="utf-8", newline="\n")
    ref.write_text(ours_text, encoding="utf-8", newline="\n")

    ok_rep = tl.validate_file(ours, ref)
    assert ok_rep["ok"] is True and ok_rep["byte_identical"] is True
    assert ok_rep["ours_sha256"] == ok_rep["ref_sha256"]

    ref.write_text(ours_text.replace("150.25", "150.26"), encoding="utf-8", newline="\n")
    bad_rep = tl.validate_file(ours, ref)
    assert bad_rep["ok"] is False and bad_rep["byte_identical"] is False
    assert "150.25" in bad_rep["first_diff"]["ours"] and "150.26" in bad_rep["first_diff"]["ref"]


def test_build_record_gates_tt_on_a21_byte_check_and_inventory_coverage(tmp_path):
    """A21 + design coverage: TT libs emitted only when FF byte check, ORFS audit, and r1 masters all pass."""
    stock_dir, base_dir, ff_dir = tmp_path / "stock", tmp_path / "base", tmp_path / "ff"
    for d in (stock_dir, base_dir, ff_dir):
        d.mkdir()
    fams = (
        {
            "family": "INVBUF",
            "orfs_ff_file": "asap7sc7p5t_INVBUF_RVT_FF_nldm_220122.lib.gz",
            "orfs_ff_expected_target": "asap7sc7p5t_INVBUF_RVT_FF_nldm_220122.lib.gz",
            "orfs_tt_file": "asap7sc7p5t_INVBUF_RVT_TT_nldm_220122.lib.gz",
            "pin3d_base_ff_file": "asap7sc7p5t_INVBUF_RVT_FF_nldm_220122.lib",
            "pin3d_ff_stem": "asap7sc7p5t_INVBUF_RVT_FF_nldm_220122",
            "tt_out_stem": "asap7sc7p5t_INVBUF_RVT_TT_nldm_220122",
            "orfs_ff_mode": "exact",
        },
    )

    ff_stock, tt_stock = _make_stock("FF"), _make_stock("TT")
    ff_gz = stock_dir / "asap7sc7p5t_INVBUF_RVT_FF_nldm_220122.lib.gz"
    tt_gz = stock_dir / "asap7sc7p5t_INVBUF_RVT_TT_nldm_220122.lib.gz"
    ff_gz.write_bytes(gzip.compress(ff_stock.encode("utf-8")))
    tt_gz.write_bytes(gzip.compress(tt_stock.encode("utf-8")))
    base_ff = base_dir / "asap7sc7p5t_INVBUF_RVT_FF_nldm_220122.lib"
    base_ff.write_text(ff_stock, encoding="utf-8", newline="\n")

    orfs_pins = {ff_gz.name: tl.digest_file(ff_gz), tt_gz.name: tl.digest_file(tt_gz)}
    base_pins = {base_ff.name: tl.digest_file(base_ff)}
    ff_pins = {}
    for tier in tl.TIERS:
        ref_text, _ = tl.convert_liberty_text(ff_stock, tier)
        name = f"asap7sc7p5t_INVBUF_RVT_FF_nldm_220122.{tier}.lib"
        p = ff_dir / name
        p.write_text(ref_text, encoding="utf-8", newline="\n")
        ff_pins[name] = tl.digest_file(p)

    inv_ok = tmp_path / "inv_ok.json"
    inv_ok_sha = _write_inv(inv_ok, {"bottom": ["BUFx10_ASAP7_75t_R_bottom"], "upper": ["BUFx10_ASAP7_75t_R_upper"]})

    # 1. Passing run emits TT outputs, records corner_note, and verifies inventory coverage.
    out_ok = tmp_path / "out_ok"
    m_ok = tl.build_record(
        stock_dir, base_dir, ff_dir, inv_ok, out_ok,
        families=fams, orfs_pins=orfs_pins, pin3d_base_pins=base_pins, pin3d_ff_pins=ff_pins,
        inventory_sha=inv_ok_sha, memory_peak=lambda: 4096,
    )
    assert m_ok["ok"] is True
    assert m_ok["ff_byte_validation_passed"] is True
    assert m_ok["orfs_ff_audit_passed"] is True
    assert m_ok["inventory_coverage_passed"] is True
    assert "mixed corners" in m_ok["corner_note"] and "uniform 25 C / 0.7 V" in m_ok["corner_note"]
    assert len(m_ok["tt_outputs"]) == 2
    assert m_ok["peak_container_bytes"] == 4096

    # 2. Planted missing master in r1 inventory -> refuses to emit TT files and marks manifest failed.
    inv_miss = tmp_path / "inv_miss.json"
    inv_miss_sha = _write_inv(
        inv_miss,
        {"bottom": ["BUFx10_ASAP7_75t_R_bottom", "MISSING_CELL_ASAP7_75t_R_bottom"], "upper": ["BUFx10_ASAP7_75t_R_upper"]},
    )
    out_miss = tmp_path / "out_miss"
    m_miss = tl.build_record(
        stock_dir, base_dir, ff_dir, inv_miss, out_miss,
        families=fams, orfs_pins=orfs_pins, pin3d_base_pins=base_pins, pin3d_ff_pins=ff_pins,
        inventory_sha=inv_miss_sha, memory_peak=lambda: 4096,
    )
    assert m_miss["ok"] is False
    assert m_miss["inventory_coverage_passed"] is False
    assert "MISSING_CELL_ASAP7_75t_R_bottom" in m_miss["error"]
    assert m_miss["tt_outputs"] == {} and not (out_miss / "tt").exists()

    # 3. Planted byte diff in Pin-3D FF ref -> A21 gate blocks TT generation.
    bad_ref = ff_dir / "asap7sc7p5t_INVBUF_RVT_FF_nldm_220122.bottom.lib"
    bad_ref.write_text(bad_ref.read_text(encoding="utf-8").replace("150.25", "999.0"), encoding="utf-8", newline="\n")
    ff_pins[bad_ref.name] = tl.digest_file(bad_ref)
    out_ff_fail = tmp_path / "out_ff_fail"
    m_fail = tl.build_record(
        stock_dir, base_dir, ff_dir, inv_ok, out_ff_fail,
        families=fams, orfs_pins=orfs_pins, pin3d_base_pins=base_pins, pin3d_ff_pins=ff_pins,
        inventory_sha=inv_ok_sha, memory_peak=lambda: 4096,
    )
    assert m_fail["ok"] is False and m_fail["ff_byte_validation_passed"] is False
    assert m_fail["tt_outputs"] == {} and not (out_ff_fail / "tt").exists()


def test_cli_convert_and_validate_exit_codes(tmp_path, capsys):
    stock_path = tmp_path / "stock.lib"
    stock_path.write_text(_make_stock("FF"), encoding="utf-8", newline="\n")
    ours, ref = tmp_path / "ours.bottom.lib", tmp_path / "ref.bottom.lib"
    assert tl.main(["convert", str(stock_path), "bottom", str(ours)]) == 0
    assert tl.main(["convert", str(stock_path), "bottom", str(ref)]) == 0
    assert tl.main(["validate", str(ours), str(ref)]) == 0
    capsys.readouterr()
    ref.write_text(ref.read_text(encoding="utf-8").replace("150.25", "150.26"), encoding="utf-8", newline="\n")
    assert tl.main(["validate", str(ours), str(ref)]) == 1
    out_json = json.loads(capsys.readouterr().out)
    assert out_json["ok"] is False and out_json["byte_identical"] is False


def test_real_orfs_pin3d_and_r1_inventory_full_5_family_build(tmp_path):
    """L89: real stock ORFS NLDM + Pin-3D 51a19d6f git blobs + pinned r1 Ibex inventory.json."""
    orfs_dir = Path("D:/Work/open3d-thermal-ext/orfs-asap7-nldm/NLDM")
    pin_repo = Path("D:/Work/open3d-thermal-ext/pin3d")
    inv_path = Path("D:/Work/open3d-thermal/gates/g2/record/2026-11-22_dry_v4/bundle/inventory.json")
    if not (orfs_dir.is_dir() and (pin_repo / ".git").exists() and inv_path.is_file()):
        pytest.skip("local ORFS NLDM copy, Pin-3D git repo, or r1 inventory.json not present")

    base_dir, ff_dir = tmp_path / "pin3d_base", tmp_path / "pin3d_ff"
    base_dir.mkdir()
    ff_dir.mkdir()
    for spec in tl.RVT_FAMILIES:
        raw_base = subprocess.check_output(
            ["git", "-C", str(pin_repo), "show", f"{tl.PIN3D_COMMIT}:platforms/asap7/lib/NLDM/{spec['pin3d_base_ff_file']}"]
        )
        (base_dir / spec["pin3d_base_ff_file"]).write_bytes(raw_base)
        for tier in tl.TIERS:
            fn = f"{spec['pin3d_ff_stem']}.{tier}.lib"
            raw_t = subprocess.check_output(
                ["git", "-C", str(pin_repo), "show", f"{tl.PIN3D_COMMIT}:platforms/asap7_3D/lib_{tier}/NLDM/{fn}"]
            )
            (ff_dir / fn).write_bytes(raw_t)

    out_dir = tmp_path / "out"
    manifest = tl.build_record(orfs_dir, base_dir, ff_dir, inv_path, out_dir, memory_peak=lambda: 1234)
    assert manifest["ok"] is True
    assert manifest["ff_byte_validation_passed"] is True
    assert manifest["orfs_ff_audit_passed"] is True
    assert manifest["inventory_coverage_passed"] is True
    assert manifest["inventory_coverage"]["tiers"]["bottom"]["required_masters"] == 65
    assert manifest["inventory_coverage"]["tiers"]["upper"]["required_masters"] == 60
    assert len(manifest["tt_outputs"]) == 10
    assert all(v["pvt"] == {"nom_temperature": 25.0, "nom_voltage": 0.7} for v in manifest["tt_outputs"].values())
