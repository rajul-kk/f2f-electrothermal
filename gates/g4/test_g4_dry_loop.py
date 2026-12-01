"""Synthetic unit tests for G4 dry_loop (analytic controls, mesh-hash pin, L88 budget, PLACEHOLDER labels); no Docker."""

import importlib.util
import json
from pathlib import Path

import numpy as np
import pytest
import yaml

_SPEC = importlib.util.spec_from_file_location("g4_dry_loop", Path(__file__).with_name("dry_loop.py"))
loop = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(loop)


def _write_synthetic_bundle(tmp_path):
    """Build tiny 4x4 die (12x12 package) stacks for n16/n16v2 slots and synthetic G92e result."""
    bundle = tmp_path / "bundle"
    pins = {}
    for mesh_case, n_sub in (("n16", 1), ("n16v2", 2)):
        folder = bundle / mesh_case
        folder.mkdir(parents=True)
        doc = {
            "name": f"synth_{mesh_case}",
            "size_um": [12.0, 12.0],
            "grid": [12, 12],
            "ambient_K": 300.0,
            "heat_sink": {"htc": 1e5, "side": "top", "opposite_htc": 0.0},
            "materials": {"silicon": {"k": 130.0, "cv": 1.6e6}},
            "layers": [
                {"name": "upper", "material": "silicon", "thickness_um": 50.0, "die": True,
                 "source_um": 2.0, "source_side": "bottom", "n_sub": n_sub},
                {"name": "bottom", "material": "silicon", "thickness_um": 100.0, "die": True,
                 "source_um": 2.0, "source_side": "top", "n_sub": n_sub},
            ],
        }
        st_path = folder / "stack.yaml"
        st_path.write_text(yaml.safe_dump(doc, sort_keys=False), encoding="utf-8", newline="\n")
        p_bot = np.zeros((12, 12), dtype=float)
        p_up = np.zeros((12, 12), dtype=float)
        p_bot[4:8, 4:8] = 0.001
        p_up[4:8, 4:8] = 0.0008
        pw_path = folder / "power.npz"
        loop.write_npz_atomic(pw_path, bottom=p_bot, upper=p_up)
        pins[mesh_case] = {
            "stack_sha256": loop.digest_file(st_path),
            "power_sha256": loop.digest_file(pw_path),
        }

    g92e_path = tmp_path / "g92e_asap7_result.json"
    g92e_doc = {
        "b": {"windows": {"k0": {"design_leak_W": {
            "25": 2.0e-6, "50": 6.0e-6, "75": 1.8e-5, "100": 4.8e-5, "125": 1.15e-4,
        }}}},
        "c": {"cases": {"k0_nominal": {"leak_share": 0.002}}},
    }
    loop.write_json_atomic(g92e_path, g92e_doc)
    return bundle, pins, g92e_path, loop.digest_file(g92e_path)


def test_control_1tile_and_two_tier_closed_form_margins(tmp_path):
    report = loop.run_controls(tmp_path / "ctl", rtol=1e-4)
    assert report["status"] == "REPORTED_ONLY" and report["bars"] is None
    assert report["all_controls_pass"] is True
    assert report["one_tile"]["pass"] is True
    assert report["uncoupled_two_tier"]["pass"] is True
    assert report["coupled_symmetric_two_tier"]["pass"] is True
    # Coupled per-tier margins must be symmetric and strictly larger than whole-stack margin.
    cpl = report["coupled_symmetric_two_tier"]["measured"]
    assert cpl["bottom"]["s_lo"] > cpl["stack"]["s_hi"]
    assert cpl["bottom"]["s_star"] == pytest.approx(cpl["upper"]["s_star"], rel=1e-4)


