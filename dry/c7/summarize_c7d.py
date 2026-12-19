"""Summarise a C7d, C7e, or C7f run: per-config BS/FS ratios (C7d), pattern-effect table (C7e), or cooling-map delta vs baseline (C7f).

    python -B dry/c7/summarize_c7d.py dry/c7/runs/c7d_v1 > dry/c7/runs/c7d_v1/summary.md
    python -B dry/c7/summarize_c7d.py dry/c7/runs/c7d_c7e_v1 > dry/c7/runs/c7d_c7e_v1/summary.md
    python -B dry/c7/summarize_c7d.py dry/c7/runs/c7f_v1 [--own-baseline dry/c7/runs/c7d_v1/stretch_own] [--gated-c7 gates/c7/runs/c7_gated_v1/c7.json]
"""
import argparse
import json
import math
import re
import sys
from pathlib import Path

NUM = r"(\d+(?:\.\d*)?(?:[eE][+-]?\d+)?)"   # any spelling run_c7d.sh accepts (2, 2.0, 2e0), matched by float()
CLUSTER_DIR_RE = re.compile(rf"^cluster-c{NUM}-f{NUM}_{NUM}$")
UNIFORM_DIR_RE = re.compile(rf"^uniform_{NUM}$")
EFFECT_THRESH = 0.05
EFFECT_TOL = 1e-9   # 0.45 - 0.40 and 0.40 - 0.35 both count as exactly 0.05, not over it
SWEEP_CONTRASTS, SWEEP_F_PCT = (2.0, 5.0, 10.0, 20.0), (5.0, 15.0, 50.0)   # run_c7e.sh's grid, for coverage


def _parse_c7e_dir(name):
    """Parse `uniform_<d>` or `cluster-c<C>-f<F>_<d>` into (contrast, cluster_pct, density) or None."""
    m = UNIFORM_DIR_RE.match(name)
    if m:
        return 1.0, 0.0, float(m.group(1))
    m = CLUSTER_DIR_RE.match(name)
    if m:
        return float(m.group(1)), float(m.group(2)), float(m.group(3))
    return None


