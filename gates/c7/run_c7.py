"""C7 thin runner: G3 Ibex dynamic power maps on C7c's MATRIX-A5 stacks (PACT + 3D-ICE).

    python -B run_c7.py run <g3_dir> <leak.json> <pdn.json> <c7c_ref.json> <workdir> <out_dir> [options]

Imports dry/c6/c6.py, dry/c7/c7a.py, and dry/c7/c7c.py unchanged. Builds the linear thermal operator R once per
(stack, solver), loops G3 windows (dynamic = bottom+upper internal+switching, 2x2 summed 32->16, normalised to
c6.DYN_W_MM2 mean on the 1 x 1 mm die), records s_crit_thermal and reported-only IR at area_L50_p20 (arm 1.0),
and reruns C7c's validity checks plus uniform-workload reproduction against c7c_v3.
"""
import argparse
import hashlib
import inspect
import json
import os
import sys
import time
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
_ROOT = HERE.parent.parent if (HERE.parent.parent / "dry" / "c7").is_dir() else None
if _ROOT is not None:
    for _cand in (_ROOT / "dry" / "c7", _ROOT / "dry" / "c6", _ROOT / "dry" / "c4", _ROOT / "gates" / "g4c"):
        if _cand.is_dir() and str(_cand) not in sys.path:
            sys.path.insert(0, str(_cand))
elif str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import c6
import c7a
import c7c

GRID = c7c.GRID
AMBIENTS_K = c7c.AMBIENTS_K
SOLVERS = c7c.SOLVERS
DEFAULT_STACKS = c7c.DEFAULT_STACKS
PDN_NAME = "area_L50_p20"
PDN_ARM = 1.0
DYN_KEYS = ("bottom_internal_W", "bottom_switching_W", "upper_internal_W", "upper_switching_W")
REPRO_TOL_REL = 1e-9
BRACKET_RTOL = 1e-4
BRACKET_CEILING = float(c6.BRACKET[1]) * (1.0 - BRACKET_RTOL)
RETRY_ITER_MULT = 4
DEFAULT_MAX_IT = 100
DEFAULT_PICARD_IT = 100_000


def sha256_file(path):
    """Streaming SHA-256 hex digest of a file."""
    h = hashlib.sha256()
    with Path(path).open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def g3_files_digest(maps_sha, receipts_sha):
    """Single SHA-256 hex digest over sorted selected (unit_id, receipt.json sha256, maps_32x32.npz sha256)."""
    h = hashlib.sha256()
    for uid in sorted(set(maps_sha) | set(receipts_sha)):
        h.update(f"{uid}\treceipt.json\t{receipts_sha[uid]}\n".encode())
        h.update(f"{uid}\tmaps_32x32.npz\t{maps_sha[uid]}\n".encode())
    return h.hexdigest()


def g3_dynamic_map_to_tiles(arrays, grid=GRID):
    """Convert G3 32x32 npz mapping to (grid*grid,) row-major W/tile matching c7c.dyn_tiles orientation and mean.

    Dynamic only: bottom_internal_W + bottom_switching_W + upper_internal_W + upper_switching_W.
    Coarsens by block sums (2x2 for 32->16) and normalises to c6.DYN_W_MM2 mean on the 1 x 1 mm die.
    """
    missing = [k for k in DYN_KEYS if k not in arrays]
    if missing:
        raise ValueError(f"G3 power map missing required dynamic key(s): {missing}")
    fine = None
    for k in DYN_KEYS:
        a = np.asarray(arrays[k], dtype=float)
        if a.ndim != 2 or a.shape[0] != a.shape[1] or a.shape[0] < grid or a.shape[0] % grid != 0:
            raise ValueError(f"{k}: invalid shape {a.shape} for grid={grid}")
        if not np.isfinite(a).all() or np.any(a < 0):
            raise ValueError(f"{k}: non-finite or negative entries")
        if fine is None:
            fine = a.copy()
        else:
            if a.shape != fine.shape:
                raise ValueError(f"{k}: shape {a.shape} differs from {fine.shape}")
            fine += a
    factor = fine.shape[0] // grid
    coarse = fine.reshape(grid, factor, grid, factor).sum(axis=(1, 3))
    mean_val = float(coarse.mean())
    if mean_val <= 0.0:
        raise ValueError("G3 dynamic power map sums to zero")
    tile_mm2 = (c6.SIZE_UM / grid / 1000.0) ** 2
    return (coarse / mean_val * c6.DYN_W_MM2 * tile_mm2).ravel()


