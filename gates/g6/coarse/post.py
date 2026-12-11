"""Post-process the G6 coarse conjugate OpenFOAM case: h_eff(x, y) on the 16x16 lid-top grid + convergence & energy checks.

    python -B gates/g6/coarse/post.py CASE [--out OUT] [--tol 0.01]

Reads:
- `0/lid/C` (or `<latest>/lid/C`): `lid_to_sink` face centres (x, y, z).
- `<prev>/lid/{T,wallHeatFlux}` and `<latest>/lid/{T,wallHeatFlux}`: two checkpoints for map stability.
- `solver.log`: last outer iteration's initial residuals across `air`, `lid`, and `sink`.
- `postProcessing/lid/lidWallHeatFlux/<t>/wallHeatFlux.dat` and
  `postProcessing/air/airWallHeatFlux/<t>/wallHeatFlux.dat`: same-time rows at `<latest>`.

Outputs (in `--out`, default `CASE`):
- `post.json`: `ok`, `reasons`, convergence diagnostics, lid temperatures, h_eff stats, and energy balance.
- `h_eff_n16.npy`: float64 (16, 16) W/(m^2 K) in OpenTSense (ny, nx) order, written ONLY when `ok` is True.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import re
import sys
from pathlib import Path

import numpy as np

COARSE_DIR = Path(__file__).resolve().parent
G6_DIR = COARSE_DIR.parent
for _p in (COARSE_DIR, G6_DIR):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import make_case as mc  # noqa: E402
import v1_check  # noqa: E402

N_BINS = 16
BALANCE_TOL_REL = 0.01
CHECKPOINT_MAP_TOL = 0.005
RESIDUAL_THRESHOLDS: dict[str, dict[str, float]] = {
    region: dict(fields) for region, fields in mc.RESIDUAL_THRESHOLDS.items()
}
RESIDUAL_THRESHOLDS["air"].update({
    "k": mc.RESIDUAL_THRESHOLDS["air"]["Ux"],
    "omega": mc.RESIDUAL_THRESHOLDS["air"]["Ux"],
})

_TIME_RE = re.compile(r"^Time\s*=\s*(\S+)")
_REGION_RE = re.compile(r"^Solving for (?:fluid|solid) region\s+(\S+)")
_RESID_RE = re.compile(r"Solving for\s+([^,\s]+),\s*Initial residual\s*=\s*([^,\s]+)")


def find_time_dirs(case_dir: str | Path) -> list[str]:
    """Return positive numeric time directory names under case_dir, sorted ascending."""
    root = Path(case_dir)
    times: list[tuple[float, str]] = []
    if not root.is_dir():
        return []
    for child in root.iterdir():
        if not child.is_dir():
            continue
        try:
            t = float(child.name)
        except ValueError:
            continue
        if t > 0 and math.isfinite(t):
            times.append((t, child.name))
    times.sort(key=lambda item: item[0])
    return [name for _, name in times]


def find_latest_time(case_dir: str | Path) -> str:
    """Return the name of the largest positive numeric time directory in case_dir."""
    times = find_time_dirs(case_dir)
    if not times:
        raise FileNotFoundError(f"no positive time directory found under {case_dir}")
    return times[-1]


def bin_h_eff(
    centres: np.ndarray,
    q_out: np.ndarray,
    temp_k: np.ndarray,
    *,
    x_bounds: tuple[float, float] = (mc.X_LID_0, mc.X_LID_1),
    y_bounds: tuple[float, float] = (mc.Y_LID_0, mc.Y_LID_1),
    t_amb_k: float = mc.T_INLET_K,
    n_bins: int = N_BINS,
    dx: float = mc.DX_M,
    dy: float = mc.DY_M,
) -> tuple[np.ndarray, np.ndarray]:
    """Bin per-face interface flux and temperature onto an (n_bins, n_bins) (ny, nx) grid by overlap area.

    Each face is [cx - dx/2, cx + dx/2] x [cy - dy/2, cy + dy/2] (dx, dy scalars or one per face); q*A and (T - T_amb)*A are accumulated
    using exact rectangular face-bin overlap areas via `make_case.face_grid_overlaps`.
    Returns (h_eff_n16, overlap_counts).
    """
    pts = np.asarray(centres, dtype=np.float64)
    q = np.asarray(q_out, dtype=np.float64)
    t = np.asarray(temp_k, dtype=np.float64)
    if pts.ndim != 2 or pts.shape[1] < 2:
        raise ValueError(f"centres must have shape (N, >=2), got {pts.shape}")
    n_faces = pts.shape[0]
    if q.shape != (n_faces,) or t.shape != (n_faces,):
        raise ValueError(f"shape mismatch: centres {pts.shape}, q {q.shape}, T {t.shape}")
    if not (np.all(np.isfinite(pts)) and np.all(np.isfinite(q)) and np.all(np.isfinite(t))):
        raise ValueError("non-finite values in centres, heat flux, or temperature")
    if not (np.all(np.isfinite(dx) & (np.asarray(dx) > 0)) and np.all(np.isfinite(dy) & (np.asarray(dy) > 0))):
        raise ValueError("dx and dy must be positive and finite")

    x0, x1 = x_bounds
    y0, y1 = y_bounds
    eps = 1e-9
    fx0, fx1 = pts[:, 0] - 0.5 * dx, pts[:, 0] + 0.5 * dx
    fy0, fy1 = pts[:, 1] - 0.5 * dy, pts[:, 1] + 0.5 * dy
    if fx0.min() < x0 - eps or fx1.max() > x1 + eps or fy0.min() < y0 - eps or fy1.max() > y1 + eps:
        raise ValueError(
            f"faces extend outside lid bounds x=[{x0}, {x1}], y=[{y0}, {y1}]: "
            f"got x=[{fx0.min()}, {fx1.max()}], y=[{fy0.min()}, {fy1.max()}]"
        )

    bx_edges = np.linspace(x0, x1, n_bins + 1)
    by_edges = np.linspace(y0, y1, n_bins + 1)
    ox, oy = mc.face_grid_overlaps(pts, bx_edges, by_edges, dx=dx, dy=dy)

    bin_area = np.einsum("fj,fi->ji", oy, ox)
    q_num = np.einsum("f,fj,fi->ji", q, oy, ox)
    dt_den = np.einsum("f,fj,fi->ji", t - t_amb_k, oy, ox)
    counts = np.einsum("fj,fi->ji", (oy > 0).astype(np.int64), (ox > 0).astype(np.int64))

    if np.any(bin_area <= 0):
        raise ValueError(f"{int(np.sum(bin_area <= 0))} empty bin(s) in {n_bins}x{n_bins} grid")
    if np.any(dt_den <= 0):
        raise ValueError("non-positive (T - T_amb) in at least one lid-top bin")

    h_eff = q_num / dt_den
    return h_eff, counts


def parse_solver_residuals(
    log_path: str | Path,
    *,
    thresholds: dict[str, dict[str, float]] = RESIDUAL_THRESHOLDS,
) -> dict[str, object]:
    """Parse the last outer iteration's initial residuals per region/field from a chtMultiRegionSimpleFoam log."""
    p = Path(log_path)
    if not p.is_file():
        raise FileNotFoundError(f"solver log not found: {p}")

    last_time: float | None = None
    current_region: str | None = None
    last_residuals: dict[str, dict[str, float]] = {}

    with p.open("r", encoding="utf-8", errors="replace") as fh:
        for raw in fh:
            line = raw.strip()
            if not line:
                continue
            m_t = _TIME_RE.match(line)
            if m_t:
                try:
                    t_val = float(m_t.group(1))
                except ValueError:
                    continue
                if math.isfinite(t_val):
                    last_time = t_val
                    current_region = None
                    last_residuals = {}
                continue
            if last_time is None:
                continue
            m_r = _REGION_RE.match(line)
            if m_r:
                current_region = m_r.group(1)
                last_residuals.setdefault(current_region, {})
                continue
            if current_region is None:
                continue
            m_res = _RESID_RE.search(line)
            if m_res:
                field = m_res.group(1)
                try:
                    val = float(m_res.group(2))
                except ValueError:
                    val = float("nan")
                # Keep the first solve per (region, field) in the outer step (outer-loop initial residual).
                last_residuals[current_region].setdefault(field, val)

    missing: list[str] = []
    exceeded: list[str] = []
    for region, field_limits in thresholds.items():
        reg_vals = last_residuals.get(region, {})
        for field, limit in field_limits.items():
            if field not in reg_vals:
                missing.append(f"{region}/{field}")
                continue
            val = reg_vals[field]
            if not (math.isfinite(val) and 0.0 <= val <= limit):
                exceeded.append(f"{region}/{field}={val:.3e} > {limit:.3e}")

    safe_residuals: dict[str, dict[str, float | None]] = {
        reg: {f: (v if math.isfinite(v) else None) for f, v in fvals.items()}
        for reg, fvals in last_residuals.items()
    }
    ok = (last_time is not None) and (not missing) and (not exceeded)
    return {
        "path": str(p),
        "time": last_time,
        "residuals": safe_residuals,
        "thresholds": thresholds,
        "missing": missing,
        "exceeded": exceeded,
        "ok": ok,
    }


