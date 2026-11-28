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
