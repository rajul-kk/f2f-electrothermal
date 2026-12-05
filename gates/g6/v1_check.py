"""G6 V1 validation: laminar flat-plate mean Nusselt number check against Pohlhausen/Incropera correlation."""

from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path

L_M = 0.10
W_Z_M = 0.01
U_INF_M_S = 1.50
RHO_KG_M3 = 1.20
MU_PA_S = 1.80e-5
CP_J_KGK = 1005.0
PR = 0.70
T_INF_K = 300.0
T_WALL_K = 310.0

# Proposed tolerances for discussion only (not registered bars; bars are set by the owner).
PROPOSED_TOL_REL = 0.05
PROPOSED_REFINE_DIFF_REL = 0.02
TEMP_CHECK_TOL_K = 1.0e-2


def correlation_reference(
    *,
    L: float = L_M,
    w_z: float = W_Z_M,
    u_inf: float = U_INF_M_S,
    rho: float = RHO_KG_M3,
    mu: float = MU_PA_S,
    cp: float = CP_J_KGK,
    pr: float = PR,
    t_inf: float = T_INF_K,
    t_wall: float = T_WALL_K,
) -> dict[str, float]:
    """Laminar isothermal flat plate: Nu_L = 0.664 Re_L^(1/2) Pr^(1/3) (Incropera et al., ch. 7, Eq. 7.30)."""
    if not all(v > 0 and math.isfinite(v) for v in (L, w_z, u_inf, rho, mu, cp, pr)):
        raise ValueError("L, w_z, u_inf, rho, mu, cp, pr must be positive and finite")
    if not (math.isfinite(t_inf) and math.isfinite(t_wall) and t_wall != t_inf):
        raise ValueError("t_inf and t_wall must be finite and distinct")
    if pr < 0.6:
        raise ValueError(f"correlation requires Pr >= 0.6, got {pr}")
    k = mu * cp / pr
    re_l = rho * u_inf * L / mu
    nu_l = 0.664 * math.sqrt(re_l) * (pr ** (1.0 / 3.0))
    delta_t = t_wall - t_inf
    h_bar = nu_l * k / L
    q_bar = h_bar * abs(delta_t)
    area = L * w_z
    q_total = q_bar * area
    return {
        "L_m": L,
        "W_z_m": w_z,
        "A_plate_m2": area,
        "U_inf_m_s": u_inf,
        "rho_kg_m3": rho,
        "mu_Pa_s": mu,
        "Cp_J_kgK": cp,
        "Pr": pr,
        "k_W_mK": k,
        "T_inf_K": t_inf,
        "T_wall_K": t_wall,
        "Re_L": re_l,
        "Nu_L_corr": nu_l,
        "h_bar_corr_W_m2K": h_bar,
        "q_bar_corr_W_m2": q_bar,
        "Q_corr_W": q_total,
    }


def parse_wall_heat_flux(path: str | Path, patch: str = "plate") -> dict[str, float | int | str]:
    """Parse OpenFOAM wallHeatFlux.dat and return the latest row for `patch` (supports OpenCFD & Foundation columns)."""
    p = Path(path)
    if not p.is_file():
        raise FileNotFoundError(f"wallHeatFlux file not found: {p}")
    header_cols: list[str] | None = None
    rows: list[tuple[float, float, float, float]] = []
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
        rows.append((time_val, q_min, q_max, q_int))
    if not rows:
        raise ValueError(f"{p}: no data rows found for patch {patch!r}")
    latest_time, q_min, q_max, q_int = rows[-1]
    return {
        "path": str(p),
        "patch": patch,
        "rows": len(rows),
        "time": latest_time,
        "q_min_W_m2": q_min,
        "q_max_W_m2": q_max,
        "Q_signed_W": q_int,
        "Q_abs_W": abs(q_int),
    }


