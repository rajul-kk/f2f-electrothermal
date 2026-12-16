"""G2 stack builder, from gates/g2/dry_stack.py (full file in git history: docs/frozen-code.md)."""
import dataclasses
import hashlib
import importlib.util
import json
import math
import os
from pathlib import Path
import numpy as np
from opentsense.stack import model

TIERS = ("bottom", "upper")   # gates/g2/inspect_tiers.py
ARCHIVE_SHA = "afa5157fb45e0c8038d9dcb4d0e5771ffc2264617829fea1f338df92bb0aee08"
PAD_UM = 52.352
GRIDS = (16, 32)


@dataclasses.dataclass(frozen=True)
class StackParams:
    """Single source of truth for G2 stack material and boundary parameters (A9)."""

    beol_thickness_scale: float = 1.0
    beol_k: float = 2.0
    hybrid_R_mm2K_W: float = 1.2
    si_thickness_scale: float = 1.0
    tim_R_scale: float = 1.0
    lid_widths: int = 3
    cooler_R_K_W: float = 0.5


NOMINAL = StackParams()
SOLVERS = ("ice", "pact", "hotspot")
CONTAINER_MEM_CAP_BYTES = 6 * 1024**3  # 6 GiB container --memory cap
L88_RAM_MULTIPLIER = 1.5  # L88: 1.5x superlinear RAM margin over node-linear estimate
# Measured n16 costs from gates/g2/record/2026-11-22_dry_v3/results/comparison.json (n16/nominal).
V3_COST_PRIOR = {
    "ice": {"nodes": 73728, "peak_bytes": 602603520, "wall_s": 8.81},
    "pact": {"nodes": 76032, "peak_bytes": 878411776, "wall_s": 19.92},
    "hotspot": {"nodes": 78336, "peak_bytes": 1789169664, "wall_s": 33.36},
}


def need(condition, message):
    if not condition:
        raise ValueError(message)


