"""Synthetic unit tests for G3 stage 2 OpenSTA power parser, tier join, 32x32 binning, and hash pins; no Docker."""

import importlib.util
import json
from pathlib import Path

import pytest

_SPEC = importlib.util.spec_from_file_location("g3_power", Path(__file__).with_name("power.py"))
pwr = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(pwr)

SYNTH_RECTS = [
    {"name": "u0", "tier": "bottom", "master": "INVx1_bottom", "rect_um": [2.0, 3.0, 2.0, 1.0]},
    {"name": r"u1\[0\]", "tier": "upper", "master": "INVx1_upper", "rect_um": [10.0, 12.0, 1.5, 2.0]},
    {"name": "u2__SPLITBUF__0", "tier": "bottom", "master": "DFFx1_bottom", "rect_um": [50.0, 50.0, 2.3, 2.3]},
]

SYNTH_VCD_REPORT = (
    "Annotated 995 pin activities.\n"
    "vcd         995\n"
    "unannotated   5\n"
    "Group                      Internal      Switching        Leakage          Total\n"
    "--------------------------------------------------------------------------------\n"
    "Total                3.50000000e-03 2.50000000e-03 3.00000000e-06 6.00300000e-03 100.0%\n"
    "       Internal      Switching        Leakage          Total\n"
    "------------------------------------------------------------\n"
    " 1.00000000e-03 5.00000000e-04 1.00000000e-06 1.50100000e-03 u0\n"
    " 1.50000000e-03 1.00000000e-03 1.00000000e-06 2.50100000e-03 u1\\[0\\]\n"
    " 1.00000000e-03 1.00000000e-03 1.00000000e-06 2.00100000e-03 u2__SPLITBUF__0\n"
    "POWER_COMPLETE\n"
)

SYNTH_DEFAULT_REPORT = (
    "ACTIVITY_SETTINGS mode=default input_activity=0.2 input_duty=0.5 reg_out_pins=1938 reg_activity=0.2 reg_duty=0.5\n"
    "Total                3.50000000e-03 2.50000000e-03 3.00000000e-06 6.00300000e-03 100.0%\n"
    " 1.00000000e-03 5.00000000e-04 1.00000000e-06 1.50100000e-03 u0\n"
    " 1.50000000e-03 1.00000000e-03 1.00000000e-06 2.50100000e-03 u1[0]\n"
    " 1.00000000e-03 1.00000000e-03 1.00000000e-06 2.00100000e-03 u2__SPLITBUF__0\n"
    "POWER_COMPLETE\n"
)


def test_coverage_parser_accepts_good_report_and_flags_low_or_unmatched():
    cov = pwr.parse_annotation_coverage(SYNTH_VCD_REPORT)
    assert cov["annotated_pins"] == 995
    assert cov["unannotated_pins"] == 5
    assert cov["coverage_fraction"] == pytest.approx(0.995)
    assert cov["meets_99pct_proposal"] is True
    assert cov["unmatched_scopes"] == []

    # Below 99% must set meets_99pct_proposal=False.
    low_cov = pwr.parse_annotation_coverage("Annotated 980 pin activities.\nvcd 980\nunannotated 20\n")
    assert low_cov["meets_99pct_proposal"] is False

    # Unmatched scope warning must be recorded and fail meets_99pct_proposal.
    warn_cov = pwr.parse_annotation_coverage(
        "Warning: scope tb/dut/missing not found\nAnnotated 1000 pin activities.\nvcd 1000\nunannotated 0\n"
    )
    assert len(warn_cov["unmatched_scopes"]) == 1
    assert warn_cov["meets_99pct_proposal"] is False

    # Pins annotated other than from the VCD don't count toward coverage.
    fallback = pwr.parse_annotation_coverage("Annotated 1000 pin activities.\nvcd 0\nunannotated 0\n")
    assert fallback["coverage_fraction"] == 0.0 and fallback["meets_99pct_proposal"] is False
    with pytest.raises(ValueError, match="vcd annotation count"):
        pwr.parse_annotation_coverage("Annotated 1000 pin activities.\nunannotated 0\n")

    # Missing annotation counts must raise.
    with pytest.raises(ValueError, match="missing activity annotation"):
        pwr.parse_annotation_coverage("Total 1 1 1 3\nPOWER_COMPLETE\n")


def test_join_tier_split_and_32x32_map_conservation():
    raw_inst, meta = pwr.parse_power_report(SYNTH_VCD_REPORT, is_vcd=True)
    assert meta["instance_count"] == 3
    joined, tier_totals = pwr.join_power_to_tiers(raw_inst, SYNTH_RECTS)
    assert tier_totals["bottom"]["total"] == pytest.approx(3.502e-3, rel=1e-12)
    assert tier_totals["upper"]["total"] == pytest.approx(2.501e-3, rel=1e-12)

    maps, conservation = pwr.bin_tier_power_maps(joined, n=32)
    for tier in ("bottom", "upper"):
        for cat in pwr.CATEGORIES:
            assert maps[tier][cat].shape == (32, 32)
            assert conservation[tier][cat]["rel_err"] <= 1e-12
            assert float(maps[tier][cat].sum()) == pytest.approx(tier_totals[tier][cat], rel=1e-12)

    # Missing positive completion marker must fail (L67/L72).
    with pytest.raises(ValueError, match="POWER_COMPLETE"):
        pwr.parse_power_report(SYNTH_VCD_REPORT.replace("POWER_COMPLETE", ""), is_vcd=True)

    # Unmatched instance name in report must fail join.
    bad_inst = {**raw_inst, "rogue_cell": (1e-4, 0.0, 0.0, 1e-4)}
    with pytest.raises(ValueError, match="join mismatch"):
        pwr.join_power_to_tiers(bad_inst, SYNTH_RECTS)


