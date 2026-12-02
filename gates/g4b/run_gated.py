"""G4b gated runner: left-Perron margin sensitivity on G3 v4-tt-test windows (300 K gated, 358.15 K reported).

    python gates/g4b/run_gated.py OUT_DIR [--g3-dir ...] [--ops-dir ...] [--g92e ...] [unit ...]

Reuses public loaders/pins from gates/g4/dry_loop.py and public perturbation logic from gates/g4b/dry_perron.py.
Writes one atomic JSON per (unit, ambient) with full settings + solver file SHAs (including opentsense thermal solver
files and opentsense git HEAD) + maps_sha256 pins (A17, L42, L93), rewrites summary.json atomically after every
unit, and writes the positive end marker + manifest.json only when all expected units complete with finite outputs
(L67, L77, L94).
"""
import argparse
import hashlib
import importlib.util
import json
import math
import os
import platform
import sys
import time
from pathlib import Path

import numpy as np
from opentsense.thermal import runaway

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
DRY_LOOP_PATH = ROOT / "gates" / "g4" / "dry_loop.py"
DRY_PERRON_PATH = HERE / "dry_perron.py"
OPENTSENSE_SOLVER_RELPATHS = (
    "opentsense/__init__.py",
    "opentsense/thermal/__init__.py",
    "opentsense/thermal/electrothermal.py",
    "opentsense/thermal/runaway.py",
)


def load_unique_module(mod_name, path):
    """Load a gate module under a unique sys.modules name so sibling gates never shadow each other."""
    if mod_name in sys.modules:
        return sys.modules[mod_name]
    spec = importlib.util.spec_from_file_location(mod_name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[mod_name] = mod
    spec.loader.exec_module(mod)
    return mod


g4 = load_unique_module("g4b_dry_loop", DRY_LOOP_PATH)
dp = load_unique_module("g4b_dry_perron", DRY_PERRON_PATH)

DEFAULT_SOURCE = "v4-tt-test"
DEFAULT_G3_DIR = ROOT / "gates" / "g3" / "record" / "2026-11-23_power_v4"
DEFAULT_OPS_DIR = dp.OPS
DEFAULT_G92E = dp.G92E
MESH = dp.MESH
BASE_BRACKET_BOUNDS = (1e-2, 1e6)       # matches dry_perron.boundary(lo=1e-2, hi=1e6)
REBRACKET_FACTORS = (0.5, 1.5)          # matches dry_perron.rebracket(0.5*s*, 1.5*s*)
END_MARKER = "G4B_GATED_COMPLETE"
EXPECTED_SETS = ("z", "w", "leak", "hot", "slope", "zlow")
AMBIENTS = tuple(g4.AMBIENTS_K.keys())


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 16), b""):
            h.update(chunk)
    return h.hexdigest()


def opentsense_root():
    return Path(runaway.__file__).resolve().parents[2]


def opentsense_solver_sha256(pkg_root=None):
    """SHA-256 over sorted relative paths + NUL + bytes of the opentsense thermal solver source files."""
    base = opentsense_root() if pkg_root is None else Path(pkg_root)
    h = hashlib.sha256()
    for rel in sorted(OPENTSENSE_SOLVER_RELPATHS):
        p = base / rel
        if not p.is_file():
            raise FileNotFoundError(f"opentsense solver file missing: {p}")
        h.update(rel.encode("utf-8") + b"\x00" + p.read_bytes())
    return h.hexdigest()


def opentsense_git_head(pkg_root=None):
    """Read opentsense git HEAD from .git (or OPENTSENSE_GIT_HEAD env var when staged without .git)."""
    base = opentsense_root() if pkg_root is None else Path(pkg_root)
    git_dir = base / ".git"
    if git_dir.is_file():
        txt = git_dir.read_text(encoding="utf-8").strip()
        if txt.startswith("gitdir:"):
            gd = Path(txt.split(":", 1)[1].strip())
            git_dir = gd if gd.is_absolute() else (base / gd).resolve()
    head_file = git_dir / "HEAD"
    if head_file.is_file():
        head_txt = head_file.read_text(encoding="utf-8").strip()
        if head_txt.startswith("ref: "):
            ref = head_txt[5:].strip()
            ref_path = git_dir / ref
            if ref_path.is_file():
                return ref_path.read_text(encoding="utf-8").strip()
            packed = git_dir / "packed-refs"
            if packed.is_file():
                for line in packed.read_text(encoding="utf-8").splitlines():
                    if not line.startswith("#") and line.endswith(" " + ref):
                        return line.split()[0]
        elif head_txt:
            return head_txt
    return os.environ.get("OPENTSENSE_GIT_HEAD") or None