def summarize_c7e(run):
    """Build C7e Markdown: pattern-effect table vs uniform and first |effect| > 0.05 per stack and density."""
    run = Path(run)
    rows = []
    uniform = {}
    for d in sorted(p for p in run.iterdir() if (p / "result.json").is_file()):
        parsed = _parse_c7e_dir(d.name)
        if parsed is None:
            continue
        contrast, f_pct, density = parsed
        r = json.loads((d / "result.json").read_text(encoding="utf-8"))
        for bs, s in sorted(r["per_stack"].items()):
            ratio = s.get("max")
            # The evaluator's verdict covers both stacks of a config; validity here is per stack: its own excluded
            # share within the evaluator's limit, and no problem other than the run-wide exclusion count.
            other = [p for p in r.get("problems", []) if not p.startswith("excluded cells")]
            ok = (not other and r["reproduction"]["ok"]
                  and s["excluded_cells"] <= r["max_excluded_fraction"] * s["total_cells"])
            row = {
                "stack": bs, "density": density, "contrast": contrast, "f_pct": f_pct,
                "ratio": ratio, "sub": s["twin_substituted_cells"], "excl": s["excluded_cells"],
                "verdict": "INVALID" if not ok else r["verdict"] if r["verdict"] != "INVALID" else "valid (this stack)",
                "repro_ok": r["reproduction"]["ok"],
            }
            if contrast == 1.0:
                uniform[(bs, density)] = row
            rows.append(row)
    rows.sort(key=lambda x: (x["stack"], x["density"], x["contrast"], x["f_pct"]))
    lines = [
        "| BS stack | Density (W/mm^2) | Contrast | Cluster (%) | max BS/FS | Uniform BS/FS | Effect (ratio - uniform) | Sub / Excl | Verdict |",
        "|---|---:|---:|---:|---:|---:|---:|---|---|",
    ]
    for row in rows:
        u_row = uniform.get((row["stack"], row["density"]))
        u = u_row["ratio"] if u_row else None
        row["uniform"] = u
        # an INVALID result on either side (too many excluded cells) gives no effect; its maximum is still shown
        comparable = row["verdict"] != "INVALID" and u_row is not None and u_row["verdict"] != "INVALID"
        row["effect"] = (row["ratio"] - u) if (comparable and row["ratio"] is not None and u is not None) else None
        r_s = "-" if row["ratio"] is None else f"{row['ratio']:.3f}"
        u_s = "-" if u is None else f"{u:.3f}"
        e_s = "-" if row["effect"] is None else f"{row['effect']:+.3f}"
        f_s = "-" if row["contrast"] == 1.0 else f"{row['f_pct']:g}"
        v_s = row["verdict"] if row["repro_ok"] else f"{row['verdict']} (repro FAIL)"
        lines.append(
            f"| `{row['stack']}` | {row['density']:g} | {row['contrast']:g} | {f_s} | {r_s} | {u_s} | {e_s} | "
            f"{row['sub']} / {row['excl']} | {v_s} |"
        )

    lines += ["", f"## First |effect| > {EFFECT_THRESH:g} (ascending contrast)", "",
              "Cluster % is the continuous square's area fraction; boundary tiles get area-weighted power. "
              "'observed' means some sweep configs had no valid comparison (count given).", ""]
    groups = sorted({(r["stack"], r["density"]) for r in rows})
    all_valid, all_hits, n_missing = [], [], 0
    for stack, density in groups:
        c_rows = [r for r in rows if r["stack"] == stack and r["density"] == density and r["contrast"] > 1.0]
        valid = [r for r in c_rows if r["effect"] is not None]
        hits = [r for r in valid if abs(r["effect"]) > EFFECT_THRESH + EFFECT_TOL]
        missing = len(SWEEP_CONTRASTS) * len(SWEEP_F_PCT) - len(valid)
        n_missing += max(missing, 0)
        cov = f" observed, {missing} of {len(SWEEP_CONTRASTS) * len(SWEEP_F_PCT)} configs without a comparison" \
            if missing > 0 else ""
        all_valid.extend(valid)
        all_hits.extend(hits)
        if hits:
            min_c = hits[0]["contrast"]
            at_c = ", ".join(f"f={h['f_pct']:g}% ({h['effect']:+.3f})" for h in hits if h["contrast"] == min_c)
            lines.append(f"- `{stack}`, {density:g} W/mm^2: first{cov} at c={min_c:g} ({at_c})")
        elif valid:
            worst = max(valid, key=lambda r: abs(r["effect"]))
            lines.append(f"- `{stack}`, {density:g} W/mm^2: none{cov} (max |effect| = {abs(worst['effect']):.3f} at "
                         f"c={worst['contrast']:g}, f={worst['f_pct']:g}%)")
        else:
            lines.append(f"- `{stack}`, {density:g} W/mm^2: no valid comparison")
    if n_missing:
        lines.append(f"- Coverage: {n_missing} stack/config pairs without a valid comparison; overall claims are as observed")
    if all_hits:
        first = min(all_hits, key=lambda r: (r["contrast"], r["density"], r["f_pct"], r["stack"]))
        peak = max(all_hits, key=lambda r: abs(r["effect"]))
        lines.append(
            f"- Overall: first at c={first['contrast']:g}, f={first['f_pct']:g}%, {first['density']:g} W/mm^2 on "
            f"`{first['stack']}` ({first['effect']:+.3f}); peak |effect| = {abs(peak['effect']):.3f} at "
            f"c={peak['contrast']:g}, f={peak['f_pct']:g}%, {peak['density']:g} W/mm^2 on `{peak['stack']}` "
            f"({peak['effect']:+.3f})"
        )
    elif all_valid:
        lines.append(f"- Overall: |effect| never exceeds {EFFECT_THRESH:g}")
    else:
        lines.append("- Overall: no valid comparison")
    return "\n".join(lines)


REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_OWN_BASELINE = REPO_ROOT / "dry" / "c7" / "runs" / "c7d_v1" / "stretch_own"
DEFAULT_GATED_C7 = REPO_ROOT / "gates" / "c7" / "runs" / "c7_gated_v1" / "c7.json"
C7F_ARMS = ("control", "unit", "g6_0.5", "g6_own")
C7F_DIRECT_STACKS = ("fs_kbeol1.2", "bs_kbeol1.2_tc50_kbs71")
C7F_REF_STACK = "fs_kbeol1.2"
C7F_PARITY_TOL_REL = 1e-9
# Half of PACT's 0.01 K printed output step (c6.B_TOL_K = 0.005 K) + 1 uK floating-point slack
C7F_PACT_DIRECT_TOL_K = 0.005 + 1e-6
C7_HTC = 5.0e4
C7_TOP_K = 400.0
C7_TOP_DZ_M = 500e-6 / 10   # 500 um copper spreader, n_sub=10 (dry/c6/c6.py)
STAGED_INPUT_KEYS = ("leak_sha256", "pdn_sha256", "c7c_ref_sha256", "power_manifest_sha256", "g3_files_sha256")


