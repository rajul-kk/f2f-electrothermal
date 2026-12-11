"""`f2fet margin` command: fixed point and certified runaway margins per ambient.

Reuses gates/g4/dry_loop.py (compute_mesh_margins, two_tier_margins,
load_g92e_rvt_curve, cgroup_peak_bytes) and opentsense.thermal.{runaway,electrothermal}.
"""

from __future__ import annotations

import json
import math
import time
from pathlib import Path

import numpy as np
from opentsense.thermal import runaway

from . import (
    check_sha256_format,
    load_g4,
    read_sha256_sidecar,
    verify_optional_sha,
    write_sha256_sidecar,
)
from .operator import load_r


def parse_ambients(spec: str | dict[str, float]) -> dict[str, float]:
    """Parse 'nominal=300.0,hot=358.15' or '300,358.15' into {name: T_amb_K}."""
    if isinstance(spec, dict):
        items = list(spec.items())
    else:
        raw = [part.strip() for part in str(spec).split(",") if part.strip()]
        if not raw:
            raise ValueError("ambients must specify at least one ambient temperature")
        items = []
        for part in raw:
            if "=" in part:
                name, val = part.split("=", 1)
                name = name.strip()
                if not name:
                    raise ValueError(f"empty ambient name in {part!r}")
                items.append((name, float(val.strip())))
            else:
                v = float(part)
                items.append((f"{v:g}K", v))
    out: dict[str, float] = {}
    for name, val in items:
        if name in out:
            raise ValueError(f"duplicate ambient name {name!r}")
        if isinstance(val, bool) or not isinstance(val, (int, float)) or not math.isfinite(val) or val <= 0:
            raise ValueError(f"ambient {name!r} temperature must be finite and > 0 K, got {val!r}")
        out[name] = float(val)
    if not out:
        raise ValueError("ambients must not be empty")
    return out


def load_operator_verified(
    operator_path: Path,
    *,
    expected_operator_sha: str | None = None,
    expected_stack_sha: str | None = None,
) -> tuple[np.ndarray, int, dict]:
    """Load and hash-verify an operator directory (R.npz + receipt.json) or R.npz file."""
    p = Path(operator_path)
    if p.is_dir():
        r_path = p / "R.npz"
        receipt_path = p / "receipt.json"
    else:
        r_path = p
        receipt_path = p.with_name("receipt.json")
    if not r_path.is_file():
        raise ValueError(f"missing operator file: {r_path}")

    rec = None
    sidecar = r_path.with_name(r_path.name + ".sha256")
    if receipt_path.is_file():
        rec = json.loads(receipt_path.read_bytes())
        if rec.get("ok") is not True or rec.get("status") != "ok" or rec.get("positivity_ok") is not True:
            raise ValueError(f"operator receipt {receipt_path}: missing, failed, or non-positive")
        rec_r_sha = check_sha256_format(rec.get("R_sha256"), "receipt R_sha256")
        if expected_operator_sha is not None and check_sha256_format(expected_operator_sha, "operator_sha") != rec_r_sha:
            raise ValueError(f"operator R_sha256 mismatch: receipt has {rec_r_sha}, expected {expected_operator_sha}")
        if expected_stack_sha is not None:
            check_sha256_format(expected_stack_sha, "stack_sha")
            if rec.get("stack_sha256") != expected_stack_sha:
                raise ValueError(
                    f"operator stack_sha256 mismatch: receipt has {rec.get('stack_sha256')}, expected {expected_stack_sha}"
                )
        r_sha = rec_r_sha
    else:
        if expected_stack_sha is not None:
            raise ValueError("cannot verify --stack-sha without operator receipt.json")
        if expected_operator_sha is not None:
            r_sha = check_sha256_format(expected_operator_sha, "operator_sha")
        elif sidecar.is_file():
            r_sha = read_sha256_sidecar(sidecar)
        else:
            raise ValueError(
                f"unauthenticated operator {r_path}: provide receipt.json, R.npz.sha256, or --operator-sha"
            )

    r_mat, die_n = load_r(r_path, r_sha)

    meta = {
        "R_sha256": r_sha,
        "stack_sha256": None if rec is None else rec.get("stack_sha256"),
        "solver": None if rec is None else rec.get("solver"),
        "positivity_ok": True if rec is None else bool(rec.get("positivity_ok")),
    }
    return r_mat, die_n, meta


