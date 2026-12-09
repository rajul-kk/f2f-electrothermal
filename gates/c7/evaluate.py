"""C7 evaluator: BS/FS runaway-margin ratios and verdict from run_c7.py output.

    python -B evaluate.py <c7.json> [result.json] [--g3-manifest <power_manifest.json>]
        [--include-default] [--runner-rc <int>] [--host-inputs-mismatch]

Rules (gates/c7/draft.md):
- One cell = one (window, Vt, ambient_K, solver); ratio = s_crit_thermal(bs) / s_crit_thermal(c6.fs_of(bs)).
- Plan axes (planned_stacks, planned_solvers, windows, vts, ambients_K) must be explicit and unique, and observed case
  row keys must match their Cartesian product exactly; missing, extra, duplicate, malformed, or contradictory rows
  (both non-empty s_crit_thermal_err and populated s_crit_thermal) -> INVALID.
- Exclusion reasons are classified separately as 'nonconverged', 'bracket_miss', or 'ceiling'
  (s_crit_thermal >= c6.BRACKET[1] * (1 - BRACKET_RTOL); s_crit_thermal_hi is diagnostic only).
- An excluded cell whose other-solver twin (same stack pair, window, Vt, ambient, other solver) is valid takes the
  twin's ratio into the per-stack max and is reported in twin_substitutions; only cells where both solvers fail (or no
  valid twin exists) count as exclusions toward the 5% budget.
- INVALID if incomplete, nonzero runner_rc, host-input mismatch, a planned solver failed, >5% of cells are excluded,
  any backside stack has no valid cell, reproduction does not cover every planned solver x vt x ambient on the
  designated stack within 1e-9 relative, a C7c validity check fails, or a gate verdict lacks required provenance.
- Gate eligibility requires ALL of: power_manifest_sha256 == GATED_POWER_MANIFEST_SHA256, 'default' among windows,
  the 8 C7c stacks, both solvers, 3 Vts, 2 ambients, grid == 16, and full manifest window match. Eligible runs emit
  kind='gate', gate='C7', and PASS / FAIL / INVALID; all other runs emit kind='diagnostic' (no gate='C7') and
  DIAGNOSTIC_PASS / DIAGNOSTIC_FAIL / INVALID.
"""
import argparse
import hashlib
import json
import math
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
_ROOT = HERE.parent.parent if (HERE.parent.parent / "dry" / "c6").is_dir() else None
if _ROOT is not None:
    for _cand in (_ROOT / "dry" / "c6", _ROOT / "dry" / "c7", _ROOT / "gates" / "g4c"):
        if _cand.is_dir() and str(_cand) not in sys.path:
            sys.path.insert(0, str(_cand))
elif str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import c6
import c7c

BAR_MAX_RATIO = 0.90
MAX_EXCLUDED_FRAC = 0.05
REPRO_TOL_REL = 1e-9
BRACKET_UPPER = float(c6.BRACKET[1])
BRACKET_RTOL = 1e-4
# Ceiling exclusion rule: applied to s_crit_thermal (s_lo) only; s_crit_thermal_hi (s_hi) is diagnostic only.
# Excluded iff s_lo >= c6.BRACKET[1] * (1 - BRACKET_RTOL) (999.9 for BRACKET[1] = 1e3, rtol = 1e-4),
# i.e. the bracket search never found thermal runaway below the upper bracket ceiling.
BRACKET_CEILING = BRACKET_UPPER * (1.0 - BRACKET_RTOL)
D4_TOL_K = 1e-4
DIRECT_TOL_K = 0.05
GATED_POWER_MANIFEST_SHA256 = "bb25013aa2dee34294f772afbd39897d5d777a27f4d28df3823e24de19c32b9b"
EXCLUSION_REASONS = ("nonconverged", "bracket_miss", "ceiling")


def _is_finite_number(val):
    return not isinstance(val, bool) and isinstance(val, (int, float)) and math.isfinite(val)


def _is_sha256_hex(val):
    return isinstance(val, str) and len(val) == 64 and all(c in "0123456789abcdefABCDEF" for c in val)


def _other_solver(sv):
    if sv == "pact":
        return "ice"
    if sv == "ice":
        return "pact"
    return None