def _is_pos_finite(val):
    return not isinstance(val, bool) and isinstance(val, (int, float)) and math.isfinite(val) and float(val) > 0.0


def _is_nonneg_finite(val):
    return not isinstance(val, bool) and isinstance(val, (int, float)) and math.isfinite(val) and float(val) >= 0.0


def _read_json_opt(path):
    p = Path(path)
    if not p.is_file():
        return None
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None


def assembled_top_conductance_shift(values, *, htc=C7_HTC, k_top=C7_TOP_K, dz_m=C7_TOP_DZ_M):
    """(mean_factor, rel_shift) for 3D-ICE's assembled top conductance (h_i in series with top half-cell dz/2)."""
    vals = [float(x) for x in values]
    if not vals or any(not math.isfinite(x) or x <= 0.0 for x in vals):
        raise ValueError("factor values must be non-empty, finite, and positive")
    mean_f = sum(vals) / len(vals)
    g_unif = (2.0 * k_top * htc) / (dz_m * htc + 2.0 * k_top)
    g_map = sum((2.0 * k_top * (htc * x)) / (dz_m * (htc * x) + 2.0 * k_top) for x in vals) / len(vals)
    return mean_f, g_map / g_unif - 1.0


def _check_uneven_reproduction(c7_doc):
    """Verify reproduction row coverage, uniqueness, and finite positive margins (exempting only ref deviation)."""
    if not isinstance(c7_doc, dict):
        return False, "missing c7.json for reproduction check"
    stacks = c7_doc.get("planned_stacks")
    solvers = c7_doc.get("planned_solvers")
    vts = c7_doc.get("vts")
    ambs = c7_doc.get("ambients_K")
    if not all(isinstance(x, list) and x for x in (stacks, solvers, vts, ambs)):
        return False, "missing plan axes for reproduction check"
    exp_stack = C7F_REF_STACK if C7F_REF_STACK in stacks else stacks[0]
    exp_keys = {(exp_stack, sv, vt, float(a)) for sv in solvers for vt in vts for a in ambs}
    repro = c7_doc.get("reproduction")
    if not isinstance(repro, dict) or not isinstance(repro.get("cases"), list) or not repro["cases"]:
        return False, "reproduction cases missing or empty"
    if repro.get("stack") != exp_stack:
        return False, f"reproduction stack {repro.get('stack')!r} != {exp_stack!r}"
    seen = set()
    for c in repro["cases"]:
        if not isinstance(c, dict) or not _is_nonneg_finite(c.get("ambient_K")):
            return False, "malformed reproduction row"
        k = (c.get("stack"), c.get("solver"), c.get("vt"), float(c["ambient_K"]))
        if k in seen:
            return False, f"duplicate reproduction row {k}"
        seen.add(k)
        if c.get("error"):
            return False, f"reproduction row error on {k}: {c['error']}"
        if not (_is_pos_finite(c.get("s_crit_thermal")) and _is_pos_finite(c.get("ref_s_crit_thermal"))):
            return False, f"non-finite or non-positive reproduction margin on {k}"
    missing = sorted(exp_keys - seen)
    extra = sorted(seen - exp_keys)
    if missing:
        return False, f"missing {len(missing)}/{len(exp_keys)} reproduction row(s)"
    if extra:
        return False, f"extra {len(extra)} unexpected reproduction row(s)"
    return True, "ok"