def test_operator_stage_pins_mesh_hash_resumes_and_enforces_l88_budget(tmp_path):
    bundle, pins, _, _ = _write_synthetic_bundle(tmp_path)
    op_dir = tmp_path / "operators/n16"

    calls = [0]

    def fake_build(stack, workdir):
        calls[0] += 1
        n = stack.grid[0] // 3
        nt = 2 * n * n
        return np.eye(nt) * 40.0 + np.full((nt, nt), 1.0)

    # Wrong mesh hash must be refused before running.
    with pytest.raises(ValueError, match="SHA-256 mismatch"):
        loop.build_operator(bundle, "n16", op_dir, expected_stack_sha="0" * 64,
                            build_fn=fake_build, memory_peak=lambda: 1024, image=loop.IMAGE)
    assert calls[0] == 0

    # Valid run writes R.npz and receipt; second call resumes without rebuilding (A17).
    assert loop.build_operator(bundle, "n16", op_dir, expected_stack_sha=pins["n16"]["stack_sha256"],
                               build_fn=fake_build, memory_peak=lambda: 1024, image=loop.IMAGE)
    assert calls[0] == 1
    rec = json.loads((op_dir / "receipt.json").read_bytes())
    assert rec["ok"] is True and rec["positivity_ok"] is True and rec["symmetry_max_abs_K_per_W"] == 0.0
    assert rec["cost_projection"]["ram_multiplier"] == loop.L88_RAM_MULTIPLIER

    assert loop.build_operator(bundle, "n16", op_dir, expected_stack_sha=pins["n16"]["stack_sha256"],
                               build_fn=fake_build, memory_peak=lambda: 1024, image=loop.IMAGE)
    assert calls[0] == 1

    # L88 budget refusal fires and still writes a cost receipt without invoking builder.
    def must_not_build(*args, **kwargs):
        raise AssertionError("builder must not run when L88 projected RAM exceeds cap")

    refused_dir = tmp_path / "operators/n16_refused"
    ok = loop.build_operator(bundle, "n16", refused_dir, expected_stack_sha=pins["n16"]["stack_sha256"],
                             build_fn=must_not_build, memory_peak=lambda: 1024, image=loop.IMAGE, mem_cap_bytes=1)
    assert ok is False
    ref_rec = json.loads((refused_dir / "receipt.json").read_bytes())
    assert ref_rec["status"] == "refused-by-budget" and ref_rec["refused_by_budget"] is True
    assert ref_rec["cost_projection"]["exceeds_cap"] is True
    assert not (refused_dir / "R.npz").exists()


def test_margin_stage_computes_mesh_shift_stamps_placeholder_and_refuses_hash_drift(tmp_path):
    bundle, pins, g92e_path, g92e_sha = _write_synthetic_bundle(tmp_path)
    ops_dir = tmp_path / "operators"

    def make_builder(scale):
        def _b(stack, workdir):
            n = stack.grid[0] // 3
            nt = 2 * n * n
            # Symmetric positive operator; bottom (first half) slightly higher thermal resistance than upper.
            r = np.full((nt, nt), 5.0 * scale)
            r += np.diag(np.concatenate([np.full(n * n, 60.0 * scale), np.full(n * n, 40.0 * scale)]))
            return r
        return _b

    assert loop.build_operator(bundle, "n16", ops_dir / "n16", expected_stack_sha=pins["n16"]["stack_sha256"],
                               build_fn=make_builder(1.0), memory_peak=lambda: 1024, image=loop.IMAGE)
    assert loop.build_operator(bundle, "n16v2", ops_dir / "n16v2", expected_stack_sha=pins["n16v2"]["stack_sha256"],
                               build_fn=make_builder(1.02), memory_peak=lambda: 1024, image=loop.IMAGE)

    res_dir = tmp_path / "results"
    summary = loop.run_margin(
        bundle, ops_dir, g92e_path, res_dir,
        pins=pins, g92e_sha=g92e_sha, ambients={"nominal": 300.0}, rtol=1e-3,
    )
    assert summary["status"] == "REPORTED_ONLY" and summary["bars"] is None
    assert summary["placeholder"] == "PLACEHOLDER"
    assert "PLACEHOLDER" in summary["placeholder_note"]
    for mesh_case in ("n16", "n16v2"):
        per_mesh = json.loads((res_dir / f"margin_{mesh_case}.json").read_bytes())
        assert per_mesh["placeholder"] == "PLACEHOLDER"
        assert "PLACEHOLDER" in per_mesh["power_source"]
        assert "PLACEHOLDER" in per_mesh["leakage_corner"]
        nom = per_mesh["ambients"]["nominal"]
        assert nom["placeholder"] == "PLACEHOLDER"
        assert nom["nominal"]["status"] == "converged"
        assert nom["bottom"]["s_lo"] >= nom["stack"]["s_lo"]
        assert nom["upper"]["s_lo"] >= nom["stack"]["s_lo"]

    shift = summary["mesh_shift_n16_to_n16v2"]["nominal"]
    assert shift["placeholder"] == "PLACEHOLDER"
    # Higher resistance on n16v2 (1.02x) must reduce s*.
    assert shift["stack"]["signed_diff"] < 0

    # Changing a mesh stack.yaml after operator build must be refused by run_margin (L85).
    st_v2 = bundle / "n16v2/stack.yaml"
    orig_v2 = st_v2.read_bytes()
    st_v2.write_bytes(orig_v2 + b"# drift\n")
    with pytest.raises(ValueError, match="SHA-256 mismatch"):
        loop.run_margin(bundle, ops_dir, g92e_path, res_dir, pins=pins, g92e_sha=g92e_sha, ambients={"nominal": 300.0})
    st_v2.write_bytes(orig_v2)