def write_json_lf(path, obj):
    """Write strict UTF-8 LF JSON atomically (L9, L31, L42, L51)."""
    path = Path(path)
    tmp = path.with_name(path.name + ".tmp")
    text = json.dumps(obj, indent=1, allow_nan=False) + "\n"
    with open(tmp, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)
    os.replace(tmp, path)


def unit_filename(unit_id, ambient):
    return f"{unit_id.replace('/', '_')}_{ambient}.json"


def all_numbers_finite(obj):
    if isinstance(obj, bool) or obj is None or isinstance(obj, str):
        return True
    if isinstance(obj, (int, float)):
        return math.isfinite(obj)
    if isinstance(obj, list):
        return all(all_numbers_finite(v) for v in obj)
    if isinstance(obj, dict):
        return all(all_numbers_finite(v) for v in obj.values())
    return False


_UNSET = object()


def build_settings(
    source,
    manifest_sha,
    stack_sha,
    r_sha,
    g92e_sha,
    *,
    k=None,
    scale=None,
    power_frac=None,
    rtol=None,
    max_it=None,
    t_cap=None,
    base_bracket_bounds=BASE_BRACKET_BOUNDS,
    rebracket_factors=REBRACKET_FACTORS,
    dry_perron_sha=None,
    dry_loop_sha=None,
    opentsense_sha=None,
    opentsense_head=_UNSET,
    mesh=MESH,
):
    return {
        "source": source,
        "mesh": mesh,
        "power_manifest_sha256": manifest_sha,
        "stack_sha256": stack_sha,
        "R_sha256": r_sha,
        "g92e_result_sha256": g92e_sha,
        "dry_perron_sha256": sha256_file(DRY_PERRON_PATH) if dry_perron_sha is None else dry_perron_sha,
        "dry_loop_sha256": sha256_file(DRY_LOOP_PATH) if dry_loop_sha is None else dry_loop_sha,
        "opentsense_solver_sha256": opentsense_solver_sha256() if opentsense_sha is None else opentsense_sha,
        "opentsense_git_head": opentsense_git_head() if opentsense_head is _UNSET else opentsense_head,
        "K": int(dp.K if k is None else k),
        "scale": float(dp.SCALE if scale is None else scale),
        "power_frac": float(dp.POWER_FRAC if power_frac is None else power_frac),
        "rtol": float(dp.RTOL if rtol is None else rtol),
        "max_it": int(dp.MAX_IT if max_it is None else max_it),
        "t_cap": float(dp.T_CAP if t_cap is None else t_cap),
        "base_bracket_bounds": [float(base_bracket_bounds[0]), float(base_bracket_bounds[1])],
        "rebracket_factors": [float(rebracket_factors[0]), float(rebracket_factors[1])],
    }


def _validate_cached_unit(rec, path, expected_unit, expected_amb, expected_maps_sha, expected_settings):
    if not isinstance(rec, dict):
        raise TypeError(f"{path.name}: cached unit is not a JSON object")
    if rec.get("unit") != expected_unit or rec.get("ambient") != expected_amb:
        raise ValueError(f"{path.name}: cached identity ({rec.get('unit')!r}, {rec.get('ambient')!r}) mismatch")
    if rec.get("settings") != expected_settings or rec.get("maps_sha256") != expected_maps_sha:
        raise ValueError(f"{path.name}: made with other settings or maps; use a new OUT_DIR (A14/L93)")
    if not all_numbers_finite(rec):
        raise ValueError(f"{path.name}: cached unit contains non-finite numbers (L94)")


def _check_request(source, source_units, units, ambients, ambients_k):
    """Return the requested (units, ambients), refusing anything outside the pinned source and ambient table."""
    req_units = source_units if units is None else tuple(units)
    bad_units = [u for u in req_units if u not in source_units]
    if bad_units:
        raise ValueError(f"units not in {source}: {bad_units}")
    if not req_units:
        raise ValueError("empty unit list")
    req_ambs = tuple(ambients)
    bad_ambs = [a for a in req_ambs if a not in ambients_k]
    if bad_ambs:
        raise ValueError(f"unknown ambients: {bad_ambs}")
    return req_units, req_ambs


