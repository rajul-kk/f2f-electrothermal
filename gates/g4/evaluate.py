"""G4 gated evaluator: score electrothermal fixed points and runaway margins into result.json.

Protocol: gates/g4/registration.md (fixed bars B1-B4, validity checks, reported-only default arm).
Reuses gates/g4/dry_loop.py (pins, digest/verify, atomic JSON, G3_POWER_SOURCES) and
opentsense.thermal.runaway.operator (runaway.py:48-55).
"""

import argparse
import importlib.util
import json
import math
import sys
from pathlib import Path

import numpy as np
from opentsense.thermal import runaway

_G4_DIR = Path(__file__).resolve().parent
if str(_G4_DIR) not in sys.path:
    sys.path.insert(0, str(_G4_DIR))


def _load_loop():
    spec = importlib.util.spec_from_file_location("g4_eval_dry_loop", _G4_DIR / "dry_loop.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


loop = _load_loop()

B1_RTOL_LIMIT = 1e-4
B2_PICARD_LIMIT_K = 1e-6
B3_BRACKET_REL_LIMIT = 1e-4
B3_RHO_LO_LIMIT = 0.97
B4_MESH_REL_LIMIT = 0.01  # <= 1%
LEAK_TABLE_MAX_K = 273.15 + max(loop.TEMPS_C)  # 398.15 K (125 C)
SCOPES = ("stack", "bottom", "upper")


def _read_json(path):
    try:
        return json.loads(Path(path).read_bytes()), None
    except (OSError, json.JSONDecodeError) as exc:
        return None, f"{path}: {exc}"


def _verify_b1(control_doc):
    """Verify B1 (analytic 1-tile, uncoupled two-tier, coupled symmetric two-tier controls within rtol 1e-4)."""
    issues = []
    if not isinstance(control_doc, dict):
        return False, ["control.json is not a JSON object"], {}
    rtol = control_doc.get("rtol")
    if not (isinstance(rtol, (int, float)) and math.isfinite(rtol) and rtol <= B1_RTOL_LIMIT):
        issues.append(f"control rtol {rtol!r} > {B1_RTOL_LIMIT}")

    def _check_bracket(name, exact, b):
        lo, hi = b.get("s_lo"), b.get("s_hi")
        if not (isinstance(lo, (int, float)) and isinstance(hi, (int, float)) and lo > 0 and hi >= lo):
            issues.append(f"{name}: invalid bracket [{lo!r}, {hi!r}]")
            return None
        width = hi / lo - 1.0
        if not (lo <= exact <= hi):
            issues.append(f"{name}: exact {exact} outside [{lo}, {hi}]")
        if width > B1_RTOL_LIMIT + 1e-12:
            issues.append(f"{name}: bracket width {width:.3e} > {B1_RTOL_LIMIT}")
        return width

    widths = {}
    one = control_doc.get("one_tile", {})
    widths["one_tile"] = _check_bracket("one_tile", one.get("exact_s_star", float("nan")), one)
    unc = control_doc.get("uncoupled_two_tier", {})
    for scope in SCOPES:
        widths[f"uncoupled_{scope}"] = _check_bracket(
            f"uncoupled.{scope}", unc.get("exact", {}).get(scope, float("nan")), unc.get("measured", {}).get(scope, {})
        )
    cpl = control_doc.get("coupled_symmetric_two_tier", {})
    cpl_m = cpl.get("measured", {})
    widths["coupled_stack"] = _check_bracket("coupled.stack", cpl.get("exact_stack_s_star", float("nan")), cpl_m.get("stack", {}))
    bs = cpl_m.get("bottom", {}).get("s_star")
    us = cpl_m.get("upper", {}).get("s_star")
    if not (isinstance(bs, (int, float)) and isinstance(us, (int, float)) and bs > 0):
        issues.append("coupled: invalid bottom/upper s_star")
    else:
        sym_rel = abs(bs - us) / bs
        if sym_rel > B1_RTOL_LIMIT + 1e-12:
            issues.append(f"coupled: bottom/upper asymmetry {sym_rel:.3e} > {B1_RTOL_LIMIT}")
    if not (cpl_m.get("bottom", {}).get("s_lo", 0.0) > cpl_m.get("stack", {}).get("s_hi", float("inf"))):
        issues.append("coupled: bottom s_lo is not strictly above stack s_hi")
    if control_doc.get("all_controls_pass") is not True:
        issues.append("control.json all_controls_pass is not True")
    return len(issues) == 0, issues, {"rtol": rtol, "bracket_widths": widths}


def _check_unit(results_dir, unit_id, *, expected_image, expected_manifest_sha, expected_g92e_sha, expected_op_pins,
                meshes, ambients):
    """Authenticate one unit's receipt and margin_<mesh>.json files; return (rec, docs_by_mesh, validity_errors)."""
    u_dir = results_dir / unit_id
    errs = []
    rec, r_err = _read_json(u_dir / "receipt.json")
    if r_err is not None:
        return None, None, [f"{unit_id}: {r_err}"]
    if rec.get("ok") is not True or rec.get("status") != "ok":
        errs.append(f"{unit_id}: receipt ok={rec.get('ok')!r}, status={rec.get('status')!r}")
    if rec.get("image") != expected_image:
        errs.append(f"{unit_id}: unpinned image {rec.get('image')!r}")
    if rec.get("unit_id") != unit_id:
        errs.append(f"{unit_id}: receipt unit_id {rec.get('unit_id')!r} mismatch")
    if rec.get("power_manifest_sha256") != expected_manifest_sha:
        errs.append(f"{unit_id}: power_manifest_sha256 mismatch")
    if rec.get("g92e_result_sha256") != expected_g92e_sha:
        errs.append(f"{unit_id}: g92e_result_sha256 mismatch")
    if rec.get("operator_pins") != expected_op_pins:
        errs.append(f"{unit_id}: operator_pins mismatch")
    docs = {}
    for mesh_case in meshes:
        fname = f"margin_{mesh_case}.json"
        fpath = u_dir / fname
        exp_sha = (rec.get("outputs_sha256") or {}).get(fname)
        if not fpath.is_file() or exp_sha is None:
            errs.append(f"{unit_id}/{mesh_case}: missing {fname} or outputs_sha256 entry")
            continue
        if loop.digest_file(fpath) != exp_sha:
            errs.append(f"{unit_id}/{mesh_case}: {fname} SHA-256 differs from receipt")
            continue
        doc, d_err = _read_json(fpath)
        if d_err is not None:
            errs.append(f"{unit_id}/{mesh_case}: {d_err}")
            continue
        if doc.get("power_manifest_sha256") != expected_manifest_sha:
            errs.append(f"{unit_id}/{mesh_case}: doc power_manifest_sha256 mismatch")
        if doc.get("g92e_result_sha256") != expected_g92e_sha:
            errs.append(f"{unit_id}/{mesh_case}: doc g92e_result_sha256 mismatch")
        if doc.get("stack_sha256") != expected_op_pins[mesh_case]["stack_sha256"]:
            errs.append(f"{unit_id}/{mesh_case}: doc stack_sha256 mismatch")
        if doc.get("R_sha256") != expected_op_pins[mesh_case]["R_sha256"]:
            errs.append(f"{unit_id}/{mesh_case}: doc R_sha256 mismatch")
        if doc.get("operator_positivity_ok") is not True or (doc.get("operator_R_projected_min_K_per_W") or -1.0) < 0.0:
            errs.append(f"{unit_id}/{mesh_case}: operator R >= 0 positivity check missing or failed")
        if doc.get("leakage_table_positive_nondecreasing") is not True:
            errs.append(f"{unit_id}/{mesh_case}: leakage table positive non-decreasing check missing or failed")
        amb_map = doc.get("ambients") or {}
        for amb in ambients:
            if amb not in amb_map:
                errs.append(f"{unit_id}/{mesh_case}/{amb}: missing ambient entry")
                continue
            a = amb_map[amb]
            nom = a.get("nominal") or {}
            certs = a.get("certificates") or {}
            # Validity: every converged verdict carries upper_solution; every runaway carries Tarski certificate.
            if nom.get("status") == "converged" and nom.get("upper_solution_certified") is not True:
                errs.append(f"{unit_id}/{mesh_case}/{amb}: converged nominal missing upper_solution certificate")
            if nom.get("status") == "runaway" and nom.get("tarski_runaway_certified") is not True:
                errs.append(f"{unit_id}/{mesh_case}/{amb}: runaway nominal missing Tarski certificate")
            for scope in SCOPES:
                b = a.get(scope) or {}
                if b.get("s_lo_status") != "converged" or b.get("s_lo_upper_solution_certified") is not True:
                    errs.append(f"{unit_id}/{mesh_case}/{amb}/{scope}: s_lo missing upper_solution certificate")
                if b.get("s_hi_status") != "runaway" or b.get("s_hi_tarski_runaway_certified") is not True:
                    errs.append(f"{unit_id}/{mesh_case}/{amb}/{scope}: s_hi missing Tarski runaway certificate")
            if certs.get("all_converged_have_upper_solution") is not True:
                errs.append(f"{unit_id}/{mesh_case}/{amb}: certificates.all_converged_have_upper_solution != True")
            if certs.get("all_runaway_have_tarski") is not True:
                errs.append(f"{unit_id}/{mesh_case}/{amb}: certificates.all_runaway_have_tarski != True")
        docs[mesh_case] = doc
    return rec, docs, errs


def _score_unit(docs, ambients, meshes):
    """Compute B2, B3, B4 metrics and pass flags for one authenticated unit across ambients and meshes."""
    b2_failures, b3_failures, b4_failures = [], [], []
    max_picard = 0.0
    max_width = 0.0
    min_rho_lo = float("inf")
    total_not_conv = 0
    max_mesh_rel = 0.0
    per_amb = {}

    for amb in ambients:
        amb_info = {"meshes": {}, "mesh_shift_rel": {}}
        for mesh_case in meshes:
            a = docs[mesh_case]["ambients"][amb]
            nom = a["nominal"]
            pic_diff = nom.get("newton_picard_max_abs_K")
            # B2 applies to converged fixed points only; a Tarski-certified runaway is not a B2 miss.
            pic_ok = (nom.get("status") == "runaway" and nom.get("tarski_runaway_certified") is True) or (
                nom.get("status") == "converged"
                and nom.get("picard_status") == "converged"
                and isinstance(pic_diff, (int, float))
                and math.isfinite(pic_diff)
                and pic_diff <= B2_PICARD_LIMIT_K
            )
            if isinstance(pic_diff, (int, float)) and math.isfinite(pic_diff):
                max_picard = max(max_picard, float(pic_diff))
            if not pic_ok:
                b2_failures.append(f"{mesh_case}/{amb}: status={nom.get('status')}, picard={nom.get('picard_status')}, diff={pic_diff!r}")

            not_conv = (a.get("certificates") or {}).get("not_converged_probes")
            if type(not_conv) is not int:
                b3_failures.append(f"{mesh_case}/{amb}: not_converged_probes missing ({not_conv!r})")
                not_conv = 0
            total_not_conv += not_conv
            if not_conv > 0:
                b3_failures.append(f"{mesh_case}/{amb}: not_converged_probes={not_conv}")

            sc_info = {}
            for scope in SCOPES:
                b = a[scope]
                width = float(b["s_hi"] / b["s_lo"] - 1.0)
                rho_lo = float(b["rho_at_s_lo"])
                b_nc = b.get("not_converged_probes") if type(b.get("not_converged_probes")) is int else -1  # missing counts as a B3 miss
                max_width = max(max_width, width)
                min_rho_lo = min(min_rho_lo, rho_lo)
                w_ok = math.isfinite(width) and width <= B3_BRACKET_REL_LIMIT
                r_ok = math.isfinite(rho_lo) and rho_lo >= B3_RHO_LO_LIMIT
                if not (w_ok and r_ok and b_nc == 0):
                    b3_failures.append(f"{mesh_case}/{amb}/{scope}: width={width:.3e}, rho_lo={rho_lo:.5f}, not_conv={b_nc}")
                sc_info[scope] = {"s_star": float(b["s_star"]), "bracket_rel_width": width, "rho_at_s_lo": rho_lo}
            peak_k = max(float(nom["bottom_peak_K"]), float(nom["upper_peak_K"]))
            amb_info["meshes"][mesh_case] = {
                "bottom_peak_K": float(nom["bottom_peak_K"]),
                "upper_peak_K": float(nom["upper_peak_K"]),
                "exceeds_leak_table_125C": peak_k > LEAK_TABLE_MAX_K,
                "newton_picard_max_abs_K": pic_diff,
                "scopes": sc_info,
            }
        for scope in SCOPES:
            s16 = float(docs["n16"]["ambients"][amb][scope]["s_star"])
            sv2 = float(docs["n16v2"]["ambients"][amb][scope]["s_star"])
            rel = abs(sv2 / s16 - 1.0)
            max_mesh_rel = max(max_mesh_rel, rel)
            amb_info["mesh_shift_rel"][scope] = float(sv2 / s16 - 1.0)
            if not (math.isfinite(rel) and rel <= B4_MESH_REL_LIMIT):
                b4_failures.append(f"{amb}/{scope}: |s*_n16v2/s*_n16 - 1| = {rel:.5f} > {B4_MESH_REL_LIMIT}")
        per_amb[amb] = amb_info

    return {
        "ambients": per_amb,
        "b2_pass": len(b2_failures) == 0,
        "b3_pass": len(b3_failures) == 0,
        "b4_pass": len(b4_failures) == 0,
        "b2_failures": b2_failures,
        "b3_failures": b3_failures,
        "b4_failures": b4_failures,
        "max_newton_picard_K": max_picard,
        "max_bracket_rel_width": max_width,
        "min_rho_at_s_lo": min_rho_lo if math.isfinite(min_rho_lo) else None,
        "not_converged_probes": total_not_conv,
        "max_mesh_rel_shift": max_mesh_rel,
    }


def evaluate(
    record_dir,
    *,
    power_source="v4-tt-test",
    g3_power_dir=None,
    out_path=None,
    expected_image=loop.IMAGE,
    expected_op_pins=loop.G4_DRY_V1_OPERATOR_PINS,
    expected_g92e_sha=loop.G92E_ASAP7_RESULT_SHA,
    expected_manifest_sha=None,
    units=None,
):
    """Evaluate a G4 record against registration.md (B1-B4 + validity) into result.json."""
    record_dir = Path(record_dir)
    stage_dir = record_dir / "stage"
    results_dir = record_dir / "results"
    meshes = loop.MESH_CASES
    ambients = tuple(loop.AMBIENTS_K)

    row_sha, row_corner, row_label, row_units = loop.G3_POWER_SOURCES[power_source]
    exp_manifest_sha = row_sha if expected_manifest_sha is None else expected_manifest_sha
    unit_list = tuple(row_units if units is None else units)
    test_units = tuple(u for u in unit_list if u != "default")

    validity_issues = []

    # 1. Verify staged G3 power_manifest.json (and optional external g3_power_dir) + tier Liberties.
    staged_man_path = stage_dir / "g3_power" / "power_manifest.json"
    staged_man, man_err = _read_json(staged_man_path)
    if man_err is not None:
        validity_issues.append(f"staged G3 power_manifest: {man_err}")
    else:
        if loop.digest_file(staged_man_path) != exp_manifest_sha:
            validity_issues.append("staged G3 power_manifest.json SHA-256 differs from pin")
        if power_source.startswith(("v3-tt", "v4-tt")) and staged_man.get("corner") != "tt":
            validity_issues.append(f"G3 power_manifest corner {staged_man.get('corner')!r} != 'tt'")
        libs = staged_man.get("liberty_sha256")
        if not isinstance(libs, dict) or not libs:
            validity_issues.append("G3 power_manifest missing liberty_sha256 map")
    if g3_power_dir is not None:
        ext_man_path = Path(g3_power_dir) / "power_manifest.json"
        if not ext_man_path.is_file() or loop.digest_file(ext_man_path) != exp_manifest_sha:
            validity_issues.append(f"external G3 power_manifest {ext_man_path} missing or SHA-256 mismatch")

    # 2. Verify staged operators (stack/R pins and R >= 0 after runaway.operator projection).
    for mesh_case in meshes:
        op_dir = stage_dir / "operators" / mesh_case
        op_rec, o_err = _read_json(op_dir / "receipt.json")
        if o_err is not None:
            validity_issues.append(f"operator/{mesh_case}: {o_err}")
            continue
        if op_rec.get("stack_sha256") != expected_op_pins[mesh_case]["stack_sha256"]:
            validity_issues.append(f"operator/{mesh_case}: stack_sha256 mismatch")
        if op_rec.get("R_sha256") != expected_op_pins[mesh_case]["R_sha256"]:
            validity_issues.append(f"operator/{mesh_case}: R_sha256 mismatch")
        if op_rec.get("positivity_ok") is not True:
            validity_issues.append(f"operator/{mesh_case}: positivity_ok != True")
        r_path = op_dir / "R.npz"
        if not r_path.is_file() or loop.digest_file(r_path) != expected_op_pins[mesh_case]["R_sha256"]:
            validity_issues.append(f"operator/{mesh_case}: R.npz missing or SHA-256 mismatch")
        else:
            try:
                with np.load(r_path, allow_pickle=False) as rd:
                    r_proj = runaway.operator(np.asarray(rd["R"], dtype=np.float64))
                if float(r_proj.min()) < 0.0:
                    validity_issues.append(f"operator/{mesh_case}: projected R.min() < 0")
            except (OSError, ValueError) as exc:
                validity_issues.append(f"operator/{mesh_case}: R.npz invalid ({exc})")

    # 3. Verify staged G92e leakage curve (pinned SHA + positive non-decreasing).
    g92e_path = stage_dir / "g92e_asap7_result.json"
    try:
        rel_curve, _, _ = loop.load_g92e_rvt_curve(g92e_path, expected_sha=expected_g92e_sha)
        if not (np.all(np.isfinite(rel_curve) & (rel_curve > 0)) and np.all(np.diff(rel_curve) >= 0)):
            validity_issues.append("G92e leakage curve is not positive non-decreasing")
    except (OSError, ValueError, KeyError, json.JSONDecodeError) as exc:
        validity_issues.append(f"G92e curve: {exc}")

    # 4. B1 analytic control from results/control.json.
    ctl_doc, ctl_err = _read_json(results_dir / "control.json")
    if ctl_err is not None:
        validity_issues.append(f"control.json: {ctl_err}")
        b1_pass, b1_issues, b1_detail = False, [ctl_err], {}
    else:
        b1_pass, b1_issues, b1_detail = _verify_b1(ctl_doc)

    # 5. Authenticate and score all 16 test units (gated) and default arm (reported only).
    op_pins_used = {m: expected_op_pins[m] for m in meshes}
    receipts = {}
    scored_test = {}
    b2_all_fail, b3_all_fail, b4_all_fail = [], [], []
    worst_b2, worst_b3_width, worst_b3_rho, total_not_conv, worst_b4 = 0.0, 0.0, float("inf"), 0, 0.0

    for uid in test_units:
        rec, docs, errs = _check_unit(
            results_dir, uid,
            expected_image=expected_image,
            expected_manifest_sha=exp_manifest_sha,
            expected_g92e_sha=expected_g92e_sha,
            expected_op_pins=op_pins_used,
            meshes=meshes,
            ambients=ambients,
        )
        if rec is not None:
            receipts[uid] = rec
        if errs:
            validity_issues.extend(errs)
            continue
        sc = _score_unit(docs, ambients, meshes)
        scored_test[uid] = sc
        worst_b2 = max(worst_b2, sc["max_newton_picard_K"])
        worst_b3_width = max(worst_b3_width, sc["max_bracket_rel_width"])
        if sc["min_rho_at_s_lo"] is not None:
            worst_b3_rho = min(worst_b3_rho, sc["min_rho_at_s_lo"])
        total_not_conv += sc["not_converged_probes"]
        worst_b4 = max(worst_b4, sc["max_mesh_rel_shift"])
        b2_all_fail.extend(f"{uid}/{f}" for f in sc["b2_failures"])
        b3_all_fail.extend(f"{uid}/{f}" for f in sc["b3_failures"])
        b4_all_fail.extend(f"{uid}/{f}" for f in sc["b4_failures"])

    default_report = None
    if "default" in unit_list:
        d_rec, d_docs, d_errs = _check_unit(
            results_dir, "default",
            expected_image=expected_image,
            expected_manifest_sha=exp_manifest_sha,
            expected_g92e_sha=expected_g92e_sha,
            expected_op_pins=op_pins_used,
            meshes=meshes,
            ambients=ambients,
        )
        if d_rec is not None:
            receipts["default"] = d_rec
        if d_errs:
            default_report = {"available": False, "errors": d_errs}
        else:
            default_report = {"available": True, "reported_only": True, **_score_unit(d_docs, ambients, meshes)}

    b2_pass = len(b2_all_fail) == 0 and len(scored_test) == len(test_units) > 0  # the unit list itself comes from the pinned power-source row
    b3_pass = len(b3_all_fail) == 0 and len(scored_test) == len(test_units) > 0  # the unit list itself comes from the pinned power-source row
    b4_pass = len(b4_all_fail) == 0 and len(scored_test) == len(test_units) > 0  # the unit list itself comes from the pinned power-source row

    if validity_issues:
        verdict = "INCONCLUSIVE"
    elif b1_pass and b2_pass and b3_pass and b4_pass:
        verdict = "PASS"
    else:
        verdict = "FAIL"

    walls = [float(r["wall_s"]) for r in receipts.values() if isinstance(r.get("wall_s"), (int, float))]
    peaks = [int(r["peak_container_bytes"]) for r in receipts.values() if isinstance(r.get("peak_container_bytes"), int)]
    result = {
        "gate": "G4",
        "protocol": "gates/g4/registration.md",
        "power_source": power_source,
        "power_label": row_label,
        "leakage_corner": row_corner,
        "verdict": verdict,
        "pins": {
            "image": expected_image,
            "power_manifest_sha256": exp_manifest_sha,
            "g92e_result_sha256": expected_g92e_sha,
            "operator_pins": op_pins_used,
        },
        "validity": {
            "pass": len(validity_issues) == 0,
            "issues": validity_issues,
        },
        "bars": {
            "B1_analytic_control": {"pass": b1_pass, "rtol_limit": B1_RTOL_LIMIT, "failures": b1_issues, **b1_detail},
            "B2_newton_vs_picard": {
                "pass": b2_pass,
                "limit_K": B2_PICARD_LIMIT_K,
                "max_abs_K": worst_b2 if scored_test else None,
                "failures": b2_all_fail,
            },
            "B3_bisection_brackets": {
                "pass": b3_pass,
                "bracket_rel_limit": B3_BRACKET_REL_LIMIT,
                "rho_lo_limit": B3_RHO_LO_LIMIT,
                "max_bracket_rel_width": worst_b3_width if scored_test else None,
                "min_rho_at_s_lo": worst_b3_rho if math.isfinite(worst_b3_rho) else None,
                "not_converged_probes": total_not_conv,
                "failures": b3_all_fail,
            },
            "B4_mesh_stability": {
                "pass": b4_pass,
                "rel_limit": B4_MESH_REL_LIMIT,
                "max_abs_rel_shift": worst_b4 if scored_test else None,
                "failures": b4_all_fail,
            },
        },
        "test_window_count": len(test_units),
        "test_windows": scored_test,
        "reported_only_default_arm": default_report,
        "cost": {
            "unit_count": len(receipts),
            "total_wall_s": sum(walls) if walls else None,
            "min_unit_wall_s": min(walls) if walls else None,
            "max_unit_wall_s": max(walls) if walls else None,
            "max_peak_container_bytes": max(peaks) if peaks else None,
            "max_peak_container_gib": (max(peaks) / (1024**3)) if peaks else None,
        },
    }
    if out_path is not None:
        loop.write_json_atomic(out_path, result)
    return result


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("record_dir", type=Path, help="G4 run record directory containing stage/ and results/")
    ap.add_argument("--power-source", choices=sorted(loop.G3_POWER_SOURCES), default="v4-tt-test")
    ap.add_argument("--g3-power-dir", type=Path, default=None, help="optional external G3 power record to cross-check")
    ap.add_argument("--out", type=Path, default=None, help="output result.json path (default: <record_dir>/result.json)")
    args = ap.parse_args(argv)
    out = args.out if args.out is not None else args.record_dir / "result.json"
    res = evaluate(args.record_dir, power_source=args.power_source, g3_power_dir=args.g3_power_dir, out_path=out)
    print(json.dumps({"verdict": res["verdict"], "validity_pass": res["validity"]["pass"],
                      "bars": {k: v["pass"] for k, v in res["bars"].items()}}, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
