"""Unit tests for G4 gated evaluator (evaluate.py: PASS, FAIL on B1-B4, INCONCLUSIVE on validity, reported default)."""

import importlib.util
import json
import shutil
from pathlib import Path

import numpy as np

_G4_DIR = Path(__file__).resolve().parent


def _load(name):
    spec = importlib.util.spec_from_file_location(f"g4_eval_test_{name}", _G4_DIR / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


loop = _load("dry_loop")
ev = _load("evaluate")


def _make_valid_record(tmp_path, units=("default", "matmult-int/w000")):
    rec_dir = tmp_path / "g4_record"
    stage = rec_dir / "stage"
    results = rec_dir / "results"
    g3_dir = stage / "g3_power"
    ops_dir = stage / "operators"
    g3_dir.mkdir(parents=True)
    results.mkdir(parents=True)

    # Synthetic G3 manifest & unit power maps.
    libs = {"asap7_bottom.lib": "a" * 64, "asap7_upper.lib": "b" * 64}
    vcds = {u: {"vcd_sha256": f"{i:064x}"} for i, u in enumerate(units) if u != "default"}
    man_path = g3_dir / "power_manifest.json"
    loop.write_json_atomic(man_path, {"corner": "tt", "orfs_image": "orfs@sha256:test", "liberty_sha256": libs, "vcd_units": vcds})
    man_sha = loop.digest_file(man_path)

    for idx, uid in enumerate(units):
        u_dir = g3_dir / "results" / uid
        u_dir.mkdir(parents=True)
        scale = 1.0 if uid == "default" else 0.5 + 0.05 * idx
        arrays = {}
        for tier in ("bottom", "upper"):
            ts = 1.0 if tier == "bottom" else 0.8
            internal = np.full((32, 32), 2.0e-6 * scale * ts)
            switching = np.full((32, 32), 1.5e-6 * scale * ts)
            leakage = np.full((32, 32), 2.0e-8 * ts)
            arrays[f"{tier}_internal_W"] = internal
            arrays[f"{tier}_switching_W"] = switching
            arrays[f"{tier}_leakage_W"] = leakage
            arrays[f"{tier}_total_W"] = internal + switching + leakage
        mp = u_dir / "maps_32x32.npz"
        loop.write_npz_atomic(mp, **arrays)
        loop.write_json_atomic(u_dir / "receipt.json", {
            "unit_id": uid, "ok": True, "status": "ok", "maps_sha256": loop.digest_file(mp),
            "image": "orfs@sha256:test", "liberty_sha256": libs,
            "vcd_sha256": None if uid == "default" else vcds[uid]["vcd_sha256"],
        })

    # Synthetic operators (n16 and n16v2 with 0.3% shift, well inside 1% B4 bar).
    op_pins = {}
    for mesh_case, scale in (("n16", 1.0), ("n16v2", 1.003)):
        m_dir = ops_dir / mesh_case
        m_dir.mkdir(parents=True)
        r_mat = 1.0e3 * np.full((512, 512), 2.0 * scale) + 1.0e3 * np.diag(
            np.concatenate([np.full(256, 80.0 * scale), np.full(256, 50.0 * scale)])
        )
        rp = m_dir / "R.npz"
        loop.write_npz_atomic(rp, R=r_mat, dies=np.array(loop.DIES), die_n=np.array(16), ambient_K=np.array(300.0))
        r_sha = loop.digest_file(rp)
        st_sha = "1" * 64 if mesh_case == "n16" else "2" * 64
        loop.write_json_atomic(m_dir / "receipt.json", {
            "ok": True, "mesh_case": mesh_case, "positivity_ok": True,
            "stack_sha256": st_sha, "R_sha256": r_sha,
        })
        op_pins[mesh_case] = {"stack_sha256": st_sha, "R_sha256": r_sha}

    g92e_path = stage / "g92e_asap7_result.json"
    loop.write_json_atomic(g92e_path, {
        "b": {"windows": {"k0": {"design_leak_W": {
            "25": 2.0e-6, "50": 6.0e-6, "75": 1.8e-5, "100": 4.8e-5, "125": 1.15e-4,
        }}}},
        "c": {"cases": {"k0_nominal": {"leak_share": 0.002}}},
    })
    g92e_sha = loop.digest_file(g92e_path)

    loop.run_controls(results, rtol=1e-4)
    for uid in units:
        assert loop.run_g3_unit_margin(
            g3_dir, ops_dir, g92e_path, uid, results / uid,
            operator_pins=op_pins, g3_manifest_sha=man_sha, g92e_sha=g92e_sha,
            ambients=loop.AMBIENTS_K, rtol=1e-4, memory_peak=lambda: 100 * 1024 * 1024, image=loop.IMAGE,
        )
    return rec_dir, {"expected_manifest_sha": man_sha, "expected_op_pins": op_pins,
                     "expected_g92e_sha": g92e_sha, "units": units}


def _rehash_unit_doc(u_dir, fname, mutator):
    fpath = u_dir / fname
    doc = json.loads(fpath.read_bytes())
    mutator(doc)
    loop.write_json_atomic(fpath, doc)
    rec_path = u_dir / "receipt.json"
    rec = json.loads(rec_path.read_bytes())
    rec["outputs_sha256"][fname] = loop.digest_file(fpath)
    loop.write_json_atomic(rec_path, rec)


def test_evaluate_pass_bars_fail_and_inconclusive(tmp_path):
    base_rec, kw = _make_valid_record(tmp_path)

    # 1. Valid record passes all bars; default arm failing B4 stays reported-only and does NOT fail verdict.
    rec_pass = tmp_path / "case_pass"
    shutil.copytree(base_rec, rec_pass)
    _rehash_unit_doc(rec_pass / "results/default", "margin_n16v2.json",
                     lambda d: d["ambients"]["nominal"]["stack"].__setitem__("s_star", 1.0))
    res_pass = ev.evaluate(rec_pass, out_path=rec_pass / "result.json", **kw)
    assert res_pass["verdict"] == "PASS"
    assert all(b["pass"] for b in res_pass["bars"].values())
    assert res_pass["reported_only_default_arm"]["b4_pass"] is False
    assert (rec_pass / "result.json").is_file()

    # 2. B1 FAIL (loosened control rtol / failed control).
    rec_b1 = tmp_path / "case_b1"
    shutil.copytree(base_rec, rec_b1)
    ctl = json.loads((rec_b1 / "results/control.json").read_bytes())
    ctl["rtol"] = 1e-2
    loop.write_json_atomic(rec_b1 / "results/control.json", ctl)
    res_b1 = ev.evaluate(rec_b1, **kw)
    assert res_b1["verdict"] == "FAIL" and res_b1["bars"]["B1_analytic_control"]["pass"] is False

    # 3. B2 FAIL (Newton vs Picard > 1e-6 K).
    rec_b2 = tmp_path / "case_b2"
    shutil.copytree(base_rec, rec_b2)
    _rehash_unit_doc(rec_b2 / "results/matmult-int/w000", "margin_n16.json",
                     lambda d: d["ambients"]["nominal"]["nominal"].__setitem__("newton_picard_max_abs_K", 5e-6))
    res_b2 = ev.evaluate(rec_b2, **kw)
    assert res_b2["verdict"] == "FAIL" and res_b2["bars"]["B2_newton_vs_picard"]["pass"] is False

    # 4. B3 FAIL (rho_at_s_lo < 0.97).
    rec_b3 = tmp_path / "case_b3"
    shutil.copytree(base_rec, rec_b3)
    _rehash_unit_doc(rec_b3 / "results/matmult-int/w000", "margin_n16.json",
                     lambda d: d["ambients"]["hot"]["stack"].__setitem__("rho_at_s_lo", 0.95))
    res_b3 = ev.evaluate(rec_b3, **kw)
    assert res_b3["verdict"] == "FAIL" and res_b3["bars"]["B3_bisection_brackets"]["pass"] is False

    # 5. B4 FAIL (mesh shift > 1%).
    rec_b4 = tmp_path / "case_b4"
    shutil.copytree(base_rec, rec_b4)
    _rehash_unit_doc(rec_b4 / "results/matmult-int/w000", "margin_n16v2.json",
                     lambda d: d["ambients"]["nominal"]["bottom"].__setitem__(
                         "s_star", d["ambients"]["nominal"]["bottom"]["s_star"] * 1.05
                     ))
    res_b4 = ev.evaluate(rec_b4, **kw)
    assert res_b4["verdict"] == "FAIL" and res_b4["bars"]["B4_mesh_stability"]["pass"] is False

    # 6. INCONCLUSIVE on missing upper_solution / Tarski certificate.
    rec_cert = tmp_path / "case_cert"
    shutil.copytree(base_rec, rec_cert)
    _rehash_unit_doc(rec_cert / "results/matmult-int/w000", "margin_n16.json",
                     lambda d: d["ambients"]["nominal"]["stack"].__setitem__("s_hi_tarski_runaway_certified", False))
    res_cert = ev.evaluate(rec_cert, **kw)
    assert res_cert["verdict"] == "INCONCLUSIVE" and res_cert["validity"]["pass"] is False

    # 7. INCONCLUSIVE on tampered G3 power_manifest.json hash.
    rec_pin = tmp_path / "case_pin"
    shutil.copytree(base_rec, rec_pin)
    mp = rec_pin / "stage/g3_power/power_manifest.json"
    mp.write_bytes(mp.read_bytes() + b"\n")
    res_pin = ev.evaluate(rec_pin, **kw)
    assert res_pin["verdict"] == "INCONCLUSIVE" and res_pin["validity"]["pass"] is False