def load_g3_windows(g3_record_dir, *, grid=GRID, windows=None, include_default=False, max_windows=None):
    """Authenticate a G3 record's manifest, unit receipts, and maps_32x32.npz; return (window_maps, meta)."""
    g3_dir = Path(g3_record_dir)
    man_path = g3_dir / "power_manifest.json"
    if not man_path.is_file():
        raise ValueError(f"{g3_dir}: missing power_manifest.json")
    manifest_sha = sha256_file(man_path)
    manifest = json.loads(man_path.read_text(encoding="utf-8"))
    vcd_units = manifest.get("vcd_units", {})

    if windows is not None:
        unit_ids = list(windows)
        if "default" in unit_ids:
            raise ValueError("'default' cannot be passed in --windows; use --include-default")
        if len(set(unit_ids)) != len(unit_ids):
            raise ValueError(f"duplicate window id(s): {unit_ids}")
        bad = [u for u in unit_ids if u not in vcd_units]
        if bad:
            raise ValueError(f"unknown window id(s) not in power_manifest.json: {bad}")
    else:
        unit_ids = sorted(vcd_units)
    if include_default:
        unit_ids.append("default")
    if max_windows is not None:
        if max_windows <= 0:
            raise ValueError(f"max_windows must be > 0, got {max_windows}")
        unit_ids = unit_ids[:max_windows]
    if not unit_ids:
        raise ValueError(f"{g3_dir}: no windows selected")

    window_maps = []
    maps_sha = {}
    receipts_sha = {}
    for uid in unit_ids:
        udir = g3_dir / "results" / uid
        rec_path = udir / "receipt.json"
        if not rec_path.is_file():
            raise ValueError(f"G3 unit {uid!r}: missing receipt.json")
        rec_sha = sha256_file(rec_path)
        rec = json.loads(rec_path.read_text(encoding="utf-8"))
        expected_vcd = None if uid == "default" else vcd_units[uid]["vcd_sha256"]
        if (
            rec.get("ok") is not True
            or rec.get("status") != "ok"
            or rec.get("unit_id") != uid
            or rec.get("image") != manifest["orfs_image"]
            or rec.get("liberty_sha256") != manifest["liberty_sha256"]
            or rec.get("vcd_sha256") != expected_vcd
        ):
            raise ValueError(f"G3 unit {uid!r}: receipt failed or mismatched power_manifest.json")
        mp = udir / "maps_32x32.npz"
        if not mp.is_file():
            raise ValueError(f"G3 unit {uid!r}: missing maps_32x32.npz")
        got_sha = sha256_file(mp)
        if got_sha != rec.get("maps_sha256"):
            raise ValueError(f"G3 unit {uid!r}: maps_32x32.npz sha256 mismatch ({got_sha} != {rec.get('maps_sha256')})")
        with np.load(mp, allow_pickle=False) as data:
            dyn = g3_dynamic_map_to_tiles({k: data[k] for k in DYN_KEYS if k in data.files}, grid=grid)
        window_maps.append((uid, dyn))
        maps_sha[uid] = got_sha
        receipts_sha[uid] = rec_sha

    meta = {
        "power_manifest_sha256": manifest_sha,
        "manifest_windows": sorted(vcd_units),
        "include_default": bool(include_default),
        "windows": [u for u, _ in window_maps],
        "maps_sha256": maps_sha,
        "receipts_sha256": receipts_sha,
        "files_sha256": g3_files_digest(maps_sha, receipts_sha),
    }
    return window_maps, meta


def _classify_thermal_error(msg):
    """Classify a critical_scale RuntimeError message as 'nonconverged' or 'bracket_miss'."""
    low = str(msg).lower()
    if "not converged" in low or "not_converged" in low or "nonconverg" in low:
        return "nonconverged"
    return "bracket_miss"


