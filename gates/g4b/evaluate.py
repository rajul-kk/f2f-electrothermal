"""G4b gated evaluator: independently verify pins, completeness, certificates, and bars into result.json.

Protocol: gates/g4b/registration.md (owner bars fixed 24 Nov 2026; zlow verdict rule 25 Nov 2026).
- Gated population: 16 unseen G3 v4-tt-test windows at nominal (300 K) ambient.
- Reported only: hot (358.15 K) ambient (out-of-table extrapolation caveat) and default arm.
- Registered constants and solver file SHAs are hard-coded below (A9) so drift from registration is caught.
- Validity and can-fail control (zlow) checked before bars (L59, L94).
"""
import argparse
import importlib.util
import json
import math
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]


def _load_unique_module(mod_name, path):
    if mod_name in sys.modules:
        return sys.modules[mod_name]
    spec = importlib.util.spec_from_file_location(mod_name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[mod_name] = mod
    spec.loader.exec_module(mod)
    return mod


g4 = _load_unique_module("g4b_dry_loop", ROOT / "gates" / "g4" / "dry_loop.py")
rg = _load_unique_module("g4b_run_gated", HERE / "run_gated.py")

# Hard-coded registered constants (gates/g4b/registration.md, verified against dry_perron.py & dry_v1; A9).
REG_MESH = "n16"
REG_K = 26
REG_SCALE = 1.1
REG_POWER_FRAC = 0.01
REG_RTOL = 1e-5
REG_TIE = 2e-5
REG_MAX_IT = 400
REG_T_CAP = 1000.0
REG_BASE_BRACKET_BOUNDS = (1e-2, 1e6)
REG_REBRACKET_FACTORS = (0.5, 1.5)
REG_DRY_PERRON_SHA = "1b24f203b0fd9d717840549b33c95ae02cdf475bb799da3f014ffa5ee2387afd"
REG_DRY_LOOP_SHA = "56ad517ce41d19b07562c1643989ae2a4fb037d0e5dcca39eb60ed5eab43cbca"
REG_OPENTSENSE_SOLVER_SHA = "0ba30a2036ff128060a03f7ce9802867b92f781600253a6da47598f1dc99d7aa"

B_FIRST_ORDER_LIMIT = 0.10
LEAK_TABLE_MAX_K = 273.15 + max(g4.TEMPS_C)  # 398.15 K (125 C)
GATED_AMBIENT = "nominal"
REPORTED_AMBIENT = "hot"
EXPECTED_SETS = rg.EXPECTED_SETS
A2_BASELINES = ("hot", "w", "slope", "leak")
C_BASELINES = ("z", "leak", "hot", "slope")
HEX64_RE = re.compile(r"^[0-9a-f]{64}$")
HEX40_RE = re.compile(r"^[0-9a-f]{40}$")


def _read_json(path):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8")), None
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        return None, f"{path}: {exc}"


def _is_finite_num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def _check_base_bracket(b, label):
    errs = []
    if not isinstance(b, dict):
        return [f"{label}: base bracket is not an object"]
    for key in ("s_lo", "s_hi", "s_star", "rho_at_s_lo"):
        if not _is_finite_num(b.get(key)):
            errs.append(f"{label}: base.{key} is missing or non-finite ({b.get(key)!r})")
    if not errs and not (b["s_lo"] > 0.0 and b["s_hi"] >= b["s_lo"]):
        errs.append(f"{label}: invalid base bracket [{b['s_lo']}, {b['s_hi']}]")
    if b.get("s_lo_status") != "converged" or b.get("s_lo_upper_solution_certified") is not True:
        errs.append(f"{label}: base s_lo missing upper_solution certificate")
    if b.get("s_hi_status") != "runaway" or b.get("s_hi_tarski_runaway_certified") is not True:
        errs.append(f"{label}: base s_hi missing Tarski runaway certificate")
    if b.get("not_converged_probes") != 0:
        errs.append(f"{label}: base not_converged_probes={b.get('not_converged_probes')!r}")
    return errs


def _check_unit_doc(doc, label, expected_settings, *, is_gated):
    """Validate a unit record; return (common_issues, gated_only_issues).

    Common issues (provenance/settings/structure/finiteness) apply to every unit.
    Gated-only issues (D_min >= 0, peak_T_K <= 398.15 K, base & perturbed certificates) void the gate only on
    gated 300 K cases and are recorded under reported_only_cases[key]['issues'] on reported cases.
    """
    common = []
    gated_only = []
    if not isinstance(doc, dict):
        return [f"{label}: unit record is not an object"], []
    if doc.get("settings") != expected_settings:
        common.append(f"{label}: unit settings mismatch (L93)")
    msha = doc.get("maps_sha256")
    if not (isinstance(msha, str) and HEX64_RE.match(msha)):
        common.append(f"{label}: invalid maps_sha256 ({msha!r})")
    for fld in ("T_amb_K", "D_min", "peak_T_K", "delta_W", "total_power_W", "z_tier_ratio"):
        if not _is_finite_num(doc.get(fld)):
            common.append(f"{label}: {fld} is missing or non-finite ({doc.get(fld)!r})")

    exp_k = expected_settings["K"]
    if _is_finite_num(doc.get("delta_W")) and _is_finite_num(doc.get("total_power_W")):
        exp_delta = expected_settings["power_frac"] * float(doc["total_power_W"]) / exp_k
        if not math.isclose(float(doc["delta_W"]), exp_delta, rel_tol=1e-9, abs_tol=1e-15):
            common.append(f"{label}: delta_W={doc['delta_W']!r} != power_frac*total_power_W/K ({exp_delta!r})")

    if _is_finite_num(doc.get("D_min")) and doc["D_min"] < 0.0:
        gated_only.append(f"{label}: D_min={doc['D_min']!r} < 0")
    if _is_finite_num(doc.get("peak_T_K")) and doc["peak_T_K"] > LEAK_TABLE_MAX_K:
        gated_only.append(f"{label}: peak_T_K={doc['peak_T_K']:.2f} K exceeds G92e table {LEAK_TABLE_MAX_K:.2f} K")

    base = doc.get("base")
    if not isinstance(base, dict) or not _is_finite_num(base.get("s_star")):
        common.append(f"{label}: base missing or base.s_star non-finite")
    gated_only.extend(_check_base_bracket(base, label))

    sets = doc.get("sets")
    if not isinstance(sets, dict):
        common.append(f"{label}: sets missing or not an object")
        return common, gated_only
    for sname in EXPECTED_SETS:
        row = sets.get(sname)
        if not isinstance(row, dict):
            common.append(f"{label}: missing set {sname!r}")
            continue
        tiles = row.get("tiles")
        if (
            not isinstance(tiles, list)
            or len(tiles) != exp_k
            or not all(isinstance(t, int) and not isinstance(t, bool) for t in tiles)
        ):
            common.append(f"{label}/{sname}: tiles must be a list of {exp_k} ints")
        if not _is_finite_num(row.get("bottom_share")):
            common.append(f"{label}/{sname}: bottom_share missing or non-finite")
        for mode in ("power", "leak"):
            m = row.get(mode)
            if not isinstance(m, dict):
                common.append(f"{label}/{sname}/{mode}: missing perturbation block")
                continue
            for fld in ("s_star", "drop", "pred"):
                if not _is_finite_num(m.get(fld)):
                    common.append(f"{label}/{sname}/{mode}: {fld} missing or non-finite ({m.get(fld)!r})")
            if m.get("certified") is not True:
                gated_only.append(f"{label}/{sname}/{mode}: bracket not certified")
    return common, gated_only


def _check_external_inputs(exp_settings, *, g3_dir, ops_dir, g92e_path, expected_units, ambients_k, unit_docs):
    errs = []
    if g3_dir is not None:
        g3_dir = Path(g3_dir)
        man_path = g3_dir / "power_manifest.json"
        if not man_path.is_file():
            errs.append(f"external G3 power_manifest missing: {man_path}")
        elif rg.sha256_file(man_path) != exp_settings["power_manifest_sha256"]:
            errs.append("external G3 power_manifest.json SHA-256 differs from pin")
        for u in expected_units:
            unit_dir = g3_dir / "results" / u
            rec_path = unit_dir / "receipt.json"
            rec, r_err = _read_json(rec_path)
            if r_err is not None:
                errs.append(f"external G3 unit receipt {u}: {r_err}")
                continue
            if not isinstance(rec, dict):
                errs.append(f"external G3 unit receipt {u}: not a JSON object")
                continue
            exp_msha = rec.get("maps_sha256")
            if not (isinstance(exp_msha, str) and HEX64_RE.match(exp_msha)):
                errs.append(f"external G3 unit receipt {u}: missing or invalid maps_sha256 ({exp_msha!r})")
                continue
            maps_path = unit_dir / "maps_32x32.npz"
            if not maps_path.is_file():
                errs.append(f"external G3 unit {u}: missing maps_32x32.npz")
            elif rg.sha256_file(maps_path) != exp_msha:
                errs.append(f"external G3 unit {u}: maps_32x32.npz SHA-256 differs from receipt maps_sha256")
            for amb in ambients_k:
                key = f"{u}|{amb}"
                if key in unit_docs and isinstance(unit_docs[key], dict) and unit_docs[key].get("maps_sha256") != exp_msha:
                    errs.append(f"{key}: maps_sha256 differs from G3 receipt")
    if ops_dir is not None:
        op_dir = Path(ops_dir) / exp_settings["mesh"]
        op_rec, o_err = _read_json(op_dir / "receipt.json")
        if o_err is not None:
            errs.append(f"external operator receipt: {o_err}")
        elif not isinstance(op_rec, dict):
            errs.append("external operator receipt is not a JSON object")
        else:
            if op_rec.get("stack_sha256") != exp_settings["stack_sha256"]:
                errs.append("external operator stack_sha256 differs from pin")
            if op_rec.get("R_sha256") != exp_settings["R_sha256"]:
                errs.append("external operator R_sha256 differs from pin")
        r_npz = op_dir / "R.npz"
        if not r_npz.is_file() or rg.sha256_file(r_npz) != exp_settings["R_sha256"]:
            errs.append("external operator R.npz missing or SHA-256 differs from pin")
    if g92e_path is not None:
        gp = Path(g92e_path)
        if not gp.is_file() or rg.sha256_file(gp) != exp_settings["g92e_result_sha256"]:
            errs.append("external G92e result.json missing or SHA-256 differs from pin")
    return errs


def _summarize_case(doc, tie):
    sets = doc["sets"]
    dz = float(sets["z"]["power"]["drop"])
    pz = float(sets["z"]["power"]["pred"])
    dl = float(sets["leak"]["power"]["drop"])
    dh = float(sets["hot"]["power"]["drop"])
    dzlow = float(sets["zlow"]["power"]["drop"])
    dw_lk = float(sets["w"]["leak"]["drop"])
    rel_err_z = abs(dz - pz) / dz if dz > 0.0 else float("inf")
    a1_ok = dz >= dl + tie
    a2_margin = min(dz - float(sets[b]["power"]["drop"]) for b in A2_BASELINES)
    a2_ok = a2_margin >= -tie
    b_ok = dz > tie and math.isfinite(rel_err_z) and rel_err_z <= B_FIRST_ORDER_LIMIT
    c_margin = min(dw_lk - float(sets[b]["leak"]["drop"]) for b in C_BASELINES)
    c_ok = c_margin >= -tie
    zlow_ok = dzlow < dl + tie
    ov = sets["z"].get("overlap")
    return {
        "s_star": float(doc["base"]["s_star"]),
        "peak_T_K": float(doc["peak_T_K"]),
        "exceeds_g92e_table_398_15K": bool(doc["peak_T_K"] > LEAK_TABLE_MAX_K),
        "picard_it": int(doc.get("picard_it", 0)),
        "z_tier_ratio": float(doc["z_tier_ratio"]),
        "peak_x_differs_from_peak_T": bool(doc.get("peak_x_tile") != doc.get("peak_T_tile")),
        "drop_z": dz,
        "pred_z": pz,
        "drop_z_minus_leak": dz - dl,
        "drop_z_minus_hot": dz - dh,
        "pred_z_minus_hot": pz - float(sets["hot"]["power"]["pred"]),
        "a2_min_margin": a2_margin,
        "first_order_rel_err_z": rel_err_z if math.isfinite(rel_err_z) else None,
        "c_min_margin": c_margin,
        "drop_zlow_minus_leak": dzlow - dl,
        "bottom_share": {s: float(sets[s]["bottom_share"]) for s in EXPECTED_SETS},
        "overlap_z": dict(ov) if isinstance(ov, dict) else {},
        "wall_s": doc.get("wall_s"),
        "a1_pass": a1_ok,
        "a2_pass": a2_ok,
        "b_pass": b_ok,
        "c_pass": c_ok,
        "zlow_control_pass": zlow_ok,
    }


def _check_summary(summary_dict, exp_settings, expected_keys, tie):
    """Validity issues of a parsed summary.json object against the registered pins and expected unit keys."""
    issues = []
    if summary_dict.get("complete") is not True:
        issues.append(f"summary.json complete={summary_dict.get('complete')!r} != True")
    if summary_dict.get("end_marker") != rg.END_MARKER:
        issues.append(f"summary.json end_marker={summary_dict.get('end_marker')!r} != {rg.END_MARKER!r}")
    for k_pin, v_pin in exp_settings.items():
        if summary_dict.get(k_pin) != v_pin:
            issues.append(f"summary.json {k_pin}={summary_dict.get(k_pin)!r} != {v_pin!r}")
    r_min = summary_dict.get("R_min")
    if not _is_finite_num(r_min) or r_min < 0.0:
        issues.append(f"summary.json R_min invalid ({r_min!r})")
    if not _is_finite_num(summary_dict.get("tie")) or abs(summary_dict["tie"] - tie) > 1e-12:
        issues.append(f"summary.json tie={summary_dict.get('tie')!r} != {tie!r}")
    sum_units = summary_dict.get("units")
    if not isinstance(sum_units, dict):
        issues.append("summary.json units is missing or not a JSON object")
    elif set(sum_units) != set(expected_keys):
        missing = sorted(set(expected_keys) - set(sum_units))
        extra = sorted(set(sum_units) - set(expected_keys))
        issues.append(f"summary.json units keys mismatch (missing={missing}, extra={extra})")
    return issues


def _score_gated(gated_keys, unit_docs, unit_checks, tie):
    """Score every valid gated case; return (cases, (a1, a2, b, c, zlow) failure lists)."""
    cases = {}
    a1_fail, a2_fail, b_fail, c_fail, zlow_fail = [], [], [], [], []
    for key in gated_keys:
        if key not in unit_docs:
            continue
        common_issues, gated_only_issues = unit_checks[key]
        if common_issues or gated_only_issues:
            continue
        sc = _summarize_case(unit_docs[key], tie)
        cases[key] = sc
        if not sc["a1_pass"]:
            a1_fail.append(f"{key}: drop(z)-drop(leak)={sc['drop_z_minus_leak']:.3e} < {tie:.1e}")
        if not sc["a2_pass"]:
            a2_fail.append(f"{key}: min(drop(z)-drop(base))={sc['a2_min_margin']:.3e} < -{tie:.1e}")
        if not sc["b_pass"]:
            b_fail.append(f"{key}: drop={sc['drop_z']:.3e}, rel_err={sc['first_order_rel_err_z']}")
        if not sc["c_pass"]:
            c_fail.append(f"{key}: min(drop_leak(w)-drop_leak(base))={sc['c_min_margin']:.3e} < -{tie:.1e}")
        if not sc["zlow_control_pass"]:
            zlow_fail.append(f"{key}: drop(zlow)-drop(leak)={sc['drop_zlow_minus_leak']:.3e} >= {tie:.1e}")
    return cases, (a1_fail, a2_fail, b_fail, c_fail, zlow_fail)


def evaluate(
    run_dir,
    *,
    source=rg.DEFAULT_SOURCE,
    out_path=None,
    g3_dir=None,
    ops_dir=None,
    g92e_path=None,
    power_sources=g4.G3_POWER_SOURCES,
    operator_pins=g4.G4_DRY_V1_OPERATOR_PINS,
    expected_g92e_sha=g4.G92E_ASAP7_RESULT_SHA,
    expected_mesh=REG_MESH,
    expected_k=REG_K,
    expected_scale=REG_SCALE,
    expected_power_frac=REG_POWER_FRAC,
    expected_rtol=REG_RTOL,
    expected_tie=REG_TIE,
    expected_max_it=REG_MAX_IT,
    expected_t_cap=REG_T_CAP,
    expected_base_bracket_bounds=REG_BASE_BRACKET_BOUNDS,
    expected_rebracket_factors=REG_REBRACKET_FACTORS,
    expected_dry_perron_sha=REG_DRY_PERRON_SHA,
    expected_dry_loop_sha=REG_DRY_LOOP_SHA,
    expected_opentsense_sha=REG_OPENTSENSE_SOLVER_SHA,
    expected_opentsense_head=None,
    ambients_k=g4.AMBIENTS_K,
):
    """Evaluate a G4b run directory independently against hard-coded registration.md constants (A9)."""
    run_dir = Path(run_dir)
    eval_sha = rg.sha256_file(Path(__file__))
    manifest_sha, leakage_corner, power_label, source_units = power_sources[source]
    source_units = tuple(source_units)
    gated_units = tuple(u for u in source_units if u != "default")
    op_pin = operator_pins[expected_mesh]
    tie = float(expected_tie)
    expected_keys = [f"{u}|{a}" for u in source_units for a in ambients_k]
    gated_keys = [f"{u}|{GATED_AMBIENT}" for u in gated_units]

    validity_issues = []

    # 1. Read summary.json first so opentsense_git_head can be checked consistently across summary & every unit.
    summary, s_err = _read_json(run_dir / "summary.json")
    summary_dict = summary if (s_err is None and isinstance(summary, dict)) else None
    if expected_opentsense_head is not None:
        exp_ots_head = expected_opentsense_head
    elif summary_dict is not None:
        exp_ots_head = summary_dict.get("opentsense_git_head")
    else:
        exp_ots_head = None
    if exp_ots_head is not None and not (isinstance(exp_ots_head, str) and HEX40_RE.match(exp_ots_head)):
        validity_issues.append(f"invalid opentsense_git_head ({exp_ots_head!r})")

    exp_settings = rg.build_settings(
        source,
        manifest_sha,
        op_pin["stack_sha256"],
        op_pin["R_sha256"],
        expected_g92e_sha,
        k=expected_k,
        scale=expected_scale,
        power_frac=expected_power_frac,
        rtol=expected_rtol,
        max_it=expected_max_it,
        t_cap=expected_t_cap,
        base_bracket_bounds=expected_base_bracket_bounds,
        rebracket_factors=expected_rebracket_factors,
        dry_perron_sha=expected_dry_perron_sha,
        dry_loop_sha=expected_dry_loop_sha,
        opentsense_sha=expected_opentsense_sha,
        opentsense_head=exp_ots_head,
        mesh=expected_mesh,
    )

    if s_err is not None:
        validity_issues.append(f"summary.json: {s_err}")
    elif summary_dict is None:
        validity_issues.append("summary.json is not a JSON object")
    else:
        validity_issues.extend(_check_summary(summary_dict, exp_settings, expected_keys, tie))

    # 2. Independently read every expected per-unit JSON from disk (never trust summary.json alone; A17, L29, L83).
    unit_docs = {}
    unit_checks = {}
    sum_units_dict = summary_dict.get("units") if (summary_dict and isinstance(summary_dict.get("units"), dict)) else None
    for u in source_units:
        for amb in ambients_k:
            key = f"{u}|{amb}"
            fpath = run_dir / rg.unit_filename(u, amb)
            doc, u_err = _read_json(fpath)
            if u_err is not None:
                validity_issues.append(f"missing/invalid unit file {key}: {u_err}")
                continue
            if not isinstance(doc, dict):
                validity_issues.append(f"{key}: unit file {fpath.name} is not a JSON object")
                continue
            if doc.get("unit") != u or doc.get("ambient") != amb:
                validity_issues.append(f"{key}: file identity ({doc.get('unit')!r}, {doc.get('ambient')!r}) mismatch")
                continue
            if sum_units_dict is not None and sum_units_dict.get(key) != doc:
                validity_issues.append(f"{key}: summary.json entry differs from on-disk {fpath.name}")
            is_gated = (u in gated_units) and (amb == GATED_AMBIENT)
            common_issues, gated_only_issues = _check_unit_doc(doc, key, exp_settings, is_gated=is_gated)
            validity_issues.extend(common_issues)
            if is_gated:
                validity_issues.extend(gated_only_issues)
            unit_docs[key] = doc
            unit_checks[key] = (common_issues, gated_only_issues)

    # 3. Optional on-disk re-hashing of external inputs (L85).
    validity_issues.extend(
        _check_external_inputs(
            exp_settings, g3_dir=g3_dir, ops_dir=ops_dir, g92e_path=g92e_path,
            expected_units=source_units, ambients_k=ambients_k, unit_docs=unit_docs,
        )
    )

    # 4. Score gated population (16 test windows at 300 K) and reported-only population independently (L58, L59).
    gated_cases, (a1_fail, a2_fail, b_fail, c_fail, zlow_fail) = _score_gated(gated_keys, unit_docs, unit_checks, tie)

    reported_cases = {}
    reported_keys = [k for k in expected_keys if k not in gated_keys]
    for key in reported_keys:
        if key not in unit_docs:
            continue
        common_issues, gated_only_issues = unit_checks[key]
        if common_issues:
            reported_cases[key] = {"reported_only": True, "certified": False, "issues": common_issues + gated_only_issues}
            continue
        sc = _summarize_case(unit_docs[key], tie)
        sc["certified"] = not any("certified" in msg or "bracket" in msg or "not_converged" in msg for msg in gated_only_issues)
        sc["issues"] = gated_only_issues
        sc["reported_only"] = True
        reported_cases[key] = sc

    # Computed completeness (never hard-coded; L29, L94).
    all_units_present = len(unit_docs) == len(expected_keys) > 0
    all_gated_scored = len(gated_cases) == len(gated_keys) > 0
    complete = bool(all_units_present and all_gated_scored and len(validity_issues) == 0)

    a1_pass = all_gated_scored and len(a1_fail) == 0
    a2_pass = all_gated_scored and len(a2_fail) == 0
    b_pass = all_gated_scored and len(b_fail) == 0
    c_pass = all_gated_scored and len(c_fail) == 0
    zlow_pass = all_gated_scored and len(zlow_fail) == 0

    # Validity / finiteness checked BEFORE bars (L59, L94); owner, 25 Nov: can-fail control (zlow) -> INCONCLUSIVE.
    if not complete or validity_issues or not zlow_pass:
        verdict = "INCONCLUSIVE"
    elif a1_pass and a2_pass and b_pass and c_pass:
        verdict = "PASS"
    else:
        verdict = "FAIL"

    def _range(vals):
        vals = [v for v in vals if _is_finite_num(v)]
        return [min(vals), max(vals)] if vals else None

    walls = [d["wall_s"] for d in unit_docs.values() if _is_finite_num(d.get("wall_s"))]
    result = {
        "gate": "G4b",
        "protocol": "gates/g4b/registration.md",
        "evaluator_sha256": eval_sha,
        "power_source": source,
        "power_label": power_label,
        "leakage_corner": leakage_corner,
        "verdict": verdict,
        "complete": complete,
        "gated_ambient": GATED_AMBIENT,
        "gated_case_count": len(gated_keys),
        "scored_gated_count": len(gated_cases),
        "expected_total_cases": len(expected_keys),
        "found_total_cases": len(unit_docs),
        "pins": exp_settings,
        "validity": {
            "pass": len(validity_issues) == 0,
            "issues": validity_issues,
        },
        "bars": {
            "a1_z_beats_leak": {
                "pass": a1_pass,
                "tie": tie,
                "range_drop_z_minus_leak": _range([c["drop_z_minus_leak"] for c in gated_cases.values()]),
                "failures": a1_fail,
            },
            "a2_z_non_inferior": {
                "pass": a2_pass,
                "tie": tie,
                "min_margin": min((c["a2_min_margin"] for c in gated_cases.values()), default=None),
                "failures": a2_fail,
            },
            "b_first_order_law": {
                "pass": b_pass,
                "rel_err_limit": B_FIRST_ORDER_LIMIT,
                "min_drop_limit": tie,
                "range_rel_err": _range([c["first_order_rel_err_z"] for c in gated_cases.values()]),
                "failures": b_fail,
            },
            "c_g101_leak_replication": {
                "pass": c_pass,
                "tie": tie,
                "min_margin": min((c["c_min_margin"] for c in gated_cases.values()), default=None),
                "failures": c_fail,
            },
            "zlow_can_fail_control": {
                "pass": zlow_pass,
                "range_drop_zlow_minus_leak": _range([c["drop_zlow_minus_leak"] for c in gated_cases.values()]),
                "failures": zlow_fail,
            },
        },
        "reported_summary": {
            "gated_300K_drop_z_minus_hot_range": _range([c["drop_z_minus_hot"] for c in gated_cases.values()]),
            "gated_300K_peak_x_differs_count": sum(c["peak_x_differs_from_peak_T"] for c in gated_cases.values()),
            "gated_300K_z_tier_ratio_range": _range([c["z_tier_ratio"] for c in gated_cases.values()]),
            "hot_358K_exceeds_table_count": sum(
                1 for k, c in reported_cases.items()
                if k.endswith(f"|{REPORTED_AMBIENT}") and c.get("exceeds_g92e_table_398_15K")
            ),
            "hot_358K_caveat": "358.15 K boundaries may exceed G92e 398.15 K table (end-segment extrapolation); reported only",
        },
        "gated_cases": gated_cases,
        "reported_only_cases": reported_cases,
        "cost": {
            "unit_count": len(unit_docs),
            "total_wall_s": round(sum(walls), 1) if walls else None,
            "min_wall_s": min(walls) if walls else None,
            "max_wall_s": max(walls) if walls else None,
        },
    }
    if out_path is not None:
        rg.write_json_lf(out_path, result)
    return result


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("run_dir", type=Path, help="G4b run directory containing summary.json and per-unit JSONs")
    ap.add_argument("--source", default=rg.DEFAULT_SOURCE, help=f"G3 power source key (default: {rg.DEFAULT_SOURCE})")
    ap.add_argument("--out", type=Path, default=None, help="output result.json path (default: <run_dir>/result.json)")
    ap.add_argument("--g3-dir", type=Path, default=None, help="optional G3 power dir for on-disk re-hashing (L85)")
    ap.add_argument("--ops-dir", type=Path, default=None, help="optional G4 operators dir for on-disk re-hashing (L85)")
    ap.add_argument("--g92e", type=Path, default=None, help="optional G92e result.json for on-disk re-hashing (L85)")
    args = ap.parse_args(argv)
    out = args.out if args.out is not None else args.run_dir / "result.json"
    res = evaluate(
        args.run_dir,
        source=args.source,
        out_path=out,
        g3_dir=args.g3_dir,
        ops_dir=args.ops_dir,
        g92e_path=args.g92e,
    )
    print(json.dumps({
        "verdict": res["verdict"],
        "complete": res["complete"],
        "validity_pass": res["validity"]["pass"],
        "bars": {k: v["pass"] for k, v in res["bars"].items()},
    }, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
