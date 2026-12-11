"""`f2fet perron` command: left-Perron margin sensitivity on two tiers.

Reuses gates/g4b/dry_perron.py (unit, boundary, rebracket, certified) unchanged by import.
"""

from __future__ import annotations

import time
from pathlib import Path

import numpy as np
from opentsense.thermal import runaway

from . import load_g4, load_g4b, write_sha256_sidecar
from .margin import load_leak_curve, load_operator_verified, load_power_verified, parse_ambients


def run_perron(
    operator_path: Path,
    power_path: Path,
    leak_curve_path: Path,
    out_dir: Path,
    *,
    ambients: str | dict[str, float] | None = None,
    expected_operator_sha: str | None = None,
    expected_stack_sha: str | None = None,
    expected_power_sha: str | None = None,
    expected_leak_curve_sha: str | None = None,
    memory_peak=None,
) -> dict:
    """Compute left-Perron margin sensitivity per ambient via dry_perron.unit."""
    g4 = load_g4()
    dp = load_g4b()
    amb_map = dict(g4.AMBIENTS_K) if ambients is None else parse_ambients(ambients)

    r_mat, op_n, op_meta = load_operator_verified(
        operator_path,
        expected_operator_sha=expected_operator_sha,
        expected_stack_sha=expected_stack_sha,
    )
    dyn, leak_anchor, p_n, p_meta = load_power_verified(power_path, expected_power_sha=expected_power_sha)
    if p_n != op_n:
        raise ValueError(f"power grid n={p_n} disagrees with operator die_n={op_n}")
    if len(dyn) < dp.K:
        raise ValueError(f"perron requires at least K={dp.K} tiles, got {len(dyn)}")
    if not np.any(leak_anchor > 0):
        raise ValueError("power map has zero leakage on every tile; perron requires positive leakage anchor")

    temps_c, rel_curve, curve_sha = load_leak_curve(leak_curve_path, expected_sha=expected_leak_curve_sha)
    if len(temps_c) != len(g4.TEMPS_C) or not np.allclose(temps_c, g4.TEMPS_C, rtol=0.0, atol=1e-9):
        raise ValueError(f"perron requires G4 temperature table {g4.TEMPS_C}, got {temps_c.tolist()}")

    r_op = runaway.operator(r_mat)
    if r_op.min() < 0.0:
        raise ValueError(f"operator has negative entries after projection: R.min()={r_op.min():g}")

    start = time.monotonic()
    by_ambient = {}
    for amb_name, t_amb in amb_map.items():
        t0 = time.monotonic()
        res = dp.unit(r_op, dyn, leak_anchor, rel_curve, t_amb)
        sets = res["sets"]
        s_z = sets["z"]["power"]
        s_lk = sets["leak"]["power"]
        s_hot = sets["hot"]["power"]
        s_zlow = sets["zlow"]["power"]
        s_w_lk = sets["w"]["leak"]
        other_power = [sets[k]["power"]["drop"] for k in ("hot", "w", "slope", "leak")]
        other_leak = [sets[k]["leak"]["drop"] for k in ("z", "leak", "hot", "slope")]
        summary = {
            "s_star": float(res["base"]["s_star"]),
            "peak_T_K": float(res["peak_T_K"]),
            "picard_it": int(res["picard_it"]),
            "z_tier_ratio": float(res["z_tier_ratio"]),
            "peak_x_differs_from_peak_T": bool(res["peak_x_tile"] != res["peak_T_tile"]),
            "drop_z": float(s_z["drop"]),
            "pred_z": float(s_z["pred"]),
            "drop_z_minus_leak": float(s_z["drop"] - s_lk["drop"]),
            "drop_z_minus_hot": float(s_z["drop"] - s_hot["drop"]),
            "pred_z_minus_hot": float(s_z["pred"] - s_hot["pred"]),
            "a2_min_margin": float(min(s_z["drop"] - v for v in other_power)),
            "first_order_rel_err_z": float(abs(s_z["pred"] - s_z["drop"]) / abs(s_z["drop"])),
            "c_min_margin": float(min(s_w_lk["drop"] - v for v in other_leak)),
            "drop_zlow_minus_leak": float(s_zlow["drop"] - s_lk["drop"]),
            "bottom_share": {k: float(v["bottom_share"]) for k, v in sets.items()},
        }
        by_ambient[amb_name] = {**res, "summary": summary, "wall_s": time.monotonic() - t0}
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
        "settings": {"K": int(dp.K), "scale": float(dp.SCALE), "power_frac": float(dp.POWER_FRAC), "rtol": float(dp.RTOL)},
        "operator_sha256": op_meta["R_sha256"],
        "stack_sha256": op_meta["stack_sha256"],
        "solver": op_meta["solver"],
        "power_sha256": p_meta["power_sha256"],
        "unit_id": p_meta["unit_id"],
        "power_manifest_sha256": p_meta["power_manifest_sha256"],
        "maps_sha256": p_meta["maps_sha256"],
        "leak_curve_sha256": curve_sha,
        "ambients": by_ambient,
    }
    perron_path = out_dir / "perron.json"
    g4.write_json_atomic(perron_path, doc)
    perron_sha = g4.digest_file(perron_path)
    write_sha256_sidecar(perron_path, perron_sha)

    receipt = {
        "stage": "perron",
        "status": "ok",
        "ok": True,
        "wall_s": wall_s,
        "peak_container_bytes": peak_bytes,
        "operator_sha256": op_meta["R_sha256"],
        "stack_sha256": op_meta["stack_sha256"],
        "power_sha256": p_meta["power_sha256"],
        "leak_curve_sha256": curve_sha,
        "outputs_sha256": {"perron.json": perron_sha},
    }
    g4.write_json_atomic(out_dir / "receipt.json", receipt)
    return doc