def test_coarsen_power_map_conserves_and_maps_coordinates():
    fine = np.zeros((32, 32), dtype=np.float64)
    # Place distinct non-symmetric impulses at (row=2*3+1=7, col=2*5=10) -> coarse (3, 5)
    # and (row=2*14=28, col=2*1+1=3) -> coarse (14, 1) so any transpose fails immediately.
    fine[7, 10] = 1.25e-3
    fine[28, 3] = 2.75e-3
    coarse, rel_err = loop.coarsen_power_map(fine, n_coarse=16)
    assert coarse.shape == (16, 16)
    assert rel_err <= 1e-12
    assert coarse[3, 5] == pytest.approx(1.25e-3, rel=1e-14)
    assert coarse[14, 1] == pytest.approx(2.75e-3, rel=1e-14)
    assert float(coarse.sum()) == pytest.approx(float(fine.sum()), rel=1e-14)
    # Reject negative values.
    bad = fine.copy()
    bad[0, 0] = -1e-6
    with pytest.raises(ValueError, match="invalid power map"):
        loop.coarsen_power_map(bad, n_coarse=16)


def _write_synthetic_g3_record(tmp_path, units=("default", "crc32/w000")):
    g3_dir = tmp_path / "g3_power"
    g3_dir.mkdir()
    manifest_path = g3_dir / "power_manifest.json"
    libs = {"tier.lib": "c" * 64}
    vcds = {u: {"vcd_sha256": f"{i:064x}"} for i, u in enumerate(units) if u != "default"}
    loop.write_json_atomic(manifest_path, {"orfs_image": "orfs@sha256:test", "liberty_sha256": libs, "vcd_units": vcds})
    manifest_sha = loop.digest_file(manifest_path)

    for idx, unit_id in enumerate(units):
        u_dir = g3_dir / "results" / unit_id
        u_dir.mkdir(parents=True)
        scale = 1.0 if unit_id == "default" else 0.4 + 0.1 * idx
        arrays = {}
        for tier in ("bottom", "upper"):
            t_scale = 1.0 if tier == "bottom" else 0.8
            internal = np.full((32, 32), 2.0e-6 * scale * t_scale)
            switching = np.full((32, 32), 1.5e-6 * scale * t_scale)
            leakage = np.full((32, 32), 2.0e-8 * t_scale)
            # Make total deliberately different from internal + switching (includes leakage + offset)
            # so a mutant using total instead of internal + switching changes dyn!
            total = internal + switching + leakage
            arrays[f"{tier}_internal_W"] = internal
            arrays[f"{tier}_switching_W"] = switching
            arrays[f"{tier}_leakage_W"] = leakage
            arrays[f"{tier}_total_W"] = total
        maps_path = u_dir / "maps_32x32.npz"
        loop.write_npz_atomic(maps_path, **arrays)
        loop.write_json_atomic(u_dir / "receipt.json", {
            "unit_id": unit_id, "ok": True, "status": "ok", "maps_sha256": loop.digest_file(maps_path),
            "image": "orfs@sha256:test", "liberty_sha256": libs,
            "vcd_sha256": None if unit_id == "default" else vcds[unit_id]["vcd_sha256"],
        })
    return g3_dir, manifest_sha