def _sha256_file(path):
    h = hashlib.sha256()
    with Path(path).open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _g3_files_digest(maps_sha, receipts_sha):
    h = hashlib.sha256()
    for uid in sorted(set(maps_sha) | set(receipts_sha)):
        h.update(f"{uid}\treceipt.json\t{receipts_sha[uid]}\n".encode())
        h.update(f"{uid}\tmaps_32x32.npz\t{maps_sha[uid]}\n".encode())
    return h.hexdigest()


def registered_plan(manifest_windows, *, include_default=False, power_manifest_sha256=None):
    """Build the full registered C7 plan for a G3 manifest's window ids."""
    windows = sorted(manifest_windows)
    if include_default:
        windows.append("default")
    plan = {
        "stacks": list(c7c.DEFAULT_STACKS),
        "solvers": list(c7c.SOLVERS),
        "windows": windows,
        "vts": list(c6.VTS),
        "ambients_K": [float(a) for a in c7c.AMBIENTS_K],
    }
    if power_manifest_sha256 is not None:
        plan["power_manifest_sha256"] = power_manifest_sha256
    return plan


def expected_plan_from_manifest(manifest_path, *, include_default=False):
    """Load G3 power_manifest.json and return its full registered C7 plan."""
    mpath = Path(manifest_path)
    manifest = json.loads(mpath.read_text(encoding="utf-8"))
    vcd_units = manifest.get("vcd_units")
    if not isinstance(vcd_units, dict) or not vcd_units:
        raise ValueError(f"{mpath}: missing or empty vcd_units")
    return registered_plan(vcd_units, include_default=include_default, power_manifest_sha256=_sha256_file(mpath))


def _classify_err_reason(row, err):
    """Classify a non-empty s_crit_thermal_err as 'nonconverged' or 'bracket_miss'."""
    reason = row.get("s_crit_thermal_reason")
    if reason in ("nonconverged", "bracket_miss"):
        return reason
    low = err.lower()
    if "not converged" in low or "not_converged" in low or "nonconverg" in low:
        return "nonconverged"
    return "bracket_miss"


def _classify_row(row, side):
    """Classify one side of a BS/FS cell as ('valid', None), ('exclude', reason), or ('invalid', reason)."""
    if row is None:
        return ("invalid", f"missing_{side}")
    err = row.get("s_crit_thermal_err")
    s = row.get("s_crit_thermal")
    if err is not None:
        if not isinstance(err, str) or not err.strip():
            return ("invalid", f"{side}_malformed_err")
        if s is not None:
            return ("invalid", f"{side}_contradictory_err_and_s")
        return ("exclude", _classify_err_reason(row, err))
    if not _is_finite_number(s) or float(s) <= 0.0:
        return ("invalid", f"{side}_malformed_s")
    if float(s) >= BRACKET_CEILING:
        return ("exclude", "ceiling")
    return ("valid", None)


def _require_plan_axis(res, key, problems, *, numeric=False):
    """Extract an explicit, non-empty, unique plan axis from res; record any violation in problems."""
    if key not in res or not isinstance(res[key], list) or not res[key]:
        problems.append(f"plan axis {key!r} missing or empty")
        return []
    vals = []
    for item in res[key]:
        if numeric:
            if not _is_finite_number(item):
                problems.append(f"plan axis {key!r} has invalid numeric entry: {item!r}")
                continue
            vals.append(float(item))
        else:
            if not isinstance(item, str) or not item.strip():
                problems.append(f"plan axis {key!r} has invalid entry: {item!r}")
                continue
            vals.append(item)
    if len(set(vals)) != len(vals):
        problems.append(f"plan axis {key!r} contains duplicate entries")
    return list(dict.fromkeys(vals))