def parse_wall_heat_flux_at_time(
    path: str | Path,
    patch: str,
    target_time: float,
    *,
    time_tol: float = 1e-6,
) -> dict[str, float | int | str]:
    """Parse OpenFOAM wallHeatFlux.dat and return the row for `patch` matching `target_time`."""
    p = Path(path)
    if not p.is_file():
        raise FileNotFoundError(f"wallHeatFlux file not found: {p}")
    header_cols: list[str] | None = None
    all_times: list[float] = []
    matched: list[tuple[float, float, float, float]] = []
    tol = time_tol * max(1.0, abs(target_time))

    for raw in p.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line:
            continue
        if line.startswith("#"):
            tokens = line.lstrip("#").strip().split()
            if len(tokens) >= 4 and tokens[0].lower() == "time":
                header_cols = tokens
            continue
        parts = line.split()
        if len(parts) < 5:
            raise ValueError(f"{p}: malformed wallHeatFlux row {raw!r}")
        if parts[1] != patch:
            continue
        time_val = float(parts[0])
        q_min = float(parts[2])
        q_max = float(parts[3])
        int_idx = 4
        if header_cols is not None:
            for idx, col in enumerate(header_cols):
                low = col.lower()
                if low in ("integral", "q") or low.startswith("q["):
                    int_idx = idx
                    break
        q_int = float(parts[int_idx])
        if not all(math.isfinite(v) for v in (time_val, q_min, q_max, q_int)):
            raise ValueError(f"{p}: non-finite entry in row {raw!r}")
        all_times.append(time_val)
        if abs(time_val - target_time) <= tol:
            matched.append((time_val, q_min, q_max, q_int))

    if not all_times:
        raise ValueError(f"{p}: no data rows found for patch {patch!r}")
    if not matched:
        raise ValueError(
            f"{p}: patch {patch!r} has no row at time {target_time:g} "
            f"(available times {min(all_times):g}..{max(all_times):g})"
        )
    t_row, q_min, q_max, q_int = matched[-1]
    return {
        "path": str(p),
        "patch": patch,
        "time": t_row,
        "q_min_W_m2": q_min,
        "q_max_W_m2": q_max,
        "Q_signed_W": q_int,
        "Q_abs_W": abs(q_int),
    }