def _check_pact_direct(arm, arm_dir, c7_doc):
    """Validate PACT captured-operator vs direct off-wedge solve within half of PACT's 0.01 K output step."""
    if arm == "control":
        return True, None, "not applicable"
    if not isinstance(c7_doc, dict):
        return False, None, "missing c7.json"
    solvers = c7_doc.get("planned_solvers", [])
    if "pact" not in solvers:
        return True, None, "pact not planned"
    planned_stacks = c7_doc.get("planned_stacks", [])
    exp_stacks = [s for s in C7F_DIRECT_STACKS if s in planned_stacks] or planned_stacks[:1]
    chk = _read_json_opt(Path(arm_dir) / "c7f_check.json")
    if not isinstance(chk, dict) or not isinstance(chk.get("stacks"), dict):
        return False, None, "missing or unreadable c7f_check.json"
    st_map = chk["stacks"]
    vals = []
    for st in exp_stacks:
        entry = st_map.get(st)
        err = entry.get("pact_off_wedge_max_abs_k") if isinstance(entry, dict) else None
        if not _is_nonneg_finite(err):
            return False, None, f"missing/non-finite pact_off_wedge_max_abs_k on {st}"
        vals.append(float(err))
    worst = max(vals) if vals else None
    if worst is None:
        return False, None, "no stacks checked"
    if worst > C7F_PACT_DIRECT_TOL_K:
        return False, worst, f"PACT direct off-wedge {worst:.4f} K > {C7F_PACT_DIRECT_TOL_K:.6f} K"
    return True, worst, "ok"


def _c7f_arm_status(arm, arm_dir, r, c7_doc):
    """(is_valid, status_label, pact_direct_info) for one C7f arm.

    `control` and `unit` keep uniform HTC, so every evaluator check must pass. Uneven-map arms break uniform
    C7c reference values and D4 symmetry by construction; reproduction coverage/uniqueness/finiteness and
    PACT direct-solve accuracy are still enforced.
    """
    problems = list(r.get("problems", []))
    pact_ok, pact_err, pact_reason = _check_pact_direct(arm, arm_dir, c7_doc)
    if arm in ("control", "unit"):
        extra = [] if pact_ok else [pact_reason]
        ok = r.get("verdict") != "INVALID" and not problems and bool(r.get("reproduction", {}).get("ok")) and pact_ok
        detail = "; ".join((problems + extra)[:2]) or "repro FAIL"
        return ok, (r.get("verdict", "INVALID") if ok else f"INVALID ({detail})"), (pact_ok, pact_err, pact_reason)

    repro_ok, repro_reason = _check_uneven_reproduction(c7_doc)
    unexpected = []
    if not repro_ok:
        unexpected.append(repro_reason)
    if not pact_ok:
        unexpected.append(pact_reason)
    stacks_meta = (c7_doc or {}).get("stacks", {}) if isinstance(c7_doc, dict) else {}
    for p in problems:
        if p.startswith("reproduction failed"):
            if not repro_ok:
                continue   # already recorded specific structural reason above
            continue       # uniform-reference deviation only: exempted
        if p.startswith("PACT D4 symmetry exceeded"):
            # Exempt only if every planned PACT stack actually reported a finite non-negative d4_sym_max_abs_k
            p_stacks = (c7_doc or {}).get("planned_stacks", [])
            d4_finite = bool(p_stacks) and all(
                _is_nonneg_finite((stacks_meta.get(s) or {}).get("solvers", {}).get("pact", {}).get("d4_sym_max_abs_k"))
                for s in p_stacks
            )
            if d4_finite:
                continue
        unexpected.append(p)
    if unexpected:
        return False, f"INVALID ({'; '.join(unexpected[:2])})", (pact_ok, pact_err, pact_reason)
    return True, "valid (uneven map)", (pact_ok, pact_err, pact_reason)


def _index_cases(c7_doc):
    """Index c7.json cases by (stack, window, vt, ambient_K, solver) -> s_crit_thermal; return (map, dup_count)."""
    out, dups = {}, 0
    for c in c7_doc.get("cases", []):
        k = (c["stack"], c["window"], c["vt"], float(c["ambient_K"]), c["solver"])
        if k in out:
            dups += 1
        out[k] = c.get("s_crit_thermal")
    return out, dups