def _check_reproduction(res, planned_stacks, planned_solvers, planned_vts, planned_ambients, problems):
    """Verify uniform-workload reproduction covers planned solver x vt x ambient on designated stack within tol."""
    expected_stack = (
        c7c.C4_REF_STACK if c7c.C4_REF_STACK in planned_stacks else (planned_stacks[0] if planned_stacks else None)
    )
    expected_keys = (
        {(expected_stack, sv, vt, amb)
         for sv in planned_solvers for vt in planned_vts for amb in planned_ambients}
        if expected_stack is not None else set()
    )
    repro = res.get("reproduction")
    if not isinstance(repro, dict) or not isinstance(repro.get("cases"), list) or not repro["cases"]:
        problems.append("reproduction check missing or empty")
        return {
            "ok": False, "stack": None, "expected_stack": expected_stack,
            "cases_checked": 0, "cases_expected": len(expected_keys), "max_rel_diff": None,
        }
    max_rel = 0.0
    bad = []
    if expected_stack is not None and repro.get("stack") != expected_stack:
        bad.append(f"stack {repro.get('stack')!r} != designated {expected_stack!r}")
    seen = set()
    for c in repro["cases"]:
        if not isinstance(c, dict) or not _is_finite_number(c.get("ambient_K")):
            bad.append("malformed reproduction entry")
            continue
        k = (c.get("stack"), c.get("solver"), c.get("vt"), float(c["ambient_K"]))
        if k in seen:
            bad.append(f"duplicate reproduction row: {k}")
        seen.add(k)
        got = c.get("s_crit_thermal")
        ref = c.get("ref_s_crit_thermal")
        if (
            c.get("error")
            or not (_is_finite_number(got) and _is_finite_number(ref) and float(got) > 0.0 and float(ref) > 0.0)
        ):
            bad.append(f"{k[0]}/{k[1]}/{k[2]}/{k[3]}: missing/error")
            continue
        rel = abs(float(got) - float(ref)) / abs(float(ref))
        max_rel = max(max_rel, rel)
        if rel > REPRO_TOL_REL:
            bad.append(f"{k[0]}/{k[1]}/{k[2]}/{k[3]}: rel={rel:.3e}")
    missing = sorted(expected_keys - seen)
    extra = sorted(seen - expected_keys)
    if missing:
        bad.append(f"missing {len(missing)}/{len(expected_keys)} reproduction row(s), e.g. {missing[:3]}")
    if extra:
        bad.append(f"extra {len(extra)} unexpected reproduction row(s), e.g. {extra[:3]}")
    ok = bool(repro.get("ok") is True and not bad and bool(expected_keys))
    if not ok:
        detail = "; ".join(bad[:5]) if bad else "reproduction.ok is not True"
        problems.append(f"reproduction failed (tol {REPRO_TOL_REL:.0e}): {detail}")
    return {
        "ok": ok,
        "stack": repro.get("stack"),
        "expected_stack": expected_stack,
        "cases_checked": len(repro["cases"]),
        "cases_expected": len(expected_keys),
        "max_rel_diff": max_rel,
    }


def _check_validity_extras(res, planned_stacks, planned_solvers, problems):
    """Check planned solver failures and C7c sanity checks; empty or missing stacks metadata is INVALID."""
    stacks_meta = res.get("stacks")
    if not isinstance(stacks_meta, dict) or not stacks_meta:
        problems.append("stacks metadata missing or empty")
    else:
        for name in planned_stacks:
            st_entry = stacks_meta.get(name)
            solvers = st_entry.get("solvers", {}) if isinstance(st_entry, dict) else {}
            if not isinstance(solvers, dict):
                solvers = {}
            for sv in planned_solvers:
                if sv not in solvers:
                    problems.append(f"planned solver missing: {name}/{sv}")
                elif "error" in solvers[sv]:
                    problems.append(f"planned solver failed: {name}/{sv}: {solvers[sv]['error']}")
                else:
                    info = solvers[sv]
                    if "check_1d_rel" in info and abs(float(info["check_1d_rel"])) > c6.A_TOL:
                        problems.append(f"1-D thermal check out of 10%: {name}/{sv} ({info['check_1d_rel']:+.3%})")
                    if "d4_sym_max_abs_k" in info and float(info["d4_sym_max_abs_k"]) > D4_TOL_K:
                        problems.append(f"PACT D4 symmetry exceeded {D4_TOL_K} K: {name} ({info['d4_sym_max_abs_k']:.3e})")
    ch = res.get("checks")
    if isinstance(ch, dict):
        if "d_1tile_thermal_rel" in ch and abs(float(ch["d_1tile_thermal_rel"])) > c6.D_TOL:
            problems.append(f"1-tile thermal check failed: {ch['d_1tile_thermal_rel']:+.3e}")
        c1 = ch.get("coupled_1tile")
        if isinstance(c1, dict) and c1.get("ok") is not True:
            problems.append(f"1-tile coupled check failed: {c1}")
        for st, d in ch.get("d4_and_direct", {}).items():
            if d.get("off_wedge_max_abs_k") is not None and float(d["off_wedge_max_abs_k"]) > DIRECT_TOL_K:
                problems.append(f"3D-ICE off-wedge check failed on {st}: {d['off_wedge_max_abs_k']:.4f} K")
            if d.get("g3_map_max_abs_k") is not None and float(d["g3_map_max_abs_k"]) > DIRECT_TOL_K:
                problems.append(f"3D-ICE G3 map check failed on {st}: {d['g3_map_max_abs_k']:.4f} K")