def check_energy_balance(
    *,
    q_prescribed_w: float,
    q_lid_bottom_whf_w: float,
    q_lid_top_field_w: float,
    q_to_air_w: float,
    target_w: float = mc.POWER_W,
    tol_rel: float = BALANCE_TOL_REL,
) -> dict[str, object]:
    """Require 1% agreement between prescribed 10 W, lid-bottom input, lid-top field flux, and air uptake."""
    if not (math.isfinite(target_w) and target_w > 0):
        raise ValueError("target_w must be positive and finite")
    if not (math.isfinite(tol_rel) and tol_rel > 0):
        raise ValueError("tol_rel must be positive and finite")

    named = {
        "prescribed": float(q_prescribed_w),
        "lid_bottom_whf": float(q_lid_bottom_whf_w),
        "lid_to_sink_field": float(q_lid_top_field_w),
        "air_uptake": float(q_to_air_w),
    }
    reasons: list[str] = []
    rel_errs: dict[str, float | None] = {}
    positive_vals = [float(target_w)]

    for name, val in named.items():
        if not (math.isfinite(val) and val > 0):
            rel_errs[name] = None
            reasons.append(f"energy term {name} is not positive finite ({val})")
            continue
        err = abs(val - target_w) / target_w
        rel_errs[name] = err
        positive_vals.append(val)
        if err > tol_rel:
            reasons.append(f"energy term {name}={val:.6g} W differs from {target_w:g} W by {err:.2%} (> {tol_rel:.2%})")

    if len(positive_vals) == len(named) + 1:
        spread = (max(positive_vals) - min(positive_vals)) / target_w
        rel_errs["spread"] = spread
        if spread > tol_rel:
            reasons.append(
                f"energy spread {spread:.2%} across prescribed/lid-bottom/lid-top/air exceeds {tol_rel:.2%}"
            )
        max_rel_err: float | None = max(float(v) for v in rel_errs.values() if v is not None)
    else:
        rel_errs["spread"] = None
        max_rel_err = None

    return {
        "ok": len(reasons) == 0,
        "rel_errs": rel_errs,
        "max_rel_err": max_rel_err,
        "reasons": reasons,
    }