def _compare_cases(c7_a, c7_b, *, require_exact_keys=True, tol_rel=C7F_PARITY_TOL_REL):
    """Compare s_crit_thermal across case keys; returns dict with ok, max_abs, max_rel, n_matched, reason."""
    if not isinstance(c7_a, dict) or not isinstance(c7_b, dict):
        return {"ok": False, "max_abs": None, "max_rel": None, "n_matched": 0, "n_unmatched": 0, "reason": "missing c7.json"}
    ma, da = _index_cases(c7_a)
    mb, db = _index_cases(c7_b)
    if da or db:
        return {"ok": False, "max_abs": None, "max_rel": None, "n_matched": 0, "n_unmatched": 0, "reason": f"duplicate case keys ({da}/{db})"}
    if not ma:
        return {"ok": False, "max_abs": None, "max_rel": None, "n_matched": 0, "n_unmatched": 0, "reason": "no case rows"}
    missing = set(ma) - set(mb)
    extra = (set(mb) - set(ma)) if require_exact_keys else set()
    n_unmatched = len(missing) + len(extra)
    if missing or extra:
        return {
            "ok": False, "max_abs": None, "max_rel": None,
            "n_matched": len(set(ma) & set(mb)), "n_unmatched": n_unmatched,
            "reason": f"case coverage mismatch (missing={len(missing)}, extra={len(extra)})",
        }
    max_abs, max_rel = 0.0, 0.0
    for k, va in ma.items():
        vb = mb[k]
        if (va is None) != (vb is None):
            return {"ok": False, "max_abs": None, "max_rel": None, "n_matched": len(ma), "n_unmatched": 0,
                    "reason": f"one-sided missing s_crit_thermal on {k}"}
        if va is None:
            continue
        if not (_is_pos_finite(va) and _is_pos_finite(vb)):
            return {"ok": False, "max_abs": None, "max_rel": None, "n_matched": len(ma), "n_unmatched": 0,
                    "reason": f"non-finite/non-positive s_crit_thermal on {k}"}
        da_v = abs(float(va) - float(vb))
        rel = da_v / max(abs(float(va)), abs(float(vb)))
        max_abs = max(max_abs, da_v)
        max_rel = max(max_rel, rel)
    ok = max_rel <= tol_rel
    reason = "ok" if ok else f"max rel diff {max_rel:.3e} > {tol_rel:.0e}"
    return {"ok": ok, "max_abs": max_abs, "max_rel": max_rel, "n_matched": len(ma), "n_unmatched": 0, "reason": reason}


def _stage_sha_from_inputs_file(run_dir):
    """Read the stage.sha256 digest line from <run_dir>/inputs.sha256 if present."""
    p = Path(run_dir) / "inputs.sha256"
    if not p.is_file():
        return None
    for line in p.read_text(encoding="utf-8", errors="replace").splitlines():
        parts = line.split()
        if len(parts) >= 2 and parts[1].lstrip("*").endswith("stage.sha256"):
            return parts[0]
    return None


def _check_staged_inputs_match(c7_a, c7_b, *, require_same_windows=True):
    """Verify staged input SHA-256 digests match between two c7.json docs."""
    ia, ib = c7_a.get("inputs"), c7_b.get("inputs")
    if not isinstance(ia, dict) or not isinstance(ib, dict):
        return False, "missing inputs metadata"
    keys = STAGED_INPUT_KEYS if require_same_windows else STAGED_INPUT_KEYS[:4]
    for k in keys:
        if not ia.get(k) or ia.get(k) != ib.get(k):
            return False, f"staged input {k} mismatch"
    ma, mb = ia.get("g3_maps_sha256"), ib.get("g3_maps_sha256")
    ra, rb = ia.get("g3_receipts_sha256"), ib.get("g3_receipts_sha256")
    if isinstance(ma, dict) and isinstance(mb, dict) and isinstance(ra, dict) and isinstance(rb, dict):
        wins = set(c7_a.get("windows", []))
        for w in wins:
            if ma.get(w) != mb.get(w) or ra.get(w) != rb.get(w):
                return False, f"staged G3 window {w!r} digest mismatch"
    elif ma is not None or mb is not None or ra is not None or rb is not None:
        return False, "incomplete per-window G3 digests"
    return True, "ok"


