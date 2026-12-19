"""C7f (dry, no bars): G6 uneven top-cooling factor map on C7's backside/frontside stacks.

    python -B c7f.py factor <h_eff.npy> <out_dir> [--grid 16]
    python -B c7f.py run <g3_dir> <leak> <pdn> <c7c_ref> <workdir> <out_dir> ARM=CONFIG [ARM=CONFIG ...] [options]

Imports dry/c6/c6.py, dry/c7/c7c.py, dry/c7/c7d.py, and gates/c7/run_c7.py unchanged.
When any top-HTC factor env var (PACT_TOP_HTC_FACTOR, TDICE_TOP_HTC_FACTOR, HOTSPOT_SINK_HTC_FACTOR) is set,
3D-ICE's thermal operator R is built with all grid*grid unit solves (no D4 symmetry); PACT's c6.operator already
solves all grid*grid basis patterns from its captured conductance matrix without D4 symmetry.
"""
import argparse
import json
import os
import shutil
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
_ROOT = next((p for p in HERE.parents if (p / "gates" / "c7").is_dir() and (p / "dry" / "c6").is_dir()), None)
if _ROOT is not None:
    for _cand in (HERE, _ROOT / "dry" / "c7", _ROOT / "dry" / "c6", _ROOT / "dry" / "c4", _ROOT / "gates" / "c7", _ROOT / "gates" / "g4c"):
        if _cand.is_dir() and str(_cand) not in sys.path:
            sys.path.insert(0, str(_cand))
elif str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import c6
import c7c
import c7d
import run_c7

VARS = ("PACT_TOP_HTC_FACTOR", "TDICE_TOP_HTC_FACTOR", "HOTSPOT_SINK_HTC_FACTOR")
_ORIG_ICE_OP = c7c.build_ice_operator


def has_factor_env(env=None):
    """True if any solver top-HTC factor environment variable is set and non-empty."""
    e = os.environ if env is None else env
    return any(bool(e.get(v)) for v in VARS)


def _overlap_1d(n_dst, n_src):
    """(n_dst, n_src) area-conservative overlap weights mapping [0, 1] from n_src to n_dst uniform bins."""
    d_lo = np.arange(n_dst, dtype=np.float64)[:, None] / n_dst
    d_hi = (np.arange(n_dst, dtype=np.float64) + 1.0)[:, None] / n_dst
    s_lo = np.arange(n_src, dtype=np.float64)[None, :] / n_src
    s_hi = (np.arange(n_src, dtype=np.float64) + 1.0)[None, :] / n_src
    return np.clip(np.minimum(d_hi, s_hi) - np.maximum(d_lo, s_lo), 0.0, None) * n_dst


def resample_factor(h_map, grid_shape):
    """Normalise a 2D positive finite h_eff map to mean 1 and conservatively resample to (ny, nx).

    Preserves mean 1 (total conductance), positivity, and OpenTSense orientation (row 0 = lower y edge,
    col 0 = upstream/left x edge; flow along +x). Identity when grid_shape == h_map.shape.
    """
    arr = np.asarray(h_map, dtype=np.float64)
    if arr.ndim != 2 or arr.shape[0] == 0 or arr.shape[1] == 0:
        raise ValueError(f"expected non-empty 2D h_eff map, got shape {arr.shape}")
    if not np.all(np.isfinite(arr) & (arr > 0)):
        raise ValueError("h_eff map must contain only positive finite values")
    ny, nx = (int(grid_shape[0]), int(grid_shape[1]))
    if ny <= 0 or nx <= 0:
        raise ValueError(f"invalid target grid_shape {grid_shape!r}")
    factor = arr / float(arr.mean())
    hy, hx = factor.shape
    if (ny, nx) == (hy, hx):
        return factor.copy()
    return _overlap_1d(ny, hy) @ factor @ _overlap_1d(nx, hx).T


def load_g6_factor(h_eff_path, grid_shape, *, check_post=True):
    """Load G6 h_eff .npy, verify sibling post.json ok=True (if check_post), and resample to mean-1 factor."""
    p = Path(h_eff_path)
    if check_post:
        post_path = p.resolve().parent / "post.json"
        if not post_path.is_file():
            raise ValueError(f"refusing to load {p}: missing {post_path}")
        doc = json.loads(post_path.read_text(encoding="utf-8"))
        if not isinstance(doc, dict) or doc.get("ok") is not True:
            raise ValueError(f"refusing to load {p}: {post_path} has ok={doc.get('ok') if isinstance(doc, dict) else None!r}")
    return resample_factor(np.load(p, allow_pickle=False), grid_shape)


def write_factor_txt(arr, path):
    """Write a 2D factor array in OpenTSense (ny, nx) order (row 0 = lower edge) with LF newlines."""
    lines = [" ".join(f"{float(x):.17g}" for x in row) for row in np.asarray(arr, dtype=np.float64)]
    Path(path).write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")