def _check_expected_plan(res, planned_stacks, planned_solvers, planned_windows, planned_vts, planned_ambients,
                         inputs_out, expected_plan, problems):
    """Compare the run's plan axes, grid, default window, and manifest sha against gate eligibility."""
    mismatches = []
    grid = res.get("grid")
    if isinstance(grid, bool) or grid != c7c.GRID:
        mismatches.append(f"grid: got {grid!r}, registered {c7c.GRID}")
    fixed = (
        ("stacks", set(planned_stacks), set(c7c.DEFAULT_STACKS)),
        ("solvers", set(planned_solvers), set(c7c.SOLVERS)),
        ("vts", set(planned_vts), set(c6.VTS)),
        ("ambients_K", set(planned_ambients), {float(a) for a in c7c.AMBIENTS_K}),
    )
    for axis, got, reg in fixed:
        if got != reg:
            mismatches.append(f"{axis}: got {len(got)} ({sorted(got)[:3]}), registered {len(reg)}")
    if "default" not in planned_windows:
        mismatches.append("windows: missing required 'default' window")

    got_sha = inputs_out.get("power_manifest_sha256") if isinstance(inputs_out, dict) else None
    if expected_plan is None:
        if not any(m.startswith("windows:") for m in mismatches):
            mismatches.append("windows: no expected_plan / --g3-manifest supplied")
        if got_sha != GATED_POWER_MANIFEST_SHA256:
            mismatches.append(f"power_manifest_sha256: got {got_sha!r}, registered {GATED_POWER_MANIFEST_SHA256}")
        return mismatches

    exp_axes = (
        ("stacks", set(planned_stacks), set(expected_plan["stacks"])),
        ("solvers", set(planned_solvers), set(expected_plan["solvers"])),
        ("windows", set(planned_windows), set(expected_plan["windows"])),
        ("vts", set(planned_vts), set(expected_plan["vts"])),
        ("ambients_K", set(planned_ambients), {float(a) for a in expected_plan["ambients_K"]}),
    )
    for axis, got, exp in exp_axes:
        if got != exp and not any(m.startswith(f"{axis}:") for m in mismatches):
            mismatches.append(f"{axis}: got {len(got)}, expected {len(exp)}")

    exp_sha = expected_plan.get("power_manifest_sha256")
    if exp_sha is not None:
        if exp_sha != GATED_POWER_MANIFEST_SHA256:
            mismatches.append(f"power_manifest_sha256: got {exp_sha}, registered {GATED_POWER_MANIFEST_SHA256}")
        if got_sha is not None and got_sha != exp_sha:
            problems.append(f"power_manifest_sha256 mismatch ({got_sha} != {exp_sha})")
            if got_sha != GATED_POWER_MANIFEST_SHA256 and not any(
                m.startswith("power_manifest_sha256:") for m in mismatches
            ):
                mismatches.append(
                    f"power_manifest_sha256: got {got_sha}, registered {GATED_POWER_MANIFEST_SHA256}"
                )
    elif got_sha != GATED_POWER_MANIFEST_SHA256:
        mismatches.append(f"power_manifest_sha256: got {got_sha!r}, registered {GATED_POWER_MANIFEST_SHA256}")
    return mismatches


def _carry_and_verify_inputs(res, planned_windows, problems):
    """Carry input hashes (including G3 map/receipt digests) into result.json and verify consistency."""
    inputs_out = dict(res["inputs"]) if isinstance(res.get("inputs"), dict) else None
    g3 = res.get("g3")
    if isinstance(g3, dict):
        for src_k, dst_k in (
            ("files_sha256", "g3_files_sha256"),
            ("maps_sha256", "g3_maps_sha256"),
            ("receipts_sha256", "g3_receipts_sha256"),
        ):
            if src_k in g3:
                if inputs_out is None:
                    inputs_out = {}
                if dst_k not in inputs_out:
                    inputs_out[dst_k] = g3[src_k]
    if isinstance(inputs_out, dict) and any(
        k in inputs_out for k in ("g3_files_sha256", "g3_maps_sha256", "g3_receipts_sha256")
    ):
        files_sha = inputs_out.get("g3_files_sha256")
        maps = inputs_out.get("g3_maps_sha256")
        recs = inputs_out.get("g3_receipts_sha256")
        if (
            not _is_sha256_hex(files_sha)
            or not isinstance(maps, dict)
            or not isinstance(recs, dict)
            or set(maps) != set(recs)
            or not all(_is_sha256_hex(v) for v in maps.values())
            or not all(_is_sha256_hex(v) for v in recs.values())
            or _g3_files_digest(maps, recs) != files_sha
        ):
            problems.append("g3_files_sha256 does not match g3_maps_sha256 + g3_receipts_sha256")
        elif planned_windows and set(maps) != set(planned_windows):
            problems.append(
                f"g3 per-window digest keys ({len(maps)}) do not match planned windows ({len(planned_windows)})"
            )
    return inputs_out