def _solver_settings(k, scale, power_frac, rtol, max_it, t_cap):
    """Effective solver settings; dp.unit reads dry_perron module globals, so explicit values must match them (L93)."""
    eff = (
        int(dp.K if k is None else k),
        float(dp.SCALE if scale is None else scale),
        float(dp.POWER_FRAC if power_frac is None else power_frac),
        float(dp.RTOL if rtol is None else rtol),
        int(dp.MAX_IT if max_it is None else max_it),
        float(dp.T_CAP if t_cap is None else t_cap),
    )
    if eff != (int(dp.K), float(dp.SCALE), float(dp.POWER_FRAC), float(dp.RTOL), int(dp.MAX_IT), float(dp.T_CAP)):
        raise ValueError("solver settings differ from dry_perron module globals (L93)")
    return eff


def _write_manifest(out, settings, summary, req_units, req_ambs):
    """Write manifest.json for recorder/auditor provenance (L77)."""
    manifest = {
        "gate": "G4b",
        "protocol": "gates/g4b/registration.md",
        "runner_sha256": sha256_file(Path(__file__)),
        "dry_perron_sha256": settings["dry_perron_sha256"],
        "dry_loop_sha256": settings["dry_loop_sha256"],
        "opentsense_solver_sha256": settings["opentsense_solver_sha256"],
        "opentsense_git_head": settings["opentsense_git_head"],
        "runtime": {
            "python": platform.python_version(),
            "numpy": np.__version__,
            "container_image_env": os.environ.get("OPEN3D_IMAGE") or None,
            "expected_image": g4.IMAGE,
        },
        "settings": settings,
        "requested_units": list(req_units),
        "requested_ambients": list(req_ambs),
        "complete": summary["complete"],
        "end_marker": summary["end_marker"],
        "summary_sha256": sha256_file(out / "summary.json"),
    }
    write_json_lf(out / "manifest.json", manifest)