def write_factor_files(h_eff_path, out_dir, *, grid=run_c7.GRID, check_post=True):
    """Write factor_unit.txt and factor_g6.txt (both shape (grid, grid), mean 1) into out_dir."""
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    unit = np.ones((grid, grid), dtype=np.float64)
    g6 = load_g6_factor(h_eff_path, (grid, grid), check_post=check_post)
    p_unit, p_g6 = out / "factor_unit.txt", out / "factor_g6.txt"
    write_factor_txt(unit, p_unit)
    write_factor_txt(g6, p_g6)
    return p_unit, p_g6, g6


def build_ice_operator_full(stack, grid, workdir, run_3dice):
    """Full (n, n) linear rise operator R from 3D-ICE without D4 symmetry (n = grid*grid unit solves)."""
    n = grid * grid
    R = np.empty((n, n), dtype=float)
    for k in range(n):
        r0, c0 = divmod(k, grid)
        P = np.zeros((grid, grid), dtype=float)
        P[r0, c0] = 1.0
        wd = os.path.join(workdir, f"ice_f{k:03d}_{r0}_{c0}")
        os.makedirs(wd, exist_ok=True)
        T = run_3dice(stack, {"die": P}, wd)["die"]
        if not np.isfinite(T).all() or T.max() <= stack.ambient_K:
            raise RuntimeError(f"3D-ICE basis ({r0}, {c0}): non-finite or non-positive rise")
        R[:, k] = (T - stack.ambient_K).ravel()
        shutil.rmtree(wd, ignore_errors=True)
    return R


def ice_operator(stack, grid, workdir, run_3dice, *, d4_fn=_ORIG_ICE_OP):
    """Use full n-solve 3D-ICE operator when a factor env var is set, else c7c's D4-symmetric operator."""
    if has_factor_env():
        return build_ice_operator_full(stack, grid, workdir, run_3dice)
    return d4_fn(stack, grid, workdir, run_3dice)


def parse_arm_spec(spec):
    """Parse `ARM=PATTERN@DENSITY` into (arm_name, pattern, density)."""
    arm, sep, cfg = spec.partition("=")
    if not sep or not arm or "/" in arm or "\\" in arm or arm in (".", ".."):
        raise ValueError(f"bad arm spec {spec!r}: want ARM=PATTERN@DENSITY")
    pattern, density = c7d.parse_config(cfg)
    return arm, pattern, density


def _direct_and_orientation_check(stack_objs, r_cache, grid, workdir, solvers):
    """Verify PACT's captured operator against direct run_pact and compare PACT vs 3D-ICE rise maps."""
    from opentsense.thermal.run import run_pact

    check_stacks = [s for s in c7c.DIRECT_CHECK_STACKS if s in stack_objs] or list(stack_objs)[:1]
    n = grid * grid
    r_off, c_off = c7c.OFF_WEDGE_TILE if max(c7c.OFF_WEDGE_TILE) < grid else (grid - 1, 0)
    p_off = np.zeros((grid, grid), dtype=float)
    p_off[r_off, c_off] = 1.0
    u_1w = np.full(n, 1.0 / n, dtype=float)
    out = {"factor_env": {v: os.environ.get(v) for v in VARS if os.environ.get(v)}, "stacks": {}}
    for name in check_stacks:
        st = stack_objs[name]
        entry = {}
        r_pact = r_cache.get(("pact", name, grid))
        r_ice = r_cache.get(("ice", name, grid))
        if "pact" in solvers and r_pact is not None:
            wd = os.path.join(workdir, f"c7f_pact_direct_{name}")
            t_off = run_pact(st, {"die": p_off}, wd)["die"]
            shutil.rmtree(wd, ignore_errors=True)
            pred = st.ambient_K + r_pact[:, r_off * grid + c_off].reshape(grid, grid)
            entry["pact_off_wedge_max_abs_k"] = float(np.abs(pred - t_off).max())
        if r_pact is not None and r_ice is not None:
            tp = (r_pact @ u_1w).reshape(grid, grid)
            ti = (r_ice @ u_1w).reshape(grid, grid)
            entry["uniform_1w_pact_vs_ice_max_abs_k"] = float(np.abs(tp - ti).max())
            entry["uniform_1w_pact_mean_rise_k"] = float(tp.mean())
            entry["uniform_1w_ice_mean_rise_k"] = float(ti.mean())
            entry["uniform_1w_pact_vs_ice_corr"] = (
                float(np.corrcoef(tp.ravel(), ti.ravel())[0, 1]) if tp.std() > 0 < ti.std() else None
            )
            # Flow along +x (col 0 = upstream, col -1 = downstream): report left/right half mean rises
            hx = grid // 2
            entry["uniform_1w_pact_left_minus_right_k"] = float(tp[:, :hx].mean() - tp[:, hx:].mean())
            entry["uniform_1w_ice_left_minus_right_k"] = float(ti[:, :hx].mean() - ti[:, hx:].mean())
        out["stacks"][name] = entry
    return out


