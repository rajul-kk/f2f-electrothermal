"""Unit tests for tools/f2fet: stack, power, operator cache/corruption, margin, hash verification, CLI checks."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest
import yaml

TOOLS_DIR = Path(__file__).resolve().parents[1]
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

import f2fet
from f2fet import _g2 as g2
from f2fet import _g4 as g4
from f2fet import cli, margin, operator, perron, stack_power, sweep
from opentsense.stack import model


def _write_synth_stack(path: Path, *, lid_widths: int = 3, die_n: int = 4) -> tuple[Path, str]:
    grid_n = lid_widths * die_n
    offset = ((lid_widths - 1) * die_n) // 2
    rect = [float(offset), float(offset), float(die_n), float(die_n)]
    doc = {
        "name": f"synth_lw{lid_widths}_n{die_n}",
        "size_um": [float(grid_n), float(grid_n)],
        "grid": [grid_n, grid_n],
        "ambient_K": 300.0,
        "heat_sink": {"htc": 1e5, "side": "top", "opposite_htc": 0.0},
        "materials": {"silicon": {"k": 130.0, "cv": 1.6e6}, "air": {"k": 0.026, "cv": 1200.0}},
        "layers": [
            {
                "name": "upper",
                "material": "air",
                "thickness_um": 50.0,
                "die": True,
                "source_um": 2.0,
                "source_side": "bottom",
                "n_sub": 1,
                "regions": [{"material": "silicon", "rect_um": rect}],
            },
            {
                "name": "bottom",
                "material": "air",
                "thickness_um": 100.0,
                "die": True,
                "source_um": 2.0,
                "source_side": "top",
                "n_sub": 1,
                "regions": [{"material": "silicon", "rect_um": rect}],
            },
        ],
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    g4.atomic_bytes(path, yaml.safe_dump(doc, sort_keys=False).encode("utf-8"))
    return path, g4.digest_file(path)


def _write_synth_g3_record(root: Path, unit_id: str = "prog/w000") -> tuple[Path, str]:
    g3_dir = root / "g3_rec"
    unit_dir = g3_dir / "results" / unit_id
    unit_dir.mkdir(parents=True, exist_ok=True)
    n_fine = 32
    maps_path = unit_dir / "maps_32x32.npz"
    arrays = {}
    totals = {}
    for tier, scale in (("bottom", 1.0), ("upper", 0.7)):
        internal = np.full((n_fine, n_fine), 1e-5 * scale, dtype=np.float64)
        switching = np.full((n_fine, n_fine), 5e-6 * scale, dtype=np.float64)
        leakage = np.full((n_fine, n_fine), 2e-7 * scale, dtype=np.float64)
        total = internal + switching + leakage
        arrays[f"{tier}_internal_W"] = internal
        arrays[f"{tier}_switching_W"] = switching
        arrays[f"{tier}_leakage_W"] = leakage
        arrays[f"{tier}_total_W"] = total
        totals[tier] = {
            "internal": float(internal.sum()),
            "switching": float(switching.sum()),
            "leakage": float(leakage.sum()),
            "total": float(total.sum()),
        }
    g4.write_npz_atomic(maps_path, **arrays)
    maps_sha = g4.digest_file(maps_path)
    vcd_sha = "a" * 64
    lib_sha = "b" * 64
    img = "orfs:test"
    rec = {
        "ok": True,
        "status": "ok",
        "unit_id": unit_id,
        "image": img,
        "liberty_sha256": lib_sha,
        "vcd_sha256": vcd_sha,
        "maps_sha256": maps_sha,
        "tier_totals_W": totals,
    }
    g4.write_json_atomic(unit_dir / "receipt.json", rec)
    man = {
        "corner": "tt",
        "archive_sha256": g2.ARCHIVE_SHA,
        "orfs_image": img,
        "dry_plan_sha256": "c" * 64,
        "liberty_sha256": lib_sha,
        "vcd_units": {unit_id: {"program": "prog", "window_index": 0, "vcd_sha256": vcd_sha}},
    }
    man_path = g3_dir / "power_manifest.json"
    g4.write_json_atomic(man_path, man)
    return g3_dir, g4.digest_file(man_path)


def _write_synth_g92e(path: Path) -> tuple[Path, str]:
    doc = {
        "b": {
            "windows": {
                "k0": {
                    "design_leak_W": {
                        "25": 2.0e-6,
                        "50": 6.0e-6,
                        "75": 1.8e-5,
                        "100": 4.8e-5,
                        "125": 1.15e-4,
                    }
                }
            }
        },
        "c": {"cases": {"k0_nominal": {"leak_share": 0.002}}},
    }
    g4.write_json_atomic(path, doc)
    return path, g4.digest_file(path)


def test_stack_reproduces_g2_and_g4_pins(tmp_path):
    """Done-check 1: n16 nominal and n16v2 nominal match G4 G2_DRY_V3_PINS and G2 dry_v6 bundle.sha256."""
    r16 = stack_power.build_f2f_stack(tmp_path / "n16", n=16, sublayer_factor=1)
    assert r16["stack_sha256"] == g4.G2_DRY_V3_PINS["n16"]["stack_sha256"]
    assert f2fet.read_sha256_sidecar(tmp_path / "n16" / "stack.yaml.sha256") == r16["stack_sha256"]

    rv2 = stack_power.build_f2f_stack(tmp_path / "n16v2", n=16, sublayer_factor=2)
    assert rv2["stack_sha256"] == g4.G2_DRY_V3_PINS["n16v2"]["stack_sha256"]
    assert rv2["stack_sha256"].startswith("f5621bd0")


def test_stack_custom_die_side_bond_fraction_and_arg_checks(tmp_path):
    res = stack_power.build_f2f_stack(
        tmp_path / "custom", n=16, die_side_um=1000.0, beol_k=1.2, bond_metal_fraction=0.1
    )
    assert res["die_side_um"] == 1000.0
    assert res["bond_metal_fraction"] == 0.1
    assert res["size_um"] == [3000.0, 3000.0]

    with pytest.raises(ValueError, match="at most one"):
        stack_power.build_f2f_stack(tmp_path / "bad1", hybrid_R_mm2K_W=1.2, bond_metal_fraction=0.1)
    with pytest.raises(ValueError, match="bond_metal_fraction"):
        stack_power.build_f2f_stack(tmp_path / "bad2", bond_metal_fraction=1.5)
    with pytest.raises(ValueError, match="die_side_um"):
        stack_power.build_f2f_stack(tmp_path / "bad3", die_side_um=-10.0)
    with pytest.raises(ValueError, match="16, 32 or 64"):
        stack_power.build_f2f_stack(tmp_path / "bad4", n=8)
    with pytest.raises(ValueError, match="lid_widths"):
        stack_power.build_f2f_stack(tmp_path / "bad5", lid_widths=1)


def test_power_g3_hash_verification_and_uniform_checks(tmp_path):
    g3_dir, man_sha = _write_synth_g3_record(tmp_path)

    # Missing authentication refuses.
    with pytest.raises(ValueError, match="requires --power-source or --manifest-sha"):
        stack_power.build_power_g3(g3_dir, "prog/w000", tmp_path / "p_noauth")

    # Wrong manifest hash refuses.
    with pytest.raises(ValueError, match="SHA-256 mismatch"):
        stack_power.build_power_g3(g3_dir, "prog/w000", tmp_path / "p_badsha", manifest_sha="0" * 64)

    # Valid G3 single unit succeeds and conserves total power.
    out = stack_power.build_power_g3(g3_dir, "prog/w000", tmp_path / "p_ok", n=16, manifest_sha=man_sha)
    assert out["mode"] == "g3" and out["n"] == 16
    assert f2fet.read_sha256_sidecar(tmp_path / "p_ok" / "power.npz.sha256") == out["power_sha256"]

    # G3 all-units path reuses dry_stack.load_g3_workload_maps and refuses wrong manifest hash.
    with pytest.raises(ValueError, match="SHA-256 mismatch"):
        stack_power.build_power_g3_all(g3_dir, tmp_path / "all_bad", manifest_sha="0" * 64)
    idx = stack_power.build_power_g3_all(g3_dir, tmp_path / "all_ok", manifest_sha=man_sha)
    assert len(idx["cases"]) == 1 and idx["cases"][0]["unit_id"] == "prog/w000"

    # Tampered maps_32x32.npz refuses.
    maps_path = g3_dir / "results" / "prog/w000" / "maps_32x32.npz"
    maps_path.write_bytes(maps_path.read_bytes() + b"\x00")
    with pytest.raises(ValueError, match="SHA-256 mismatch"):
        stack_power.build_power_g3(g3_dir, "prog/w000", tmp_path / "p_tampered", manifest_sha=man_sha)

    # Uniform power conservation and argument checks.
    uni = stack_power.build_power_uniform(
        tmp_path / "uni", density_W_mm2=2.0, die_side_um=1000.0, n=16, bottom_fraction=0.6, leak_share=0.05
    )
    assert uni["total_W"] == pytest.approx(2.0, rel=1e-12)
    assert uni["tier_power_W"]["bottom"]["total"] == pytest.approx(1.2, rel=1e-12)
    assert uni["tier_power_W"]["bottom"]["leak"] == pytest.approx(0.06, rel=1e-12)
    with pytest.raises(ValueError, match="density_W_mm2"):
        stack_power.build_power_uniform(tmp_path / "uni_bad1", density_W_mm2=0.0)
    with pytest.raises(ValueError, match="bottom_fraction"):
        stack_power.build_power_uniform(tmp_path / "uni_bad2", density_W_mm2=1.0, bottom_fraction=1.2)
    with pytest.raises(ValueError, match="leak_share"):
        stack_power.build_power_uniform(tmp_path / "uni_bad3", density_W_mm2=1.0, leak_share=-0.1)


def test_operator_cache_hit_miss_corruption_and_hash_refusal(tmp_path):
    st_path, st_sha = _write_synth_stack(tmp_path / "stack" / "stack.yaml")
    cache_dir = tmp_path / "cache"
    calls = [0]

    def fake_build(stack, workdir):
        calls[0] += 1
        n = stack.grid[0] // 3
        nt = 2 * n * n
        return np.eye(nt) * 50.0 + np.full((nt, nt), 2.0)

    # Hash mismatch on stack.yaml refuses before running solver.
    with pytest.raises(ValueError, match="SHA-256 mismatch"):
        operator.build_or_load_operator(
            st_path,
            solver="pact",
            cache_dir=cache_dir,
            expected_stack_sha="0" * 64,
            build_fn=fake_build,
            memory_peak=lambda: 1024,
            image=f2fet.IMAGE,
        )
    assert calls[0] == 0

    # Unpinned image refuses before running solver.
    with pytest.raises(ValueError, match="unpinned image"):
        operator.build_or_load_operator(
            st_path,
            solver="pact",
            cache_dir=cache_dir,
            build_fn=fake_build,
            memory_peak=lambda: 1024,
            image="sha256:" + "1" * 64,
        )
    assert calls[0] == 0

    # First call: cache miss -> builds once and populates cache + out_dir.
    ok1, rec1 = operator.build_or_load_operator(
        st_path,
        solver="pact",
        cache_dir=cache_dir,
        out_dir=tmp_path / "out1",
        expected_stack_sha=st_sha,
        build_fn=fake_build,
        memory_peak=lambda: 1024,
        image=f2fet.IMAGE,
    )
    assert ok1 is True and rec1["cache_hit"] is False and calls[0] == 1

    # Second call with same key: cache hit -> builder NOT called.
    ok2, rec2 = operator.build_or_load_operator(
        st_path,
        solver="pact",
        cache_dir=cache_dir,
        out_dir=tmp_path / "out2",
        expected_stack_sha=st_sha,
        build_fn=fake_build,
        memory_peak=lambda: 1024,
        image=f2fet.IMAGE,
    )
    assert ok2 is True and rec2["cache_hit"] is True and calls[0] == 1
    assert rec2["R_sha256"] == rec1["R_sha256"]

    # Different solver -> different cache key -> cache miss.
    ok_ice, rec_ice = operator.build_or_load_operator(
        st_path,
        solver="ice",
        cache_dir=cache_dir,
        build_fn=fake_build,
        memory_peak=lambda: 1024,
        image=f2fet.IMAGE,
    )
    assert ok_ice is True and rec_ice["cache_hit"] is False and calls[0] == 2
    assert rec_ice["cache_key"] != rec1["cache_key"]

    # 3D-ICE without D4 is its own entry, so --no-d4 on a warm cache still builds and checks symmetry.
    ok_nod4, rec_nod4 = operator.build_or_load_operator(
        st_path, solver="ice", cache_dir=cache_dir, out_dir=tmp_path / "out_nod4", use_d4=False,
        build_fn=fake_build, memory_peak=lambda: 1024, image=f2fet.IMAGE,
    )
    assert ok_nod4 and rec_nod4["cache_hit"] is False and calls[0] == 3
    assert rec_nod4["use_d4"] is False and rec_nod4["cache_key"] != rec_ice["cache_key"]
    # An out_dir written in the other mode is refused, not reused.
    with pytest.raises(ValueError, match="cache_key mismatch"):
        operator.build_or_load_operator(
            st_path, solver="ice", out_dir=tmp_path / "out_nod4", use_d4=True,
            build_fn=fake_build, memory_peak=lambda: 1024, image=f2fet.IMAGE,
        )

    # Corrupt cached R.npz -> REFUSES on hash mismatch, does NOT rebuild.
    entry_dir = cache_dir / rec1["cache_key"]
    r_cached = entry_dir / "R.npz"
    orig_bytes = r_cached.read_bytes()
    r_cached.write_bytes(orig_bytes[:-1] + bytes([orig_bytes[-1] ^ 0xFF]))
    with pytest.raises(ValueError, match="SHA-256 mismatch"):
        operator.build_or_load_operator(
            st_path,
            solver="pact",
            cache_dir=cache_dir,
            build_fn=fake_build,
            memory_peak=lambda: 1024,
            image=f2fet.IMAGE,
        )
    assert calls[0] == 3

    # Restore R.npz, corrupt receipt.json -> refuses.
    r_cached.write_bytes(orig_bytes)
    (entry_dir / "receipt.json").write_text("{bad json", encoding="utf-8")
    with pytest.raises(ValueError, match="corrupted operator cache entry"):
        operator.build_or_load_operator(
            st_path,
            solver="pact",
            cache_dir=cache_dir,
            build_fn=fake_build,
            memory_peak=lambda: 1024,
            image=f2fet.IMAGE,
        )
    assert calls[0] == 3

    # L88 budget refusal writes receipt to out_dir and leaves cache unpolluted.
    st2_path, _ = _write_synth_stack(tmp_path / "stack2" / "stack.yaml", lid_widths=2, die_n=4)
    ok_ref, rec_ref = operator.build_or_load_operator(
        st2_path,
        solver="pact",
        cache_dir=cache_dir,
        out_dir=tmp_path / "refused_out",
        build_fn=lambda *_: (_ for _ in ()).throw(AssertionError("must not run")),
        memory_peak=lambda: 1024,
        image=f2fet.IMAGE,
        mem_cap_bytes=1,
    )
    assert ok_ref is False and rec_ref["status"] == "refused-by-budget"
    assert not (cache_dir / rec_ref["cache_key"]).exists()
    assert (tmp_path / "refused_out" / "receipt.json").is_file()


def test_ice_d4_operator_matches_full_solve(tmp_path):
    """D4 symmetry reconstruction on a symmetric two-tier 4x4 stack matches full 32-impulse solve exactly."""
    st_path, _ = _write_synth_stack(tmp_path / "sym" / "stack.yaml", lid_widths=3, die_n=4)
    from opentsense.stack import model

    stack = model.load(st_path)
    calls_d4, calls_full = [0], [0]

    def mock_3dice(counter):
        def _run(st, power, workdir, timeout=900.0):
            counter[0] += 1
            ny, nx = st.grid[1], st.grid[0]
            ys, xs = np.mgrid[0:ny, 0:nx]
            out = {}
            for dst in ("bottom", "upper"):
                field = np.full((ny, nx), st.ambient_K, dtype=np.float64)
                for src in ("bottom", "upper"):
                    nz = np.argwhere(power[src] > 0)
                    for r, c in nz:
                        dist2 = (ys - r) ** 2 + (xs - c) ** 2
                        same = 1.0 if src == dst else 0.6
                        tier_bias = 1.1 if src == "bottom" else 0.9
                        field += power[src][r, c] * same * tier_bias * 40.0 / (1.0 + 0.5 * dist2)
                out[dst] = field
            return out
        return _run

    r_d4 = operator.build_ice_operator(stack, tmp_path / "wd_d4", use_d4=True, run_3dice_fn=mock_3dice(calls_d4))
    r_full = operator.build_ice_operator(stack, tmp_path / "wd_full", use_d4=False, run_3dice_fn=mock_3dice(calls_full))
    assert calls_d4[0] == 6   # 2 tiers * 3 wedge cells for n=4
    assert calls_full[0] == 32  # 2 tiers * 16 cells
    assert np.allclose(r_d4, r_full, rtol=0.0, atol=1e-13)


def test_margin_end_to_end_and_hash_refusals(tmp_path):
    st_path, st_sha = _write_synth_stack(tmp_path / "st" / "stack.yaml", lid_widths=3, die_n=4)
    op_dir = tmp_path / "op"
    ok, op_rec = operator.build_or_load_operator(
        st_path,
        solver="pact",
        out_dir=op_dir,
        expected_stack_sha=st_sha,
        build_fn=lambda st, wd: np.eye(32) * 40.0 + np.full((32, 32), 1.0),
        memory_peak=lambda: 1024,
        image=f2fet.IMAGE,
    )
    assert ok is True

    pw_dir = tmp_path / "pw"
    pw_meta = stack_power.build_power_uniform(
        pw_dir, density_W_mm2=100.0, die_side_um=100.0, n=4, bottom_fraction=0.5, leak_share=0.01
    )
    g92e_path, g92e_sha = _write_synth_g92e(tmp_path / "g92e.json")

    doc = margin.run_margin(
        op_dir,
        pw_dir,
        g92e_path,
        tmp_path / "m_ok",
        ambients="nominal=300,hot=358.15",
        expected_operator_sha=op_rec["R_sha256"],
        expected_stack_sha=st_sha,
        expected_power_sha=pw_meta["power_sha256"],
        expected_leak_curve_sha=g92e_sha,
        memory_peak=lambda: 2048,
    )
    assert doc["status"] == "ok"
    assert set(doc["ambients"]) == {"nominal", "hot"}
    assert doc["ambients"]["nominal"]["stack"]["s_star"] > doc["ambients"]["hot"]["stack"]["s_star"]
    assert doc["ambients"]["nominal"]["certificates"]["all_converged_have_upper_solution"] is True
    assert doc["ambients"]["nominal"]["certificates"]["all_runaway_have_tarski"] is True

    # Wrong operator hash refuses.
    with pytest.raises(ValueError, match="operator R_sha256 mismatch"):
        margin.run_margin(op_dir, pw_dir, g92e_path, tmp_path / "m1", expected_operator_sha="0" * 64,
                          expected_leak_curve_sha=g92e_sha, memory_peak=lambda: 1024)
    # Wrong power hash refuses.
    with pytest.raises(ValueError, match="power_sha256 mismatch"):
        margin.run_margin(op_dir, pw_dir, g92e_path, tmp_path / "m2", expected_power_sha="0" * 64,
                          expected_leak_curve_sha=g92e_sha, memory_peak=lambda: 1024)
    # Wrong leakage curve hash refuses.
    with pytest.raises(ValueError, match="SHA-256 mismatch"):
        margin.run_margin(op_dir, pw_dir, g92e_path, tmp_path / "m3", expected_leak_curve_sha="0" * 64,
                          memory_peak=lambda: 1024)
    # Tampered R.npz refused even without explicit --operator-sha (receipt check).
    orig_r = (op_dir / "R.npz").read_bytes()
    (op_dir / "R.npz").write_bytes(orig_r + b"\x00")
    with pytest.raises(ValueError, match="SHA-256 mismatch"):
        margin.run_margin(op_dir, pw_dir, g92e_path, tmp_path / "m4",
                          expected_leak_curve_sha=g92e_sha, memory_peak=lambda: 1024)
    (op_dir / "R.npz").write_bytes(orig_r)

    # Tampered power.npz refused by power_meta.json check.
    orig_p = (pw_dir / "power.npz").read_bytes()
    (pw_dir / "power.npz").write_bytes(orig_p + b"\x00")
    with pytest.raises(ValueError, match="SHA-256 mismatch"):
        margin.run_margin(op_dir, pw_dir, g92e_path, tmp_path / "m5",
                          expected_leak_curve_sha=g92e_sha, memory_peak=lambda: 1024)
    (pw_dir / "power.npz").write_bytes(orig_p)

    # Bad ambients and rtol arguments refuse.
    with pytest.raises(ValueError, match="ambient"):
        margin.parse_ambients("nominal=-5")
    with pytest.raises(ValueError, match="duplicate"):
        margin.parse_ambients("a=300,a=310")
    with pytest.raises(ValueError, match="rtol"):
        margin.run_margin(op_dir, pw_dir, g92e_path, tmp_path / "m6", rtol=0.0,
                          expected_leak_curve_sha=g92e_sha, memory_peak=lambda: 1024)


def test_perron_end_to_end_and_hash_refusals(tmp_path):
    st_path, st_sha = _write_synth_stack(tmp_path / "st" / "stack.yaml", lid_widths=3, die_n=4)
    op_dir = tmp_path / "op"
    # Asymmetric tier coupling so bottom tier has higher z weight than upper tier (32 tiles >= K=26).
    rng = np.random.default_rng(7)
    base = np.eye(32) * 35.0 + np.full((32, 32), 1.5)
    base[:16, :16] += 8.0
    base = 0.5 * (base + base.T)
    ok, op_rec = operator.build_or_load_operator(
        st_path,
        solver="pact",
        out_dir=op_dir,
        expected_stack_sha=st_sha,
        build_fn=lambda st, wd: base,
        memory_peak=lambda: 1024,
        image=f2fet.IMAGE,
    )
    assert ok is True

    pw_dir = tmp_path / "pw"
    b_dyn = (0.002 + 0.0005 * rng.random((4, 4))).astype(np.float64)
    u_dyn = (0.0015 + 0.0004 * rng.random((4, 4))).astype(np.float64)
    b_lk = (2e-5 + 1e-5 * rng.random((4, 4))).astype(np.float64)
    u_lk = (1.8e-5 + 1e-5 * rng.random((4, 4))).astype(np.float64)
    pw_meta = stack_power._write_power_bundle(pw_dir, b_dyn, u_dyn, b_lk, u_lk, {"mode": "synth"})
    g92e_path, g92e_sha = _write_synth_g92e(tmp_path / "g92e.json")

    doc = perron.run_perron(
        op_dir,
        pw_dir,
        g92e_path,
        tmp_path / "perron_ok",
        ambients="nominal=300",
        expected_operator_sha=op_rec["R_sha256"],
        expected_stack_sha=st_sha,
        expected_power_sha=pw_meta["power_sha256"],
        expected_leak_curve_sha=g92e_sha,
        memory_peak=lambda: 2048,
    )
    assert doc["status"] == "ok"
    nom = doc["ambients"]["nominal"]
    assert set(nom["sets"]) == {"z", "w", "leak", "hot", "slope", "zlow"}
    assert nom["summary"]["drop_z"] > nom["summary"]["drop_zlow_minus_leak"]
    assert f2fet.read_sha256_sidecar(tmp_path / "perron_ok" / "perron.json.sha256") == g4.digest_file(
        tmp_path / "perron_ok" / "perron.json"
    )

    # Hash mismatch refusals on operator, power, and leakage curve.
    with pytest.raises(ValueError, match="operator R_sha256 mismatch"):
        perron.run_perron(op_dir, pw_dir, g92e_path, tmp_path / "pr1", expected_operator_sha="0" * 64,
                          expected_leak_curve_sha=g92e_sha, memory_peak=lambda: 1024)
    with pytest.raises(ValueError, match="power_sha256 mismatch"):
        perron.run_perron(op_dir, pw_dir, g92e_path, tmp_path / "pr2", expected_power_sha="0" * 64,
                          expected_leak_curve_sha=g92e_sha, memory_peak=lambda: 1024)
    with pytest.raises(ValueError, match="SHA-256 mismatch"):
        perron.run_perron(op_dir, pw_dir, g92e_path, tmp_path / "pr3", expected_leak_curve_sha="0" * 64,
                          memory_peak=lambda: 1024)

    # Non-G4 temperature table refuses.
    bad_curve = tmp_path / "bad_curve.json"
    g4.write_json_atomic(bad_curve, {"temps_C": [25.0, 100.0], "rel_curve": [1.0, 10.0]})
    with pytest.raises(ValueError, match="G4 temperature table"):
        perron.run_perron(op_dir, pw_dir, bad_curve, tmp_path / "pr4", memory_peak=lambda: 1024)


def test_sweep_cross_product_cache_reuse_and_refusals(tmp_path):
    g92e_path, g92e_sha = _write_synth_g92e(tmp_path / "g92e.json")
    spec_path = tmp_path / "sweep.yaml"
    # 2 stacks (beol_k) x 2 densities = 4 cells, but only 2 distinct stacks -> 2 builds + 2 cache hits.
    spec_doc = {
        "solver": "pact",
        "n": 16,
        "sublayer_factor": 1,
        "ambients": {"nominal": 300.0},
        "power": {"mode": "uniform", "bottom_fraction": 0.5, "leak_share": 0.002},
        "axes": {"beol_k": [1.0, 6.0], "density_W_mm2": [1.0, 2.0]},
    }
    g4.atomic_bytes(spec_path, yaml.safe_dump(spec_doc, sort_keys=False).encode("utf-8"))
    spec_sha = g4.digest_file(spec_path)

    # Wrong spec SHA-256 refuses before running any cell.
    with pytest.raises(ValueError, match="SHA-256 mismatch"):
        sweep.run_sweep(spec_path, g92e_path, tmp_path / "sw_bad", expected_spec_sha="0" * 64,
                        expected_leak_curve_sha=g92e_sha, memory_peak=lambda: 1024, image=f2fet.IMAGE)

    # Wrong leak-curve SHA-256 refuses before running any cell.
    with pytest.raises(ValueError, match="SHA-256 mismatch"):
        sweep.run_sweep(spec_path, g92e_path, tmp_path / "sw_bad_lc", expected_spec_sha=spec_sha,
                        expected_leak_curve_sha="0" * 64, memory_peak=lambda: 1024, image=f2fet.IMAGE)

    # Unknown axis key refuses.
    bad_spec = tmp_path / "bad_sweep.yaml"
    g4.atomic_bytes(bad_spec, yaml.safe_dump({**spec_doc, "axes": {"bogus": [1]}}, sort_keys=False).encode("utf-8"))
    with pytest.raises(ValueError, match="unsupported sweep axis"):
        sweep.load_sweep_spec(bad_spec)

    calls = [0]

    def fake_build(stack, workdir):
        calls[0] += 1
        n = stack.grid[0] // 3
        nt = 2 * n * n
        k_beol = stack.materials["beol"].k
        return np.eye(nt) * (1500.0 + 500.0 / k_beol) + np.full((nt, nt), 2000.0)

    out_dir = tmp_path / "sw_ok"
    rec = sweep.run_sweep(
        spec_path,
        g92e_path,
        out_dir,
        expected_spec_sha=spec_sha,
        expected_leak_curve_sha=g92e_sha,
        build_fn=fake_build,
        memory_peak=lambda: 1024,
        image=f2fet.IMAGE,
    )
    assert rec["ok"] is True and rec["total_cells"] == 4 and rec["ok_cells"] == 4
    assert calls[0] == 2  # shared operator cache hit on second density for each beol_k
    lines = [json.loads(ln) for ln in (out_dir / "cells.jsonl").read_text(encoding="utf-8").splitlines()]
    assert len(lines) == 4
    assert sum(1 for r in lines if r["cache_hit"]) == 2
    assert all(r["status"] == "ok" and "axes" in r and "nominal" in r["ambients"] for r in lines)
    assert f2fet.read_sha256_sidecar(out_dir / "cells.jsonl.sha256") == rec["outputs_sha256"]["cells.jsonl"]


def test_cli_argument_checks_and_launcher_integrity(tmp_path):
    # CLI error exit code 2 on ValueError (bad hash / bad args) across commands.
    assert cli.main(["stack", "--out", str(tmp_path / "s_bad"), "--n", "8"]) == 2
    assert cli.main(["power", "--out", str(tmp_path / "p_bad"), "--uniform-density", "-1.0"]) == 2
    assert cli.main(["operator", "--stack", str(tmp_path / "missing.yaml"), "--out", str(tmp_path / "o_bad")]) == 2
    assert cli.main(["margin", "--operator", str(tmp_path / "no_op"), "--power", str(tmp_path / "no_pw"),
                     "--leak-curve", str(tmp_path / "no_lc"), "--out", str(tmp_path / "m_bad")]) == 2
    assert cli.main(["perron", "--operator", str(tmp_path / "no_op"), "--power", str(tmp_path / "no_pw"),
                     "--leak-curve", str(tmp_path / "no_lc"), "--out", str(tmp_path / "pr_bad")]) == 2
    assert cli.main(["sweep", "--spec", str(tmp_path / "no_spec.yaml"), "--leak-curve", str(tmp_path / "no_lc"),
                     "--out", str(tmp_path / "sw_bad")]) == 2

    # Launcher exists, uses LF endings, wraps body in main(), and pins the exact image digest.
    launcher = Path(__file__).with_name("f2fet.sh")
    raw = launcher.read_bytes()
    assert b"\r\n" not in raw, "f2fet.sh must use LF line endings"
    text = raw.decode("utf-8")
    assert "main() {" in text and text.rstrip().endswith('main "$@"')
    assert f'IMG="{f2fet.IMAGE}"' in text
    git_bash = Path(r"C:\Program Files\Git\bin\bash.exe")
    bash_exe = str(git_bash) if git_bash.is_file() else "bash"
    res = subprocess.run([bash_exe, "-n"], input=text, capture_output=True, text=True)
    if res.returncode != 0:
        pytest.fail(f"bash -n f2fet.sh failed: {res.stderr}")


def test_d4_refuses_off_center_material_patch(tmp_path):
    """Review 3 Dec: a centred die with an off-centre patch in another layer must not use D4 reconstruction."""
    from opentsense.stack import model

    st_path, _ = _write_synth_stack(tmp_path / "st" / "stack.yaml", lid_widths=3, die_n=4)
    stack = model.load(st_path)
    i0, i1, j0, j1, n = operator._die_window(stack)
    lid = model.Layer("lid", "silicon", 10.0)
    stack.layers.append(lid)
    assert operator._is_d4_symmetric(stack, i0, i1, j0, j1, n)
    cx, cy = stack.cell_um
    lid.regions.append(model.Region("air", (0.0, 0.0, cx, cy)))
    assert not operator._is_d4_symmetric(stack, i0, i1, j0, j1, n)


def test_conflicting_sidecar_refused_beside_receipt(tmp_path):
    """Review 3 Dec: a present .sha256 sidecar that disagrees with the receipt or power_meta is refused."""
    st_path, st_sha = _write_synth_stack(tmp_path / "st" / "stack.yaml", lid_widths=3, die_n=4)
    op_dir = tmp_path / "op"
    operator.build_or_load_operator(
        st_path, solver="pact", out_dir=op_dir, expected_stack_sha=st_sha,
        build_fn=lambda st, wd: np.eye(32) * 40.0 + np.full((32, 32), 1.0),
        memory_peak=lambda: 1024, image=f2fet.IMAGE,
    )
    (op_dir / "R.npz.sha256").write_text("0" * 64 + "  R.npz\n")
    with pytest.raises(ValueError):
        margin.load_operator_verified(op_dir)
    pw_dir = tmp_path / "pw"
    stack_power.build_power_uniform(pw_dir, density_W_mm2=100.0, die_side_um=100.0, n=4,
                                    bottom_fraction=0.5, leak_share=0.01)
    (pw_dir / "power.npz.sha256").write_text("0" * 64 + "  power.npz\n")
    with pytest.raises(ValueError):
        margin.load_power_verified(pw_dir)


def test_n64_stack_is_the_n16_stack_on_a_finer_grid(tmp_path):
    """f2fet-grid64: n=64 (beyond the recorded G2 16/32 grids) changes only the grid and the name."""
    m16 = stack_power.build_f2f_stack(tmp_path / "s16", n=16)
    m64 = stack_power.build_f2f_stack(tmp_path / "s64", n=64)
    assert m64["n"] == 64 and m64["grid"] == [192, 192] and m64["size_um"] == m16["size_um"]
    s16, s64 = (model.load(tmp_path / d / "stack.yaml") for d in ("s16", "s64"))
    assert s64.name == "g2_ibex_n64" and s64.layers == s16.layers and s64.materials == s16.materials
    with pytest.raises(ValueError, match="16, 32 or 64"):
        stack_power.build_f2f_stack(tmp_path / "bad", n=48)


def test_n64_g3_power_splits_each_32_cell_evenly(tmp_path):
    g3_dir, man_sha = _write_synth_g3_record(tmp_path)
    stack_power.build_power_g3(g3_dir, "prog/w000", tmp_path / "p32", n=32, manifest_sha=man_sha)
    stack_power.build_power_g3(g3_dir, "prog/w000", tmp_path / "p64", n=64, manifest_sha=man_sha)
    with np.load(tmp_path / "p32" / "power.npz") as a, np.load(tmp_path / "p64" / "power.npz") as b:
        for key in ("bottom_dyn_W", "upper_dyn_W"):
            assert b[key].shape == (64, 64)
            np.testing.assert_allclose(b[key].reshape(32, 2, 32, 2).sum(axis=(1, 3)), a[key], rtol=1e-15, atol=0)
            np.testing.assert_array_equal(b[key][0::2, 0::2], b[key][1::2, 1::2])
    meta64 = json.loads((tmp_path / "p64" / "power_meta.json").read_text())
    assert meta64["grid_resample"] == "G3 maps loaded at 32x32, written at 64x64"
    rel = stack_power.build_power_g3_all(g3_dir, tmp_path / "all64", n=64, manifest_sha=man_sha)["cases"][0]["power_total_npz"]
    stack_power.build_power_g3_all(g3_dir, tmp_path / "all32", n=32, manifest_sha=man_sha)
    with np.load(tmp_path / "all64" / rel) as t64, np.load(tmp_path / "all32" / rel) as t32:
        for key in ("bottom_total_W", "upper_total_W"):
            np.testing.assert_allclose(t64[key].reshape(32, 2, 32, 2).sum(axis=(1, 3)), t32[key], rtol=1e-15, atol=0)


def test_operator_cap_follows_the_container_and_ice_projects_as_ice(tmp_path, monkeypatch):
    """L137: the cap is the container's memory.max; ICE is projected with ICE's own cost, plus the dense R."""
    lim = tmp_path / "memory.max"
    assert operator.container_mem_cap_bytes(7, lim) == 7
    lim.write_text("max\n")
    assert operator.container_mem_cap_bytes(7, lim) == 7
    lim.write_text("3221225472\n")
    assert operator.container_mem_cap_bytes(7, lim) == 3221225472
    st_path, _ = _write_synth_stack(tmp_path / "s" / "stack.yaml", lid_widths=2, die_n=4)
    recs = {}
    for solver in ("pact", "ice"):
        ok, recs[solver] = operator.build_or_load_operator(
            st_path, solver=solver, out_dir=tmp_path / solver, build_fn=lambda *_: 1 / 0,
            memory_peak=lambda: 1024, image=f2fet.IMAGE, mem_cap_bytes=1)
        assert ok is False and recs[solver]["status"] == "refused-by-budget"
    pact, ice = (recs[s]["cost_projection"] for s in ("pact", "ice"))
    assert pact["solver_grid_nodes"] - ice["solver_grid_nodes"] == 8 * 8  # PACT adds one film plane
    assert ice["r_matrix_bytes"] == (2 * 4 * 4) ** 2 * 8
    # No cap passed: the container's limit is used; a centered-third ICE build takes the same ICE projection.
    monkeypatch.setattr(operator, "container_mem_cap_bytes", lambda default: 5)
    st3_path, _ = _write_synth_stack(tmp_path / "s3" / "stack.yaml", lid_widths=3, die_n=4)
    ok, rec = operator.build_or_load_operator(
        st3_path, solver="ice", out_dir=tmp_path / "ice3", build_fn=lambda *_: 1 / 0,
        memory_peak=lambda: 1024, image=f2fet.IMAGE)
    assert ok is False and rec["cost_projection"]["cap_bytes"] == 5 and "r_matrix_bytes" in rec["cost_projection"]


def test_m3d_stack_replaces_the_bond_with_film_and_ild(tmp_path):
    """a9-m3d-stack: G2's dies and footprint, the upper tier a thin film under its BEOL, an ILD for the bond."""
    meta = stack_power.build_m3d_stack(tmp_path / "m3d", n=16, miv_fraction=6e-4)
    f2f_meta = stack_power.build_f2f_stack(tmp_path / "f2f", n=16)
    st, f2f = (model.load(tmp_path / d / "stack.yaml") for d in ("m3d", "f2f"))
    assert [l.name for l in st.layers] == ["lid", "tim", "upper_beol", "upper", "ild", "bottom_beol", "bottom"]
    by = {l.name: l for l in st.layers}
    assert by["upper"].die and by["upper"].thickness_um == 0.1 and by["upper"].source_side == "top"
    assert by["ild"].thickness_um == 0.1 and not by["ild"].die
    assert st.materials["silicon_film"].k == 65.0
    assert st.materials["ild"].k == pytest.approx(6e-4 * 400.0 + (1 - 6e-4) * 1.38)
    assert st.size_um == f2f.size_um and st.grid == f2f.grid
    assert [r.rect_um for r in by["ild"].regions] == [r.rect_um for r in {l.name: l for l in f2f.layers}["hybrid"].regions]
    assert meta["variant"] == "m3d" and meta["stack_sha256"] != f2f_meta["stack_sha256"]


def test_cli_m3d_variant_and_f2f_only_options(tmp_path, capsys):
    assert cli.main(["stack", "--out", str(tmp_path / "m"), "--variant", "m3d", "--miv-fraction", "6e-4"]) == 0
    assert json.loads((tmp_path / "m" / "stack_meta.json").read_text())["m3d"]["miv_fraction"] == 6e-4
    with pytest.raises(SystemExit):
        cli.main(["stack", "--out", str(tmp_path / "x"), "--variant", "m3d", "--hybrid-r", "2.0"])
    with pytest.raises(SystemExit):
        cli.main(["stack", "--out", str(tmp_path / "y"), "--miv-fraction", "0.1"])
