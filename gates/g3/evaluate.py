"""G3 gated evaluator: score V1-V5 from sim + power records and report default-vs-VCD map contrasts.

Protocol: gates/g3/registration.md (V1-V5 fixed bars; PASS / FAIL / INCONCLUSIVE).
Writes strict UTF-8 JSON atomically via dry_adapter.write_json_atomic.
"""

import argparse
import importlib.util
import json
import math
import re
import sys
from itertools import pairwise
from pathlib import Path

import numpy as np

_G3_DIR = Path(__file__).resolve().parent


def _load_mod(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


adapter = _load_mod(_G3_DIR / "dry_adapter.py", "g3_eval_adapter")
smoke = _load_mod(_G3_DIR / "smoke.py", "g3_eval_smoke")
power = _load_mod(_G3_DIR / "power.py", "g3_eval_power")

TIERS = ("bottom", "upper")
DEFAULT_WINDOWS_PER_PROGRAM = 4
_VCD_TS_LINE = re.compile(r"^\s*(\d+)\s*(fs|ps|ns|us|ms|s)\b")


def _read_json(path):
    try:
        return json.loads(Path(path).read_bytes()), None
    except (OSError, json.JSONDecodeError) as exc:
        return None, f"{path}: {exc}"


def _combine_status(statuses):
    """Registration precedence: any unverifiable item -> INCONCLUSIVE, else any measured miss -> FAIL, else PASS."""
    if any(s == "INCONCLUSIVE" for s in statuses):
        return "INCONCLUSIVE"
    if any(s == "FAIL" for s in statuses):
        return "FAIL"
    return "PASS"


def _scan_vcd_ticks(vcd_path):
    """Stream a VCD file to read $timescale, monotonic #<tick> check, and first/last ticks without full-file regex."""
    tick_ps = None
    in_ts = False
    first_tick = None
    last_tick = None
    prev_tick = None
    count = 0
    non_monotonic = False
    with Path(vcd_path).open("r", encoding="utf-8", errors="replace") as fh:
        for line in fh:
            if tick_ps is None:
                if "$timescale" in line:
                    m = adapter._VCD_TIMESCALE.search(line)
                    if m is not None:
                        tick_ps = int(m.group(1)) * adapter._UNIT_PS[m.group(2)]
                    else:
                        in_ts = True
                elif in_ts:
                    m = _VCD_TS_LINE.match(line)
                    if m is not None:
                        tick_ps = int(m.group(1)) * adapter._UNIT_PS[m.group(2)]
                    if "$end" in line:
                        in_ts = False
            if line.startswith("#"):
                rest = line[1:].strip()
                if rest.isdigit():
                    val = int(rest)
                    if first_tick is None:
                        first_tick = val
                    if prev_tick is not None and val < prev_tick:
                        non_monotonic = True
                    prev_tick = val
                    last_tick = val
                    count += 1
    return {
        "tick_ps": tick_ps,
        "first_tick": first_tick,
        "last_tick": last_tick,
        "timestamp_count": count,
        "non_monotonic": non_monotonic,
    }


def _eval_v1_program(prog, sim_dir, exp_result, exp_markers):
    prog_dir = sim_dir / "results" / prog
    rec, err = _read_json(prog_dir / "receipt.json")
    if err is not None:
        return "INCONCLUSIVE", {"error": err}, None, None
    if rec.get("ok") is not True:
        return "INCONCLUSIVE", {"error": f"{prog}: smoke receipt ok={rec.get('ok')!r}"}, rec, None
    try:
        actual_tree = smoke.tree_hashes(prog_dir)
        actual_tree.pop("receipt.json", None)
    except (OSError, ValueError) as exc:
        return "INCONCLUSIVE", {"error": str(exc)}, rec, None
    if actual_tree != rec.get("artifacts_sha256"):
        return "INCONCLUSIVE", {"error": f"{prog}: sim artifacts changed since receipt"}, rec, None

    log_path = prog_dir / "run.log"
    if not log_path.is_file():
        return "INCONCLUSIVE", {"error": f"{prog}: missing run.log"}, rec, None
    log_text = log_path.read_text(encoding="utf-8", errors="replace")
    if adapter._SIM_ERROR.search(log_text):
        return "INCONCLUSIVE", {"error": f"{prog}: run.log contains an error marker"}, rec, log_text

    res_matches = adapter._SIM_RESULT.findall(log_text)
    if len(res_matches) != 1:
        return "INCONCLUSIVE", {"error": f"{prog}: expected 1 RESULT line, found {len(res_matches)}"}, rec, log_text
    res_hex, done, done_cyc, start_cyc, stop_cyc, cycles = res_matches[0]
    done_i, start_i, stop_i = int(done), int(start_cyc), int(stop_cyc)

    reasons = []
    if done_i != 1:
        reasons.append(f"done={done_i} != 1")
    if res_hex.lower() != exp_result.lower():
        reasons.append(f"result={res_hex.lower()} != expected {exp_result.lower()}")

    info = {
        "result": res_hex.lower(),
        "expected_result": exp_result.lower(),
        "done": done_i,
        "done_cycle": int(done_cyc),
        "cycles": int(cycles),
        "expected_markers": [int(v) for v in exp_markers],
    }
    if prog == "idle":
        phases = [(int(p), int(c)) for p, c in adapter._SIM_MARK_PHASE.findall(log_text)]
        obs = [c for _, c in phases]
        info["observed_markers"] = obs
        if len(phases) < 3 or any(b <= a for a, b in pairwise(obs)):
            reasons.append(f"invalid phase markers ({len(phases)} found)")
        elif obs != [int(v) for v in exp_markers]:
            reasons.append(f"observed phase markers differ from expected ({len(obs)} vs {len(exp_markers)})")
    else:
        starts = [int(v) for v in adapter._SIM_MARK_START.findall(log_text)]
        stops = [int(v) for v in adapter._SIM_MARK_STOP.findall(log_text)]
        if len(starts) != 1 or len(stops) != 1:
            reasons.append(f"expected 1 MARK start and 1 MARK stop, found {len(starts)} and {len(stops)}")
            info["observed_markers"] = None
        else:
            obs = [starts[0], stops[0]]
            info["observed_markers"] = obs
            if obs != [start_i, stop_i]:
                reasons.append(f"MARK start/stop {obs} disagree with RESULT [{start_i}, {stop_i}]")
            if obs != [int(v) for v in exp_markers]:
                reasons.append(f"observed start/stop {obs} != expected {[int(v) for v in exp_markers]}")

    info["reasons"] = reasons
    return ("FAIL" if reasons else "PASS"), info, rec, log_text


def _eval_v2_window(prog, idx, sim_dir, plan_doc, log_text, sim_rec, expected_count):
    if plan_doc is None or sim_rec is None or log_text is None:
        return "INCONCLUSIVE", {"error": "missing verified sim plan, receipt, or run.log"}
    prog_spec = plan_doc.get("programs", {}).get(prog)
    if not prog_spec or idx >= len(prog_spec.get("windows", [])):
        return "INCONCLUSIVE", {"error": f"{prog}/w{idx:03d}: missing from dry_plan.json"}

    win_matches = adapter._SIM_WINDOWS.findall(log_text)
    if len(win_matches) != 1:
        return "INCONCLUSIVE", {"error": f"{prog}: expected 1 WINDOWS marker, found {len(win_matches)}"}
    written, requested, truncated = (int(v) for v in win_matches[0])

    fname = f"w{idx:03d}.vcd"
    vcd_path = sim_dir / "results" / prog / fname
    exp_vcd_sha = sim_rec.get("artifacts_sha256", {}).get(fname)
    if not vcd_path.is_file() or not exp_vcd_sha:
        return "INCONCLUSIVE", {"error": f"{prog}/{fname}: missing VCD or sim receipt hash"}
    actual_vcd_sha = power.digest_file(vcd_path)
    if actual_vcd_sha != exp_vcd_sha:
        return "INCONCLUSIVE", {"error": f"{prog}/{fname}: VCD SHA-256 differs from sim receipt"}

    scan = _scan_vcd_ticks(vcd_path)
    if scan["tick_ps"] is None or scan["timestamp_count"] == 0:
        return "INCONCLUSIVE", {"error": f"{prog}/{fname}: missing $timescale or timestamps"}

    start_cycle = prog_spec["windows"][idx]
    wlen = plan_doc["window_len_cycles"]
    clock_ps = plan_doc["clock_period_ps"]
    exp_start, exp_end = adapter.expected_vcd_window_ticks(start_cycle, wlen, clock_ps, scan["tick_ps"])

    reasons = []
    if truncated != 0 or written != expected_count or requested != expected_count:
        reasons.append(f"WINDOWS written={written} requested={requested} truncated={truncated} (expected {expected_count})")
    if scan["non_monotonic"]:
        reasons.append("non-monotonic VCD timestamps")
    if scan["first_tick"] != exp_start:
        reasons.append(f"start tick {scan['first_tick']} != expected {exp_start}")
    if scan["last_tick"] != exp_end:
        reasons.append(f"end tick {scan['last_tick']} != expected {exp_end}")

    return ("FAIL" if reasons else "PASS"), {
        "start_cycle": start_cycle,
        "window_len_cycles": wlen,
        "expected_start_tick": exp_start,
        "expected_end_tick": exp_end,
        "observed_start_tick": scan["first_tick"],
        "observed_end_tick": scan["last_tick"],
        "timestamp_count": scan["timestamp_count"],
        "vcd_sha256": actual_vcd_sha,
        "reasons": reasons,
    }


def _eval_v3_window(pwr_rec):
    if pwr_rec is None or pwr_rec.get("ok") is not True:
        return "INCONCLUSIVE", {"error": "missing or failed power receipt"}
    ann = pwr_rec.get("meta", {}).get("annotation")
    if not isinstance(ann, dict):
        return "INCONCLUSIVE", {"error": "power receipt missing meta.annotation"}
    vcd_pins = ann.get("vcd_pins")
    total_pins = ann.get("total_pins")
    unmatched = ann.get("unmatched_scopes")
    if (
        type(vcd_pins) is not int
        or type(total_pins) is not int
        or total_pins <= 0
        or not isinstance(unmatched, list)
    ):
        return "INCONCLUSIVE", {"error": "malformed annotation counts in power receipt"}
    cov = vcd_pins / total_pins
    reasons = []
    if cov < power.ANNOTATION_PROPOSED_MIN:
        reasons.append(f"coverage {cov:.6f} < {power.ANNOTATION_PROPOSED_MIN}")
    if unmatched:
        reasons.append(f"{len(unmatched)} unmatched scope warning(s)")
    return ("FAIL" if reasons else "PASS"), {
        "vcd_pins": vcd_pins,
        "total_pins": total_pins,
        "unannotated_pins": ann.get("unannotated_pins"),
        "coverage_fraction": cov,
        "unmatched_scopes": unmatched,
        "reasons": reasons,
    }


def _eval_v4_unit(unit_dir, pwr_rec):
    if pwr_rec is None or pwr_rec.get("ok") is not True:
        return "INCONCLUSIVE", {"error": "missing or failed power receipt"}, None
    maps_path = unit_dir / "maps_32x32.npz"
    exp_maps_sha = pwr_rec.get("maps_sha256")
    if not maps_path.is_file() or not exp_maps_sha:
        return "INCONCLUSIVE", {"error": f"missing {maps_path.name} or maps_sha256"}, None
    actual_sha = power.digest_file(maps_path)
    if actual_sha != exp_maps_sha:
        return "INCONCLUSIVE", {"error": f"maps_32x32.npz SHA-256 mismatch ({actual_sha} != {exp_maps_sha})"}, None

    cons = pwr_rec.get("conservation")
    if not isinstance(cons, dict):
        return "INCONCLUSIVE", {"error": "power receipt missing conservation block"}, None

    maps = {}
    with np.load(maps_path, allow_pickle=False) as npz:
        for tier in TIERS:
            for cat in power.CATEGORIES:
                key = f"{tier}_{cat}_W"
                if key not in npz:
                    return "INCONCLUSIVE", {"error": f"maps_32x32.npz missing {key}"}, None
                arr = np.asarray(npz[key], dtype=np.float64)
                if arr.shape != (power.BIN_GRID, power.BIN_GRID) or not np.isfinite(arr).all() or np.any(arr < 0):
                    return "INCONCLUSIVE", {"error": f"invalid array {key}"}, None
                maps[key] = arr

    reasons = []
    max_rel = 0.0
    per_tier_cat = {}
    for tier in TIERS:
        per_tier_cat[tier] = {}
        t_cons = cons.get(tier, {})
        for cat in power.CATEGORIES:
            entry = t_cons.get(cat)
            if not isinstance(entry, dict) or "leaf_W" not in entry:
                return "INCONCLUSIVE", {"error": f"missing conservation[{tier}][{cat}]"}, None
            leaf_w = float(entry["leaf_W"])
            tile_w = float(maps[f"{tier}_{cat}_W"].sum())
            if not (math.isfinite(leaf_w) and leaf_w >= 0):
                return "INCONCLUSIVE", {"error": f"invalid leaf_W for {tier}/{cat}"}, None
            rel_err = abs(tile_w - leaf_w) / leaf_w if leaf_w > 0 else abs(tile_w)
            rec_rel = float(entry.get("rel_err", rel_err))
            if not math.isfinite(rec_rel):
                return "INCONCLUSIVE", {"error": f"nonfinite receipt rel_err for {tier}/{cat}"}, None
            worst = max(rel_err, rec_rel)
            max_rel = max(max_rel, worst)
            per_tier_cat[tier][cat] = {"leaf_W": leaf_w, "tile_W": tile_w, "rel_err": rel_err}
            if not math.isfinite(worst) or worst > power.CONSERVATION_MAX_REL:
                reasons.append(f"{tier}/{cat} rel_err={worst:.4e} > {power.CONSERVATION_MAX_REL}")
    return ("FAIL" if reasons else "PASS"), {
        "max_rel_err": max_rel,
        "limit_rel": power.CONSERVATION_MAX_REL,
        "by_tier_category": per_tier_cat,
        "reasons": reasons,
    }, maps


def _shape_distance(p_def, p_vcd):
    s_def = float(p_def.sum())
    s_vcd = float(p_vcd.sum())
    if s_def <= 0 or s_vcd <= 0:
        return None
    return float(0.5 * np.sum(np.abs(p_def / s_def - p_vcd / s_vcd)))


def _spread_stats(values):
    arr = np.asarray(values, dtype=np.float64)
    return {
        "n": int(arr.size),
        "mean": float(arr.mean()),
        "std": float(arr.std(ddof=1)) if arr.size > 1 else 0.0,
        "min": float(arr.min()),
        "max": float(arr.max()),
        "range": float(arr.max() - arr.min()),
    }


def _reported_contrasts(programs, window_ids_by_prog, default_maps, unit_maps, unit_receipts):
    if default_maps is None:
        return None
    per_window = {}
    for prog in programs:
        for uid in window_ids_by_prog[prog]:
            if uid not in unit_maps:
                continue
            rec = unit_receipts[uid]
            tier_entry = {}
            for tier in TIERS:
                p_def = default_maps[f"{tier}_total_W"]
                p_vcd = unit_maps[uid][f"{tier}_total_W"]
                tot_def = float(p_def.sum())
                tot_vcd = float(p_vcd.sum())
                pk_def = float(p_def.max())
                pk_vcd = float(p_vcd.max())
                pk_ties = [[int(i), int(j)] for i, j in np.argwhere(p_vcd == pk_vcd)]
                tt = rec["tier_totals_W"][tier]
                tier_entry[tier] = {
                    "total_W": tot_vcd,
                    "dynamic_W": float(tt["internal"] + tt["switching"]),
                    "leakage_W": float(tt["leakage"]),
                    "default_total_W": tot_def,
                    "total_diff_W": tot_vcd - tot_def,
                    "total_ratio_vcd_over_default": (tot_vcd / tot_def) if tot_def > 0 else None,
                    "default_over_vcd_ratio": (tot_def / tot_vcd) if tot_vcd > 0 else None,
                    "peak_tile_W": pk_vcd,
                    "default_peak_tile_W": pk_def,
                    "peak_tile_diff_W": pk_vcd - pk_def,
                    "peak_tile_ratio_vcd_over_default": (pk_vcd / pk_def) if pk_def > 0 else None,
                    "peak_tile_indices": pk_ties,
                    "shape_distance": _shape_distance(p_def, p_vcd),
                    "map_rms_W": float(np.sqrt(np.mean((p_vcd - p_def) ** 2))),
                }
            per_window[uid] = tier_entry

    spread = {}
    for tier in TIERS:
        spread[tier] = {}
        for metric in ("total_W", "peak_tile_W", "shape_distance"):
            by_prog = {}
            prog_means = []
            for prog in programs:
                vals = [
                    per_window[uid][tier][metric]
                    for uid in window_ids_by_prog[prog]
                    if uid in per_window and per_window[uid][tier][metric] is not None
                ]
                if vals:
                    st = _spread_stats(vals)
                    by_prog[prog] = st
                    prog_means.append(st["mean"])
            within = {
                "max_range": max((s["range"] for s in by_prog.values()), default=None),
                "mean_range": float(np.mean([s["range"] for s in by_prog.values()])) if by_prog else None,
                "max_std": max((s["std"] for s in by_prog.values()), default=None),
                "mean_std": float(np.mean([s["std"] for s in by_prog.values()])) if by_prog else None,
            }
            between = _spread_stats(prog_means) if prog_means else None
            spread[tier][metric] = {"by_program": by_prog, "within_program": within, "between_program": between}

    return {"per_window": per_window, "spread": spread}


def evaluate(
    sim_dir,
    power_dir,
    out_path=None,
    *,
    programs=smoke.TEST_PROGRAMS,
    corner="tt",
    windows_per_program=DEFAULT_WINDOWS_PER_PROGRAM,
    expected_archive_sha=smoke.ARCHIVE_SHA,
    expected_sim_image=smoke.IMAGE,
    expected_power_image=power.ORFS_IMAGE,
    expected_g81b_pins=None,
    expected_liberty_pins=None,
    expected_markers=None,
    expected_results=None,
):
    """Score G3 V1-V5 against registration.md and compute reported default-vs-VCD contrasts."""
    sim_dir, power_dir = Path(sim_dir), Path(power_dir)
    programs = tuple(programs)
    exp_g81b = smoke.pins_for_programs(programs) if expected_g81b_pins is None else dict(expected_g81b_pins)
    exp_libs = dict(power.CORNER_LIBERTY_PINS[corner]) if expected_liberty_pins is None else dict(expected_liberty_pins)
    exp_markers = (
        {p: smoke.DEFAULT_PROGRAM_MARKERS[p] for p in programs} if expected_markers is None else dict(expected_markers)
    )
    exp_results = (
        {p: adapter.EXPECTED_RESULTS[p] for p in programs} if expected_results is None else dict(expected_results)
    )

    v5_issues = []
    sim_manifest, err = _read_json(sim_dir / "manifest.json")
    if err is not None:
        v5_issues.append(f"sim manifest: {err}")
    plan_doc = None
    plan_sha = None
    if sim_manifest is not None:
        if sim_manifest.get("image") != expected_sim_image:
            v5_issues.append(f"sim image {sim_manifest.get('image')!r} != pinned {expected_sim_image!r}")
        if sim_manifest.get("archive_sha256") != expected_archive_sha:
            v5_issues.append("sim archive_sha256 differs from pin")
        if sim_manifest.get("g81b_inputs_sha256") != exp_g81b:
            v5_issues.append("sim g81b_inputs_sha256 differs from pins")
        if sim_manifest.get("programs") != list(programs):
            v5_issues.append(f"sim programs {sim_manifest.get('programs')!r} != expected {list(programs)!r}")

        plan_dir = sim_dir / "plan"
        plan_path = plan_dir / "dry_plan.json"
        plan_doc, err = _read_json(plan_path)
        if err is not None:
            v5_issues.append(f"dry_plan.json: {err}")
        else:
            plan_sha = smoke.digest_file(plan_path)
            if plan_sha != sim_manifest.get("dry_plan_sha256"):
                v5_issues.append("dry_plan.json SHA-256 differs from sim manifest")
            try:
                actual_plan_tree = smoke.tree_hashes(plan_dir)
                if actual_plan_tree != sim_manifest.get("plan_tree_sha256"):
                    v5_issues.append("staged plan/ tree differs from sim manifest")
            except (OSError, ValueError) as exc:
                v5_issues.append(f"plan tree check failed: {exc}")

            for prog in programs:
                pspec = plan_doc.get("programs", {}).get(prog)
                if not pspec:
                    v5_issues.append(f"dry_plan.json missing program {prog!r}")
                    continue
                wfile = plan_dir / pspec.get("windows_file", "")
                if not wfile.is_file():
                    v5_issues.append(f"missing {pspec.get('windows_file')}")
                    continue
                wbytes = wfile.read_bytes()
                if adapter.sha256_bytes(wbytes) != pspec.get("windows_sha256"):
                    v5_issues.append(f"{wfile.name} SHA-256 differs from dry_plan.json")
                wlist = [int(ln.strip()) for ln in wbytes.decode("utf-8").splitlines() if ln.strip()]
                if wlist != pspec.get("windows"):
                    v5_issues.append(f"{wfile.name} contents disagree with dry_plan.json")
                if prog == "idle":
                    exp_win = adapter.schedule_idle_windows(
                        exp_markers[prog],
                        per_phase=windows_per_program // 2,
                        window_len=plan_doc["window_len_cycles"],
                        min_gap=plan_doc["min_gap_cycles"],
                    )["all"]
                else:
                    exp_win = adapter.schedule_crc32_windows(
                        *exp_markers[prog],
                        count=windows_per_program,
                        window_len=plan_doc["window_len_cycles"],
                        min_gap=plan_doc["min_gap_cycles"],
                    )
                if wlist != exp_win:
                    v5_issues.append(f"{prog}: scheduled windows {wlist} != expected {exp_win}")

        build_rec, b_err = _read_json(sim_dir / "sim/build_receipt.json")
        if b_err is not None:
            v5_issues.append(f"build_receipt: {b_err}")
        elif (
            build_rec.get("ok") is not True
            or build_rec.get("image") != expected_sim_image
            or build_rec.get("dry_plan_sha256") != sim_manifest.get("dry_plan_sha256")
            or build_rec.get("plan_tree_sha256") != sim_manifest.get("plan_tree_sha256")
        ):
            v5_issues.append("build_receipt failed or disagrees with pinned sim manifest")

    pwr_manifest, p_err = _read_json(power_dir / "power_manifest.json")
    if p_err is not None:
        v5_issues.append(f"power_manifest: {p_err}")
    else:
        if pwr_manifest.get("orfs_image") != expected_power_image:
            v5_issues.append(f"power image {pwr_manifest.get('orfs_image')!r} != pinned {expected_power_image!r}")
        if pwr_manifest.get("corner") != corner:
            v5_issues.append(f"power corner {pwr_manifest.get('corner')!r} != expected {corner!r}")
        if pwr_manifest.get("archive_sha256") != expected_archive_sha:
            v5_issues.append("power archive_sha256 differs from pin")
        if plan_sha is not None and pwr_manifest.get("dry_plan_sha256") != plan_sha:
            v5_issues.append("power dry_plan_sha256 differs from sim dry_plan.json")
        if pwr_manifest.get("liberty_sha256") != exp_libs:
            v5_issues.append("power liberty_sha256 differs from corner pins")

    # V1 per program.
    v1_by_prog = {}
    sim_recs = {}
    sim_logs = {}
    for prog in programs:
        st, info, srec, slog = _eval_v1_program(prog, sim_dir, exp_results[prog], exp_markers[prog])
        v1_by_prog[prog] = {"status": st, **info}
        sim_recs[prog] = srec
        sim_logs[prog] = slog

    # Default power unit (V4 + V5 + reported baseline).
    def_dir = power_dir / "results/default"
    def_rec, d_err = _read_json(def_dir / "receipt.json")
    if d_err is not None:
        v5_issues.append(f"default power receipt: {d_err}")
    else:
        if (
            def_rec.get("image") != expected_power_image
            or def_rec.get("liberty_sha256") != exp_libs
            or def_rec.get("vcd_sha256") is not None
        ):
            v5_issues.append("default power receipt image, liberty, or vcd pin mismatch")
    def_v4_st, def_v4_info, def_maps = _eval_v4_unit(def_dir, def_rec)

    # Per-window V1..V5 evaluation across all expected windows.
    expected_units = [f"{p}/w{i:03d}" for p in programs for i in range(windows_per_program)]
    if pwr_manifest is not None and sorted(pwr_manifest.get("vcd_units", {})) != sorted(expected_units):
        v5_issues.append(
            f"power_manifest vcd_units count/keys ({len(pwr_manifest.get('vcd_units', {}))}) != expected {len(expected_units)}"
        )

    windows_out = {}
    window_ids_by_prog = {p: [] for p in programs}
    unit_maps = {}
    unit_receipts = {}
    v2_statuses, v3_statuses, v4_statuses = [], [], [def_v4_st]

    for prog in programs:
        for idx in range(windows_per_program):
            uid = f"{prog}/w{idx:03d}"
            window_ids_by_prog[prog].append(uid)
            v2_st, v2_info = _eval_v2_window(prog, idx, sim_dir, plan_doc, sim_logs[prog], sim_recs[prog], windows_per_program)
            v2_statuses.append(v2_st)

            unit_dir = power_dir / "results" / prog / f"w{idx:03d}"
            pwr_rec, r_err = _read_json(unit_dir / "receipt.json")
            unit_v5_issues = []
            if r_err is not None:
                unit_v5_issues.append(r_err)
            else:
                unit_receipts[uid] = pwr_rec
                if pwr_rec.get("image") != expected_power_image:
                    unit_v5_issues.append("power receipt image differs from pin")
                if pwr_rec.get("liberty_sha256") != exp_libs:
                    unit_v5_issues.append("power receipt liberty_sha256 differs from corner pins")
                sim_vcd_sha = (sim_recs[prog] or {}).get("artifacts_sha256", {}).get(f"w{idx:03d}.vcd")
                man_vcd_sha = (pwr_manifest or {}).get("vcd_units", {}).get(uid, {}).get("vcd_sha256")
                if not (sim_vcd_sha and man_vcd_sha and pwr_rec.get("vcd_sha256")):
                    unit_v5_issues.append("vcd_sha256 missing from sim receipt, power manifest or power receipt")
                elif pwr_rec.get("vcd_sha256") != sim_vcd_sha:
                    unit_v5_issues.append("power receipt vcd_sha256 differs from sim receipt")
                elif pwr_rec.get("vcd_sha256") != man_vcd_sha:
                    unit_v5_issues.append("power receipt vcd_sha256 differs from power_manifest")
            v5_issues.extend(f"{uid}: {msg}" for msg in unit_v5_issues)

            v3_st, v3_info = _eval_v3_window(pwr_rec)
            v3_statuses.append(v3_st)
            v4_st, v4_info, wmaps = _eval_v4_unit(unit_dir, pwr_rec)
            v4_statuses.append(v4_st)
            if wmaps is not None:
                unit_maps[uid] = wmaps

            windows_out[uid] = {
                "program": prog,
                "window_index": idx,
                "V1": v1_by_prog[prog]["status"],
                "V2": {"status": v2_st, **v2_info},
                "V3": {"status": v3_st, **v3_info},
                "V4": {"status": v4_st, **v4_info},
                "V5": {"status": "INCONCLUSIVE" if unit_v5_issues else "PASS", "issues": unit_v5_issues},
            }

    bar_statuses = {
        "V1": _combine_status([v["status"] for v in v1_by_prog.values()]),
        "V2": _combine_status(v2_statuses),
        "V3": _combine_status(v3_statuses),
        "V4": _combine_status(v4_statuses),
        "V5": "INCONCLUSIVE" if v5_issues else "PASS",
    }
    verdict = _combine_status(list(bar_statuses.values()))

    result = {
        "gate": "G3",
        "verdict": verdict,
        "corner": corner,
        "programs": list(programs),
        "expected_windows": len(expected_units),
        "sim_record_dir": sim_dir.as_posix(),
        "power_record_dir": power_dir.as_posix(),
        "bars": {
            "V1": {"name": "Program result and markers", "status": bar_statuses["V1"], "by_program": v1_by_prog},
            "V2": {"name": "Window completeness", "status": bar_statuses["V2"], "expected_windows": len(expected_units)},
            "V3": {
                "name": "Annotation",
                "status": bar_statuses["V3"],
                "min_coverage_fraction": power.ANNOTATION_PROPOSED_MIN,
                "observed_min_coverage": min(
                    (w["V3"]["coverage_fraction"] for w in windows_out.values() if "coverage_fraction" in w["V3"]),
                    default=None,
                ),
            },
            "V4": {
                "name": "Conservation",
                "status": bar_statuses["V4"],
                "max_rel_limit": power.CONSERVATION_MAX_REL,
                "default_unit": {"status": def_v4_st, **def_v4_info},
                "observed_max_rel_err": max(
                    ([def_v4_info["max_rel_err"]] if "max_rel_err" in def_v4_info else [])
                    + [w["V4"]["max_rel_err"] for w in windows_out.values() if "max_rel_err" in w["V4"]],
                    default=None,
                ),
            },
            "V5": {"name": "Inputs", "status": bar_statuses["V5"], "issues": v5_issues},
        },
        "windows": windows_out,
        "reported": {
            "default_totals_W": def_rec.get("tier_totals_W") if def_rec else None,
            "default_leaf_total_W": def_rec.get("leaf_total_W") if def_rec else None,
            "default_vs_vcd": _reported_contrasts(programs, window_ids_by_prog, def_maps, unit_maps, unit_receipts),
        },
    }
    if out_path is not None:
        adapter.write_json_atomic(result, out_path)
    return result


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("sim_record_dir", type=Path, help="completed G3 Verilator simulation record dir")
    ap.add_argument("power_record_dir", type=Path, help="completed G3 OpenSTA power record dir (TT)")
    ap.add_argument("out_result_json", type=Path, help="output result.json path")
    args = ap.parse_args(argv)
    res = evaluate(args.sim_record_dir, args.power_record_dir, args.out_result_json)
    print(json.dumps({"verdict": res["verdict"], "bars": {k: v["status"] for k, v in res["bars"].items()}}, indent=2))
    return 0 if res["verdict"] == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main())