def run_arms(args):
    """Run one or more ARM=PATTERN@DENSITY specs sharing cached operators under the current factor env."""
    parsed = [parse_arm_spec(s) for s in args.arms]
    names = (
        None if args.stacks == "all"
        else (run_c7.DEFAULT_STACKS if args.stacks == "default" else tuple(args.stacks.split(",")))
    )
    solvers = tuple(s for s in args.solvers.split(",") if s)
    windows = args.windows.split(",") if args.windows else None
    ambients = tuple(float(x) for x in args.ambients.split(",")) if args.ambients else run_c7.AMBIENTS_K
    vts = tuple(args.vts.split(",")) if args.vts else None
    if vts is not None:
        bad_vt = [v for v in vts if v not in c6.VTS]
        if bad_vt or len(set(vts)) != len(vts):
            raise ValueError(f"invalid --vts {args.vts!r}: choose unique values from {c6.VTS}")

    orig_pact = c6.operator
    orig_ice = run_c7.c7c.build_ice_operator
    orig_map = run_c7.g3_dynamic_map_to_tiles
    orig_vts = c6.VTS

    r_cache = {}
    stack_objs = {}

    def cached_op(solver_name, fn):
        def wrapped(stack, grid, *rest):
            stack_objs[stack.name] = stack
            key = (solver_name, stack.name, grid)
            if key not in r_cache:
                r_cache[key] = fn(stack, grid, *rest)
            return r_cache[key].copy()
        return wrapped

    c6.operator = cached_op("pact", orig_pact)
    run_c7.c7c.build_ice_operator = cached_op("ice", lambda st, g, wd, fn: ice_operator(st, g, wd, fn, d4_fn=orig_ice))
    if vts is not None:
        c6.VTS = vts
    try:
        for arm, pattern, density in parsed:
            run_c7.g3_dynamic_map_to_tiles = c7d.make_converter(pattern, density)
            arm_out = os.path.join(args.out_dir, arm)
            print(f"c7f: {arm} ({pattern}@{density}, factor_env={has_factor_env()}) -> {arm_out}", flush=True)
            run_c7.run_container(
                args.g3_dir, args.leak, args.pdn, args.c7c_ref, args.workdir, arm_out,
                grid=args.grid, stack_names=names, solvers=solvers,
                windows=windows, include_default=args.include_default, max_windows=args.max_windows,
                ambients=ambients,
            )
            if has_factor_env():
                chk = _direct_and_orientation_check(stack_objs, r_cache, args.grid, args.workdir, solvers)
                c6.write_json(chk, os.path.join(arm_out, "c7f_check.json"))
    finally:
        c6.operator = orig_pact
        run_c7.c7c.build_ice_operator = orig_ice
        run_c7.g3_dynamic_map_to_tiles = orig_map
        c6.VTS = orig_vts


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)

    pf = sub.add_parser("factor", help="Generate factor_unit.txt and factor_g6.txt from G6 h_eff_n16.npy")
    pf.add_argument("h_eff_npy")
    pf.add_argument("out_dir")
    pf.add_argument("--grid", type=int, default=run_c7.GRID)
    pf.add_argument("--no-post-check", action="store_true", help="Skip sibling post.json ok=True check")

    pr = sub.add_parser("run", help="Run C7f arm(s) inside the v6 solver image")
    pr.add_argument("g3_dir")
    pr.add_argument("leak")
    pr.add_argument("pdn")
    pr.add_argument("c7c_ref")
    pr.add_argument("workdir")
    pr.add_argument("out_dir")
    pr.add_argument("arms", nargs="+", metavar="ARM=CONFIG")
    pr.add_argument("--grid", type=int, default=run_c7.GRID)
    pr.add_argument("--stacks", default="default")
    pr.add_argument("--solvers", default=",".join(run_c7.SOLVERS))
    pr.add_argument("--windows", default=None)
    pr.add_argument("--include-default", action="store_true")
    pr.add_argument("--max-windows", type=int, default=None)
    pr.add_argument("--vts", default=None, help="comma-separated subset of svt,lvt,ulvt (for smoke tests)")
    pr.add_argument("--ambients", default=None, help="comma-separated ambient_K values (for smoke tests)")

    a = ap.parse_args(argv)
    if a.cmd == "factor":
        p_u, p_g, g6 = write_factor_files(a.h_eff_npy, a.out_dir, grid=a.grid, check_post=not a.no_post_check)
        print(json.dumps({
            "unit": str(p_u), "g6": str(p_g), "shape": list(g6.shape),
            "mean": float(g6.mean()), "min": float(g6.min()), "max": float(g6.max()),
            "max_over_min": float(g6.max() / g6.min()),
        }, indent=1))
    else:
        run_arms(a)


if __name__ == "__main__":
    main()