def _check_gate_provenance(inputs_out, planned_windows, problems):
    """Require complete provenance (manifest sha + g3_files_sha256 + per-window digests) for a gate verdict."""
    if not isinstance(inputs_out, dict):
        problems.append("gate provenance missing: inputs metadata required")
        return
    man_sha = inputs_out.get("power_manifest_sha256")
    if not _is_sha256_hex(man_sha):
        problems.append("gate provenance missing or malformed: power_manifest_sha256")
    elif man_sha != GATED_POWER_MANIFEST_SHA256:
        problems.append(f"gate provenance power_manifest_sha256 mismatch ({man_sha} != {GATED_POWER_MANIFEST_SHA256})")
    missing = [k for k in ("g3_files_sha256", "g3_maps_sha256", "g3_receipts_sha256") if k not in inputs_out]
    if missing:
        problems.append(f"gate provenance missing required field(s): {missing}")
    elif planned_windows:
        maps = inputs_out.get("g3_maps_sha256")
        recs = inputs_out.get("g3_receipts_sha256")
        keys_bad = (
            not isinstance(maps, dict) or not isinstance(recs, dict)
            or set(maps) != set(planned_windows) or set(recs) != set(planned_windows)
        )
        if keys_bad and not any("per-window digest keys" in p for p in problems):
            problems.append("gate provenance per-window map/receipt digest keys do not match planned windows")


def _solver_gaps(cases):
    """Max relative PACT vs 3D-ICE gap on s_crit_thermal and converged worst IR."""
    by = {}
    for c in cases:
        if not isinstance(c, dict) or not _is_finite_number(c.get("ambient_K")):
            continue
        if not all(isinstance(c.get(f), str) for f in ("stack", "window", "vt", "solver")):
            continue
        k = (c["stack"], c["window"], c["vt"], float(c["ambient_K"]))
        by.setdefault(k, {})[c["solver"]] = c
    gaps = {"s_crit_thermal": [], "worst_ir": []}
    for pair in by.values():
        if "pact" not in pair or "ice" not in pair:
            continue
        p, i = pair["pact"], pair["ice"]
        if _classify_row(p, "p")[0] == "valid" and _classify_row(i, "i")[0] == "valid":
            sp, si = float(p["s_crit_thermal"]), float(i["s_crit_thermal"])
            gaps["s_crit_thermal"].append(abs(sp - si) / max(sp, si))
        if p.get("status") == "converged" and i.get("status") == "converged" and p.get("final") and i.get("final"):
            ip = float(p["final"]["ir"]["max_V"])
            ii = float(i["final"]["ir"]["max_V"])
            if max(ip, ii) > 0:
                gaps["worst_ir"].append(abs(ip - ii) / max(ip, ii))
    return {k: (float(max(v)) if v else None) for k, v in gaps.items()}


def _ir_summary(by_key, bs_stacks, cells):
    """Reported-only IR summary at area_L50_p20, arm 1.0."""
    ir_mv = []
    ratios = []
    for row in by_key.values():
        if row.get("status") == "converged" and row.get("final") and "ir" in row["final"]:
            ir_mv.append(float(row["final"]["ir"]["max_V"]) * 1e3)
    for bs in bs_stacks:
        fs = c6.fs_of(bs)
        for win, vt, amb, sv in cells:
            rb = by_key.get((bs, win, vt, amb, sv))
            rf = by_key.get((fs, win, vt, amb, sv))
            if (
                rb and rf
                and rb.get("status") == "converged" and rf.get("status") == "converged"
                and rb.get("final") and rf.get("final")
            ):
                vb = float(rb["final"]["ir"]["max_V"])
                vf = float(rf["final"]["ir"]["max_V"])
                if vf > 0:
                    ratios.append(vb / vf)
    return {
        "converged_rows": len(ir_mv),
        "worst_ir_mV_min": float(min(ir_mv)) if ir_mv else None,
        "worst_ir_mV_max": float(max(ir_mv)) if ir_mv else None,
        "bs_over_fs_ir_min": float(min(ratios)) if ratios else None,
        "bs_over_fs_ir_max": float(max(ratios)) if ratios else None,
    }


