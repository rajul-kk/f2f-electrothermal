"""`f2fet stack` and `f2fet power` commands.

Reuses gates/g2/dry_stack.py (build_stack, StackParams, stack_document,
load_g3_workload_maps) and gates/g4/dry_loop.py (load_g3_unit_power,
coarsen_power_map) unchanged.
"""

from __future__ import annotations

import dataclasses
import math
from pathlib import Path

import numpy as np
import yaml
from opentsense.stack import model

from . import (
    check_sha256_format,
    default_opentsense_root,
    load_g2,
    load_g4,
    verify_optional_sha,
    write_sha256_sidecar,
)

# Cu + SiO2 fill properties for model.bond_material (from opentsense/gates/g93/stacks.py).
_CU_K = 400.0
_CU_CV = 3.45e6
_OX_K = 1.4
_OX_CV = 1.6e6
GRIDS = (16, 32, 64)   # die cells per side; 64 is G2's n16 stack on a finer lateral grid
G3_MAP_N = 32          # G3 records power at 32 x 32 per die


def _finite_pos(value: float, name: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or value <= 0:
        raise ValueError(f"{name} must be finite and > 0, got {value!r}")
    return float(value)


def build_f2f_stack(out_dir: Path, **kwargs) -> dict:
    """Build a folded F2F stack and write stack.yaml, stack.yaml.sha256, and stack_meta.json."""
    stack, meta = _f2f_stack(**kwargs)
    return _write_stack(out_dir, stack, {**meta, "variant": "f2f"})


def build_m3d_stack(
    out_dir: Path,
    *,
    film_um: float = 0.1,
    film_k: float = 65.0,
    ild_um: float = 0.1,
    ild_k: float = 1.38,
    miv_fraction: float = 0.0,
    name: str | None = None,
    **kwargs,
) -> dict:
    """Monolithic 3D variant of the F2F stack (values: docs/m3d-params.md): the upper tier is a thin silicon film,
    face up under its own BEOL, and an ILD with MIV copper columns at miv_fraction replaces the hybrid bond."""
    if kwargs.keys() & {"hybrid_R_mm2K_W", "bond_metal_fraction", "si_thickness_scale"}:
        raise ValueError("hybrid bond and upper-die thickness options do not apply to the M3D stack")
    for value, label in ((film_um, "film_um"), (film_k, "film_k"), (ild_um, "ild_um"), (ild_k, "ild_k")):
        _finite_pos(value, label)
    if isinstance(miv_fraction, bool) or not 0.0 <= miv_fraction < 1.0:
        raise ValueError(f"miv_fraction must be in [0, 1), got {miv_fraction!r}")
    stack, meta = _f2f_stack(**kwargs)
    by = {layer.name: layer for layer in stack.layers}

    def recast(layer, material, **changes):
        regions = [dataclasses.replace(r, material=material) for r in layer.regions]
        return dataclasses.replace(layer, regions=regions, **changes)

    film = recast(by["upper"], "silicon_film", thickness_um=film_um, source_um=film_um / 2, source_side="top")
    ild = recast(by["hybrid"], "ild", name="ild", thickness_um=ild_um)
    mats = dict(stack.materials)
    mats["silicon_film"] = model.Material(film_k, mats["silicon"].cv)
    mats["ild"] = model.bond_material(_CU_K, ild_k, miv_fraction, _CU_CV, _OX_CV)
    layers = [by[k] for k in ("lid", "tim", "upper_beol")] + [film, ild] + [by[k] for k in ("bottom_beol", "bottom")]
    stack = dataclasses.replace(stack, name=name or f"m3d_ibex_n{meta['n']}", materials=mats, layers=layers).validate()
    m3d = {"film_um": film_um, "film_k": film_k, "ild_um": ild_um, "ild_k": ild_k, "miv_fraction": miv_fraction}
    return _write_stack(out_dir, stack, {**meta, "variant": "m3d", "m3d": m3d})


def _f2f_stack(
    *,
    n: int = 16,
    sublayer_factor: int = 1,
    die_side_um: float | None = None,
    beol_thickness_scale: float = 1.0,
    beol_k: float = 2.0,
    hybrid_R_mm2K_W: float | None = None,
    bond_metal_fraction: float | None = None,
    si_thickness_scale: float = 1.0,
    tim_R_scale: float = 1.0,
    lid_widths: int = 3,
    cooler_R_K_W: float = 0.5,
    name: str | None = None,
    package_root: Path | None = None,
):
    """The folded F2F stack in memory, and its build metadata."""
    g2 = load_g2()

    if hybrid_R_mm2K_W is not None and bond_metal_fraction is not None:
        raise ValueError("specify at most one of hybrid_R_mm2K_W and bond_metal_fraction")
    if bond_metal_fraction is not None:
        if (
            isinstance(bond_metal_fraction, bool)
            or not isinstance(bond_metal_fraction, (int, float))
            or not math.isfinite(bond_metal_fraction)
            or not (0.0 <= bond_metal_fraction <= 1.0)
        ):
            raise ValueError(f"bond_metal_fraction must be in [0, 1], got {bond_metal_fraction!r}")
    if die_side_um is not None:
        die_side_um = _finite_pos(die_side_um, "die_side_um")
    if n not in GRIDS:
        raise ValueError(f"n must be 16, 32 or 64, got {n!r}")

    params = g2.StackParams(
        beol_thickness_scale=beol_thickness_scale,
        beol_k=beol_k,
        hybrid_R_mm2K_W=g2.NOMINAL.hybrid_R_mm2K_W if hybrid_R_mm2K_W is None else hybrid_R_mm2K_W,
        si_thickness_scale=si_thickness_scale,
        tim_R_scale=tim_R_scale,
        lid_widths=lid_widths,
        cooler_R_K_W=cooler_R_K_W,
    )
    pkg_root = default_opentsense_root() if package_root is None else Path(package_root)
    # G2 builds only its recorded 16/32 grids; n only sets the grid and the default name there.
    g2_n = n if n in g2.GRIDS else g2.GRIDS[0]
    stack = g2.build_stack(g2_n, pkg_root, sublayer_factor=sublayer_factor, params=params, name=name)
    if n != g2_n:
        grid_n = params.lid_widths * n
        default = f"g2_ibex_n{n}" if sublayer_factor == 1 else f"g2_ibex_n{n}v{sublayer_factor}"
        stack = dataclasses.replace(stack, name=name or default, grid=(grid_n, grid_n)).validate()
        side = stack.size_um[0]
        if abs(math.floor(side / grid_n * 1000) / 1000 * grid_n - side) >= 1e-10:
            raise ValueError(f"3D-ICE effective grid differs from common grid for n={n}")

    effective_die_um = g2.PAD_UM if die_side_um is None else die_side_um
    if die_side_um is not None and die_side_um != g2.PAD_UM:
        side = params.lid_widths * die_side_um
        grid_n = params.lid_widths * n
        offset_um = (params.lid_widths - 1) * die_side_um / 2.0
        foot = (offset_um, offset_um, die_side_um, die_side_um)
        layers = []
        for layer in stack.layers:
            if layer.regions:
                regions = [model.Region(r.material, foot) for r in layer.regions]
                layers.append(dataclasses.replace(layer, regions=regions))
            else:
                layers.append(layer)
        stack = dataclasses.replace(
            stack,
            size_um=(side, side),
            htc=1.0 / (params.cooler_R_K_W * side**2 * 1e-12),
            layers=layers,
        ).validate()
        pitch = math.floor(side / grid_n * 1000) / 1000
        if abs(pitch * grid_n - side) >= 1e-10:
            raise ValueError(
                f"3D-ICE effective grid differs from common grid for die_side_um={die_side_um}, n={n}, "
                f"lid_widths={params.lid_widths} (pitch={pitch}, side={side})"
            )

    if bond_metal_fraction is not None:
        mats = dict(stack.materials)
        mats["hybrid"] = model.bond_material(_CU_K, _OX_K, float(bond_metal_fraction), _CU_CV, _OX_CV)
        stack = dataclasses.replace(stack, materials=mats).validate()

    meta = {
        "n": int(n),
        "sublayer_factor": int(sublayer_factor),
        "die_side_um": float(effective_die_um),
        "params": dataclasses.asdict(params),
        "bond_metal_fraction": None if bond_metal_fraction is None else float(bond_metal_fraction),
    }
    return stack, meta


def _write_stack(out_dir: Path, stack, meta: dict) -> dict:
    """Write stack.yaml (round-trip checked), its sha256 sidecar and stack_meta.json; return the metadata."""
    g2, g4 = load_g2(), load_g4()
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    stack_path = out_dir / "stack.yaml"
    g4.atomic_bytes(stack_path, yaml.safe_dump(g2.stack_document(stack), sort_keys=False).encode("utf-8"))
    model.load(stack_path)  # round-trip contract check
    stack_sha = g4.digest_file(stack_path)
    write_sha256_sidecar(stack_path, stack_sha)
    meta = {"name": stack.name, "stack_yaml": stack_path.name, "stack_sha256": stack_sha, **meta,
            "grid": list(stack.grid), "size_um": list(stack.size_um),
            "thermal_planes": sum(1 for _ in stack.sublayers())}
    g4.write_json_atomic(out_dir / "stack_meta.json", meta)
    return meta


def _write_power_bundle(
    out_dir: Path,
    bottom_dyn: np.ndarray,
    upper_dyn: np.ndarray,
    bottom_leak: np.ndarray,
    upper_leak: np.ndarray,
    extra_meta: dict,
) -> dict:
    g4 = load_g4()
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    b_dyn = np.asarray(bottom_dyn, dtype=np.float64)
    u_dyn = np.asarray(upper_dyn, dtype=np.float64)
    b_lk = np.asarray(bottom_leak, dtype=np.float64)
    u_lk = np.asarray(upper_leak, dtype=np.float64)
    n = b_dyn.shape[0]
    for arr, label in ((b_dyn, "bottom_dyn"), (u_dyn, "upper_dyn"), (b_lk, "bottom_leak"), (u_lk, "upper_leak")):
        if arr.shape != (n, n) or not np.isfinite(arr).all() or np.any(arr < 0):
            raise ValueError(f"{label}: expected finite nonnegative ({n}, {n}) array, got shape {arr.shape}")
    b_tot = b_dyn + b_lk
    u_tot = u_dyn + u_lk

    npz_path = out_dir / "power.npz"
    g4.write_npz_atomic(
        npz_path,
        bottom_dyn_W=b_dyn,
        upper_dyn_W=u_dyn,
        bottom_leak_W=b_lk,
        upper_leak_W=u_lk,
        bottom_total_W=b_tot,
        upper_total_W=u_tot,
        n=np.array(n, dtype=np.int64),
    )
    power_sha = g4.digest_file(npz_path)
    write_sha256_sidecar(npz_path, power_sha)
    meta = {
        **extra_meta,
        "n": int(n),
        "power_npz": npz_path.name,
        "power_sha256": power_sha,
        "tier_power_W": {
            "bottom": {"dyn": float(b_dyn.sum()), "leak": float(b_lk.sum()), "total": float(b_tot.sum())},
            "upper": {"dyn": float(u_dyn.sum()), "leak": float(u_lk.sum()), "total": float(u_tot.sum())},
        },
        "total_W": float(b_tot.sum() + u_tot.sum()),
    }
    g4.write_json_atomic(out_dir / "power_meta.json", meta)
    return meta


def _g3_load_n(n: int) -> int:
    """The grid G3 maps are loaded at: n itself up to G3_MAP_N, else G3_MAP_N (n must then be a multiple of it)."""
    if n > G3_MAP_N and n % G3_MAP_N:
        raise ValueError(f"n={n} above {G3_MAP_N} must be a multiple of {G3_MAP_N}")
    return min(n, G3_MAP_N)


def _split_to(a, n_g3: int, n: int) -> np.ndarray:
    """Spread each n_g3 x n_g3 cell's power evenly over its (n/n_g3)^2 sub-cells (identity when n == n_g3)."""
    split = np.full((n // n_g3, n // n_g3), (n_g3 / n) ** 2)
    return np.kron(np.asarray(a, dtype=np.float64).reshape(n_g3, n_g3), split)


def build_power_g3(
    g3_dir: Path,
    unit_id: str,
    out_dir: Path,
    *,
    n: int = 16,
    power_source: str | None = None,
    manifest_sha: str | None = None,
) -> dict:
    """Authenticate one G3 unit via dry_loop.load_g3_unit_power and write n x n tier maps."""
    g4 = load_g4()
    if not isinstance(n, int) or isinstance(n, bool) or n <= 0:
        raise ValueError(f"n must be a positive integer, got {n!r}")
    if power_source is None and manifest_sha is None:
        raise ValueError("G3 power requires --power-source or --manifest-sha to authenticate power_manifest.json")
    if power_source is not None:
        if power_source not in g4.G3_POWER_SOURCES:
            raise ValueError(f"unknown power_source {power_source!r}; expected one of {sorted(g4.G3_POWER_SOURCES)}")
        pinned_sha, corner_note, power_label, allowed_units = g4.G3_POWER_SOURCES[power_source]
        if manifest_sha is not None and check_sha256_format(manifest_sha, "manifest_sha") != pinned_sha:
            raise ValueError(f"manifest_sha {manifest_sha} disagrees with {power_source} pin {pinned_sha}")
        if unit_id not in allowed_units:
            raise ValueError(f"unit {unit_id!r} is not in power source {power_source!r}")
        expected_sha = pinned_sha
    else:
        expected_sha = check_sha256_format(manifest_sha, "manifest_sha")
        corner_note, power_label = None, None

    n_g3 = _g3_load_n(n)
    dyn, leak_anchor, g3_meta = g4.load_g3_unit_power(
        Path(g3_dir), unit_id, n_coarse=n_g3, expected_manifest_sha=expected_sha
    )
    half = n_g3 * n_g3
    extra = {
        "mode": "g3",
        "unit_id": unit_id,
        "power_source": power_source,
        "power_label": power_label,
        "leakage_corner": corner_note,
        "power_manifest_sha256": g3_meta["power_manifest_sha256"],
        "maps_sha256": g3_meta["maps_sha256"],
        "coarsening_rel_err": g3_meta["coarsening_rel_err"],
        "g3_tier_totals_W": g3_meta["tier_totals_W"],
        "grid_resample": f"G3 maps loaded at {n_g3}x{n_g3}, written at {n}x{n}",
    }
    maps = [_split_to(a, n_g3, n) for a in (dyn[:half], dyn[half:], leak_anchor[:half], leak_anchor[half:])]
    return _write_power_bundle(out_dir, *maps, extra)


def build_power_g3_all(
    g3_dir: Path,
    out_dir: Path,
    *,
    n: int = 16,
    corner: str = "tt",
    manifest_sha: str | None = None,
) -> dict:
    """Authenticate a G3 record via dry_stack.load_g3_workload_maps and write per-unit n x n total maps."""
    g2 = load_g2()
    g4 = load_g4()
    if not isinstance(n, int) or isinstance(n, bool) or n <= 0:
        raise ValueError(f"n must be a positive integer, got {n!r}")
    g3_dir = Path(g3_dir)
    if manifest_sha is not None:
        verify_optional_sha(g3_dir / "power_manifest.json", manifest_sha, label="manifest_sha")
    n_g3 = _g3_load_n(n)
    cases, maps_by_case, provenance = g2.load_g3_workload_maps(g3_dir, expected_corner=corner, n_coarse=n_g3)
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    written = []
    for entry in cases:
        cid = entry["case_id"]
        local = maps_by_case[cid]
        unit_out = out_dir / cid
        unit_out.mkdir(parents=True, exist_ok=True)
        npz_path = unit_out / "power_total.npz"
        g4.write_npz_atomic(
            npz_path,
            bottom_total_W=_split_to(local["bottom"], n_g3, n),
            upper_total_W=_split_to(local["upper"], n_g3, n),
            n=np.array(n, dtype=np.int64),
        )
        sha = g4.digest_file(npz_path)
        write_sha256_sidecar(npz_path, sha)
        written.append({**entry, "power_total_npz": f"{cid}/power_total.npz", "power_total_sha256": sha})
    index = {"mode": "g3-all", "n": int(n), "provenance": provenance, "cases": written}
    g4.write_json_atomic(out_dir / "power_index.json", index)
    return index


def build_power_uniform(
    out_dir: Path,
    *,
    density_W_mm2: float,
    die_side_um: float | None = None,
    n: int = 16,
    bottom_fraction: float = 0.5,
    leak_share: float = 0.0,
) -> dict:
    """Build a uniform n x n two-tier power map at the requested total stack power density (W/mm^2)."""
    g2 = load_g2()
    if not isinstance(n, int) or isinstance(n, bool) or n <= 0:
        raise ValueError(f"n must be a positive integer, got {n!r}")
    density = _finite_pos(density_W_mm2, "density_W_mm2")
    side_um = g2.PAD_UM if die_side_um is None else _finite_pos(die_side_um, "die_side_um")
    for val, label in ((bottom_fraction, "bottom_fraction"), (leak_share, "leak_share")):
        if isinstance(val, bool) or not isinstance(val, (int, float)) or not math.isfinite(val) or not (0.0 <= val <= 1.0):
            raise ValueError(f"{label} must be in [0, 1], got {val!r}")

    area_mm2 = (side_um * 1e-3) ** 2
    total_W = density * area_mm2
    cells = n * n
    b_total = np.full((n, n), (total_W * bottom_fraction) / cells, dtype=np.float64)
    u_total = np.full((n, n), (total_W * (1.0 - bottom_fraction)) / cells, dtype=np.float64)
    b_dyn = (1.0 - leak_share) * b_total
    u_dyn = (1.0 - leak_share) * u_total
    b_lk = leak_share * b_total
    u_lk = leak_share * u_total

    got_total = float(b_dyn.sum() + u_dyn.sum() + b_lk.sum() + u_lk.sum())
    if abs(got_total - total_W) > 1e-12 * max(1.0, total_W):
        raise ValueError(f"uniform power conservation failed: {got_total} vs {total_W}")

    extra = {
        "mode": "uniform",
        "density_W_mm2": density,
        "die_side_um": float(side_um),
        "die_area_mm2": area_mm2,
        "bottom_fraction": float(bottom_fraction),
        "leak_share": float(leak_share),
    }
    return _write_power_bundle(out_dir, b_dyn, u_dyn, b_lk, u_lk, extra)