def load_power_verified(power_path: Path, *, expected_power_sha: str | None = None) -> tuple[np.ndarray, np.ndarray, int, dict]:
    """Load and hash-verify a `f2fet power` output directory (power.npz + power_meta.json) or power.npz file."""
    g4 = load_g4()
    p = Path(power_path)
    if p.is_dir():
        npz_path = p / "power.npz"
        meta_path = p / "power_meta.json"
    else:
        npz_path = p
        meta_path = p.with_name("power_meta.json")
    if not npz_path.is_file():
        raise ValueError(f"missing power file: {npz_path}")

    pmeta = None
    sidecar = npz_path.with_name(npz_path.name + ".sha256")
    if meta_path.is_file():
        pmeta = json.loads(meta_path.read_bytes())
        meta_sha = check_sha256_format(pmeta.get("power_sha256"), "power_meta power_sha256")
        g4.verify_file(npz_path, meta_sha)
        if sidecar.is_file() and read_sha256_sidecar(sidecar) != meta_sha:
            raise ValueError(f"{sidecar} disagrees with power_meta power_sha256 {meta_sha}")
        if expected_power_sha is not None and check_sha256_format(expected_power_sha, "power_sha") != meta_sha:
            raise ValueError(f"power_sha256 mismatch: power_meta has {meta_sha}, expected {expected_power_sha}")
        power_sha = meta_sha
    else:
        if expected_power_sha is not None:
            power_sha = verify_optional_sha(npz_path, expected_power_sha, label="power_sha")
        elif sidecar.is_file():
            power_sha = g4.verify_file(npz_path, read_sha256_sidecar(sidecar))
        else:
            raise ValueError(
                f"unauthenticated power file {npz_path}: provide power_meta.json, power.npz.sha256, or --power-sha"
            )

    with np.load(npz_path, allow_pickle=False) as data:
        required = ("bottom_dyn_W", "upper_dyn_W", "bottom_leak_W", "upper_leak_W")
        missing = [k for k in required if k not in data.files]
        if missing:
            raise ValueError(f"power file {npz_path} missing required arrays {missing}")
        b_dyn = np.asarray(data["bottom_dyn_W"], dtype=np.float64)
        u_dyn = np.asarray(data["upper_dyn_W"], dtype=np.float64)
        b_lk = np.asarray(data["bottom_leak_W"], dtype=np.float64)
        u_lk = np.asarray(data["upper_leak_W"], dtype=np.float64)

    if b_dyn.ndim != 2 or b_dyn.shape[0] != b_dyn.shape[1]:
        raise ValueError(f"power arrays must be square 2D, got {b_dyn.shape}")
    n = b_dyn.shape[0]
    for arr, name in ((b_dyn, "bottom_dyn_W"), (u_dyn, "upper_dyn_W"), (b_lk, "bottom_leak_W"), (u_lk, "upper_leak_W")):
        if arr.shape != (n, n) or not np.isfinite(arr).all() or np.any(arr < 0):
            raise ValueError(f"{name}: expected finite nonnegative ({n}, {n}) array")

    dyn = np.concatenate([b_dyn.ravel(), u_dyn.ravel()])
    leak_anchor = np.concatenate([b_lk.ravel(), u_lk.ravel()])
    info = {
        "power_sha256": power_sha,
        "mode": None if pmeta is None else pmeta.get("mode"),
        "unit_id": None if pmeta is None else pmeta.get("unit_id"),
        "power_manifest_sha256": None if pmeta is None else pmeta.get("power_manifest_sha256"),
        "maps_sha256": None if pmeta is None else pmeta.get("maps_sha256"),
    }
    return dyn, leak_anchor, n, info


def load_leak_curve(
    curve_path: Path,
    *,
    expected_sha: str | None = None,
) -> tuple[np.ndarray, np.ndarray, str]:
    """Load a verified relative leakage curve: G92e result.json or custom {temps_C, rel_curve} JSON."""
    g4 = load_g4()
    curve_path = Path(curve_path)
    if not curve_path.is_file():
        raise ValueError(f"missing leakage curve file: {curve_path}")
    doc = json.loads(curve_path.read_bytes())
    if isinstance(doc, dict) and "b" in doc:
        exp = g4.G92E_ASAP7_RESULT_SHA if expected_sha is None else check_sha256_format(expected_sha, "leak_curve_sha")
        rel_curve, _, sha = g4.load_g92e_rvt_curve(curve_path, expected_sha=exp)
        return np.asarray(g4.TEMPS_C, dtype=np.float64), np.asarray(rel_curve, dtype=np.float64), sha

    sha = verify_optional_sha(curve_path, expected_sha, label="leak_curve_sha")
    if not isinstance(doc, dict) or "temps_C" not in doc or "rel_curve" not in doc:
        raise ValueError(f"{curve_path}: expected G92e result.json or JSON with 'temps_C' and 'rel_curve'")
    temps = np.asarray(doc["temps_C"], dtype=np.float64)
    rel = np.asarray(doc["rel_curve"], dtype=np.float64)
    if (
        temps.ndim != 1
        or rel.shape != temps.shape
        or len(temps) < 2
        or not (np.isfinite(temps).all() and np.isfinite(rel).all())
        or np.any(np.diff(temps) <= 0)
        or np.any(rel <= 0)
        or np.any(np.diff(rel) < 0)
    ):
        raise ValueError(f"{curve_path}: invalid temps_C / rel_curve values")
    return temps, rel, sha