def _load_lid_top_h_eff(
    root: Path,
    time_name: str,
    centres: np.ndarray,
    face_dxdy: tuple[object, object] = (mc.DX_M, mc.DY_M),
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, float]:
    """Read `<time_name>/lid/{T,wallHeatFlux}` on `lid_to_sink` and bin onto 16x16."""
    t_top = mc.parse_patch_field(root / time_name / "lid" / "T", "lid_to_sink", field_key="value")
    q_raw = mc.parse_patch_field(root / time_name / "lid" / "wallHeatFlux", "lid_to_sink", field_key="value")
    if t_top.ndim == 0:
        t_top = np.full(centres.shape[0], float(t_top), dtype=np.float64)
    if q_raw.ndim == 0:
        q_raw = np.full(centres.shape[0], float(q_raw), dtype=np.float64)

    # OpenFOAM wallHeatFlux is positive INTO the region; heat leaving lid into sink is -q_raw.
    q_out = -q_raw
    face_area = face_dxdy[0] * face_dxdy[1]
    q_lid_top_field_w = float(np.sum(q_out * face_area))
    h_eff, counts = bin_h_eff(centres, q_out, t_top, dx=face_dxdy[0], dy=face_dxdy[1])
    return h_eff, counts, t_top, q_out, q_lid_top_field_w


def _write_json_atomic(path: Path, doc: dict[str, object]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(doc, indent=2, allow_nan=False) + "\n", encoding="utf-8", newline="\n")
    os.replace(tmp, path)