def run(
    out_dir,
    *,
    units=None,
    source=DEFAULT_SOURCE,
    g3_dir=DEFAULT_G3_DIR,
    ops_dir=DEFAULT_OPS_DIR,
    g92e_path=DEFAULT_G92E,
    ambients=AMBIENTS,
    unit_fn=None,
    operator_loader=g4.load_verified_operator,
    power_loader=g4.load_g3_unit_power,
    curve_loader=g4.load_g92e_rvt_curve,
    power_sources=g4.G3_POWER_SOURCES,
    operator_pins=g4.G4_DRY_V1_OPERATOR_PINS,
    expected_g92e_sha=g4.G92E_ASAP7_RESULT_SHA,
    ambients_k=g4.AMBIENTS_K,
    k=None,
    scale=None,
    power_frac=None,
    rtol=None,
    max_it=None,
    t_cap=None,
    dry_perron_sha=None,
    dry_loop_sha=None,
    opentsense_sha=None,
    opentsense_head=_UNSET,
):
    """Run G4b gated units with pinned input/solver authentication, atomic resume, and end marker."""
    if source not in power_sources:
        raise ValueError(f"unknown power source {source!r}; allowed: {sorted(power_sources)}")
    manifest_sha, leakage_corner, power_label, source_units = power_sources[source]
    source_units = tuple(source_units)
    req_units, req_ambs = _check_request(source, source_units, units, ambients, ambients_k)
    eff_k, eff_scale, eff_power_frac, eff_rtol, eff_max_it, eff_t_cap = _solver_settings(
        k, scale, power_frac, rtol, max_it, t_cap
    )

    solve_unit = dp.unit if unit_fn is None else unit_fn
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)

    # Pre-flight authentication of every shared input before spending any compute (A2, L83, L85).
    pins = operator_pins[MESH]
    r_mat, _, op_rec = operator_loader(
        Path(ops_dir), MESH, expected_stack_sha=pins["stack_sha256"], expected_r_sha=pins["R_sha256"]
    )
    r_op = runaway.operator(r_mat)
    r_min = float(r_op.min())
    if not math.isfinite(r_min) or r_min < 0.0:
        raise ValueError(f"operator has invalid/negative entries: R.min() = {r_min!r}")

    curve, _, g92e_sha = curve_loader(Path(g92e_path), expected_sha=expected_g92e_sha)
    if not (np.all(np.isfinite(curve) & (curve > 0)) and np.all(np.diff(curve) >= 0)):
        raise ValueError("G92e leakage curve is not positive non-decreasing")

    settings = build_settings(
        source,
        manifest_sha,
        op_rec["stack_sha256"],
        op_rec["R_sha256"],
        g92e_sha,
        k=eff_k,
        scale=eff_scale,
        power_frac=eff_power_frac,
        rtol=eff_rtol,
        max_it=eff_max_it,
        t_cap=eff_t_cap,
        dry_perron_sha=dry_perron_sha,
        dry_loop_sha=dry_loop_sha,
        opentsense_sha=opentsense_sha,
        opentsense_head=opentsense_head,
        mesh=MESH,
    )
    expected_keys = [f"{u}|{a}" for u in source_units for a in ambients_k]

    summary = {
        "gate": "G4b",
        "protocol": "gates/g4b/registration.md",
        "power_label": power_label,
        "leakage_corner": leakage_corner,
        **settings,
        "tie": 2.0 * eff_rtol,
        "R_min": r_min,
        "expected_units": list(source_units),
        "expected_ambients": list(ambients_k),
        "expected_keys": expected_keys,
        "units": {},
        "complete": False,
        "end_marker": None,
    }

    for u in req_units:
        dyn, anchor, meta = power_loader(Path(g3_dir), u, expected_manifest_sha=manifest_sha)
        maps_sha = meta["maps_sha256"]
        for amb in req_ambs:
            t_amb = float(ambients_k[amb])
            fpath = out / unit_filename(u, amb)
            if not fpath.exists():
                t0 = time.perf_counter()
                r = solve_unit(r_op, dyn, anchor, curve, t_amb)
                r = dict(r)
                r.update(
                    unit=u,
                    ambient=amb,
                    maps_sha256=maps_sha,
                    settings=settings,
                    wall_s=round(time.perf_counter() - t0, 1),
                )
                if not all_numbers_finite(r):
                    raise ValueError(f"{u}|{amb}: computed unit contains non-finite numbers (L94)")
                write_json_lf(fpath, r)
                print(
                    u, amb, f"{r['wall_s']} s",
                    {name: round(val["power"]["drop"], 5) for name, val in r["sets"].items()},
                    flush=True,
                )
            rec = json.loads(fpath.read_text(encoding="utf-8"))
            _validate_cached_unit(rec, fpath, u, amb, maps_sha, settings)
            summary["units"][f"{u}|{amb}"] = rec
            # Rewrite summary atomically after every unit so interrupted runs retain finished units (A17).
            write_json_lf(out / "summary.json", summary)

    # Positive completeness check computed from verified units (A17, L67, L94).
    all_present = sorted(summary["units"]) == sorted(expected_keys)
    all_finite = all_present and all(all_numbers_finite(summary["units"][key]) for key in expected_keys)
    summary["complete"] = bool(all_present and all_finite)
    summary["end_marker"] = END_MARKER if summary["complete"] else None
    write_json_lf(out / "summary.json", summary)

    _write_manifest(out, settings, summary, req_units, req_ambs)
    print("wrote", out / "summary.json", f"complete={summary['complete']}", flush=True)
    return summary


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("out_dir", type=Path, help="fresh output directory for the G4b run (A14)")
    ap.add_argument("units", nargs="*", help="optional subset of unit IDs (default: all units in --source)")
    ap.add_argument("--source", default=DEFAULT_SOURCE, help=f"G3 power source key (default: {DEFAULT_SOURCE})")
    ap.add_argument("--g3-dir", type=Path, default=DEFAULT_G3_DIR, help="G3 power record directory")
    ap.add_argument("--ops-dir", type=Path, default=DEFAULT_OPS_DIR, help="G4 verified operators directory")
    ap.add_argument("--g92e", type=Path, default=DEFAULT_G92E, help="G92e ASAP7 result.json path")
    args = ap.parse_args(argv)
    run(
        args.out_dir,
        units=args.units or None,
        source=args.source,
        g3_dir=args.g3_dir,
        ops_dir=args.ops_dir,
        g92e_path=args.g92e,
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
