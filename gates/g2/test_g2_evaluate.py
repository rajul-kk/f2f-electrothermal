"""Unit tests for G2 gated evaluator (`evaluate.py`: PASS, FAIL, INCONCLUSIVE, bar-can-fail control)."""

import importlib.util
import os
import sys
from pathlib import Path

import numpy as np
import yaml

_G2_DIR = Path(__file__).resolve().parent
if str(_G2_DIR) not in sys.path:
    sys.path.insert(0, str(_G2_DIR))


def _load(name):
    spec = importlib.util.spec_from_file_location(f"g2_test_{name}", _G2_DIR / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


dry = _load("dry_stack")
ev = _load("evaluate")
PACKAGE = Path(os.environ.get("OPENTSENSE_ROOT", "D:/Work/FYP-search/fyp/opentsense"))


def _make_g2_fixture(tmp_path, *, pact_offset_K=0.1, scale_control_factor=1.10):
    rec_dir = tmp_path / "g2_rec"
    g3_dir = tmp_path / "g3_pwr"
    bundle = rec_dir / "bundle"
    results = rec_dir / "results"
    st = dry.build_stack(16, PACKAGE, sublayer_factor=2)
    folder = bundle / "n16v2"
    (folder / "cases").mkdir(parents=True)
    dry.atomic_bytes(folder / "stack.yaml", yaml.safe_dump(dry.stack_document(st), sort_keys=False).encode("utf-8"))

    # Create 2 synthetic workload windows + matching G3 power_manifest.
    w_local = {"bottom": np.full((16, 16), 0.004 / 256), "upper": np.full((16, 16), 0.002 / 256)}
    dry.write_npz(folder / "power.npz", dry.embed(st, w_local))
    dry.write_npz(folder / "control.npz", dry.embed(st, dry.asymmetric_control(16)))
    vcd_units = {}
    workload_cases = []
    for idx in range(2):
        uid = f"matmult-int/w{idx:03d}"
        cid = f"matmult-int__w{idx:03d}"
        dry.write_npz(folder / f"cases/{cid}.npz", dry.embed(st, w_local))
        vcd_units[uid] = {"program": "matmult-int", "window_index": idx, "vcd_sha256": f"{idx:064x}"}
        workload_cases.append({"case_id": cid, "unit_id": uid, "program": "matmult-int", "window_index": idx})
    dry.write_npz(folder / "cases/bar_control_1p10.npz",
                  dry.embed(st, {t: scale_control_factor * v for t, v in w_local.items()}))

    dry.write_json(g3_dir / "power_manifest.json", {
        "orfs_image": "openroad/orfs@sha256:test",
        "corner": "tt",
        "archive_sha256": dry.ARCHIVE_SHA,
        "dry_plan_sha256": "b" * 64,
        "liberty_sha256": {"a.lib": "c" * 64},
        "vcd_units": vcd_units,
    })
    g3_sha = dry.digest(g3_dir / "power_manifest.json")
    dry.write_json(bundle / "model.json", {
        "mode": "workload",
        "mesh_case": "n16v2",
        "g3_source": {"power_manifest_sha256": g3_sha, "corner": "tt"},
        "workload_cases": workload_cases,
        "bar_control": {
            "case_id": "bar_control_1p10",
            "base_case_id": "matmult-int__w000",
            "base_unit_id": "matmult-int/w000",
            "scale_factor": 1.10,
            "solver": "pact",
        },
        "placeholder_nominal": {"case_id": "nominal"},
        "n16v3_status": "skipped-for-budget",
    })

    # Synthetic linear solver (~20 K rise at 0.004 W bottom so 1.10x gives +2.0 K > 1 K and 10% > 4%).
    def _runner_for(solver, case):
        def _run(stack, power, workdir, timeout):
            Path(workdir).mkdir(parents=True)
            (Path(workdir) / "deck.txt").write_text("ok\n", encoding="utf-8")
            gain = 5000.0 if case == "control" else 1.2e6
            off = pact_offset_K if (solver == "pact" and case != "control" and case != "bar_control_1p10") else 0.0
            return {name: 300.0 + values * gain + (off if values.sum() > 0 else 0.0) for name, values in power.items()}
        return _run

    for case in ("control", "matmult-int__w000", "matmult-int__w001", "nominal"):
        for solver in dry.SOLVERS:
            assert dry.solve(bundle, "n16v2", solver, case, results / "n16v2" / case / solver, 600,
                             run_solver=_runner_for(solver, case), memory_peak=lambda: 4096, image=dry.IMAGE)
    assert dry.solve(bundle, "n16v2", "pact", "bar_control_1p10", results / "n16v2/bar_control_1p10/pact", 600,
                     run_solver=_runner_for("pact", "bar_control_1p10"), memory_peak=lambda: 4096, image=dry.IMAGE)
    return rec_dir, g3_dir


def test_evaluate_pass_fail_and_inconclusive_verdicts(tmp_path):
    # 1. Clean PASS (0.1 K offset << 1 K and 4%; 1.10x control gives +1.9 K > 1 K and 10% > 4%).
    rec_dir, g3_dir = _make_g2_fixture(tmp_path / "pass_case", pact_offset_K=0.1, scale_control_factor=1.10)
    out_json = rec_dir / "results/result.json"
    res = ev.evaluate(rec_dir, g3_dir, out_json, expected_windows=2)
    assert out_json.is_file()
    assert res["verdict"] == "PASS"
    assert res["validity"]["pass"] is True
    assert res["bar_control"]["failed_peak_bar"] is True
    assert res["bars"]["all_windows_pass"] is True
    assert res["reported"]["placeholder_nominal"] is not None

    # 2. Measured bar miss (1.5 K peak diff > 1 K) -> FAIL.
    rec_dir, g3_dir = _make_g2_fixture(tmp_path / "fail_case", pact_offset_K=1.5, scale_control_factor=1.10)
    res_fail = ev.evaluate(rec_dir, g3_dir, expected_windows=2)
    assert res_fail["validity"]["pass"] is True
    assert res_fail["verdict"] == "FAIL"
    assert res_fail["bars"]["all_windows_pass"] is False

    # 3. Bar-can-fail control does NOT fail (1.01x stays under 1 K and 4%) -> INCONCLUSIVE.
    rec_dir, g3_dir = _make_g2_fixture(tmp_path / "bad_ctrl", pact_offset_K=0.05, scale_control_factor=1.01)
    res_inc_ctrl = ev.evaluate(rec_dir, g3_dir, expected_windows=2)
    assert res_inc_ctrl["bar_control"]["failed_peak_bar"] is False
    assert res_inc_ctrl["verdict"] == "INCONCLUSIVE"

    # 4. Tampered G3 power_manifest hash -> INCONCLUSIVE.
    rec_dir, g3_dir = _make_g2_fixture(tmp_path / "bad_pin", pact_offset_K=0.1, scale_control_factor=1.10)
    pm_p = g3_dir / "power_manifest.json"
    pm_p.write_bytes(pm_p.read_bytes() + b" ")
    res_inc_pin = ev.evaluate(rec_dir, g3_dir, expected_windows=2)
    assert res_inc_pin["verdict"] == "INCONCLUSIVE"
    assert any("power_manifest SHA-256" in msg for msg in res_inc_pin["validity"]["issues"])