def _check_own_baseline(run_dir, g6_own_c7, own_baseline_dir):
    """Validate C7d uniform own-density baseline against g6_own on axes, staged inputs, and validity."""
    if own_baseline_dir is None:
        return False, None, "no own-density baseline provided"
    bdir = Path(own_baseline_dir)
    bres = _read_json_opt(bdir / "result.json")
    bc7 = _read_json_opt(bdir / "c7.json")
    if not isinstance(bres, dict) or not isinstance(bc7, dict):
        return False, None, f"missing result.json or c7.json in {bdir}"
    if bres.get("verdict") == "INVALID" or bres.get("problems") or not bres.get("reproduction", {}).get("ok"):
        return False, None, f"own baseline {bdir} is not valid (verdict={bres.get('verdict')})"
    if not isinstance(g6_own_c7, dict):
        return False, None, "missing g6_own c7.json"
    if g6_own_c7.get("grid") != bc7.get("grid"):
        return False, None, f"grid mismatch ({g6_own_c7.get('grid')} != {bc7.get('grid')})"
    axes = (
        ("stacks", set(g6_own_c7.get("planned_stacks", [])), set(bc7.get("planned_stacks", []))),
        ("windows", set(g6_own_c7.get("windows", [])), set(bc7.get("windows", []))),
        ("vts", set(g6_own_c7.get("vts", [])), set(bc7.get("vts", []))),
        ("ambients_K", {float(x) for x in g6_own_c7.get("ambients_K", [])}, {float(x) for x in bc7.get("ambients_K", [])}),
        ("solvers", set(g6_own_c7.get("planned_solvers", [])), set(bc7.get("planned_solvers", []))),
    )
    for axis, ga, gb in axes:
        if not ga or ga != gb:
            return False, None, f"own baseline {axis} mismatch (g6_own={len(ga)}, baseline={len(gb)})"
    inp_ok, inp_reason = _check_staged_inputs_match(g6_own_c7, bc7, require_same_windows=True)
    if not inp_ok:
        return False, None, f"own baseline {inp_reason}"
    s_run = _stage_sha_from_inputs_file(run_dir)
    s_base = _stage_sha_from_inputs_file(bdir.parent)
    if s_run is not None and s_base is not None and s_run != s_base:
        return False, None, "own baseline stage.sha256 mismatch"
    return True, bres, "ok"