def parse_surface_field_value(path: str | Path) -> dict[str, float | int | str]:
    """Parse OpenFOAM surfaceFieldValue.dat and return the latest scalar T entry."""
    p = Path(path)
    if not p.is_file():
        raise FileNotFoundError(f"surfaceFieldValue file not found: {p}")
    header_cols: list[str] | None = None
    rows: list[tuple[float, float]] = []
    for raw in p.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line:
            continue
        if line.startswith("#"):
            tokens = line.lstrip("#").strip().split()
            if len(tokens) >= 2 and tokens[0].lower() == "time":
                header_cols = tokens
            continue
        parts = line.split()
        if len(parts) < 2:
            raise ValueError(f"{p}: malformed surfaceFieldValue row {raw!r}")
        col_idx = len(parts) - 1
        if header_cols is not None:
            t_cols = [i for i, name in enumerate(header_cols) if i > 0 and ("(T)" in name or name == "T")]
            if t_cols:
                col_idx = t_cols[-1]
        t_val = float(parts[0])
        temp = float(parts[col_idx])
        if not (math.isfinite(t_val) and math.isfinite(temp)):
            raise ValueError(f"{p}: non-finite entry in row {raw!r}")
        rows.append((t_val, temp))
    if not rows:
        raise ValueError(f"{p}: no data rows found")
    latest_time, latest_temp = rows[-1]
    return {"path": str(p), "rows": len(rows), "time": latest_time, "T_K": latest_temp}


def find_postproc_dat(case_dir: str | Path, func_name: str, filename: str, region: str = "air") -> Path:
    """Locate the latest start-time postProcessing .dat file for a functionObject."""
    root = Path(case_dir)
    if root.is_file():
        return root
    candidates: list[tuple[float, Path]] = []
    for base in (root / "postProcessing" / region / func_name, root / "postProcessing" / func_name):
        if not base.is_dir():
            continue
        for child in base.iterdir():
            dat = child / filename
            if not dat.is_file():
                continue
            try:
                t_start = float(child.name)
            except ValueError:
                continue
            candidates.append((t_start, dat))
    if not candidates:
        raise FileNotFoundError(
            f"no postProcessing/[{region}/]{func_name}/<time>/{filename} under {root}"
        )
    candidates.sort(key=lambda item: (item[0], str(item[1])))
    return candidates[-1][1]


def _check_one(
    case_or_dat: str | Path,
    ref: dict[str, float],
    tol_rel: float,
    region: str,
    patch: str,
) -> dict[str, object]:
    whf_dat = find_postproc_dat(case_or_dat, "wallHeatFlux", "wallHeatFlux.dat", region=region)
    whf = parse_wall_heat_flux(whf_dat, patch=patch)
    t_wall = ref["T_wall_K"]
    t_inf = ref["T_inf_K"]
    temp_ok = True
    extra: dict[str, object] = {}

    p = Path(case_or_dat)
    if p.is_dir():
        for fn, key, expected in (("plateMeanT", "T_plate_num_K", ref["T_wall_K"]),
                                  ("inletMeanT", "T_inlet_num_K", ref["T_inf_K"])):
            try:
                dat = find_postproc_dat(p, fn, "surfaceFieldValue.dat", region=region)
            except FileNotFoundError:
                continue
            parsed = parse_surface_field_value(dat)
            val = float(parsed["T_K"])
            extra[key] = val
            if abs(val - expected) > TEMP_CHECK_TOL_K:
                temp_ok = False
        if "T_plate_num_K" in extra:
            t_wall = float(extra["T_plate_num_K"])
        if "T_inlet_num_K" in extra:
            t_inf = float(extra["T_inlet_num_K"])

    delta_t = abs(t_wall - t_inf)
    if delta_t <= 0:
        raise ValueError(f"degenerate plate-inlet temperature difference: {t_wall} vs {t_inf}")
    q_bar = float(whf["Q_abs_W"]) / ref["A_plate_m2"]
    h_bar = q_bar / delta_t
    nu_num = h_bar * ref["L_m"] / ref["k_W_mK"]
    rel_err = (nu_num - ref["Nu_L_corr"]) / ref["Nu_L_corr"]
    abs_rel_err = abs(rel_err)
    return {
        "wallHeatFlux_dat": whf["path"],
        "time": whf["time"],
        "Q_signed_W": whf["Q_signed_W"],
        "Q_abs_W": whf["Q_abs_W"],
        "q_bar_W_m2": q_bar,
        "h_bar_W_m2K": h_bar,
        "Nu_L_num": nu_num,
        "rel_err": rel_err,
        "abs_rel_err": abs_rel_err,
        "temp_bc_ok": temp_ok,
        "within_proposed_tol": temp_ok and (abs_rel_err <= tol_rel),
        **extra,
    }