def evaluate_case(
    case_dir: str | Path,
    *,
    out_dir: str | Path | None = None,
    balance_tol_rel: float = BALANCE_TOL_REL,
    checkpoint_map_tol: float = CHECKPOINT_MAP_TOL,
    residual_thresholds: dict[str, dict[str, float]] = RESIDUAL_THRESHOLDS,
    solver_log: str | Path | None = None,
    in_patch: str = "lidBottom",
    q_in_w: float | None = None,
    edges: tuple[np.ndarray, np.ndarray] | None = None,
) -> tuple[np.ndarray | None, dict[str, object]]:
    """Validate convergence, energy balance, and map quality; write h_eff_n16.npy only if every check passes.

    The heat enters the lid through `in_patch`; `q_in_w` is the prescribed total (default: `in_patch`'s flux `q` in
    0/lid/T). `edges` (x, y cell edges) gives each lid-top face its own width; default the uniform DX_M x DY_M.
    """
    if not (math.isfinite(balance_tol_rel) and balance_tol_rel > 0):
        raise ValueError("balance_tol_rel must be positive and finite")
    if not (math.isfinite(checkpoint_map_tol) and checkpoint_map_tol > 0):
        raise ValueError("checkpoint_map_tol must be positive and finite")

    root = Path(case_dir)
    out = Path(out_dir) if out_dir is not None else root
    reasons: list[str] = []

    time_dirs = find_time_dirs(root)
    latest = time_dirs[-1] if time_dirs else None
    prev_time = time_dirs[-2] if len(time_dirs) >= 2 else None
    if latest is None:
        reasons.append(f"no positive time directory found under {root}")

    centres: np.ndarray | None = None
    if latest is not None:
        c_path = root / "0" / "lid" / "C"
        if not c_path.is_file():
            c_path = root / latest / "lid" / "C"
        try:
            centres = mc.parse_patch_field(c_path, "lid_to_sink", field_key="value")
        except (OSError, KeyError, ValueError) as exc:
            reasons.append(f"failed to read lid_to_sink face centres: {exc}")
    if (edges is not None or in_patch != "lidBottom") and q_in_w is None:
        raise ValueError("q_in_w is required when the input patch or face widths differ from the coarse case")
    face_dxdy: tuple[object, object] = (mc.DX_M, mc.DY_M)
    if edges is not None and centres is not None:
        face_dxdy = tuple(np.diff(e)[np.searchsorted(e, centres[:, i]) - 1] for i, e in enumerate(edges))

    h_eff: np.ndarray | None = None
    counts: np.ndarray | None = None
    t_top: np.ndarray | None = None
    q_lid_top_field_w: float | None = None
    t_bot_max: float | None = None
    all_positive = False

    if latest is not None and centres is not None:
        try:
            h_eff, counts, t_top, _, q_lid_top_field_w = _load_lid_top_h_eff(root, latest, centres, face_dxdy)
            all_positive = bool(np.all(np.isfinite(h_eff) & (h_eff > 0)))
            if not all_positive:
                reasons.append("h_eff_n16 contains non-positive or non-finite entries")
            if not (q_lid_top_field_w > 0):
                reasons.append(f"lid_to_sink outward heat flow is not positive: {q_lid_top_field_w} W")
        except (OSError, KeyError, ValueError) as exc:
            reasons.append(f"failed to read/bin latest lid fields at time {latest}: {exc}")

        try:
            t_bot = mc.parse_patch_field(root / latest / "lid" / "T", in_patch, field_key="value")
            t_bot_max = float(np.max(t_bot))
        except (OSError, KeyError, ValueError) as exc:
            reasons.append(f"failed to read {in_patch} temperature at time {latest}: {exc}")

    # 1. Two-checkpoint lid map convergence (normalised 16x16 shape and mean h_eff each agree within 0.5%).
    checkpoint_ok = False
    checkpoint_map_max_abs_diff: float | None = None
    checkpoint_h_mean_rel_diff: float | None = None
    if prev_time is None or latest is None:
        reasons.append("need at least 2 positive time checkpoints for lid map convergence check")
    elif centres is not None and h_eff is not None and all_positive:
        try:
            h_prev, _, _, _, _ = _load_lid_top_h_eff(root, prev_time, centres, face_dxdy)
            if not np.all(np.isfinite(h_prev) & (h_prev > 0)):
                reasons.append(f"checkpoint {prev_time} h_eff_n16 contains non-positive or non-finite entries")
            else:
                f_prev = h_prev / float(h_prev.mean())
                f_latest = h_eff / float(h_eff.mean())
                checkpoint_map_max_abs_diff = float(np.max(np.abs(f_latest - f_prev)))
                checkpoint_h_mean_rel_diff = abs(float(h_eff.mean()) - float(h_prev.mean())) / float(h_eff.mean())
                shape_ok = checkpoint_map_max_abs_diff <= checkpoint_map_tol
                mean_ok = checkpoint_h_mean_rel_diff <= checkpoint_map_tol
                checkpoint_ok = shape_ok and mean_ok
                if not shape_ok:
                    reasons.append(
                        f"normalised 16x16 lid map changed by {checkpoint_map_max_abs_diff:.4%} max abs "
                        f"between {prev_time} and {latest} (> {checkpoint_map_tol:.2%})"
                    )
                if not mean_ok:
                    reasons.append(
                        f"mean h_eff changed by {checkpoint_h_mean_rel_diff:.4%} "
                        f"between {prev_time} and {latest} (> {checkpoint_map_tol:.2%})"
                    )
        except (OSError, KeyError, ValueError) as exc:
            reasons.append(f"failed to read/bin previous checkpoint {prev_time}: {exc}")

    # 2. Solver log initial residuals on the last outer iteration.
    log_path = Path(solver_log) if solver_log is not None else root / "solver.log"
    residuals_ok = False
    solver_res_doc: dict[str, object] | None = None
    try:
        solver_res_doc = parse_solver_residuals(log_path, thresholds=residual_thresholds)
        if solver_res_doc["time"] is None:
            reasons.append(f"{log_path.name}: no Time = ... iteration found")
        elif latest is not None:
            t_latest = float(latest)
            t_log = float(solver_res_doc["time"])
            if abs(t_log - t_latest) > 1e-6 * max(1.0, abs(t_latest)):
                reasons.append(f"{log_path.name} last Time={t_log:g} does not match latest field time {latest}")
        for item in solver_res_doc["missing"]:
            reasons.append(f"{log_path.name}: missing initial residual for {item}")
        for item in solver_res_doc["exceeded"]:
            reasons.append(f"{log_path.name}: residual not converged ({item})")
        time_matches = (
            latest is not None
            and solver_res_doc["time"] is not None
            and abs(float(solver_res_doc["time"]) - float(latest)) <= 1e-6 * max(1.0, abs(float(latest)))
        )
        residuals_ok = bool(solver_res_doc["ok"]) and time_matches
    except (OSError, ValueError) as exc:
        reasons.append(f"failed to parse solver residuals: {exc}")

    # 3. Same-time energy balance across prescribed 10 W, lid-bottom input, lid-top field flux, and air uptake.
    if q_in_w is None:
        try:
            q_in_field = mc.parse_patch_field(root / "0" / "lid" / "T", in_patch, field_key="q")
            face_area = mc.DX_M * mc.DY_M
            q_in_w = float(np.sum(q_in_field * face_area)) if q_in_field.ndim == 1 else float(q_in_field) * mc.LID_SIDE_M ** 2
        except (OSError, KeyError, ValueError) as exc:
            reasons.append(f"failed to read prescribed {in_patch} flux: {exc}")

    same_time_ok = False
    q_to_air_w: float | None = None
    q_lid_bot_whf_w: float | None = None
    q_lid_to_sink_whf_w: float | None = None
    dat_times: dict[str, float | None] = {"air_to_sink": None, in_patch: None, "lid_to_sink": None}

    if latest is not None:
        t_target = float(latest)
        same_time_errors: list[str] = []
        try:
            air_whf_dat = v1_check.find_postproc_dat(root, "airWallHeatFlux", "wallHeatFlux.dat", region="air")
            air_whf = parse_wall_heat_flux_at_time(air_whf_dat, patch="air_to_sink", target_time=t_target)
            q_to_air_w = float(air_whf["Q_signed_W"])
            dat_times["air_to_sink"] = float(air_whf["time"])
        except (OSError, ValueError) as exc:
            same_time_errors.append(f"airWallHeatFlux at time {latest}: {exc}")

        try:
            lid_whf_dat = v1_check.find_postproc_dat(root, "lidWallHeatFlux", "wallHeatFlux.dat", region="lid")
            lid_bot_whf = parse_wall_heat_flux_at_time(lid_whf_dat, patch=in_patch, target_time=t_target)
            lid_top_whf = parse_wall_heat_flux_at_time(lid_whf_dat, patch="lid_to_sink", target_time=t_target)
            q_lid_bot_whf_w = float(lid_bot_whf["Q_signed_W"])
            q_lid_to_sink_whf_w = -float(lid_top_whf["Q_signed_W"])
            dat_times[in_patch] = float(lid_bot_whf["time"])
            dat_times["lid_to_sink"] = float(lid_top_whf["time"])
        except (OSError, ValueError) as exc:
            same_time_errors.append(f"lidWallHeatFlux at time {latest}: {exc}")

        if same_time_errors:
            reasons.extend(same_time_errors)
        else:
            same_time_ok = True

    balance_ok = False
    balance_rel_err: float | None = None
    lid_balance_rel_err: float | None = None
    energy_rel_errs: dict[str, float | None] | None = None

    if (
        same_time_ok
        and q_in_w is not None
        and q_lid_bot_whf_w is not None
        and q_lid_top_field_w is not None
        and q_to_air_w is not None
    ):
        eb = check_energy_balance(
            q_prescribed_w=q_in_w,
            q_lid_bottom_whf_w=q_lid_bot_whf_w,
            q_lid_top_field_w=q_lid_top_field_w,
            q_to_air_w=q_to_air_w,
            target_w=mc.POWER_W,
            tol_rel=balance_tol_rel,
        )
        balance_ok = bool(eb["ok"])
        balance_rel_err = eb["max_rel_err"]  # type: ignore[assignment]
        energy_rel_errs = eb["rel_errs"]  # type: ignore[assignment]
        if q_in_w > 0:
            lid_balance_rel_err = abs(q_lid_top_field_w - q_in_w) / q_in_w
        if not balance_ok:
            reasons.extend(eb["reasons"])  # type: ignore[arg-type]
        if q_lid_to_sink_whf_w is not None:
            whf_field_err = abs(q_lid_to_sink_whf_w - q_lid_top_field_w) / mc.POWER_W
            if whf_field_err > balance_tol_rel:
                balance_ok = False
                reasons.append(
                    f"lid_to_sink .dat integral ({q_lid_to_sink_whf_w:.6g} W) differs from "
                    f"field integral ({q_lid_top_field_w:.6g} W) by {whf_field_err:.2%}"
                )

    h_mean = float(h_eff.mean()) if (h_eff is not None and all_positive) else None
    h_min = float(h_eff.min()) if (h_eff is not None and all_positive) else None
    h_max = float(h_eff.max()) if (h_eff is not None and all_positive) else None
    rc_k_w = float(1.0 / (h_mean * mc.LID_SIDE_M ** 2)) if (h_mean is not None and h_mean > 0) else None

    ok = len(reasons) == 0
    doc: dict[str, object] = {
        "ok": ok,
        "reasons": reasons,
        "case_dir": str(root),
        "latest_time": latest,
        "checkpoint_times": [prev_time, latest] if (prev_time is not None and latest is not None) else time_dirs,
        "checkpoint_map_max_abs_diff": checkpoint_map_max_abs_diff,
        "checkpoint_h_mean_rel_diff": checkpoint_h_mean_rel_diff,
        "checkpoint_map_tol": checkpoint_map_tol,
        "checkpoint_ok": checkpoint_ok,
        "residuals_ok": residuals_ok,
        "solver_residuals": solver_res_doc,
        "same_time_ok": same_time_ok,
        "dat_times": dat_times,
        "n_lid_top_faces": int(centres.shape[0]) if centres is not None else None,
        "bin_counts_min": int(counts.min()) if counts is not None else None,
        "bin_counts_max": int(counts.max()) if counts is not None else None,
        "T_amb_K": mc.T_INLET_K,
        "T_lid_top_min_K": float(t_top.min()) if t_top is not None else None,
        "T_lid_top_max_K": float(t_top.max()) if t_top is not None else None,
        "T_lid_top_mean_K": float(t_top.mean()) if t_top is not None else None,
        "T_lid_bottom_max_K": t_bot_max,
        "h_eff_shape": list(h_eff.shape) if h_eff is not None else None,
        "h_eff_mean_W_m2K": h_mean,
        "h_eff_min_W_m2K": h_min,
        "h_eff_max_W_m2K": h_max,
        "h_eff_max_over_min": float(h_max / h_min) if (h_max is not None and h_min is not None and h_min > 0) else None,
        "h_eff_all_positive": all_positive,
        "R_c_K_W": rc_k_w if (rc_k_w is not None and math.isfinite(rc_k_w)) else None,
        "Q_prescribed_target_W": mc.POWER_W,
        "Q_in_prescribed_W": q_in_w,
        "Q_lid_bottom_whf_W": q_lid_bot_whf_w,
        "Q_lid_to_sink_field_W": q_lid_top_field_w,
        "Q_lid_to_sink_whf_W": q_lid_to_sink_whf_w,
        "Q_to_air_W": q_to_air_w,
        "energy_rel_errs": energy_rel_errs,
        "lid_balance_rel_err": lid_balance_rel_err,
        "balance_rel_err": balance_rel_err,
        "balance_tol_rel": balance_tol_rel,
        "balance_ok": balance_ok,
    }

    out.mkdir(parents=True, exist_ok=True)
    map_path = out / "h_eff_n16.npy"
    if ok and h_eff is not None:
        np.save(map_path, h_eff)
    else:
        map_path.unlink(missing_ok=True)
    _write_json_atomic(out / "post.json", doc)
    return (h_eff if ok else None), doc


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Compute h_eff_n16.npy and convergence/energy checks for the G6 coarse case.")
    ap.add_argument("case_dir", help="Completed OpenFOAM case directory")
    ap.add_argument("--out", help="Output directory for h_eff_n16.npy and post.json (default: case_dir)")
    ap.add_argument("--tol", type=float, default=BALANCE_TOL_REL, help="Energy-balance relative tolerance (default 0.01)")
    ap.add_argument(
        "--map-tol",
        type=float,
        default=CHECKPOINT_MAP_TOL,
        help="Tolerance on normalised 16x16 lid map max abs diff and relative mean h_eff drift between checkpoints (default 0.005)",
    )
    args = ap.parse_args(argv)

    _, doc = evaluate_case(
        args.case_dir,
        out_dir=args.out,
        balance_tol_rel=args.tol,
        checkpoint_map_tol=args.map_tol,
    )
    sys.stdout.write(json.dumps(doc, indent=2, allow_nan=False) + "\n")
    return 0 if doc["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