def summarize_c7f(run, *, own_baseline=None, gated_c7=None):
    """Build C7f Markdown: per-arm max BS/FS ratio, delta vs matched uniform baseline, and validity gates."""
    run = Path(run)
    own_baseline_path = DEFAULT_OWN_BASELINE if own_baseline is None else Path(own_baseline)
    gated_c7_path = DEFAULT_GATED_C7 if gated_c7 is None else Path(gated_c7)

    present = {p.name: p for p in run.iterdir() if (p / "result.json").is_file()}
    arm_names = [a for a in C7F_ARMS if a in present] + sorted(a for a in present if a not in C7F_ARMS)
    results = {a: json.loads((present[a] / "result.json").read_text(encoding="utf-8")) for a in arm_names}
    c7_docs = {a: _read_json_opt(present[a] / "c7.json") for a in arm_names}
    arm_info = {a: _c7f_arm_status(a, present[a], results[a], c7_docs[a]) for a in arm_names}
    statuses = {a: (info[0], info[1]) for a, info in arm_info.items()}

    ctrl_res = results.get("control")
    ctrl_c7 = c7_docs.get("control")
    ctrl_ok = statuses.get("control", (False, ""))[0]
    ctrl_max = {bs: s.get("max") for bs, s in (ctrl_res or {}).get("per_stack", {}).items()}

    # Parity gate 1: control == gated C7 on matching cases + staged inputs
    gated_doc = _read_json_opt(gated_c7_path)
    ctrl_gated = _compare_cases(ctrl_c7, gated_doc, require_exact_keys=False)
    if ctrl_gated["ok"]:
        inp_ok, inp_reason = _check_staged_inputs_match(ctrl_c7, gated_doc, require_same_windows=False)
        if not inp_ok:
            ctrl_gated = {**ctrl_gated, "ok": False, "reason": inp_reason}
    if not ctrl_ok:
        ctrl_gated = {**ctrl_gated, "ok": False, "reason": f"control arm invalid: {statuses.get('control', (False, 'missing'))[1]}"}

    # Parity gate 2: unit == control with full case coverage
    unit_ok = statuses.get("unit", (False, ""))[0]
    unit_ctrl = _compare_cases(ctrl_c7, c7_docs.get("unit"), require_exact_keys=True)
    if not (ctrl_ok and unit_ok):
        unit_ctrl = {**unit_ctrl, "ok": False, "reason": f"unit/control arm invalid (control={ctrl_ok}, unit={unit_ok})"}
    parity_ok = bool(ctrl_gated["ok"] and unit_ctrl["ok"])

    # Own-density uniform baseline for g6_own (never mix with 0.5 W/mm^2 control)
    own_ok, own_res, own_reason = (False, None, "g6_own not present")
    if "g6_own" in present:
        own_ok, own_res, own_reason = _check_own_baseline(run, c7_docs.get("g6_own"), own_baseline_path)
    own_max = {bs: s.get("max") for bs, s in (own_res or {}).get("per_stack", {}).items()}

    lines = [
        "| Arm | BS stack | max BS/FS | Baseline | Change vs baseline | min BS/FS | Sub / Excl | Solver gap | Status |",
        "|---|---|---:|---|---:|---:|---|---:|---|",
    ]
    for arm in arm_names:
        r = results[arm]
        arm_ok, label = statuses[arm]
        if arm == "g6_own":
            base_name, base_ok, base_map = "c7d stretch_own", own_ok, own_max
        elif arm == "control":
            base_name, base_ok, base_map = "-", False, {}
        else:
            base_name, base_ok, base_map = "control", ctrl_ok, ctrl_max

        if arm in ("g6_0.5", "g6_own") and arm_ok and not parity_ok:
            pub_label = "INVALID (parity gate failed)"
            can_delta = False
        elif arm == "g6_own" and arm_ok and not own_ok:
            pub_label = f"{label} (own baseline refused)"
            can_delta = False
        else:
            pub_label = label
            can_delta = arm != "control" and arm_ok and parity_ok and base_ok

        sg = (r.get("solver_gaps") or {}).get("s_crit_thermal")
        sg_s = "-" if sg is None else f"{sg:.3%}"
        for bs, s in sorted(r.get("per_stack", {}).items()):
            mx, mn = s.get("max"), s.get("min")
            bm = base_map.get(bs)
            d_s = f"{mx - bm:+.3f}" if (can_delta and mx is not None and bm is not None) else "-"
            mx_s = "-" if mx is None else f"{mx:.3f}"
            mn_s = "-" if mn is None else f"{mn:.3f}"
            lines.append(
                f"| `{arm}` | `{bs}` | {mx_s} | {base_name} | {d_s} | {mn_s} | "
                f"{s['twin_substituted_cells']} / {s['excluded_cells']} | {sg_s} | {pub_label} |"
            )

    lines += ["", "## Checks", ""]
    if ctrl_res is not None:
        rep = ctrl_res.get("reproduction", {})
        lines.append(f"- `control` uniform reproduction: ok={rep.get('ok')}, max_rel_diff={rep.get('max_rel_diff')}")
    cg_rel = "n/a" if ctrl_gated["max_rel"] is None else f"{ctrl_gated['max_rel']:.3e}"
    lines.append(
        f"- `control` vs gated C7 (`{gated_c7_path}`): {'PASS' if ctrl_gated['ok'] else 'FAIL'} "
        f"(matched={ctrl_gated['n_matched']}, max_rel={cg_rel}; {ctrl_gated['reason']})"
    )
    uc_abs = "n/a" if unit_ctrl["max_abs"] is None else f"{unit_ctrl['max_abs']:.3e}"
    uc_rel = "n/a" if unit_ctrl["max_rel"] is None else f"{unit_ctrl['max_rel']:.3e}"
    lines.append(
        f"- `unit` vs `control`: {'PASS' if unit_ctrl['ok'] else 'FAIL'} "
        f"(matched={unit_ctrl['n_matched']}, unmatched={unit_ctrl['n_unmatched']}, "
        f"max |delta s_crit|={uc_abs}, max_rel={uc_rel}; {unit_ctrl['reason']})"
    )
    if "g6_own" in present:
        lines.append(
            f"- `g6_own` baseline (`{own_baseline_path}`): {'PASS' if own_ok else 'REFUSED'} ({own_reason})"
        )
    factor_path = run / "factor_g6.txt"
    if factor_path.is_file():
        vals = factor_path.read_text(encoding="utf-8").split()
        mean_f, cond_shift = assembled_top_conductance_shift(vals)
        lines.append(
            f"- `factor_g6.txt` invariant: fixed area-integrated HTC (mean factor = {mean_f:.6f}); "
            f"3D-ICE assembled top conductance shift = {cond_shift:+.2%} (50 um Cu half-cell in series with h)"
        )

    for arm in arm_names:
        parts = []
        c7_doc = c7_docs[arm]
        if isinstance(c7_doc, dict):
            d4d = c7_doc.get("checks", {}).get("d4_and_direct", {})
            if d4d:
                ice_off = max((v["off_wedge_max_abs_k"] for v in d4d.values() if v.get("off_wedge_max_abs_k") is not None), default=None)
                ice_g3 = max((v["g3_map_max_abs_k"] for v in d4d.values() if v.get("g3_map_max_abs_k") is not None), default=None)
                if ice_off is not None:
                    parts.append(f"3D-ICE direct off-wedge={ice_off:.4f} K")
                if ice_g3 is not None:
                    parts.append(f"3D-ICE direct G3={ice_g3:.4f} K")
        pact_ok, pact_err, pact_reason = arm_info[arm][2]
        if arm != "control":
            if pact_err is not None:
                parts.append(f"PACT direct off-wedge={pact_err:.4f} K ({'PASS' if pact_ok else 'FAIL'} <= {C7F_PACT_DIRECT_TOL_K:.4f} K)")
            elif not pact_ok:
                parts.append(f"PACT direct off-wedge=FAIL ({pact_reason})")
        chk = _read_json_opt(present[arm] / "c7f_check.json")
        if isinstance(chk, dict) and isinstance(chk.get("stacks"), dict):
            st_chk = chk["stacks"]
            u_gap = max((v["uniform_1w_pact_vs_ice_max_abs_k"] for v in st_chk.values() if v.get("uniform_1w_pact_vs_ice_max_abs_k") is not None), default=None)
            u_corr = min((v["uniform_1w_pact_vs_ice_corr"] for v in st_chk.values() if v.get("uniform_1w_pact_vs_ice_corr") is not None), default=None)
            if u_gap is not None:
                parts.append(f"1W PACT-ICE max diff={u_gap:.4f} K")
            if u_corr is not None:
                parts.append(f"1W PACT-ICE corr={u_corr:.4f}")
        if parts:
            lines.append(f"- `{arm}` direct/orientation: " + "; ".join(parts))
    return "\n".join(lines)


