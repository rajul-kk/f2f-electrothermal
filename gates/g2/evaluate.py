"""G2 gated evaluator: score three-solver agreement on G3 test-window maps into result.json.

Protocol: gates/g2/registration.md (fixed bars, validity checks, bar-can-fail control).
Reuses dry_stack.py (`pairwise`, `check_control`, `validate_fields`, `tree_hashes`, `digest`).
"""

import argparse
import importlib.util
import json
import sys
from pathlib import Path

import numpy as np
from opentsense.stack import model

_G2_DIR = Path(__file__).resolve().parent
if str(_G2_DIR) not in sys.path:
    sys.path.insert(0, str(_G2_DIR))


def _load_dry():
    spec = importlib.util.spec_from_file_location("g2_eval_dry_stack", _G2_DIR / "dry_stack.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


dry = _load_dry()

PEAK_ABS_LIMIT_K = 1.0  # <= 1 K (inclusive)
PEAK_REL_LIMIT = 0.04  # <= 4% of 3D-ICE peak rise (inclusive)
RMS_REL_LIMIT = 0.02  # <= 2% of 3D-ICE mean rise (inclusive)
EXPECTED_WINDOWS = 16


def _read_json(path):
    try:
        return json.loads(Path(path).read_bytes()), None
    except (OSError, json.JSONDecodeError) as exc:
        return None, f"{path}: {exc}"


def _verify_unit(results, bundle_hashes, mesh_case, case, solver, expected_image):
    folder = results / mesh_case / case / solver
    rec, err = _read_json(folder / "receipt.json")
    if err is not None:
        return None, None, err
    if rec.get("image") != expected_image:
        return rec, None, f"{mesh_case}/{case}/{solver}: unpinned image {rec.get('image')!r}"
    if rec.get("mesh_case") != mesh_case or rec.get("case") != case or rec.get("solver") != solver:
        return rec, None, f"{mesh_case}/{case}/{solver}: receipt identity mismatch"
    if rec.get("bundle_sha256") != bundle_hashes:
        return rec, None, f"{mesh_case}/{case}/{solver}: bundle_sha256 differs from current bundle"
    try:
        actual = dry.tree_hashes(folder)
        actual.pop("receipt.json", None)
    except (OSError, ValueError) as exc:
        return rec, None, f"{mesh_case}/{case}/{solver}: {exc}"
    if actual != rec.get("artifacts_sha256"):
        return rec, None, f"{mesh_case}/{case}/{solver}: artifacts changed since receipt"
    if rec.get("ok") is not True or rec.get("status") != "ok":
        return rec, None, f"{mesh_case}/{case}/{solver}: status={rec.get('status')!r}, ok={rec.get('ok')!r}"
    fields_path = folder / "source_fields_K.npz"
    try:
        with np.load(fields_path, allow_pickle=False) as data:
            fields = {k: data[k] for k in data.files}
    except (OSError, ValueError) as exc:
        return rec, None, f"{mesh_case}/{case}/{solver}: failed reading source_fields_K.npz ({exc})"
    return rec, fields, None


def _score_row(row):
    peak_abs_ok = bool(row["absolute_peak_rise_difference_K"] <= PEAK_ABS_LIMIT_K)
    peak_rel_ok = bool(row["relative_peak_rise_difference"] <= PEAK_REL_LIMIT)
    peak_bar_ok = peak_abs_ok and peak_rel_ok
    rms_bar_ok = bool(row["field_rms_over_ice_mean_rise"] <= RMS_REL_LIMIT)
    return {
        **row,
        "peak_abs_ok": peak_abs_ok,
        "peak_rel_ok": peak_rel_ok,
        "peak_bar_ok": peak_bar_ok,
        "rms_bar_ok": rms_bar_ok,
        "pass": peak_bar_ok and rms_bar_ok,
    }


def evaluate(
    record_dir,
    g3_power_dir,
    out_path=None,
    *,
    expected_image=dry.IMAGE,
    expected_archive_sha=dry.ARCHIVE_SHA,
    expected_g3_corner="tt",
    expected_windows=EXPECTED_WINDOWS,
):
    """Evaluate a G2 workload record against registration.md: PASS, FAIL, or INCONCLUSIVE."""
    record_dir, g3_dir = Path(record_dir), Path(g3_power_dir)
    bundle = record_dir / "bundle"
    results = record_dir / "results"
    validity_issues = []

    model_doc, err = _read_json(bundle / "model.json")
    if err is not None:
        validity_issues.append(f"bundle model.json: {err}")
    bundle_hashes = None
    try:
        bundle_hashes = dry.tree_hashes(bundle)
    except (OSError, ValueError) as exc:
        validity_issues.append(f"bundle tree: {exc}")

    # Verify G3 power_manifest pin against the bundle.
    g3_man_path = g3_dir / "power_manifest.json"
    g3_man, g3_err = _read_json(g3_man_path)
    if g3_err is not None:
        validity_issues.append(f"G3 power_manifest: {g3_err}")
    elif model_doc is not None:
        g3_sha = dry.digest(g3_man_path)
        src = model_doc.get("g3_source", {})
        if g3_sha != src.get("power_manifest_sha256"):
            validity_issues.append("G3 power_manifest SHA-256 differs from bundle model.json")
        if g3_man.get("corner") != expected_g3_corner:
            validity_issues.append(f"G3 corner {g3_man.get('corner')!r} != {expected_g3_corner!r}")
        if g3_man.get("archive_sha256") != expected_archive_sha:
            validity_issues.append("G3 archive_sha256 differs from pin")
        if len(g3_man.get("vcd_units", {})) != expected_windows:
            validity_issues.append(f"G3 vcd_units count {len(g3_man.get('vcd_units', {}))} != {expected_windows}")

    mesh_case = (model_doc or {}).get("mesh_case", "n16v2")
    stack = None
    stack_path = bundle / mesh_case / "stack.yaml"
    if not stack_path.is_file():
        validity_issues.append(f"missing {stack_path}")
    else:
        try:
            stack = model.load(stack_path)
        except (OSError, ValueError) as exc:
            validity_issues.append(f"stack.yaml: {exc}")

    # Verify mapping control (all 3 solvers must peak at the exact expected asymmetric cell).
    control_checks = {}
    all_receipts = {}
    if stack is not None and bundle_hashes is not None:
        for solver in dry.SOLVERS:
            rec, fields, u_err = _verify_unit(results, bundle_hashes, mesh_case, "control", solver, expected_image)
            if u_err is not None:
                validity_issues.append(u_err)
                continue
            all_receipts[f"{mesh_case}/control/{solver}"] = rec
            try:
                control_checks[solver] = dry.check_control(fields, stack)
            except ValueError as exc:
                validity_issues.append(f"control/{solver}: {exc}")

    # Verify and score all workload windows.
    workload_cases = (model_doc or {}).get("workload_cases", [])
    if len(workload_cases) != expected_windows:
        validity_issues.append(f"bundle workload_cases count {len(workload_cases)} != {expected_windows}")

    scored_windows = {}
    fields_by_window = {}
    worst = {"peak_abs_K": None, "peak_rel": None, "rms_rel": None}
    any_bar_fail = False

    if stack is not None and bundle_hashes is not None:
        for entry in workload_cases:
            cid = entry["case_id"]
            case_fields = {}
            unit_ok = True
            for solver in dry.SOLVERS:
                rec, fields, u_err = _verify_unit(results, bundle_hashes, mesh_case, cid, solver, expected_image)
                if u_err is not None:
                    validity_issues.append(u_err)
                    unit_ok = False
                    continue
                all_receipts[f"{mesh_case}/{cid}/{solver}"] = rec
                case_fields[solver] = fields
            if not unit_ok:
                continue
            try:
                rows = [_score_row(r) for r in dry.pairwise(case_fields, stack, solvers=dry.SOLVERS)]
            except ValueError as exc:
                validity_issues.append(f"{cid}: {exc}")
                continue
            fields_by_window[cid] = case_fields
            win_pass = all(r["pass"] for r in rows)
            if not win_pass:
                any_bar_fail = True
            for r in rows:
                for key, field in (
                    ("peak_abs_K", "absolute_peak_rise_difference_K"),
                    ("peak_rel", "relative_peak_rise_difference"),
                    ("rms_rel", "field_rms_over_ice_mean_rise"),
                ):
                    if worst[key] is None or r[field] > worst[key]["value"]:
                        worst[key] = {"value": r[field], "case_id": cid, "unit_id": entry["unit_id"],
                                      "die": r["die"], "pair": r["pair"]}
            scored_windows[cid] = {
                "unit_id": entry["unit_id"],
                "program": entry["program"],
                "window_index": entry["window_index"],
                "pass": win_pass,
                "pairwise": rows,
            }

    # Bar-can-fail control (required: 1.10x scaled PACT map must fail the peak bar, else INCONCLUSIVE).
    bc_meta = (model_doc or {}).get("bar_control") or {}
    bar_control_out = {"status": "INCONCLUSIVE", "failed_peak_bar": False, "pairwise": None}
    if stack is not None and bundle_hashes is not None and bc_meta:
        bc_cid = bc_meta.get("case_id", "bar_control_1p10")
        bc_base = bc_meta.get("base_case_id")
        bc_solver = bc_meta.get("solver", "pact")
        bc_rec, bc_fields, bc_err = _verify_unit(results, bundle_hashes, mesh_case, bc_cid, bc_solver, expected_image)
        if bc_err is not None:
            validity_issues.append(f"bar_control: {bc_err}")
        elif bc_base not in fields_by_window:
            validity_issues.append(f"bar_control: missing base window {bc_base!r} 3D-ICE reference")
        else:
            all_receipts[f"{mesh_case}/{bc_cid}/{bc_solver}"] = bc_rec
            try:
                bc_rows = [_score_row(r) for r in dry.pairwise(
                    {"ice": fields_by_window[bc_base]["ice"], "pact": bc_fields}, stack, solvers=("ice", "pact")
                )]
                failed_peak = any(not r["peak_bar_ok"] for r in bc_rows)
                bar_control_out = {
                    **bc_meta,
                    "failed_peak_bar": failed_peak,
                    "status": "PASS" if failed_peak else "INCONCLUSIVE",
                    "pairwise": bc_rows,
                }
                if not failed_peak:
                    validity_issues.append("bar-can-fail control did not fail the peak bar")
            except ValueError as exc:
                validity_issues.append(f"bar_control: {exc}")
    else:
        validity_issues.append("missing bar_control metadata")

    # Reported-only placeholder nominal at n16v2.
    placeholder_out = None
    if stack is not None and bundle_hashes is not None:
        nom_fields = {}
        nom_ok = True
        for solver in dry.SOLVERS:
            rec, fields, u_err = _verify_unit(results, bundle_hashes, mesh_case, "nominal", solver, expected_image)
            if u_err is not None:
                nom_ok = False
                break
            all_receipts[f"{mesh_case}/nominal/{solver}"] = rec
            nom_fields[solver] = fields
        if nom_ok:
            placeholder_out = {"pairwise": [_score_row(r) for r in dry.pairwise(nom_fields, stack, solvers=dry.SOLVERS)]}

    # Cost summary across all verified receipts.
    peak_by_solver = {}
    wall_by_solver = {}
    for rec in all_receipts.values():
        s = rec["solver"]
        peak_by_solver[s] = max(peak_by_solver.get(s, 0), rec.get("peak_container_bytes") or 0)
        wall_by_solver[s] = wall_by_solver.get(s, 0.0) + float(rec.get("wall_s") or 0.0)

    if validity_issues:
        verdict = "INCONCLUSIVE"
    elif any_bar_fail:
        verdict = "FAIL"
    else:
        verdict = "PASS"

    result = {
        "gate": "G2",
        "verdict": verdict,
        "mesh_case": mesh_case,
        "expected_windows": expected_windows,
        "scored_windows": len(scored_windows),
        "bars": {
            "peak_abs_limit_K": PEAK_ABS_LIMIT_K,
            "peak_rel_limit": PEAK_REL_LIMIT,
            "rms_rel_limit": RMS_REL_LIMIT,
            "all_windows_pass": (not any_bar_fail) and len(scored_windows) == expected_windows,
            "worst_observed": worst,
        },
        "validity": {
            "pass": not validity_issues,
            "issues": validity_issues,
            "control_checks": control_checks,
        },
        "bar_control": bar_control_out,
        "windows": scored_windows,
        "reported": {
            "placeholder_nominal": placeholder_out,
            "n16v3_status": (model_doc or {}).get("n16v3_status"),
            "cost": {
                "verified_units": len(all_receipts),
                "total_wall_s": sum(wall_by_solver.values()),
                "wall_s_by_solver": wall_by_solver,
                "peak_container_bytes_by_solver": peak_by_solver,
            },
        },
    }
    if out_path is not None:
        dry.write_json(out_path, result)
    return result


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("record_dir", type=Path, help="completed G2 workload record dir")
    ap.add_argument("g3_power_dir", type=Path, help="pinned G3 TT power record dir")
    ap.add_argument("out_result_json", type=Path, help="output result.json path")
    args = ap.parse_args(argv)
    res = evaluate(args.record_dir, args.g3_power_dir, args.out_result_json)
    print(json.dumps({"verdict": res["verdict"], "validity_pass": res["validity"]["pass"],
                      "bar_control_failed_peak": res["bar_control"]["failed_peak_bar"],
                      "scored_windows": res["scored_windows"]}, indent=2))
    return 0 if res["verdict"] == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main())