def evaluate_doc(res, expected_plan=None, *, runner_rc=0, host_inputs_ok=True):
    """Evaluate a run_c7.py JSON dict against an expected registered plan and return the result dict."""
    problems = []
    if isinstance(runner_rc, bool) or not isinstance(runner_rc, int) or runner_rc != 0:
        problems.append(f"runner exited nonzero (rc={runner_rc})")
    if not host_inputs_ok:
        problems.append("host inputs changed during run (host_inputs.sha256 mismatch)")
    if res.get("complete") is not True:
        problems.append("run incomplete: missing complete=True end marker")

    raw_cases = res.get("cases")
    if not isinstance(raw_cases, list):
        problems.append("cases field missing or not a list")
        cases = []
    else:
        cases = raw_cases

    planned_stacks = _require_plan_axis(res, "planned_stacks", problems)
    planned_solvers = _require_plan_axis(res, "planned_solvers", problems)
    planned_windows = _require_plan_axis(res, "windows", problems)
    planned_vts = _require_plan_axis(res, "vts", problems)
    planned_ambients = _require_plan_axis(res, "ambients_K", problems, numeric=True)

    repro_summary = _check_reproduction(
        res, planned_stacks, planned_solvers, planned_vts, planned_ambients, problems
    )
    _check_validity_extras(res, planned_stacks, planned_solvers, problems)
    inputs_out = _carry_and_verify_inputs(res, planned_windows, problems)
    plan_mismatches = _check_expected_plan(
        res, planned_stacks, planned_solvers, planned_windows, planned_vts, planned_ambients,
        inputs_out, expected_plan, problems,
    )
    is_full_grid = not plan_mismatches
    if is_full_grid:
        _check_gate_provenance(inputs_out, planned_windows, problems)

    by_key = {}
    for idx, c in enumerate(cases):
        if not isinstance(c, dict):
            problems.append(f"case row {idx} is not an object")
            continue
        amb_raw = c.get("ambient_K")
        if (
            not isinstance(c.get("stack"), str)
            or not isinstance(c.get("window"), str)
            or not isinstance(c.get("vt"), str)
            or not isinstance(c.get("solver"), str)
            or not _is_finite_number(amb_raw)
        ):
            problems.append(f"case row {idx} has missing/malformed key fields")
            continue
        k = (c["stack"], c["window"], c["vt"], float(amb_raw), c["solver"])
        if k in by_key:
            problems.append(f"duplicate case row: {k}")
        by_key[k] = c

    if planned_stacks and planned_solvers and planned_windows and planned_vts and planned_ambients:
        expected_keys = {
            (st, w, vt, amb, sv)
            for st in planned_stacks for w in planned_windows
            for vt in planned_vts for amb in planned_ambients for sv in planned_solvers
        }
        observed_keys = set(by_key)
        missing_keys = sorted(expected_keys - observed_keys)
        extra_keys = sorted(observed_keys - expected_keys)
        if missing_keys:
            problems.append(f"missing {len(missing_keys)} planned case row(s), e.g. {missing_keys[:3]}")
        if extra_keys:
            problems.append(f"extra {len(extra_keys)} unexpected case row(s), e.g. {extra_keys[:3]}")

    bs_stacks = [s for s in planned_stacks if s.startswith("bs_")]
    if not bs_stacks:
        problems.append("no backside stacks present")
    for bs in bs_stacks:
        fs = c6.fs_of(bs)
        if fs not in planned_stacks:
            problems.append(f"planned_stacks missing frontside stack {fs!r} for {bs!r}")

    cells = [(w, vt, amb, sv) for w in planned_windows for vt in planned_vts
             for amb in planned_ambients for sv in planned_solvers]
    exclusions = []
    twin_substitutions = []
    per_stack = {}
    all_ratios = []
    total_cells = 0
    checked_keys = set()

    for bs in bs_stacks:
        fs = c6.fs_of(bs)
        raw_valid = {}
        raw_excl = {}
        for win, vt, amb, sv in cells:
            total_cells += 1
            kb = (bs, win, vt, amb, sv)
            kf = (fs, win, vt, amb, sv)
            checked_keys.add(kb)
            checked_keys.add(kf)
            rb = by_key.get(kb)
            rf = by_key.get(kf)
            sb_st, sb_rsn = _classify_row(rb, "bs")
            sf_st, sf_rsn = _classify_row(rf, "fs")
            if sb_st == "invalid" or sf_st == "invalid":
                bad_rsn = "+".join(r for st, r in ((sb_st, sb_rsn), (sf_st, sf_rsn)) if st == "invalid")
                problems.append(f"invalid cell ({bs}, {win}, {vt}, {amb}, {sv}): {bad_rsn}")
            elif sb_st == "exclude" or sf_st == "exclude":
                sides = [s for s, st in (("bs", sb_st), ("fs", sf_st)) if st == "exclude"]
                rsns = list(dict.fromkeys(r for st, r in ((sb_st, sb_rsn), (sf_st, sf_rsn)) if st == "exclude"))
                raw_excl[(win, vt, amb, sv)] = ("+".join(rsns), "+".join(sides))
            else:
                sb = float(rb["s_crit_thermal"])
                sf = float(rf["s_crit_thermal"])
                raw_valid[(win, vt, amb, sv)] = {
                    "window": win, "vt": vt, "ambient_K": amb, "solver": sv,
                    "bs_s_crit_thermal": sb, "fs_s_crit_thermal": sf, "ratio": sb / sf,
                }

        valid = list(raw_valid.values())
        all_ratios.extend(e["ratio"] for e in valid)
        st_excl = 0
        st_twin_sub = 0
        for (win, vt, amb, sv), (reason, side_str) in raw_excl.items():
            other_sv = _other_solver(sv)
            twin = raw_valid.get((win, vt, amb, other_sv)) if other_sv is not None else None
            if twin is not None:
                st_twin_sub += 1
                sub_entry = {
                    "window": win, "vt": vt, "ambient_K": amb, "solver": sv,
                    "bs_s_crit_thermal": twin["bs_s_crit_thermal"],
                    "fs_s_crit_thermal": twin["fs_s_crit_thermal"],
                    "ratio": twin["ratio"],
                    "twin_substituted": True, "source_solver": other_sv,
                }
                valid.append(sub_entry)
                all_ratios.append(twin["ratio"])
                twin_substitutions.append({
                    "stack": bs, "fs_stack": fs, "window": win, "vt": vt,
                    "ambient_K": amb, "solver": sv, "twin_solver": other_sv,
                    "reason": reason, "side": side_str,
                    "twin_ratio": twin["ratio"],
                    "twin_bs_s_crit_thermal": twin["bs_s_crit_thermal"],
                    "twin_fs_s_crit_thermal": twin["fs_s_crit_thermal"],
                })
            else:
                st_excl += 1
                exclusions.append({
                    "stack": bs, "fs_stack": fs, "window": win, "vt": vt,
                    "ambient_K": amb, "solver": sv, "reason": reason, "side": side_str,
                })

        if valid:
            max_entry = max(valid, key=lambda x: (x["ratio"], not x.get("twin_substituted", False)))
            min_val = min(x["ratio"] for x in valid)
            max_val = max_entry["ratio"]
            per_stack[bs] = {
                "fs_stack": fs,
                "valid_cells": len(valid),
                "twin_substituted_cells": st_twin_sub,
                "excluded_cells": st_excl,
                "total_cells": len(cells),
                "max": float(max_val),
                "min": float(min_val),
                "spread": float(max_val - min_val),
                "max_cell": max_entry,
                "passes_bar": bool(max_val <= BAR_MAX_RATIO),
            }
        else:
            per_stack[bs] = {
                "fs_stack": fs,
                "valid_cells": 0,
                "twin_substituted_cells": st_twin_sub,
                "excluded_cells": st_excl,
                "total_cells": len(cells),
                "max": None,
                "min": None,
                "spread": None,
                "max_cell": None,
                "passes_bar": False,
            }
            problems.append(f"{bs}: no valid cell")

    for k, row in by_key.items():
        if k not in checked_keys:
            st, rsn = _classify_row(row, "row")
            if st == "invalid":
                problems.append(f"malformed unpaired row {k}: {rsn}")

    excl_count = len(exclusions)
    if total_cells == 0:
        excl_frac = None
        problems.append("no BS/FS cells evaluated")
    else:
        excl_frac = excl_count / total_cells
        if excl_frac > MAX_EXCLUDED_FRAC:
            problems.append(
                f"excluded cells {excl_count}/{total_cells} ({excl_frac:.2%}) exceeds {MAX_EXCLUDED_FRAC:.0%}"
            )

    kind = "gate" if is_full_grid else "diagnostic"
    if problems:
        verdict = "INVALID"
    elif all(st["passes_bar"] for st in per_stack.values()):
        verdict = "PASS" if is_full_grid else "DIAGNOSTIC_PASS"
    else:
        verdict = "FAIL" if is_full_grid else "DIAGNOSTIC_FAIL"

    out = {}
    if is_full_grid:
        out["gate"] = "C7"
    out.update({
        "kind": kind,
        "verdict": verdict,
        "plan_mismatches": plan_mismatches,
        "bar_max_bs_over_fs": BAR_MAX_RATIO,
        "max_excluded_fraction": MAX_EXCLUDED_FRAC,
        "repro_tol_rel": REPRO_TOL_REL,
        "bracket_upper": BRACKET_UPPER,
        "bracket_rtol": BRACKET_RTOL,
        "bracket_ceiling": BRACKET_CEILING,
        "total_cells": total_cells,
        "valid_cells": len(all_ratios),
        "twin_substituted_cells": len(twin_substitutions),
        "excluded_cells": excl_count,
        "excluded_fraction": excl_frac,
        "exclusions_by_reason": {r: sum(1 for e in exclusions if e["reason"] == r) for r in EXCLUSION_REASONS},
        "twin_substitutions_by_reason": {
            r: sum(1 for t in twin_substitutions if t["reason"] == r) for r in EXCLUSION_REASONS
        },
        "overall_max_ratio": float(max(all_ratios)) if all_ratios else None,
        "overall_min_ratio": float(min(all_ratios)) if all_ratios else None,
        "per_stack": per_stack,
        "exclusions": exclusions,
        "twin_substitutions": twin_substitutions,
        "reproduction": repro_summary,
        "solver_gaps": _solver_gaps(cases),
        "ir_summary": _ir_summary(by_key, bs_stacks, cells),
        "inputs": inputs_out,
        "timing": res.get("timing"),
        "problems": problems,
    })
    return out