def _retry_solver_kwargs(runaway):
    """Return 4x (max_it, picard_it) kwargs for runaway.critical_scale from runaway.classify defaults."""
    sig = inspect.signature(runaway.classify)
    kw = {}
    for name, fallback in (("max_it", DEFAULT_MAX_IT), ("picard_it", DEFAULT_PICARD_IT)):
        param = sig.parameters.get(name)
        base = param.default if (param is not None and isinstance(param.default, int)
                                 and not isinstance(param.default, bool)) else fallback
        kw[name] = base * RETRY_ITER_MULT
    return kw


def _thermal_margin(R, dyn, leak_vt, tile_mm2, amb, n, et, runaway):
    """Thermal bracket search identical to c7c.run_stack_solver, with one 4x-iteration retry on non-convergence."""
    lw = np.tile(np.asarray(leak_vt["w_mm2"], dtype=float) * tile_mm2, (n, 1))
    temps_c = leak_vt["temps_c"]

    def make_th(s):
        return et.LeakModel(temps_c, lw, np.arange(n), n, scale=s)

    retried = False
    try:
        lo, hi, n_probes = runaway.critical_scale(
            R, dyn, make_th, amb, lo=c6.BRACKET[0], hi=c6.BRACKET[1], rtol=BRACKET_RTOL
        )
    except RuntimeError as e:
        if _classify_thermal_error(e) == "nonconverged":
            retried = True
            retry_kw = _retry_solver_kwargs(runaway)
            try:
                lo, hi, n_probes = runaway.critical_scale(
                    R, dyn, make_th, amb, lo=c6.BRACKET[0], hi=c6.BRACKET[1], rtol=BRACKET_RTOL, **retry_kw
                )
            except RuntimeError as e2:
                return {"error": str(e2), "reason": _classify_thermal_error(e2), "retried": True}, lw
        else:
            return {"error": str(e), "reason": "bracket_miss", "retried": False}, lw
    s_lo = float(lo)
    out = {"s_lo": s_lo, "s_hi": float(hi), "probes": int(n_probes), "retried": retried}
    if s_lo >= BRACKET_CEILING:
        out["reason"] = "ceiling"
    return out, lw


def run_stack_solver_windows(name, solver, R, window_maps, leak, pdn, grid, et, runaway, *,
                             ambients=AMBIENTS_K, direct_check_window=None):
    """Wrapper over c7c.SingleDieCase + c7c.coupled_loop + runaway.critical_scale for G3 windows.

    c7c.run_stack_solver hardcodes c6.WORKLOADS and multiple PDNs/arms; this wrapper keeps the exact
    bracket search and records IR at one PDN (area_L50_p20, arm 1.0, reported only).
    """
    n = grid * grid
    area_mm2 = (c6.SIZE_UM / 1000.0) ** 2
    tile_mm2 = area_mm2 / n
    cases = []
    direct_power = None
    for window, dyn in window_maps:
        for vt in c6.VTS:
            for amb in ambients:
                th_m, lw = _thermal_margin(R, dyn, leak[vt], tile_mm2, amb, n, et, runaway)
                case = c7c.SingleDieCase(R, dyn, lw, leak[vt]["temps_c"], amb, area_mm2,
                                         runaway.classify, et.LeakModel)
                keep = (
                    direct_check_window is not None
                    and window == direct_check_window
                    and vt == "ulvt"
                    and float(amb) == 300.0
                )
                rec = c7c.coupled_loop(case, pdn, arm=PDN_ARM, keep_field=keep)
                if keep:
                    if rec["status"] == "converged" and "T_K" in rec:
                        direct_power = case.tile_power(np.asarray(rec["T_K"]), rec["final"]["V_next"])
                    else:
                        direct_power = np.asarray(dyn, dtype=float)
                cases.append({
                    "stack": name,
                    "solver": solver,
                    "window": window,
                    "vt": vt,
                    "ambient_K": float(amb),
                    "pdn": PDN_NAME,
                    "arm": PDN_ARM,
                    "status": rec["status"],
                    "iterations": rec["iterations"],
                    "single_pass": rec["single_pass"],
                    "final": rec["final"],
                    "s_crit_thermal": th_m.get("s_lo"),
                    "s_crit_thermal_hi": th_m.get("s_hi"),
                    "s_crit_thermal_probes": th_m.get("probes"),
                    "s_crit_thermal_err": th_m.get("error"),
                    "s_crit_thermal_reason": th_m.get("reason"),
                    "retried": bool(th_m.get("retried", False)),
                })
    return cases, direct_power