def main(run_or_argv=None):
    if isinstance(run_or_argv, (str, Path)):
        argv = [str(run_or_argv)]
    else:
        argv = sys.argv[1:] if run_or_argv is None else list(run_or_argv)
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("run")
    ap.add_argument("--own-baseline", default=None, help="C7d uniform own-density arm dir for g6_own deltas")
    ap.add_argument("--gated-c7", default=None, help="Gated C7 c7.json for control parity check")
    a = ap.parse_args(argv)
    run = Path(a.run)
    if (run / "control" / "result.json").is_file():
        print(summarize_c7f(run, own_baseline=a.own_baseline, gated_c7=a.gated_c7))
        return
    dirs = sorted(p for p in run.iterdir() if (p / "result.json").is_file())
    if any(_parse_c7e_dir(d.name) is not None for d in dirs):
        print(summarize_c7e(run))
        return
    print("| Config | BS stack | max BS/FS | min | substituted / excluded | cells with s_crit < 1: FS, BS (of 192) |")
    print("|---|---|---|---|---|---|")
    for d in dirs:
        r = json.loads((d / "result.json").read_text(encoding="utf-8"))
        cases = json.loads((d / "c7.json").read_text(encoding="utf-8"))["cases"]
        for bs, s in sorted(r["per_stack"].items()):
            def runaway(stack):
                return sum(1 for c in cases if c["stack"] == stack and c.get("s_crit_thermal") is not None
                           and c["s_crit_thermal"] < 1.0)
            print(f"| {d.name} | `{bs}` | {s['max']:.3f} | {s['min']:.3f} | "
                  f"{s['twin_substituted_cells']} / {s['excluded_cells']} | "
                  f"{runaway(s['fs_stack'])}, {runaway(bs)} |")
        print(f"| {d.name} | verdict | {r['kind']} {r['verdict']} | reproduction ok: {r['reproduction']['ok']} | | |")


if __name__ == "__main__":
    main()
