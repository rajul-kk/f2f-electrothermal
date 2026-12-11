"""`f2fet sweep` command: Cartesian product of a sweep spec's axes through stack -> power -> operator -> margin."""

from __future__ import annotations

import itertools
import json
import time
from pathlib import Path

import yaml

from . import load_g4, verify_optional_sha, write_sha256_sidecar
from .margin import load_leak_curve, parse_ambients, run_margin
from .operator import SOLVERS, build_or_load_operator
from .perron import run_perron
from .stack_power import build_f2f_stack, build_power_g3, build_power_uniform

_TOP_KEYS = {
    "solver",
    "n",
    "sublayer_factor",
    "ambients",
    "rtol",
    "timeout",
    "power",
    "fixed",
    "axes",
    "include_perron",
}
_STACK_KEYS = {
    "n",
    "sublayer_factor",
    "die_side_um",
    "beol_thickness_scale",
    "beol_k",
    "hybrid_R_mm2K_W",
    "bond_metal_fraction",
    "si_thickness_scale",
    "tim_R_scale",
    "lid_widths",
    "cooler_R_K_W",
}
_POWER_KEYS = {"density_W_mm2", "bottom_fraction", "leak_share", "unit_id"}
_ALLOWED_AXES = _STACK_KEYS | _POWER_KEYS | {"solver"}


def load_sweep_spec(spec_path: Path, *, expected_spec_sha: str | None = None) -> tuple[dict, str]:
    """Load and validate a YAML/JSON sweep specification, verifying optional SHA-256."""
    spec_path = Path(spec_path)
    if not spec_path.is_file():
        raise ValueError(f"missing sweep spec: {spec_path}")
    spec_sha = verify_optional_sha(spec_path, expected_spec_sha, label="spec_sha")
    doc = yaml.safe_load(spec_path.read_text(encoding="utf-8"))
    if not isinstance(doc, dict):
        raise ValueError(f"{spec_path}: sweep spec must be a mapping")
    unknown_top = set(doc) - _TOP_KEYS
    if unknown_top:
        raise ValueError(f"{spec_path}: unknown top-level key(s): {sorted(unknown_top)}")

    axes = doc.get("axes")
    if not isinstance(axes, dict) or not axes:
        raise ValueError(f"{spec_path}: 'axes' must be a non-empty mapping of axis -> list of values")
    unknown_axes = set(axes) - _ALLOWED_AXES
    if unknown_axes:
        raise ValueError(f"{spec_path}: unsupported sweep axis key(s): {sorted(unknown_axes)}")
    for k, vals in axes.items():
        if not isinstance(vals, list) or not vals:
            raise ValueError(f"{spec_path}: axis {k!r} must be a non-empty list")

    fixed = doc.get("fixed") or {}
    if not isinstance(fixed, dict):
        raise ValueError(f"{spec_path}: 'fixed' must be a mapping")
    unknown_fixed = set(fixed) - _ALLOWED_AXES
    if unknown_fixed:
        raise ValueError(f"{spec_path}: unsupported fixed key(s): {sorted(unknown_fixed)}")
    overlap = set(fixed) & set(axes)
    if overlap:
        raise ValueError(f"{spec_path}: key(s) present in both 'fixed' and 'axes': {sorted(overlap)}")

    pwr = doc.get("power") or {}
    if not isinstance(pwr, dict) or pwr.get("mode") not in ("uniform", "g3"):
        raise ValueError(f"{spec_path}: 'power.mode' must be 'uniform' or 'g3'")

    solver = doc.get("solver", "pact")
    if solver not in SOLVERS:
        raise ValueError(f"{spec_path}: unsupported solver {solver!r}")
    if "solver" in axes and any(s not in SOLVERS for s in axes["solver"]):
        raise ValueError(f"{spec_path}: axes.solver contains unsupported value")

    return doc, spec_sha