def repro_check_uniform(name, solver, R, leak, c7c_ref, grid, et, runaway, *,
                        ambients=AMBIENTS_K, tol_rel=REPRO_TOL_REL):
    """Rebuild C7c's uniform workload on (name, solver) and compare s_crit_thermal to c7c_v3 to tol_rel."""
    n = grid * grid
    tile_mm2 = ((c6.SIZE_UM / 1000.0) ** 2) / n
    dyn = c7c.dyn_tiles("uniform", grid)
    ref_map = {}
    for row in c7c_ref.get("cases", []):
        if row.get("workload") != "uniform":
            continue
        k = (row["stack"], row["solver"], row["vt"], float(row["ambient_K"]))
        if k not in ref_map or (row.get("pdn") == PDN_NAME and float(row.get("arm", 0.0)) == PDN_ARM):
            ref_map[k] = row.get("s_crit_thermal")
    out = []
    for vt in c6.VTS:
        for amb in ambients:
            th_m, _ = _thermal_margin(R, dyn, leak[vt], tile_mm2, amb, n, et, runaway)
            ref_val = ref_map.get((name, solver, vt, float(amb)))
            got = th_m.get("s_lo")
            if got is None or ref_val is None or ref_val == 0:
                out.append({
                    "stack": name, "solver": solver, "vt": vt, "ambient_K": float(amb),
                    "s_crit_thermal": got, "ref_s_crit_thermal": ref_val,
                    "rel_diff": None, "ok": False,
                    "error": th_m.get("error") or "missing reference s_crit_thermal",
                })
            else:
                rel = abs(float(got) - float(ref_val)) / abs(float(ref_val))
                out.append({
                    "stack": name, "solver": solver, "vt": vt, "ambient_K": float(amb),
                    "s_crit_thermal": float(got), "ref_s_crit_thermal": float(ref_val),
                    "rel_diff": float(rel), "ok": bool(rel <= tol_rel),
                })
    return out


def failed_planned_solvers(res):
    """[(stack, solver, reason)] for every planned (stack, solver) that errored or never ran."""
    planned_stacks = res.get("planned_stacks", list(res.get("stacks", {})))
    planned_solvers = res.get("planned_solvers", list(SOLVERS))
    fails = []
    for name in planned_stacks:
        solvers = res.get("stacks", {}).get(name, {}).get("solvers", {})
        for sv in planned_solvers:
            if sv not in solvers:
                fails.append((name, sv, "missing"))
            elif "error" in solvers[sv]:
                fails.append((name, sv, solvers[sv]["error"]))
    return fails


def _memory_stats():
    """Best-effort peak RAM reading (cgroup v2 peak in Docker; ru_maxrss on POSIX)."""
    stats = {}
    cg = Path("/sys/fs/cgroup/memory.peak")
    if cg.is_file():
        try:
            stats["cgroup_peak_bytes"] = int(cg.read_text(encoding="utf-8").strip())
        except OSError:
            pass
    try:
        import resource
        stats["self_maxrss_kb"] = int(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)
        stats["children_maxrss_kb"] = int(resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss)
    except ImportError:
        pass
    return stats


