"""G6 V0 validation: 1D silicon slab exact solution and OpenFOAM postProcessing checker."""

from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path

L_M = 1.0e-3
K_W_MK = 150.0
Q_W_M2 = 1.0e5
H_W_M2K = 1.0e3
T_AMB_K = 300.0
PASS_TOL_K = 1.0e-3
NOISE_FLOOR_K = 1.0e-4


def exact_temps(
    *,
    L: float = L_M,
    k: float = K_W_MK,
    q: float = Q_W_M2,
    h: float = H_W_M2K,
    t_amb: float = T_AMB_K,
) -> dict[str, float]:
    """Exact steady 1D conduction through a slab with flux q at z=0 and convection h to t_amb at z=L."""
    if not (L > 0 and k > 0 and h > 0 and math.isfinite(q) and math.isfinite(t_amb)):
        raise ValueError("L, k, h must be positive and q, t_amb finite")
    delta_slab = q * L / k
    delta_conv = q / h
    t_cold = t_amb + delta_conv
    t_hot = t_amb + q * (L / k + 1.0 / h)
    return {
        "L_m": L,
        "k_W_mK": k,
        "q_W_m2": q,
        "h_W_m2K": h,
        "T_amb_K": t_amb,
        "delta_T_slab_K": delta_slab,
        "delta_T_conv_K": delta_conv,
        "T_cold_exact_K": t_cold,
        "T_hot_exact_K": t_hot,
    }


def parse_surface_field_value(path: str | Path) -> dict[str, float | int | str]:
    """Parse an OpenFOAM surfaceFieldValue.dat file and return the latest time row's scalar T."""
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
            raise ValueError(f"{p}: malformed data row {raw!r}")
        col_idx = len(parts) - 1
        if header_cols is not None:
            t_cols = [i for i, name in enumerate(header_cols) if i > 0 and ("(T)" in name or name == "T")]
            if t_cols:
                col_idx = t_cols[-1]
        time_val = float(parts[0])
        temp_val = float(parts[col_idx])
        if not (math.isfinite(time_val) and math.isfinite(temp_val)):
            raise ValueError(f"{p}: non-finite entry in row {raw!r}")
        rows.append((time_val, temp_val))
    if not rows:
        raise ValueError(f"{p}: no data rows found")
    latest_time, latest_temp = rows[-1]
    return {"path": str(p), "rows": len(rows), "time": latest_time, "T_K": latest_temp}


def find_surface_dat(case_dir: str | Path, func_name: str = "hotFaceMean", region: str = "slab") -> Path:
    """Locate the latest start-time surfaceFieldValue.dat for a functionObject in an OpenFOAM case."""
    root = Path(case_dir)
    if root.is_file():
        return root
    candidates: list[tuple[float, Path]] = []
    for base in (root / "postProcessing" / region / func_name, root / "postProcessing" / func_name):
        if not base.is_dir():
            continue
        for child in base.iterdir():
            dat = child / "surfaceFieldValue.dat"
            if not dat.is_file():
                continue
            try:
                t_start = float(child.name)
            except ValueError:
                continue
            candidates.append((t_start, dat))
    if not candidates:
        raise FileNotFoundError(
            f"no postProcessing/[{region}/]{func_name}/<time>/surfaceFieldValue.dat under {root}"
        )
    candidates.sort(key=lambda item: (item[0], str(item[1])))
    return candidates[-1][1]


def _check_one(case_or_dat: str | Path, exact: dict[str, float], tol_k: float, region: str) -> dict[str, object]:
    hot_dat = find_surface_dat(case_or_dat, "hotFaceMean", region=region)
    hot = parse_surface_field_value(hot_dat)
    abs_err = abs(float(hot["T_K"]) - exact["T_hot_exact_K"])
    rel_err = abs_err / (exact["T_hot_exact_K"] - exact["T_amb_K"])
    out: dict[str, object] = {
        "hot_dat": hot["path"],
        "time": hot["time"],
        "T_hot_num_K": hot["T_K"],
        "abs_err_K": abs_err,
        "rel_err_rise": rel_err,
        "pass": abs_err <= tol_k,
    }
    p = Path(case_or_dat)
    if p.is_dir():
        try:
            cold_dat = find_surface_dat(p, "coldFaceMean", region=region)
        except FileNotFoundError:
            cold_dat = None
        if cold_dat is not None:
            cold = parse_surface_field_value(cold_dat)
            cold_err = abs(float(cold["T_K"]) - exact["T_cold_exact_K"])
            out["cold_dat"] = cold["path"]
            out["T_cold_num_K"] = cold["T_K"]
            out["cold_abs_err_K"] = cold_err
            out["pass"] = bool(out["pass"]) and cold_err <= tol_k
    return out


def compare_case(
    coarse: str | Path,
    *,
    fine: str | Path | None = None,
    tol_k: float = PASS_TOL_K,
    region: str = "slab",
    L: float = L_M,
    k: float = K_W_MK,
    q: float = Q_W_M2,
    h: float = H_W_M2K,
    t_amb: float = T_AMB_K,
) -> dict[str, object]:
    """Compare coarse (and optional fine) V0 OpenFOAM postProcessing output against the exact solution."""
    if not (math.isfinite(tol_k) and tol_k > 0):
        raise ValueError("tol_k must be positive and finite")
    exact = exact_temps(L=L, k=k, q=q, h=h, t_amb=t_amb)
    coarse_res = _check_one(coarse, exact, tol_k, region)
    result: dict[str, object] = {
        "exact": exact,
        "tol_K": tol_k,
        "coarse": coarse_res,
        "pass": bool(coarse_res["pass"]),
    }
    if fine is not None:
        fine_res = _check_one(fine, exact, tol_k, region)
        c_err = float(coarse_res["abs_err_K"])
        f_err = float(fine_res["abs_err_K"])
        monotone_or_floor = (f_err <= c_err) or (c_err <= NOISE_FLOOR_K and f_err <= NOISE_FLOOR_K)
        result["fine"] = fine_res
        result["coarse_minus_fine_K"] = float(coarse_res["T_hot_num_K"]) - float(fine_res["T_hot_num_K"])
        result["refinement_ok"] = monotone_or_floor
        result["pass"] = bool(coarse_res["pass"]) and bool(fine_res["pass"]) and monotone_or_floor
    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Check G6 V0 silicon slab OpenFOAM output against exact T(0).")
    parser.add_argument("coarse", nargs="?", help="Coarse case directory or hotFaceMean surfaceFieldValue.dat")
    parser.add_argument("--fine", help="Optional refined (200-cell) case directory or surfaceFieldValue.dat")
    parser.add_argument("--region", default="slab", help="OpenFOAM solid region name (default: slab)")
    parser.add_argument("--tol", type=float, default=PASS_TOL_K, help=f"Pass tolerance in K (default: {PASS_TOL_K})")
    parser.add_argument("--out", help="Optional path to write JSON result")
    args = parser.parse_args(argv)

    if args.coarse is None:
        doc: dict[str, object] = {"exact": exact_temps()}
        ok = True
    else:
        doc = compare_case(args.coarse, fine=args.fine, tol_k=args.tol, region=args.region)
        ok = bool(doc["pass"])

    payload = json.dumps(doc, indent=2, allow_nan=False) + "\n"
    if args.out:
        out_path = Path(args.out)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(payload, encoding="utf-8")
    sys.stdout.write(payload)
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