def _cell_summary(margin_doc: dict) -> dict:
    out = {}
    for amb_name, a in margin_doc["ambients"].items():
        certs = a["certificates"]
        out[amb_name] = {
            "T_amb_K": a["T_amb_K"],
            "s_star_stack": a["stack"]["s_star"],
            "s_star_bottom": a["bottom"]["s_star"],
            "s_star_upper": a["upper"]["s_star"],
            "bottom_peak_K": a["nominal"]["bottom_peak_K"],
            "upper_peak_K": a["nominal"]["upper_peak_K"],
            "rho_nominal": a["nominal"]["rho"],
            "newton_picard_max_abs_K": a["nominal"]["newton_picard_max_abs_K"],
            "certificates_ok": bool(
                certs["all_converged_have_upper_solution"]
                and certs["all_runaway_have_tarski"]
                and certs["not_converged_probes"] == 0
            ),
        }
    return out


def run_sweep(
    spec_path: Path,
    leak_curve_path: Path,
    out_dir: Path,
    *,
    cache_dir: Path | None = None,
    g3_dir: Path | None = None,
    power_source: str | None = None,
    manifest_sha: str | None = None,
    package_root: Path | None = None,
    expected_spec_sha: str | None = None,
    expected_leak_curve_sha: str | None = None,
    include_perron: bool = False,
    build_fn=None,
    memory_peak=None,
    image: str | None = None,
    mem_cap_bytes: int | None = None,
) -> dict:
    """Run the Cartesian product of axes in spec_path; write one JSON line per cell to cells.jsonl."""
    g4 = load_g4()
    spec, spec_sha = load_sweep_spec(spec_path, expected_spec_sha=expected_spec_sha)
    _, _, verified_curve_sha = load_leak_curve(leak_curve_path, expected_sha=expected_leak_curve_sha)
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    op_cache = (out_dir / "operator_cache") if cache_dir is None else Path(cache_dir)

    amb_spec = spec.get("ambients")
    amb_map = dict(g4.AMBIENTS_K) if amb_spec is None else parse_ambients(amb_spec)
    rtol = float(spec.get("rtol", 1e-4))
    timeout = float(spec.get("timeout", 900.0))
    do_perron = bool(include_perron or spec.get("include_perron", False))
    base_solver = spec.get("solver", "pact")
    base_n = int(spec.get("n", 16))
    base_sub = int(spec.get("sublayer_factor", 1))
    fixed = dict(spec.get("fixed") or {})
    pwr_cfg = dict(spec["power"])
    axes = spec["axes"]
    axis_names = list(axes.keys())
    combos = list(itertools.product(*(axes[k] for k in axis_names)))

    start = time.monotonic()
    rows: list[dict] = []
    ok_count = 0
    for idx, combo in enumerate(combos):
        axis_vals = dict(zip(axis_names, combo))
        cell_id = f"c{idx:04d}"
        cell_dir = out_dir / "cells" / cell_id
        merged = {**fixed, **axis_vals}

        solver = merged.get("solver", base_solver)
        n = int(merged.get("n", base_n))
        sublayer_factor = int(merged.get("sublayer_factor", base_sub))
        stack_kw = {k: merged[k] for k in _STACK_KEYS if k in merged and k not in ("n", "sublayer_factor")}

        row = {"cell_id": cell_id, "axes": axis_vals, "solver": solver, "status": "failed"}
        try:
            st_meta = build_f2f_stack(
                cell_dir / "stack",
                n=n,
                sublayer_factor=sublayer_factor,
                package_root=package_root,
                **stack_kw,
            )
            if pwr_cfg["mode"] == "uniform":
                density = merged.get("density_W_mm2", pwr_cfg.get("density_W_mm2"))
                if density is None:
                    raise ValueError("uniform sweep cell requires density_W_mm2 in power or axes")
                pw_meta = build_power_uniform(
                    cell_dir / "power",
                    density_W_mm2=float(density),
                    die_side_um=st_meta["die_side_um"],
                    n=n,
                    bottom_fraction=float(merged.get("bottom_fraction", pwr_cfg.get("bottom_fraction", 0.5))),
                    leak_share=float(merged.get("leak_share", pwr_cfg.get("leak_share", 0.0))),
                )
            else:
                if g3_dir is None:
                    raise ValueError("g3 power mode in sweep requires --g3-dir")
                uid = merged.get("unit_id", pwr_cfg.get("unit_id"))
                if uid is None:
                    raise ValueError("g3 sweep cell requires unit_id in power or axes")
                pw_meta = build_power_g3(
                    g3_dir,
                    str(uid),
                    cell_dir / "power",
                    n=n,
                    power_source=power_source or pwr_cfg.get("power_source"),
                    manifest_sha=manifest_sha or pwr_cfg.get("manifest_sha"),
                )

            ok_op, op_rec = build_or_load_operator(
                cell_dir / "stack" / "stack.yaml",
                solver=solver,
                out_dir=cell_dir / "operator",
                cache_dir=op_cache,
                expected_stack_sha=st_meta["stack_sha256"],
                timeout=timeout,
                build_fn=build_fn,
                memory_peak=memory_peak,
                image=image,
                mem_cap_bytes=mem_cap_bytes,
            )
            row.update(
                stack_sha256=st_meta["stack_sha256"],
                power_sha256=pw_meta["power_sha256"],
                cache_key=op_rec.get("cache_key"),
                cache_hit=op_rec.get("cache_hit"),
                operator_wall_s=op_rec.get("wall_s"),
                operator_peak_bytes=op_rec.get("peak_container_bytes"),
            )
            if not ok_op:
                row["status"] = op_rec.get("status", "failed")
                row["error"] = op_rec.get("error") or op_rec.get("refusal_reason")
            else:
                t_m0 = time.monotonic()
                mg_doc = run_margin(
                    cell_dir / "operator",
                    cell_dir / "power",
                    leak_curve_path,
                    cell_dir / "margin",
                    ambients=amb_map,
                    rtol=rtol,
                    expected_operator_sha=op_rec["R_sha256"],
                    expected_stack_sha=st_meta["stack_sha256"],
                    expected_power_sha=pw_meta["power_sha256"],
                    expected_leak_curve_sha=expected_leak_curve_sha,
                    memory_peak=memory_peak,
                )
                row.update(
                    status="ok",
                    operator_sha256=op_rec["R_sha256"],
                    leak_curve_sha256=mg_doc["leak_curve_sha256"],
                    margin_wall_s=time.monotonic() - t_m0,
                    ambients=_cell_summary(mg_doc),
                    margin_json=f"cells/{cell_id}/margin/margin.json",
                )
                if do_perron:
                    pr_doc = run_perron(
                        cell_dir / "operator",
                        cell_dir / "power",
                        leak_curve_path,
                        cell_dir / "perron",
                        ambients=amb_map,
                        expected_operator_sha=op_rec["R_sha256"],
                        expected_stack_sha=st_meta["stack_sha256"],
                        expected_power_sha=pw_meta["power_sha256"],
                        expected_leak_curve_sha=expected_leak_curve_sha,
                        memory_peak=memory_peak,
                    )
                    row["perron"] = {k: v["summary"] for k, v in pr_doc["ambients"].items()}
                ok_count += 1
        except Exception as exc:  # noqa: BLE001 - record failed cell without dropping others
            row["error"] = f"{type(exc).__name__}: {exc}"
        rows.append(row)

    jsonl_path = out_dir / "cells.jsonl"
    jsonl_bytes = "".join(json.dumps(r, allow_nan=False) + "\n" for r in rows).encode("utf-8")
    g4.atomic_bytes(jsonl_path, jsonl_bytes)
    jsonl_sha = g4.digest_file(jsonl_path)
    write_sha256_sidecar(jsonl_path, jsonl_sha)

    mem_fn = g4.cgroup_peak_bytes if memory_peak is None else memory_peak
    try:
        peak_bytes = mem_fn()
    except (OSError, ValueError):
        peak_bytes = None

    receipt = {
        "stage": "sweep",
        "status": "ok" if ok_count == len(rows) else "partial",
        "ok": ok_count == len(rows),
        "spec_sha256": spec_sha,
        "leak_curve_sha256": verified_curve_sha,
        "axes": axes,
        "total_cells": len(rows),
        "ok_cells": ok_count,
        "failed_cells": len(rows) - ok_count,
        "wall_s": time.monotonic() - start,
        "peak_container_bytes": peak_bytes,
        "outputs_sha256": {"cells.jsonl": jsonl_sha},
    }
    g4.write_json_atomic(out_dir / "sweep_receipt.json", receipt)
    return receipt