def run_container(g3_dir, leak_path, pdn_path, c7c_ref_path, workdir, out_dir, *,
                  grid=GRID, stack_names=DEFAULT_STACKS, solvers=SOLVERS,
                  windows=None, include_default=False, max_windows=None, ambients=AMBIENTS_K):
    """Container entrypoint: build R per (stack, solver) once, loop G3 windows, run checks, save c7.json."""
    import yaml
    from opentsense.stack import model
    from opentsense.thermal import electrothermal as et
    from opentsense.thermal import response, runaway
    from opentsense.thermal.run import run_3dice

    t0 = time.monotonic()
    window_maps, g3_meta = load_g3_windows(
        g3_dir, grid=grid, windows=windows, include_default=include_default, max_windows=max_windows
    )
    leak = c6.read_json(leak_path)
    pdns = c6.read_json(pdn_path)
    if PDN_NAME not in pdns:
        raise ValueError(f"{pdn_path}: missing required PDN {PDN_NAME!r}")
    pdn = pdns[PDN_NAME]
    c7c_ref = c6.read_json(c7c_ref_path)

    all_stacks = c6.stacks(grid)
    if stack_names is None:
        planned = list(all_stacks)
    else:
        missing_st = [s for s in stack_names if s not in all_stacks]
        if missing_st:
            raise ValueError(f"unknown stack(s): {missing_st}")
        planned = [n for n in all_stacks if n in stack_names]
    solvers = tuple(solvers)
    bad_sv = [s for s in solvers if s not in SOLVERS]
    if bad_sv or not solvers or len(set(solvers)) != len(solvers):
        raise ValueError(f"invalid solver selection: {solvers!r}")

    repro_stack = c7c.C4_REF_STACK if c7c.C4_REF_STACK in planned else planned[0]
    direct_window = window_maps[0][0]
    os.makedirs(out_dir, exist_ok=True)
    target = os.path.join(out_dir, "c7.json")
    n = grid * grid

    res = {
        "grid": grid,
        "planned_stacks": planned,
        "planned_solvers": list(solvers),
        "windows": g3_meta["windows"],
        "vts": list(c6.VTS),
        "ambients_K": [float(a) for a in ambients],
        "pdn": PDN_NAME,
        "arm": PDN_ARM,
        "g3": g3_meta,
        "inputs": {
            "leak_sha256": sha256_file(leak_path),
            "pdn_sha256": sha256_file(pdn_path),
            "c7c_ref_sha256": sha256_file(c7c_ref_path),
            "power_manifest_sha256": g3_meta["power_manifest_sha256"],
            "g3_files_sha256": g3_meta["files_sha256"],
            "g3_maps_sha256": g3_meta["maps_sha256"],
            "g3_receipts_sha256": g3_meta["receipts_sha256"],
        },
        "stacks": {},
        "cases": [],
        "reproduction": {
            "stack": repro_stack,
            "ref_sha256": sha256_file(c7c_ref_path),
            "tol_rel": REPRO_TOL_REL,
            "cases": [],
            "max_rel_diff": None,
            "ok": False,
        },
        "checks": {
            "d_1tile_thermal_rel": c6.check_d(et, runaway),
            "coupled_1tile": c7c.check_coupled_1tile(runaway.classify, et.LeakModel),
            "d4_and_direct": {},
        },
    }

    repro_cases = []
    for name in planned:
        st = all_stacks[name]
        wd = os.path.join(workdir, name)
        os.makedirs(wd, exist_ok=True)
        ypath = os.path.join(wd, "stack.yaml")
        Path(ypath).write_text(yaml.safe_dump(c7a.solver_safe(st), sort_keys=False), encoding="utf-8")
        stack = model.load(ypath)
        est = c6.one_d_k_per_w(st)
        res["stacks"][name] = {"one_d_k_per_w": est, "solvers": {}}
        for solver in solvers:
            try:
                if solver == "pact":
                    R = c6.operator(stack, grid, os.path.join(wd, "pact"), response)
                else:
                    R = c7c.build_ice_operator(stack, grid, os.path.join(wd, "ice"), run_3dice)
            except Exception as e:  # noqa: BLE001 (A16: one solver failure recorded, rest proceed)
                res["stacks"][name]["solvers"][solver] = {"error": f"{type(e).__name__}: {e}"}
                c6.write_json(res, target)
                continue
            mean_rise = float(R.sum(axis=1).mean() / n)
            info = {
                "mean_rise_k_per_w": mean_rise,
                "check_1d_rel": mean_rise / est - 1.0,
                "r_diag_max": float(R.diagonal().max()),
            }
            if solver == "pact":
                info["d4_sym_max_abs_k"] = c7c.d4_symmetry_error(R, grid)
            res["stacks"][name]["solvers"][solver] = info

            if name == repro_stack:
                repro_cases += repro_check_uniform(name, solver, R, leak, c7c_ref, grid, et, runaway,
                                                   ambients=ambients)

            dc_win = direct_window if (solver == "ice" and name in c7c.DIRECT_CHECK_STACKS) else None
            cases, direct_p = run_stack_solver_windows(
                name, solver, R, window_maps, leak, pdn, grid, et, runaway,
                ambients=ambients, direct_check_window=dc_win,
            )
            res["cases"] += cases

            if solver == "ice" and name in c7c.DIRECT_CHECK_STACKS:
                r_off, c_off = c7c.OFF_WEDGE_TILE
                p_off = np.zeros((grid, grid))
                p_off[r_off, c_off] = 1.0
                t_off = run_3dice(stack, {"die": p_off}, os.path.join(wd, "ice_direct_off"))["die"]
                off_err = float(np.abs((stack.ambient_K + R[:, r_off * grid + c_off].reshape(grid, grid)) - t_off).max())
                g3_err = None
                if direct_p is not None:
                    p_g3 = np.asarray(direct_p, dtype=float).reshape(grid, grid)
                    t_g3 = run_3dice(stack, {"die": p_g3}, os.path.join(wd, "ice_direct_g3"))["die"]
                    rise_r = (R @ p_g3.ravel()).reshape(grid, grid)
                    g3_err = float(np.abs(rise_r - (t_g3 - stack.ambient_K)).max())
                res["checks"]["d4_and_direct"][name] = {
                    "off_wedge_max_abs_k": off_err,
                    "g3_map_window": direct_window,
                    "g3_map_max_abs_k": g3_err,
                }
            print(name, solver, f"1d_rel={info['check_1d_rel']:+.4f}", f"cases={len(cases)}", flush=True)
            c6.write_json(res, target)

    diffs = [c["rel_diff"] for c in repro_cases if c.get("rel_diff") is not None]
    res["reproduction"]["cases"] = repro_cases
    res["reproduction"]["max_rel_diff"] = float(max(diffs)) if diffs else None
    expected_repro_n = len(solvers) * len(c6.VTS) * len(ambients)
    res["reproduction"]["ok"] = bool(
        len(repro_cases) == expected_repro_n and all(c["ok"] for c in repro_cases)
    )
    res["timing"] = {"wall_s": float(time.monotonic() - t0), **_memory_stats()}

    fails = failed_planned_solvers(res)
    if fails:
        res["complete"] = False
        res["failed_solvers"] = [{"stack": s, "solver": sv, "error": e} for s, sv, e in fails]
        c6.write_json(res, target)
        raise SystemExit(f"{len(fails)} planned solver(s) failed: {fails}")
    res["complete"] = True
    c6.write_json(res, target)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("run")
    p.add_argument("g3_dir", help="G3 power record directory containing power_manifest.json and results/")
    p.add_argument("leak", help="c6 leak.json")
    p.add_argument("pdn", help="c7c pdn_base.json")
    p.add_argument("c7c_ref", help="c7c_v3 c7c.json for uniform reproduction check")
    p.add_argument("workdir")
    p.add_argument("out_dir")
    p.add_argument("--grid", type=int, default=GRID)
    p.add_argument("--stacks", default="default", help="default | all | comma-separated stack names")
    p.add_argument("--solvers", default=",".join(SOLVERS), help="comma-separated subset of pact,ice")
    p.add_argument("--windows", default=None, help="comma-separated G3 window ids")
    p.add_argument("--include-default", action="store_true", help="append G3 vectorless 'default' unit")
    p.add_argument("--max-windows", type=int, default=None, help="limit to first N selected windows")
    a = ap.parse_args(argv)
    names = None if a.stacks == "all" else (DEFAULT_STACKS if a.stacks == "default" else a.stacks.split(","))
    svs = tuple(s for s in a.solvers.split(",") if s)
    wins = a.windows.split(",") if a.windows else None
    run_container(
        a.g3_dir, a.leak, a.pdn, a.c7c_ref, a.workdir, a.out_dir,
        grid=a.grid, stack_names=names, solvers=svs,
        windows=wins, include_default=a.include_default, max_windows=a.max_windows,
    )


if __name__ == "__main__":
    main()