def test_power_unit_resumes_and_refuses_changed_vcd_or_liberty_hash(tmp_path):
    odb = tmp_path / "6_final.odb"
    sdc = tmp_path / "6_final.sdc"
    spef = tmp_path / "6_final.spef"
    lib_b = tmp_path / "bottom.lib"
    lib_u = tmp_path / "upper.lib"
    vcd = tmp_path / "w000.vcd"
    for p, txt in ((odb, "odb"), (sdc, "sdc"), (spef, "spef"), (lib_b, "lib_b"), (lib_u, "lib_u"), (vcd, "#0\n")):
        p.write_text(txt, encoding="utf-8", newline="\n")
    lib_pins = {"bottom.lib": pwr.digest_file(lib_b), "upper.lib": pwr.digest_file(lib_u)}
    vcd_sha = pwr.digest_file(vcd)

    calls = [0]

    def fake_sta_vcd(tcl_path, log_path, *, timeout):
        calls[0] += 1
        assert "read_vcd -scope tb/dut" in Path(tcl_path).read_text(encoding="utf-8")
        Path(log_path).write_text(SYNTH_VCD_REPORT, encoding="utf-8", newline="\n")
        return 0

    out_dir = tmp_path / "out_vcd"
    assert pwr.run_power_unit(
        "crc32/w000", odb, sdc, spef, [lib_b, lib_u], SYNTH_RECTS, out_dir,
        vcd_path=vcd, vcd_sha256=vcd_sha, liberty_pins=lib_pins,
        run_sta=fake_sta_vcd, memory_peak=lambda: 2048, image=pwr.ORFS_IMAGE,
    )
    assert calls[0] == 1
    rec = json.loads((out_dir / "receipt.json").read_bytes())
    assert rec["ok"] is True and rec["meta"]["annotation"]["meets_99pct_proposal"] is True

    # Resume skips re-running OpenSTA (A17).
    assert pwr.run_power_unit(
        "crc32/w000", odb, sdc, spef, [lib_b, lib_u], SYNTH_RECTS, out_dir,
        vcd_path=vcd, vcd_sha256=vcd_sha, liberty_pins=lib_pins,
        run_sta=fake_sta_vcd, memory_peak=lambda: 2048, image=pwr.ORFS_IMAGE,
    )
    assert calls[0] == 1

    # Default arm records r1 activity settings.
    def fake_sta_default(tcl_path, log_path, *, timeout):
        assert "set_power_activity -input -activity 0.2 -duty 0.5" in Path(tcl_path).read_text(encoding="utf-8")
        Path(log_path).write_text(SYNTH_DEFAULT_REPORT, encoding="utf-8", newline="\n")
        return 0

    out_def = tmp_path / "out_default"
    assert pwr.run_power_unit(
        "default", odb, sdc, spef, [lib_b, lib_u], SYNTH_RECTS, out_def,
        liberty_pins=lib_pins, run_sta=fake_sta_default, memory_peak=lambda: 2048, image=pwr.ORFS_IMAGE,
    )
    def_rec = json.loads((out_def / "receipt.json").read_bytes())
    assert def_rec["meta"]["activity_settings"]["reg_out_pins"] == 1938

    # Changed VCD bytes must be refused (L85).
    vcd.write_text("#0\n#1200\n", encoding="utf-8", newline="\n")
    with pytest.raises(ValueError, match="SHA-256 mismatch"):
        pwr.run_power_unit(
            "crc32/w000", odb, sdc, spef, [lib_b, lib_u], SYNTH_RECTS, tmp_path / "out_bad_vcd",
            vcd_path=vcd, vcd_sha256=vcd_sha, liberty_pins=lib_pins,
            run_sta=fake_sta_vcd, memory_peak=lambda: 2048, image=pwr.ORFS_IMAGE,
        )

    # Changed Liberty bytes must be refused (L85).
    lib_b.write_text("tampered_lib\n", encoding="utf-8", newline="\n")
    with pytest.raises(ValueError, match="Liberty 'bottom.lib' SHA-256 mismatch"):
        pwr.run_power_unit(
            "default", odb, sdc, spef, [lib_b, lib_u], SYNTH_RECTS, tmp_path / "out_bad_lib",
            liberty_pins=lib_pins, run_sta=fake_sta_default, memory_peak=lambda: 2048, image=pwr.ORFS_IMAGE,
        )