def run_margin(
    operator_path: Path,
    power_path: Path,
    leak_curve_path: Path,
    out_dir: Path,
    *,
    ambients: str | dict[str, float] | None = None,
    rtol: float = 1e-4,
    expected_operator_sha: str | None = None,
    expected_stack_sha: str | None = None,
    expected_power_sha: str | None = None,
    expected_leak_curve_sha: str | None = None,
    memory_peak=None,
) -> dict:
    """Compute fixed points and certified runaway margins per ambient via dry_loop.compute_mesh_margins."""
    g4 = load_g4()
    if isinstance(rtol, bool) or not isinstance(rtol, (int, float)) or not math.isfinite(rtol) or rtol <= 0:
        raise ValueError(f"rtol must be finite and > 0, got {rtol!r}")
    amb_map = dict(g4.AMBIENTS_K) if ambients is None else parse_ambients(ambients)

    r_mat, op_n, op_meta = load_operator_verified(
        operator_path,
        expected_operator_sha=expected_operator_sha,
        expected_stack_sha=expected_stack_sha,
    )
    dyn, leak_anchor, p_n, p_meta = load_power_verified(power_path, expected_power_sha=expected_power_sha)
    if p_n != op_n:
        raise ValueError(f"power grid n={p_n} disagrees with operator die_n={op_n}")
    if not np.any(leak_anchor > 0):
        raise ValueError("power map has zero leakage on every tile; runaway margin requires positive leakage anchor")
    temps_c, rel_curve, curve_sha = load_leak_curve(leak_curve_path, expected_sha=expected_leak_curve_sha)

    start = time.monotonic()
    r_proj = runaway.operator(r_mat)
    amb_results = g4.compute_mesh_margins(
        r_mat, dyn, leak_anchor, rel_curve, ambients=amb_map, temps_c=temps_c, rtol=float(rtol)
    )
    wall_s = time.monotonic() - start

    mem_fn = g4.cgroup_peak_bytes if memory_peak is None else memory_peak
    try:
        peak_bytes = mem_fn()
    except (OSError, ValueError):
        peak_bytes = None

    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    doc = {
        "status": "ok",
        "die_n": int(op_n),
        "rtol": float(rtol),
        "operator_sha256": op_meta["R_sha256"],
        "stack_sha256": op_meta["stack_sha256"],
        "solver": op_meta["solver"],
        "power_sha256": p_meta["power_sha256"],
        "power_mode": p_meta["mode"],
        "unit_id": p_meta["unit_id"],
        "power_manifest_sha256": p_meta["power_manifest_sha256"],
        "maps_sha256": p_meta["maps_sha256"],
        "leak_curve_sha256": curve_sha,
        "operator_R_min_K_per_W": float(r_mat.min()),
        "operator_R_projected_min_K_per_W": float(r_proj.min()),
        "operator_positivity_ok": bool(op_meta["positivity_ok"] and float(r_proj.min()) >= 0.0),
        "leakage_table_positive_nondecreasing": bool(
            np.all(np.isfinite(rel_curve) & (rel_curve > 0)) and np.all(np.diff(rel_curve) >= 0)
        ),
        "ambients": amb_results,
    }
    margin_path = out_dir / "margin.json"
    g4.write_json_atomic(margin_path, doc)
    margin_sha = g4.digest_file(margin_path)
    write_sha256_sidecar(margin_path, margin_sha)

    receipt = {
        "stage": "margin",
        "status": "ok",
        "ok": True,
        "wall_s": wall_s,
        "peak_container_bytes": peak_bytes,
        "operator_sha256": op_meta["R_sha256"],
        "stack_sha256": op_meta["stack_sha256"],
        "power_sha256": p_meta["power_sha256"],
        "leak_curve_sha256": curve_sha,
        "outputs_sha256": {"margin.json": margin_sha},
    }
    g4.write_json_atomic(out_dir / "receipt.json", receipt)
    return doc