def compare_case(
    coarse: str | Path,
    *,
    fine: str | Path | None = None,
    tol_rel: float = PROPOSED_TOL_REL,
    refine_diff_rel: float = PROPOSED_REFINE_DIFF_REL,
    region: str = "air",
    patch: str = "plate",
) -> dict[str, object]:
    """Compare coarse (and optional fine) V1 OpenFOAM runs against the laminar flat-plate Nu correlation."""
    if not (math.isfinite(tol_rel) and tol_rel > 0):
        raise ValueError("tol_rel must be positive and finite")
    if not (math.isfinite(refine_diff_rel) and refine_diff_rel > 0):
        raise ValueError("refine_diff_rel must be positive and finite")
    ref = correlation_reference()
    coarse_res = _check_one(coarse, ref, tol_rel, region, patch)
    result: dict[str, object] = {
        "reference": ref,
        "proposed_tol_rel": tol_rel,
        "proposed_refine_diff_rel": refine_diff_rel,
        "coarse": coarse_res,
        "within_proposed_tol": bool(coarse_res["within_proposed_tol"]),
    }
    if fine is not None:
        fine_res = _check_one(fine, ref, tol_rel, region, patch)
        c_nu = float(coarse_res["Nu_L_num"])
        f_nu = float(fine_res["Nu_L_num"])
        diff_rel = abs(c_nu - f_nu) / max(abs(f_nu), 1e-12)
        refine_ok = diff_rel <= refine_diff_rel
        result["fine"] = fine_res
        result["coarse_to_fine_rel_diff"] = diff_rel
        result["refinement_ok"] = refine_ok
        result["within_proposed_tol"] = (
            bool(coarse_res["temp_bc_ok"]) and bool(fine_res["within_proposed_tol"]) and refine_ok
        )
    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Check G6 V1 laminar flat-plate Nu_L against 0.664 Re^(1/2) Pr^(1/3).")
    parser.add_argument("coarse", nargs="?", help="Coarse case directory or wallHeatFlux.dat")
    parser.add_argument("--fine", help="Optional refined (20k-cell) case directory or wallHeatFlux.dat")
    parser.add_argument("--region", default="air", help="OpenFOAM fluid region name (default: air)")
    parser.add_argument("--patch", default="plate", help="Heated plate patch name (default: plate)")
    parser.add_argument("--tol", type=float, default=PROPOSED_TOL_REL,
                        help=f"Proposed relative Nu tolerance (default: {PROPOSED_TOL_REL})")
    parser.add_argument("--refine-tol", type=float, default=PROPOSED_REFINE_DIFF_REL,
                        help=f"Proposed coarse-to-fine relative difference (default: {PROPOSED_REFINE_DIFF_REL})")
    parser.add_argument("--out", help="Optional path to write JSON result")
    args = parser.parse_args(argv)

    if args.coarse is None:
        doc: dict[str, object] = {"reference": correlation_reference()}
        ok = True
    else:
        doc = compare_case(
            args.coarse,
            fine=args.fine,
            tol_rel=args.tol,
            refine_diff_rel=args.refine_tol,
            region=args.region,
            patch=args.patch,
        )
        ok = bool(doc["within_proposed_tol"])

    payload = json.dumps(doc, indent=2, allow_nan=False) + "\n"
    if args.out:
        out_path = Path(args.out)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(payload, encoding="utf-8")
    sys.stdout.write(payload)
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