def write_json_atomic(obj, path):
    """Atomic JSON write with NaN/Inf refused."""
    path = Path(path)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(obj, indent=1, allow_nan=False) + "\n", encoding="utf-8", newline="\n")
    os.replace(tmp, path)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("c7_json", type=Path)
    ap.add_argument("out_json", type=Path, nargs="?", default=None)
    ap.add_argument("--g3-manifest", type=Path, default=None,
                    help="G3 power_manifest.json defining full registered windows")
    ap.add_argument("--include-default", action="store_true",
                    help="expect G3 vectorless 'default' window in the registered plan (always required for gate)")
    ap.add_argument("--runner-rc", type=int, default=0,
                    help="runner exit status (nonzero forces INVALID)")
    ap.add_argument("--host-inputs-mismatch", action="store_true",
                    help="host inputs changed relative to host_inputs.sha256 (forces INVALID)")
    a = ap.parse_args(argv)
    res = c6.read_json(a.c7_json)
    manifest_path = a.g3_manifest
    if manifest_path is None:
        sibling = a.c7_json.parent / "stage" / "g3" / "power_manifest.json"
        if sibling.is_file():
            manifest_path = sibling
    expected = expected_plan_from_manifest(manifest_path, include_default=True) if manifest_path is not None else None
    result = evaluate_doc(
        res, expected_plan=expected,
        runner_rc=a.runner_rc, host_inputs_ok=not a.host_inputs_mismatch,
    )
    out = a.out_json or a.c7_json.with_name("result.json")
    write_json_atomic(result, out)
    summary = {
        "kind": result["kind"],
        "verdict": result["verdict"],
        "plan_mismatches": result["plan_mismatches"],
        "per_stack_max": {k: v["max"] for k, v in result["per_stack"].items()},
        "excluded_cells": result["excluded_cells"],
        "twin_substituted_cells": result["twin_substituted_cells"],
        "total_cells": result["total_cells"],
        "repro_max_rel_diff": result["reproduction"]["max_rel_diff"],
        "problems": result["problems"],
    }
    print(json.dumps(summary, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