def digest(path):
    h = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for block in iter(lambda: stream.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def verify_digest(path, expected):
    got = digest(path)
    need(got == expected, f"{path}: SHA-256 mismatch: {got}, expected {expected}")
    return got


def atomic_bytes(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".partial")
    with temporary.open("xb") as stream:
        stream.write(data)
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(temporary, path)


def load_module(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def stack_document(stack):
    return {"name": stack.name, "size_um": list(stack.size_um), "grid": list(stack.grid),
            "ambient_K": stack.ambient_K,
            "heat_sink": {"htc": stack.htc, "side": stack.sink_side, "opposite_htc": stack.opposite_htc},
            "materials": {name: dataclasses.asdict(mat) for name, mat in stack.materials.items()},
            "layers": [dataclasses.asdict(layer) for layer in stack.layers]}


def build_stack(n, package_root, *, sublayer_factor=1, params=NOMINAL, name=None):
    """G71 bulk materials and subdivisions; G93 air/interface cv and subtract().

    A9: repeat only G93's packaging pattern: packaged() is coupled to its own
    material factory (including k(T)) and cannot accept G71's linear materials
    or the two different BEOL films. No converter corrections are duplicated.
    """
    need(n in GRIDS, "only the nested 16/32 die grids are supported")
    need(isinstance(sublayer_factor, int) and not isinstance(sublayer_factor, bool) and sublayer_factor >= 1,
         "sublayer_factor must be a positive integer")
    need(isinstance(params, StackParams), "params must be a StackParams instance")
    need(isinstance(params.lid_widths, int) and not isinstance(params.lid_widths, bool) and params.lid_widths >= 2,
         "lid_widths must be an integer >= 2")
    need(((params.lid_widths - 1) * n) % 2 == 0,
         f"centred die offset is not an integer for lid_widths={params.lid_widths}, n={n}")
    need(all(math.isfinite(v) and v > 0 for v in (
        params.beol_thickness_scale, params.beol_k, params.hybrid_R_mm2K_W,
        params.si_thickness_scale, params.tim_R_scale, params.cooler_R_K_W,
    )), "all physical stack parameters must be finite and positive")

    package_root = Path(package_root)
    priors = model.load(package_root / "configs/stacks/g71_3d.yaml")
    g93 = load_module(package_root / "gates/g93/stacks.py", "g2_g93_stacks")
    mats = {m_name: dataclasses.replace(priors.materials[m_name]) for m_name in ("silicon", "tim", "copper")}
    if params.tim_R_scale != 1.0:
        mats["tim"] = dataclasses.replace(mats["tim"], k=mats["tim"].k / params.tim_R_scale)
    mats.update(air=dataclasses.replace(g93.BULK["air"]),
                beol=model.Material(params.beol_k, g93.BEOL_CV),
                hybrid=model.Material(1e-6 / (params.hybrid_R_mm2K_W * 1e-6), g93.CV["hybrid_bond"]))
    prior = {layer.name: layer for layer in priors.layers}
    upper_t = 50 if params.si_thickness_scale == 1.0 else 50 * params.si_thickness_scale
    bottom_t = 100 if params.si_thickness_scale == 1.0 else 100 * params.si_thickness_scale
    upper_beol_t = 0.6 if params.beol_thickness_scale == 1.0 else 0.6 * params.beol_thickness_scale
    bottom_beol_t = 0.7 if params.beol_thickness_scale == 1.0 else 0.7 * params.beol_thickness_scale
    layers = [model.Layer("lid", "copper", 500, n_sub=prior["spreader"].n_sub * sublayer_factor),
              model.Layer("tim", "tim", 25, n_sub=prior["tim"].n_sub * sublayer_factor),
              model.Layer("upper", "silicon", upper_t, die=True, source_um=2, source_side="bottom",
                          n_sub=prior["top"].n_sub * sublayer_factor),
              model.Layer("upper_beol", "beol", upper_beol_t, n_sub=sublayer_factor),
              model.Layer("hybrid", "hybrid", 1, n_sub=sublayer_factor),
              model.Layer("bottom_beol", "beol", bottom_beol_t, n_sub=sublayer_factor),
              model.Layer("bottom", "silicon", bottom_t, die=True, source_um=2, source_side="top",
                          n_sub=prior["bot"].n_sub * sublayer_factor)]
    offset_um = (params.lid_widths - 1) * PAD_UM / 2
    foot = [offset_um, offset_um, PAD_UM, PAD_UM]
    for layer in layers[1:]:
        layer.regions = [model.Region(layer.material, tuple(rect)) for rect in g93.subtract(foot, [])]
        layer.material = "air"
    side = params.lid_widths * PAD_UM
    grid_n = params.lid_widths * n
    stack_name = name or (f"g2_ibex_n{n}" if sublayer_factor == 1 else f"g2_ibex_n{n}v{sublayer_factor}")
    stack = model.Stack(stack_name, (side, side), (grid_n, grid_n), 300,
                        1 / (params.cooler_R_K_W * side**2 * 1e-12), mats, layers).validate()
    # Match the 3D-ICE writer's floor-to-nm arithmetic exactly (A19/A22).
    pitch = math.floor(side / grid_n * 1000) / 1000
    need(abs(pitch * grid_n - side) < 1e-10, "3D-ICE effective grid differs from the common grid")
    return stack


def coarsen_power_map(fine, n_coarse=16):
    """Exact conservative block sum of a nested finer W/cell die map onto the n_coarse die grid."""
    fine = np.asarray(fine, dtype=float)
    need(
        fine.ndim == 2 and fine.shape[0] == fine.shape[1] and fine.shape[0] >= n_coarse and fine.shape[0] % n_coarse == 0,
        "fine power map must be a nested integer multiple of n_coarse",
    )
    need(np.isfinite(fine).all() and np.all(fine >= 0), "fine power map must be finite and nonnegative")
    factor = fine.shape[0] // n_coarse
    coarse = fine.reshape(n_coarse, factor, n_coarse, factor).sum(axis=(1, 3))
    fine_sum = float(fine.sum())
    coarse_sum = float(coarse.sum())
    need(
        abs(coarse_sum - fine_sum) <= 1e-12 * max(1.0, fine_sum),
        f"power coarsening conservation failed: fine={fine_sum:.6e}, coarse={coarse_sum:.6e}",
    )
    return coarse


def load_g3_workload_maps(g3_power_dir, *, expected_corner="tt", n_coarse=16):
    """Authenticate a G3 power record (power_manifest + per-unit receipts + maps_32x32.npz) and coarsen to n_coarse."""
    g3_dir = Path(g3_power_dir)
    man_path = g3_dir / "power_manifest.json"
    man_sha = digest(man_path)
    man = json.loads(man_path.read_text(encoding="utf-8"))
    need(man.get("corner") == expected_corner, f"G3 power corner {man.get('corner')!r} != {expected_corner!r}")
    need(man.get("archive_sha256") == ARCHIVE_SHA, "G3 power_manifest archive_sha256 differs from pinned r1 archive")
    vcd_units = man.get("vcd_units") or {}
    need(vcd_units, "G3 power_manifest has no vcd_units")

    cases = []
    maps_by_case = {}
    for unit_id, meta in vcd_units.items():
        unit_dir = g3_dir / "results" / unit_id
        rec = json.loads((unit_dir / "receipt.json").read_text(encoding="utf-8"))
        need(
            rec.get("ok") is True
            and rec.get("status") == "ok"
            and rec.get("unit_id") == unit_id
            and rec.get("vcd_sha256") == meta.get("vcd_sha256")
            and rec.get("liberty_sha256") == man.get("liberty_sha256"),
            f"G3 power unit {unit_id!r} receipt is failed or disagrees with power_manifest",
        )
        maps_path = unit_dir / "maps_32x32.npz"
        maps_sha = verify_digest(maps_path, rec["maps_sha256"])
        local = {}
        tier_power = {}
        with np.load(maps_path, allow_pickle=False) as npz:
            for tier in TIERS:
                fine = np.asarray(npz[f"{tier}_total_W"], dtype=float)
                coarse = coarsen_power_map(fine, n_coarse)
                leaf_w = float(rec["tier_totals_W"][tier]["total"])
                coarse_w = float(coarse.sum())
                rel_err = abs(coarse_w - leaf_w) / leaf_w if leaf_w > 0 else abs(coarse_w)
                need(rel_err <= 1e-3, f"G3 {unit_id}/{tier}: coarsened sum {coarse_w:.6e} vs leaf {leaf_w:.6e}")
                local[tier] = coarse
                tier_power[tier] = coarse_w
        case_id = unit_id.replace("/", "__")
        need(case_id not in maps_by_case and case_id not in ("control", "nominal", "bar_control_1p10"),
             f"duplicate or reserved workload case_id {case_id!r}")
        maps_by_case[case_id] = local
        cases.append({
            "case_id": case_id,
            "unit_id": unit_id,
            "program": meta["program"],
            "window_index": meta["window_index"],
            "vcd_sha256": meta["vcd_sha256"],
            "maps_sha256": maps_sha,
            "tier_power_W": tier_power,
        })
    provenance = {
        "power_manifest_sha256": man_sha,
        "corner": man["corner"],
        "orfs_image": man["orfs_image"],
        "dry_plan_sha256": man["dry_plan_sha256"],
        "liberty_sha256": man["liberty_sha256"],
    }
    return cases, maps_by_case, provenance


def project_cost(
    stack,
    solver,
    *,
    mem_cap_bytes=CONTAINER_MEM_CAP_BYTES,
    ram_multiplier=L88_RAM_MULTIPLIER,
    prior=V3_COST_PRIOR,
):
    """A10/L86/L88: project solver peak RAM at 1.5x node-linear v3 estimate and wall time by node ratio."""
    need(solver in SOLVERS and solver in prior, f"unknown solver {solver!r}")
    need(mem_cap_bytes > 0 and ram_multiplier > 0, "mem_cap_bytes and ram_multiplier must be positive")
    planes = sum(1 for _ in stack.sublayers())
    solver_nodes = math.prod(stack.grid) * (planes + {"ice": 0, "pact": 1, "hotspot": 2}[solver])
    ref = prior[solver]
    scale = solver_nodes / ref["nodes"]
    node_linear_peak_bytes = round(ref["peak_bytes"] * scale)
    projected_peak_bytes = round(node_linear_peak_bytes * ram_multiplier)
    projected_wall_s = float(ref["wall_s"] * scale)
    return {
        "basis": "gates/g2/record/2026-11-22_dry_v3/results/comparison.json (L88 1.5x node-scaled)",
        "solver_grid_nodes": solver_nodes,
        "v3_reference_nodes": ref["nodes"],
        "node_scale": scale,
        "ram_multiplier": float(ram_multiplier),
        "node_linear_peak_bytes": node_linear_peak_bytes,
        "node_linear_peak_gib": node_linear_peak_bytes / (1024**3),
        "projected_peak_bytes": projected_peak_bytes,
        "projected_peak_gib": projected_peak_bytes / (1024**3),
        "cap_bytes": int(mem_cap_bytes),
        "cap_gib": mem_cap_bytes / (1024**3),
        "projected_wall_s": projected_wall_s,
        "exceeds_cap": projected_peak_bytes > mem_cap_bytes,
    }


def cgroup_peak_bytes():
    """A private per-solver container cgroup, not host-wide /proc/meminfo or process RSS."""
    location = Path("/proc/self/cgroup").read_text(encoding="utf-8").strip()
    need(location == "0::/", "peak RAM requires a private cgroup v2 namespace")
    return int(Path("/sys/fs/cgroup/memory.peak").read_text(encoding="utf-8").strip())