def test_g3_loader_and_margin_stage_refuses_tampering_and_summarizes_vs_default(tmp_path):
    g3_dir, g3_sha = _write_synthetic_g3_record(tmp_path)
    # Verify dyn = internal + switching (NOT total which includes leakage).
    dyn, leak_anchor, meta = loop.load_g3_unit_power(g3_dir, "default", n_coarse=16, expected_manifest_sha=g3_sha)
    assert dyn.shape == (512,) and leak_anchor.shape == (512,)
    expected_bot_dyn = 4 * (2.0e-6 + 1.5e-6)  # 2x2 sum of internal + switching
    assert dyn[0] == pytest.approx(expected_bot_dyn, rel=1e-12)
    assert leak_anchor[0] == pytest.approx(4 * 2.0e-8, rel=1e-12)
    assert meta["unit_id"] == "default"

    # Tampered npz must be refused (L85).
    npz_path = g3_dir / "results/default/maps_32x32.npz"
    orig_npz = npz_path.read_bytes()
    npz_path.write_bytes(orig_npz + b"tamper")
    with pytest.raises(ValueError, match="SHA-256 mismatch"):
        loop.load_g3_unit_power(g3_dir, "default", n_coarse=16, expected_manifest_sha=g3_sha)
    npz_path.write_bytes(orig_npz)

    # Failed receipt must be refused.
    rec_path = g3_dir / "results/crc32/w000/receipt.json"
    orig_rec = rec_path.read_bytes()
    bad_rec = json.loads(orig_rec)
    bad_rec["ok"] = False
    loop.write_json_atomic(rec_path, bad_rec)
    with pytest.raises(ValueError, match="failed or mismatched receipt"):
        loop.load_g3_unit_power(g3_dir, "crc32/w000", n_coarse=16, expected_manifest_sha=g3_sha)
    rec_path.write_bytes(orig_rec)

    # End-to-end G3 margin unit + summary with synthetic 16x16 operators (512x512).
    ops_dir = tmp_path / "ops_16"
    op_pins = {}
    for mesh_case, scale in (("n16", 1.0), ("n16v2", 1.01)):
        m_dir = ops_dir / mesh_case
        m_dir.mkdir(parents=True)
        r_mat = 1.0e3 * np.full((512, 512), 2.0 * scale) + 1.0e3 * np.diag(
            np.concatenate([np.full(256, 80.0 * scale), np.full(256, 50.0 * scale)])
        )
        r_path = m_dir / "R.npz"
        loop.write_npz_atomic(r_path, R=r_mat, dies=np.array(loop.DIES), die_n=np.array(16), ambient_K=np.array(300.0))
        r_sha = loop.digest_file(r_path)
        st_sha = "a" * 64 if mesh_case == "n16" else "b" * 64
        loop.write_json_atomic(m_dir / "receipt.json", {
            "ok": True, "mesh_case": mesh_case, "positivity_ok": True,
            "stack_sha256": st_sha, "R_sha256": r_sha,
        })
        op_pins[mesh_case] = {"stack_sha256": st_sha, "R_sha256": r_sha}

    _, _, g92e_path, g92e_sha = _write_synthetic_bundle(tmp_path / "g92e_only")
    res_dir = tmp_path / "g3_margins"
    units = ("default", "crc32/w000")
    for u in units:
        assert loop.run_g3_unit_margin(
            g3_dir, ops_dir, g92e_path, u, res_dir / u,
            operator_pins=op_pins, g3_manifest_sha=g3_sha, g92e_sha=g92e_sha,
            ambients={"nominal": 300.0}, rtol=1e-2, memory_peak=lambda: 2048, image=loop.IMAGE,
        )
    summary = loop.summarize_g3_margins(
        res_dir, units=units, ambients={"nominal": 300.0}, g3_manifest_sha=g3_sha, g92e_sha=g92e_sha,
        operator_pins=op_pins,
    )
    # A unit receipt from a different operator, or one that doesn't match the manifest, must be refused.
    with pytest.raises(ValueError, match="mismatched receipt"):
        loop.summarize_g3_margins(res_dir, units=units, ambients={"nominal": 300.0}, g3_manifest_sha=g3_sha,
                                  g92e_sha=g92e_sha)
    swapped = json.loads(rec_path.read_bytes())
    swapped["vcd_sha256"] = "d" * 64
    loop.write_json_atomic(rec_path, swapped)
    with pytest.raises(ValueError, match="pinned power manifest"):
        loop.load_g3_unit_power(g3_dir, "crc32/w000", n_coarse=16, expected_manifest_sha=g3_sha)
    rec_path.write_bytes(orig_rec)
    assert summary["status"] == "REPORTED_ONLY" and summary["bars"] is None
    assert "PLACEHOLDER" in summary["leakage_corner"]
    assert "PLACEHOLDER" not in summary["power_source"]
    amb = summary["ambients"]["nominal"]
    assert amb["relative_to_default"]["default"]["n16"]["stack"]["ratio_vs_default"] == pytest.approx(1.0)
    # crc32/w000 has lower dynamic power than default, so its margin must exceed default's.
    assert amb["relative_to_default"]["crc32/w000"]["n16"]["stack"]["ratio_vs_default"] > 1.0
    assert amb["mesh_shift_n16_to_n16v2"]["default"]["stack"]["signed_diff"] < 0
    # New B2/B3/certificate fields are populated on per-unit margin JSONs and carried into new summaries.
    u_doc = json.loads((res_dir / "crc32/w000/margin_n16.json").read_bytes())
    assert u_doc["operator_positivity_ok"] is True
    assert u_doc["operator_R_projected_min_K_per_W"] >= 0.0
    assert u_doc["leakage_table_positive_nondecreasing"] is True
    nom_a = u_doc["ambients"]["nominal"]
    assert nom_a["nominal"]["picard_status"] == "converged"
    assert nom_a["nominal"]["newton_picard_max_abs_K"] <= 1e-6
    assert nom_a["nominal"]["upper_solution_certified"] is True
    for scope in ("stack", "bottom", "upper"):
        assert nom_a[scope]["s_lo_upper_solution_certified"] is True
        assert nom_a[scope]["s_hi_tarski_runaway_certified"] is True
        assert nom_a[scope]["not_converged_probes"] == 0
        assert nom_a[scope]["rho_at_s_lo"] > 0.0
    assert nom_a["certificates"]["all_converged_have_upper_solution"] is True
    assert nom_a["certificates"]["all_runaway_have_tarski"] is True
    assert nom_a["certificates"]["not_converged_probes"] == 0
    assert "newton_picard_max_abs_K" in amb["units"]["crc32/w000"]["n16"]


def test_power_source_table_carries_units_and_cli_enforces_row_membership(capsys):
    assert len(loop.G3_POWER_SOURCES["v2-ff"][3]) == 9
    assert len(loop.G3_POWER_SOURCES["v3-tt"][3]) == 9
    assert len(loop.G3_POWER_SOURCES["v4-tt-test"][3]) == 17
    assert loop.G3_POWER_SOURCES["v4-tt-test"][0] == loop.G3_POWER_V4_MANIFEST_SHA
    assert loop.main(["list-units", "--power-source", "v4-tt-test"]) == 0
    listed = capsys.readouterr().out.strip().splitlines()
    assert tuple(listed) == loop.G3_TEST_UNITS
    # A v2/v3 unit must be rejected when --power-source v4-tt-test is selected.
    with pytest.raises(SystemExit) as exc:
        loop.main([
            "margin-g3-unit", "g3", "ops", "g92e.json", "crc32/w000", "out",
            "--power-source", "v4-tt-test",
        ])
    assert exc.value.code == 2
