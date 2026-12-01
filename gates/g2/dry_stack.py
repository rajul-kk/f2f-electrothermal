"""G2 dry adapter: sealed r1 placement -> conservative W/cell maps and one SI stack.

This is footprint-area placeholder power, not an electrical power estimate. Arrays
are [y, x], from the lower-left edge. Boundary cells integrate only real component
area; the 29 nm high-edge padding receives no source power. Solvers homogenise a
boundary cell over its full area (a recorded boundary approximation).

Lints applied: A2, A3, A9, A10, A14, A19, A21, A22, L22, L23, L31,
L42, L62, L85. Raster cost is O(components + intersected cells), memory
O(components + n**2); archive copying and manifests stream their input bytes.
"""

import argparse
import dataclasses
import hashlib
import importlib.util
import io
import itertools
import json
import math
import os
import re
import sys
import tarfile
import time
from decimal import Decimal
from pathlib import Path

import inspect_tiers
import numpy as np
import yaml
from opentsense.stack import model

ARCHIVE_SHA = "afa5157fb45e0c8038d9dcb4d0e5771ffc2264617829fea1f338df92bb0aee08"
PIN3D_COMMIT = "51a19d6ffa8e4483a1a3357fb69c5038d720b0b8"
IMAGE = "sha256:76e2685256694157a3b1937008377de4f8554be7b712776f88dbbde878716e98"
ADD_LAYERS_SHA = "ee3ca9c1241ed36f9170bd3761009cb7712c344da79d7e5f21f42a4860a9a950"
TECH_SHA = "81f54ec5bcb06fa7dbb03d5036a65bac7f3231cb41485ce26e34ab242110bd1d"
CONFIG_SHA = "e331a03addecde361252cb46d6a0bc4333559a1416270062762eba79bb5f40c5"
CELL_SHA = {"bottom": "1241b735f89e48b34896df7628fca5ab29f220c22de7503f0a2515d505a64945",
            "upper": "740ed2ea3f25ce49534ae5cc40c9c2ffa457e62ad1bdc787f77a15aa0835d7a9"}
MEMBER_ROOT = "results/asap7_3D/ibex/openroad/"
MEMBERS = tuple(MEMBER_ROOT + "6_final." + ext for ext in ("def", "odb", "v", "spef", "sdc"))
DIE_UM = 52.323
PAD_UM = 52.352
TOTAL_W = 0.0213  # r1 final summary, cited in gates/g2/draft.md
GRIDS = (16, 32)
CASE_SPECS = {"n16": (16, 1), "n32": (32, 1), "n16v2": (16, 2), "n16v3": (16, 3)}
CASES = tuple(CASE_SPECS)
# (base, refined): lateral n16->n32, vertical n16->n16v2->n16v3 (owner, 22 Nov: one more vertical step).
MESH_TRANSITIONS = (("n16", "n32"), ("n16", "n16v2"), ("n16", "n16v3"), ("n16v2", "n16v3"))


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

# 14 one-at-a-time sensitivity cases on n16 (gates/g2/draft.md lines 30-32 and 45).
SENS_SPECS = {
    "nominal": {},
    "beol_t_0p5": {"beol_thickness_scale": 0.5},
    "beol_t_2p0": {"beol_thickness_scale": 2.0},
    "beol_k_1": {"beol_k": 1.0},
    "beol_k_6": {"beol_k": 6.0},
    "hybrid_R_2p5": {"hybrid_R_mm2K_W": 2.5},
    "si_t_0p5": {"si_thickness_scale": 0.5},
    "si_t_2p0": {"si_thickness_scale": 2.0},
    "tim_R_0p5": {"tim_R_scale": 0.5},
    "tim_R_2p0": {"tim_R_scale": 2.0},
    "lid_w_2": {"lid_widths": 2},
    "lid_w_4": {"lid_widths": 4},
    "cooler_R_0p25": {"cooler_R_K_W": 0.25},
    "cooler_R_1p0": {"cooler_R_K_W": 1.0},
}
SENS_CASES = tuple(SENS_SPECS)
ALL_CASES = tuple(dict.fromkeys((*CASES, *SENS_CASES)))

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


def write_json(path, data):
    atomic_bytes(path, (json.dumps(data, indent=2, allow_nan=False) + "\n").encode("utf-8"))


def write_npz(path, arrays):
    data = io.BytesIO()
    np.savez_compressed(data, **arrays)
    atomic_bytes(path, data.getvalue())


def tree_hashes(root):
    root = Path(root)
    need(not any(p.is_symlink() for p in root.rglob("*")), "input tree contains symlinks")
    return {p.relative_to(root).as_posix(): digest(p) for p in sorted(root.rglob("*")) if p.is_file()}


def check_tree(root, expected):
    need(tree_hashes(root) == expected, "input tree changed (added, removed or edited bytes)")


def load_module(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def hash_listing(text):
    result = {}
    for line in text.splitlines():
        match = re.fullmatch(r"([0-9a-f]{64}) [ *](.+)", line)
        need(match is not None, "malformed SHA-256 listing")
        value, name = match.groups()
        need(name not in result, "duplicate SHA-256 listing entry")
        result[name] = value
    return result


def copy_members(archive, out, expected=ARCHIVE_SHA):
    """Authenticate compressed bytes BEFORE opening any member; never use scratch copies."""
    verify_digest(archive, expected)
    out = Path(out)
    out.mkdir(parents=True, exist_ok=False)
    found = {}
    with tarfile.open(archive, "r|gz") as tar:
        for member in tar:
            if member.name not in MEMBERS:
                continue
            need(member.name not in found and member.isfile() and member.size > 0,
                 f"missing, empty, nonregular or duplicated member: {member.name}")
            target = out / Path(member.name).name
            partial = target.with_name(target.name + ".partial")
            with tar.extractfile(member) as source, partial.open("xb") as destination:
                for block in iter(lambda: source.read(1 << 20), b""):
                    destination.write(block)
            os.replace(partial, target)
            found[member.name] = {"sha256": digest(target), "bytes": target.stat().st_size}
    need(set(found) == set(MEMBERS), "archive lacks required Ibex final members")
    return found


def dimensions(lefs):
    """Use the shared inventory parser; fail on LEF origins this rectangle adapter cannot represent."""
    result = {}
    for tier in inspect_tiers.TIERS:
        text = lefs[tier]
        origins = re.findall(r"^\s*ORIGIN\s+(\S+)\s+(\S+)\s*;", text, re.MULTILINE)
        need(all(Decimal(x) == Decimal(y) == 0 for x, y in origins), "nonzero LEF ORIGIN is unsupported")
        result[tier] = inspect_tiers.lef_sizes(text, tier)
    return result


def rectangles(inventory, sizes):
    """DEF placements are oriented lower-left bounds for these zero-origin LEFs."""
    dbu = inventory["dbu_per_um"]
    lo_x, lo_y, hi_x, hi_y = inventory["diearea_um"]
    rows = []
    for name, entry in inventory["instances"].items():
        w, h = map(float, sizes[entry["tier"]][entry["master"]])
        if entry["orientation"] in ("E", "W", "FE", "FW"):
            w, h = h, w
        x, y = (v / dbu for v in entry["location_dbu"])
        need(lo_x <= x and lo_y <= y and x + w <= hi_x + 1e-10 and y + h <= hi_y + 1e-10,
             f"{name}: oriented footprint outside DIEAREA")
        rows.append({"name": name, **entry, "rect_um": [x - lo_x, y - lo_y, w, h]})
    need(len(rows) == inventory["declared_components"] and len({r["name"] for r in rows}) == len(rows),
         "L23: footprint population differs from declared components")
    return rows


def area_map(rows, n, *, padded_um=PAD_UM, total_W=TOTAL_W):
    """Exact rectangle/cell intersection, without centroid allocation or edge clipping."""
    need(isinstance(n, int) and n > 0 and math.isfinite(padded_um) and padded_um > 0, "invalid grid")
    need(math.isfinite(total_W) and total_W > 0 and rows, "power and component population must be positive")
    need(len({r["name"] for r in rows}) == len(rows), "duplicate power population")
    maps = {tier: np.zeros((n, n)) for tier in inspect_tiers.TIERS}
    areas = {tier: 0.0 for tier in maps}
    pitch = padded_um / n
    for row in rows:
        x, y, w, h = row["rect_um"]
        need(row["tier"] in maps and all(math.isfinite(v) for v in (x, y, w, h))
             and min(x, y) >= 0 and min(w, h) > 0 and max(x + w, y + h) <= padded_um + 1e-10,
             "invalid footprint or footprint outside padded grid")
        areas[row["tier"]] += w * h
        for i in range(max(0, math.floor(y / pitch)), min(n, math.ceil((y + h) / pitch))):
            dy = max(0.0, min(y + h, (i + 1) * pitch) - max(y, i * pitch))
            for j in range(max(0, math.floor(x / pitch)), min(n, math.ceil((x + w) / pitch))):
                dx = max(0.0, min(x + w, (j + 1) * pitch) - max(x, j * pitch))
                maps[row["tier"]][i, j] += dx * dy
    need(all(v > 0 for v in areas.values()), "both tiers must contain footprint area")
    scale = total_W / math.fsum(areas.values())
    shares = {tier: area * scale for tier, area in areas.items()}
    for tier, power in maps.items():
        power *= scale
        need(abs(float(power.sum()) - shares[tier]) <= 1e-12 * shares[tier],
             f"{tier}: area-overlap power conservation failed")
    return maps, shares


def stack_document(stack):
    return {"name": stack.name, "size_um": list(stack.size_um), "grid": list(stack.grid),
            "ambient_K": stack.ambient_K,
            "heat_sink": {"htc": stack.htc, "side": stack.sink_side, "opposite_htc": stack.opposite_htc},
            "materials": {name: dataclasses.asdict(mat) for name, mat in stack.materials.items()},
            "layers": [dataclasses.asdict(layer) for layer in stack.layers]}


def die_slice(stack):
    """A3/A9: single source of truth deriving (offset_cells, die_n, (row_slice, col_slice), footprint_um) from stack."""
    need(len(stack.size_um) == 2 and math.isclose(stack.size_um[0], stack.size_um[1], rel_tol=0, abs_tol=1e-9),
         "stack must be square")
    side = stack.size_um[0]
    lid_widths = round(side / PAD_UM)
    need(lid_widths >= 1 and abs(lid_widths * PAD_UM - side) < 1e-9,
         f"stack side {side} um is not an integer multiple of PAD_UM={PAD_UM}")
    need(len(stack.grid) == 2 and stack.grid[0] == stack.grid[1] and stack.grid[0] % lid_widths == 0,
         f"stack grid {stack.grid} is not divisible by lid_widths={lid_widths}")
    n = stack.grid[0] // lid_widths
    need(((lid_widths - 1) * n) % 2 == 0,
         f"centred die offset ((lid_widths-1)*n)/2 is not an integer for lid_widths={lid_widths}, n={n}")
    offset = ((lid_widths - 1) * n) // 2
    offset_um = (lid_widths - 1) * PAD_UM / 2
    foot = (offset_um, offset_um, PAD_UM, PAD_UM)
    slc = (slice(offset, offset + n), slice(offset, offset + n))
    return offset, n, slc, foot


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


def embed(stack, local):
    _, _, _, foot = die_slice(stack)
    maps = {tier: stack.place(value, foot) for tier, value in local.items()}
    stack.check_steady(maps)
    for die in stack.dies:
        need(np.all(maps[die.name][stack.material_map(die) != "silicon"] == 0), "power outside silicon")
    return maps


def asymmetric_control(n):
    """A single bottom-tier block at (x=1,y=2) cells in the lower-left corner.

    Unequal indices detect transposition as well as either reflection. Its
    location is independent of a converter's output or a solver's temperature.
    """
    need(n >= 4, "control needs at least four cells per die edge")
    maps = {tier: np.zeros((n, n)) for tier in inspect_tiers.TIERS}
    maps["bottom"][2, 1] = TOTAL_W
    return maps


def validate_fields(fields, stack):
    need(set(fields) == {d.name for d in stack.dies}, "source-layer names differ")
    for field in fields.values():
        need(np.shape(field) == stack.grid[::-1] and np.isfinite(field).all(), "incomplete or nonfinite source field")


def check_control(fields, stack):
    validate_fields(fields, stack)
    offset, _, _, _ = die_slice(stack)
    expected = (offset + 2, offset + 1)
    peak = float(fields["bottom"].max())
    need(peak > stack.ambient_K and peak > float(fields["upper"].max()), "control peak is on the wrong tier")
    hits = np.argwhere(fields["bottom"] == peak)
    need(hits.shape == (1, 2) and tuple(hits[0]) == expected,
         "control peak has wrong corner, origin, handedness or unresolved ties")
    return {"tier": "bottom", "package_row_col": list(expected), "die_row_col": [2, 1], "peak_K": peak}


def support_areas(n):
    """Real-die and padding areas within each padded-grid cell, in square um."""
    pitch = PAD_UM / n
    edges = np.arange(n + 1) * pitch
    active = np.maximum(0, np.minimum(edges[1:], DIE_UM) - edges[:-1])
    area = np.outer(active, active)
    return {"active_area_um2": area, "padding_area_um2": pitch**2 - area}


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
            for tier in inspect_tiers.TIERS:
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


def coarsen_die_field(fine, n_coarse):
    """Area-weighted projection of a nested finer die crop onto the n_coarse die grid."""
    fine = np.asarray(fine, dtype=float)
    need(fine.ndim == 2 and fine.shape[0] == fine.shape[1] and fine.shape[0] > n_coarse and fine.shape[0] % n_coarse == 0,
         "fine field must be a nested integer multiple of n_coarse")
    need(np.isfinite(fine).all(), "fine field must be finite")
    factor = fine.shape[0] // n_coarse
    w_fine = support_areas(fine.shape[0])["active_area_um2"]
    w_blocks = w_fine.reshape(n_coarse, factor, n_coarse, factor)
    f_blocks = fine.reshape(n_coarse, factor, n_coarse, factor)
    w_sum = w_blocks.sum(axis=(1, 3))
    need(np.all(w_sum > 0), "coarsening block has zero active die area")
    return (f_blocks * w_blocks).sum(axis=(1, 3)) / w_sum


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


def pairwise(fields, stack, *, solvers=SOLVERS):
    """Report-only, all pairs on the same die support; 3D-ICE is the relative denominator."""
    solvers = tuple(solvers)
    need(len(solvers) >= 2 and "ice" in solvers and set(fields) == set(solvers),
         "comparison requires 3D-ICE and every expected solver")
    for value in fields.values():
        validate_fields(value, stack)
    _, n, (sy, sx), _ = die_slice(stack)
    weights = support_areas(n)["active_area_um2"]
    support = weights > 0
    out = []
    for die in stack.dies:
        crop = {key: value[die.name][sy, sx] - stack.ambient_K for key, value in fields.items()}
        reference = float(crop["ice"][support].max())
        mean_rise = float(np.average(crop["ice"], weights=weights))
        need(reference > 0 and mean_rise > 0, "unresolved reference rise")
        for a, b in itertools.combinations(solvers, 2):
            delta = abs(float(crop[a][support].max()) - float(crop[b][support].max()))
            rms = float(np.sqrt(np.average((crop[a] - crop[b])**2, weights=weights)))
            out.append({"die": die.name, "pair": [a, b], "absolute_peak_rise_difference_K": delta,
                        "relative_peak_rise_difference": delta / reference,
                        "relative_reference": "3D-ICE peak rise on this die",
                        "field_rms_K": rms, "field_rms_over_ice_mean_rise": rms / mean_rise,
                        "support_um2": float(weights.sum())})
    return out


def mesh_comparison(fields_by_case, stacks_by_case, refused_by_case, *, solvers=SOLVERS):
    """Per-solver, per-die change over each MESH_TRANSITIONS pair present (finer lateral grids area-weighted coarsened)."""
    rows = []
    for base, target in MESH_TRANSITIONS:
        if base not in fields_by_case or target not in fields_by_case:
            continue
        base_stack = stacks_by_case[base]
        _, n_base, (sy_b, sx_b), _ = die_slice(base_stack)
        weights = support_areas(n_base)["active_area_um2"]
        support_base = weights > 0
        target_stack = stacks_by_case[target]
        _, n_target, (sy_t, sx_t), _ = die_slice(target_stack)
        support_target = support_areas(n_target)["active_area_um2"] > 0
        transition = f"{base}->{target}"
        for solver in solvers:
            for die in base_stack.dies:
                if solver not in fields_by_case[base] or solver not in fields_by_case[target]:
                    refusal = refused_by_case.get((target, solver)) or refused_by_case.get((base, solver))
                    need(refusal is not None, f"missing {base}/{target} {solver} field without budget refusal")
                    rows.append({
                        "solver": solver, "die": die.name, "transition": transition,
                        "status": "unmeasured", "reason": "refused-by-budget",
                        "cost_projection": refusal["cost_projection"],
                    })
                    continue
                crop_base = fields_by_case[base][solver][die.name][sy_b, sx_b] - base_stack.ambient_K
                crop_target = fields_by_case[target][solver][die.name][sy_t, sx_t] - target_stack.ambient_K
                peak_base = float(crop_base[support_base].max())
                peak_target = float(crop_target[support_target].max())
                mean_base = float(np.average(crop_base, weights=weights))
                need(peak_base > 0 and mean_base > 0, f"unresolved {base} reference rise")
                if n_target > n_base:
                    projected = coarsen_die_field(crop_target, n_base)
                    coarsening = "area-weighted"
                else:
                    projected = crop_target
                    coarsening = "native"
                peak_diff = abs(peak_target - peak_base)
                rms = float(np.sqrt(np.average((projected - crop_base)**2, weights=weights)))
                rows.append({
                    "solver": solver, "die": die.name, "transition": transition,
                    "status": "measured", "coarsening": coarsening,
                    "base_peak_rise_K": peak_base, "refined_peak_rise_K": peak_target,
                    "signed_peak_rise_change_K": peak_target - peak_base,
                    "absolute_peak_rise_change_K": peak_diff,
                    "relative_peak_rise_change": peak_diff / peak_base,
                    "field_rms_K": rms, "field_rms_over_base_mean_rise": rms / mean_base,
                    "support_um2": float(weights.sum()),
                })
    return rows


def sensitivity_comparison(fields_by_case, stacks_by_case, refused_by_case, cases):
    """Per-case peak rise per solver/die and delta vs nominal (K and %), separate from mesh error."""
    need("nominal" in fields_by_case, "sensitivity comparison requires the nominal reference case")
    peaks = {}
    for case_name in cases:
        stack = stacks_by_case[case_name]
        _, n, (sy, sx), _ = die_slice(stack)
        support = support_areas(n)["active_area_um2"] > 0
        peaks[case_name] = {}
        for die in stack.dies:
            peaks[case_name][die.name] = {}
            for solver in SOLVERS:
                if solver not in fields_by_case[case_name]:
                    refusal = refused_by_case.get((case_name, solver))
                    need(refusal is not None, f"missing {case_name}/{solver} field without budget refusal")
                    peaks[case_name][die.name][solver] = None
                else:
                    crop = fields_by_case[case_name][solver][die.name][sy, sx] - stack.ambient_K
                    peaks[case_name][die.name][solver] = float(crop[support].max())

    deltas = []
    for case_name in cases:
        if case_name == "nominal":
            continue
        for die in stacks_by_case["nominal"].dies:
            for solver in SOLVERS:
                base_val = peaks["nominal"][die.name][solver]
                val = peaks[case_name][die.name][solver]
                if val is None or base_val is None:
                    refusal = refused_by_case.get((case_name, solver)) or refused_by_case.get(("nominal", solver))
                    deltas.append({
                        "case": case_name, "die": die.name, "solver": solver,
                        "status": "unmeasured", "reason": "refused-by-budget",
                        "cost_projection": refusal["cost_projection"] if refusal else None,
                    })
                else:
                    dk = val - base_val
                    deltas.append({
                        "case": case_name, "die": die.name, "solver": solver,
                        "status": "measured",
                        "nominal_peak_rise_K": base_val, "case_peak_rise_K": val,
                        "delta_peak_rise_K": dk, "delta_peak_rise_pct": 100.0 * dk / base_val,
                    })
    return peaks, deltas


def prepare(stage, bundle):
    stage, bundle = Path(stage), Path(bundle)
    bundle.mkdir(parents=True, exist_ok=False)
    initial = tree_hashes(stage)
    seal = (stage / "complete.txt").read_text(encoding="utf-8").splitlines()
    need(seal[0] == "G1 artifacts complete: g1-v1-r1", "not the r1 completion seal")
    sealed = hash_listing("\n".join(seal[1:]))
    need(sealed["flow_results.tgz"] == ARCHIVE_SHA, "seal differs from pinned r1 archive")
    verify_digest(stage / "final_outputs.sha256", sealed["record/final_outputs.sha256"])
    members = copy_members(stage / "flow_results.tgz", bundle / "members")
    finals = hash_listing((stage / "final_outputs.sha256").read_text(encoding="utf-8"))
    for name, receipt in members.items():
        if not name.endswith(".spef"):
            need(receipt["sha256"] == finals[name], f"member differs from sealed final inventory: {name}")
    verify_digest(stage / "add_layers.py", ADD_LAYERS_SHA)
    patcher = load_module(stage / "add_layers.py", "g2_add_layers")
    patched = patcher.build(stage / "pin3d", True, view="direct")
    for name, text in patched.items():
        atomic_bytes(bundle / "reconstructed" / name, text.encode("utf-8"))
    verify_digest(bundle / "reconstructed" / patcher.a7_files("direct", "_add")["lef"], TECH_SHA)
    verify_digest(bundle / "reconstructed" / patcher.CONFIG, CONFIG_SHA)
    lefs = {}
    for tier in inspect_tiers.TIERS:
        path = stage / f"pin3d/platforms/asap7_3D/lef_{tier}/asap7sc7p5t_28_R_1x_220121a.{tier}.lef"
        verify_digest(path, CELL_SHA[tier])
        lefs[tier] = path.read_text(encoding="utf-8")
    sizes = dimensions(lefs)
    inventory = inspect_tiers.inspect((bundle / "members/6_final.def").read_text(encoding="utf-8"), sizes)
    need(inventory["design"] == "ibex_core" and inventory["dbu_per_um"] == 1000
         and inventory["diearea_um"] == [0, 0, DIE_UM, DIE_UM], "unexpected r1 design, units or outline")
    # Independent expected populations from draft.md; never substitute StdCell Area.
    expected = {"bottom": (11316, 65, 1301.01714), "upper": (10910, 60, 1293.94584)}
    for tier, (count, masters, area) in expected.items():
        got = inventory["tiers"][tier]
        need(got["instances"] == count and got["distinct_masters"] == masters
             and math.isclose(got["summed_lef_footprint_um2"], area, rel_tol=1e-12), "r1 tier inventory differs")
    rows = rectangles(inventory, sizes)
    write_json(bundle / "inventory.json", {**inventory, "rectangles": rows})
    area_cache = {n: area_map(rows, n) for n in GRIDS}
    grids = {}
    cases_meta = {}
    for case_name, (n, sublayer_factor) in CASE_SPECS.items():
        local, shares = area_cache[n]
        stack = build_stack(n, stage / "pkg", sublayer_factor=sublayer_factor)
        folder = bundle / case_name
        atomic_bytes(folder / "stack.yaml", yaml.safe_dump(stack_document(stack), sort_keys=False).encode("utf-8"))
        # Exercise the serialized contract actually consumed by all workers.
        loaded = model.load(folder / "stack.yaml")
        write_npz(folder / "power.npz", embed(loaded, local))
        write_npz(folder / "control.npz", embed(loaded, asymmetric_control(n)))
        pitch = PAD_UM / n
        write_npz(folder / "support.npz", support_areas(n))
        meta = {"n": n, "sublayer_factor": sublayer_factor, "grid": list(stack.grid), "die_grid": [n, n],
                "pitch_um": pitch, "footprint_um": [PAD_UM, PAD_UM, PAD_UM, PAD_UM], "tier_power_W": shares,
                "thermal_planes": sum(1 for _ in stack.sublayers())}
        cases_meta[case_name] = meta
        if sublayer_factor == 1:
            grids[str(n)] = meta
    write_json(bundle / "model.json", {"power_model": "LEF footprint area over ALL placed components, including SOURCE TIMING",
               "total_W": TOTAL_W, "die_um": DIE_UM, "padded_die_um": PAD_UM,
               "padding_source_W": 0, "boundary_approximation": "partial-edge cells average only intersected component W over the full cell",
               "hybrid_R_m2K_W": 1.2e-6, "hybrid_k_W_mK": 1e-6 / 1.2e-6,
               "beol_plus_hybrid_R_m2K_W": 0.6e-6 / 2 + 1.2e-6 + 0.7e-6 / 2,
               "package_pattern": "G93 subtract reused; packaging repeated to allow G71 linear materials and distinct BEOL films (A9)",
               "source_sampling": "one 2 um source plane per die; existing converters retain their native sampling conventions",
               "odb_inventory": "member retained and hashed; no independent OpenDB check in the thermal image; no utilization claim",
               "cases": cases_meta, "grids": grids, "members": members})
    check_tree(stage, initial)
    return tree_hashes(bundle)


def prepare_sensitivity(stage, bundle):
    """Build the 14-case one-at-a-time material and boundary sensitivity bundle on n16."""
    stage, bundle = Path(stage), Path(bundle)
    bundle.mkdir(parents=True, exist_ok=False)
    initial = tree_hashes(stage)
    seal = (stage / "complete.txt").read_text(encoding="utf-8").splitlines()
    need(seal[0] == "G1 artifacts complete: g1-v1-r1", "not the r1 completion seal")
    sealed = hash_listing("\n".join(seal[1:]))
    need(sealed["flow_results.tgz"] == ARCHIVE_SHA, "seal differs from pinned r1 archive")
    verify_digest(stage / "final_outputs.sha256", sealed["record/final_outputs.sha256"])
    members = copy_members(stage / "flow_results.tgz", bundle / "members")
    finals = hash_listing((stage / "final_outputs.sha256").read_text(encoding="utf-8"))
    for name, receipt in members.items():
        if not name.endswith(".spef"):
            need(receipt["sha256"] == finals[name], f"member differs from sealed final inventory: {name}")
    verify_digest(stage / "add_layers.py", ADD_LAYERS_SHA)
    patcher = load_module(stage / "add_layers.py", "g2_add_layers")
    patched = patcher.build(stage / "pin3d", True, view="direct")
    for name, text in patched.items():
        atomic_bytes(bundle / "reconstructed" / name, text.encode("utf-8"))
    verify_digest(bundle / "reconstructed" / patcher.a7_files("direct", "_add")["lef"], TECH_SHA)
    verify_digest(bundle / "reconstructed" / patcher.CONFIG, CONFIG_SHA)
    lefs = {}
    for tier in inspect_tiers.TIERS:
        path = stage / f"pin3d/platforms/asap7_3D/lef_{tier}/asap7sc7p5t_28_R_1x_220121a.{tier}.lef"
        verify_digest(path, CELL_SHA[tier])
        lefs[tier] = path.read_text(encoding="utf-8")
    sizes = dimensions(lefs)
    inventory = inspect_tiers.inspect((bundle / "members/6_final.def").read_text(encoding="utf-8"), sizes)
    need(inventory["design"] == "ibex_core" and inventory["dbu_per_um"] == 1000
         and inventory["diearea_um"] == [0, 0, DIE_UM, DIE_UM], "unexpected r1 design, units or outline")
    rows = rectangles(inventory, sizes)
    write_json(bundle / "inventory.json", {**inventory, "rectangles": rows})
    local, shares = area_map(rows, 16)
    control_local = asymmetric_control(16)
    cases_meta = {}
    for case_name, overrides in SENS_SPECS.items():
        params = dataclasses.replace(NOMINAL, **overrides)
        st_name = "g2_ibex_n16" if case_name == "nominal" else f"g2_ibex_n16_{case_name}"
        stack = build_stack(16, stage / "pkg", sublayer_factor=1, params=params, name=st_name)
        folder = bundle / case_name
        atomic_bytes(folder / "stack.yaml", yaml.safe_dump(stack_document(stack), sort_keys=False).encode("utf-8"))
        loaded = model.load(folder / "stack.yaml")
        write_npz(folder / "power.npz", embed(loaded, local))
        write_npz(folder / "control.npz", embed(loaded, control_local))
        write_npz(folder / "support.npz", support_areas(16))
        _, _, _, foot = die_slice(loaded)
        cases_meta[case_name] = {
            "n": 16, "sublayer_factor": 1, "params": dataclasses.asdict(params),
            "grid": list(stack.grid), "die_grid": [16, 16], "pitch_um": PAD_UM / 16,
            "footprint_um": list(foot), "tier_power_W": shares,
            "thermal_planes": sum(1 for _ in stack.sublayers()),
        }
    write_json(bundle / "model.json", {
        "sweep": "one-at-a-time material and boundary sensitivity on n16 (gates/g2/draft.md lines 30-32)",
        "total_W": TOTAL_W, "die_um": DIE_UM, "padded_die_um": PAD_UM,
        "cases": cases_meta, "members": members,
    })
    check_tree(stage, initial)
    return tree_hashes(bundle)


def prepare_workload(stage, g3_power_dir, bundle, *, expected_corner="tt"):
    """Build the G2 gated workload bundle at n16v2: 16 G3 test-window maps, 1.10x PACT control, and placeholder."""
    stage, bundle = Path(stage), Path(bundle)
    bundle.mkdir(parents=True, exist_ok=False)
    initial = tree_hashes(stage)
    seal = (stage / "complete.txt").read_text(encoding="utf-8").splitlines()
    need(seal[0] == "G1 artifacts complete: g1-v1-r1", "not the r1 completion seal")
    sealed = hash_listing("\n".join(seal[1:]))
    need(sealed["flow_results.tgz"] == ARCHIVE_SHA, "seal differs from pinned r1 archive")
    verify_digest(stage / "final_outputs.sha256", sealed["record/final_outputs.sha256"])
    members = copy_members(stage / "flow_results.tgz", bundle / "members")
    finals = hash_listing((stage / "final_outputs.sha256").read_text(encoding="utf-8"))
    for name, receipt in members.items():
        if not name.endswith(".spef"):
            need(receipt["sha256"] == finals[name], f"member differs from sealed final inventory: {name}")
    verify_digest(stage / "add_layers.py", ADD_LAYERS_SHA)
    patcher = load_module(stage / "add_layers.py", "g2_add_layers")
    patched = patcher.build(stage / "pin3d", True, view="direct")
    for name, text in patched.items():
        atomic_bytes(bundle / "reconstructed" / name, text.encode("utf-8"))
    verify_digest(bundle / "reconstructed" / patcher.a7_files("direct", "_add")["lef"], TECH_SHA)
    verify_digest(bundle / "reconstructed" / patcher.CONFIG, CONFIG_SHA)
    lefs = {}
    for tier in inspect_tiers.TIERS:
        path = stage / f"pin3d/platforms/asap7_3D/lef_{tier}/asap7sc7p5t_28_R_1x_220121a.{tier}.lef"
        verify_digest(path, CELL_SHA[tier])
        lefs[tier] = path.read_text(encoding="utf-8")
    sizes = dimensions(lefs)
    inventory = inspect_tiers.inspect((bundle / "members/6_final.def").read_text(encoding="utf-8"), sizes)
    need(inventory["design"] == "ibex_core" and inventory["dbu_per_um"] == 1000
         and inventory["diearea_um"] == [0, 0, DIE_UM, DIE_UM], "unexpected r1 design, units or outline")
    rows = rectangles(inventory, sizes)
    write_json(bundle / "inventory.json", {**inventory, "rectangles": rows})

    workload_cases, maps_by_case, g3_prov = load_g3_workload_maps(g3_power_dir, expected_corner=expected_corner, n_coarse=16)
    placeholder_local, placeholder_shares = area_map(rows, 16)
    stack = build_stack(16, stage / "pkg", sublayer_factor=2)
    folder = bundle / "n16v2"
    atomic_bytes(folder / "stack.yaml", yaml.safe_dump(stack_document(stack), sort_keys=False).encode("utf-8"))
    loaded = model.load(folder / "stack.yaml")
    write_npz(folder / "power.npz", embed(loaded, placeholder_local))
    write_npz(folder / "control.npz", embed(loaded, asymmetric_control(16)))
    write_npz(folder / "support.npz", support_areas(16))

    cases_dir = folder / "cases"
    for entry in workload_cases:
        cid = entry["case_id"]
        write_npz(cases_dir / f"{cid}.npz", embed(loaded, maps_by_case[cid]))

    # Bar-can-fail control (registration.md): first test window scaled by 1.10 in PACT only.
    base_entry = workload_cases[0]
    scaled_local = {t: 1.10 * v for t, v in maps_by_case[base_entry["case_id"]].items()}
    write_npz(cases_dir / "bar_control_1p10.npz", embed(loaded, scaled_local))

    # shortcut: n16v3 ICE/PACT skipped in workload mode (~61 min extra over the 1.5 h budget); add n16v3 dir if a 2.5 h slot is booked.
    write_json(bundle / "model.json", {
        "mode": "workload",
        "mesh_case": "n16v2",
        "n": 16,
        "sublayer_factor": 2,
        "grid": list(stack.grid),
        "die_grid": [16, 16],
        "die_um": DIE_UM,
        "padded_die_um": PAD_UM,
        "thermal_planes": sum(1 for _ in stack.sublayers()),
        "g3_source": g3_prov,
        "workload_cases": workload_cases,
        "bar_control": {
            "case_id": "bar_control_1p10",
            "base_case_id": base_entry["case_id"],
            "base_unit_id": base_entry["unit_id"],
            "scale_factor": 1.10,
            "solver": "pact",
        },
        "placeholder_nominal": {"case_id": "nominal", "total_W": TOTAL_W, "tier_power_W": placeholder_shares},
        "n16v3_status": "skipped-for-budget (~61 min extra over 1.5 h heavy-slot budget)",
        "members": members,
    })
    check_tree(stage, initial)
    return tree_hashes(bundle)


def cgroup_peak_bytes():
    """A private per-solver container cgroup, not host-wide /proc/meminfo or process RSS."""
    location = Path("/proc/self/cgroup").read_text(encoding="utf-8").strip()
    need(location == "0::/", "peak RAM requires a private cgroup v2 namespace")
    return int(Path("/sys/fs/cgroup/memory.peak").read_text(encoding="utf-8").strip())


def solve(
    bundle,
    mesh_case,
    solver,
    case,
    output,
    timeout,
    *,
    run_solver=None,
    memory_peak=cgroup_peak_bytes,
    image=None,
    mem_cap_bytes=CONTAINER_MEM_CAP_BYTES,
):
    from opentsense.thermal import run

    need(mesh_case in ALL_CASES, f"unsupported case {mesh_case!r}; expected one of {ALL_CASES}")
    bundle, output = Path(bundle), Path(output)
    bundle_hashes = tree_hashes(bundle)
    receipt_path = output / "receipt.json"
    # A17: resume only if existing receipt is ok and matches current bundle, image, and artifact bytes.
    if receipt_path.is_file():
        prev = json.loads(receipt_path.read_text(encoding="utf-8"))
        actual = tree_hashes(output)
        actual.pop("receipt.json", None)
        if (
            prev.get("ok") is True
            and prev.get("image") == IMAGE
            and prev.get("mesh_case") == mesh_case
            and prev.get("case") == case
            and prev.get("solver") == solver
            and prev.get("bundle_sha256") == bundle_hashes
            and prev.get("artifacts_sha256") == actual
        ):
            print(f"RESUME {mesh_case}/{case}/{solver}: verified existing receipt matches bundle", flush=True)
            return True

    output.mkdir(parents=True, exist_ok=False)
    case_dir = bundle / mesh_case
    stack = model.load(case_dir / "stack.yaml")
    if case == "control":
        power_path = case_dir / "control.npz"
    elif case == "nominal":
        power_path = case_dir / "power.npz"
    else:
        need("/" not in case and "\\" not in case and ".." not in case, f"invalid case name {case!r}")
        power_path = case_dir / "cases" / f"{case}.npz"
        need(power_path.is_file(), f"missing workload power map {power_path}")
    with np.load(power_path, allow_pickle=False) as data:
        power = {name: data[name] for name in data.files}
    projection = project_cost(stack, solver, mem_cap_bytes=mem_cap_bytes)
    print(
        f"EXPECTED_COST {mesh_case}/{case}/{solver}: solver_nodes={projection['solver_grid_nodes']} "
        f"projected_peak_GiB={projection['projected_peak_gib']:.2f} (1.5x node-linear) "
        f"cap_GiB={projection['cap_gib']:.2f} projected_wall_s={projection['projected_wall_s']:.1f}",
        flush=True,
    )
    record = {"mesh_case": mesh_case, "solver": solver, "case": case, "status": "failed", "ok": False,
              "image": os.environ.get("OPENTSENSE_IMAGE") if image is None else image,
              "common_grid": list(stack.grid), "thermal_grid_nodes": math.prod(stack.grid) * sum(1 for _ in stack.sublayers()),
              "solver_grid_nodes": projection["solver_grid_nodes"],
              "cost_projection": projection,
              "source_layer_indices_from_adiabatic_face": {layer.name: i for i, (layer, kind, _) in enumerate(stack.sublayers()) if kind == "src"},
              "source_sampling": {"ice": "3D-ICE source-layer thermal node (center)",
                                  "pact": "PACT Solid virtual_node=bottom_center",
                                  "hotspot": "HotSpot detailed_3D source-layer grid node (center)"}[solver],
              "coordinate_frame": "lower-edge row-major [y,x], um, K; converters own row flips and all solver corrections",
              "bundle_sha256": bundle_hashes}
    start = time.monotonic()
    try:
        need(record["image"] == IMAGE, "unpinned OpenTSense image")
        need(math.isfinite(timeout) and timeout > 0, "solver timeout must be positive")
        memory_peak()  # refuse unmeasurable RAM before spending this unit
        if projection["exceeds_cap"]:
            record["status"] = "refused-by-budget"
            record["refused_by_budget"] = True
            record["refusal_reason"] = (
                f"projected peak {projection['projected_peak_gib']:.2f} GiB exceeds cap {projection['cap_gib']:.2f} GiB"
            )
        else:
            runner = run_solver or {"ice": run.run_3dice, "pact": run.run_pact, "hotspot": run.run_hotspot}[solver]
            fields = runner(stack, power, str(output / "work"), timeout=timeout)
            validate_fields(fields, stack)
            write_npz(output / "source_fields_K.npz", fields)
            if case == "control":
                record["mapping_check"] = check_control(fields, stack)
            record["auxiliary_node_note"] = "PACT adds one NoPackage film; HotSpot adds two thin planes; peripheral HotSpot nodes are not in grid count"
            record["status"] = "ok"
            record["ok"] = True
    except Exception as exc:  # noqa: BLE001 - recorded in the receipt, unit exits 1; a dry cost probe retains the cost and decks of failed units too (L86)
        record["error"] = f"{type(exc).__name__}: {exc}"
    finally:
        record["wall_s"] = time.monotonic() - start
        try:
            record["peak_container_bytes"] = memory_peak()
        except (OSError, ValueError) as exc:
            record["peak_container_bytes"] = None
            record["memory_error"] = str(exc)
            record["ok"] = False
            if record["status"] == "ok":
                record["status"] = "failed"
        record["scratch_bytes"] = sum(p.stat().st_size for p in output.rglob("*") if p.is_file())
        record["artifacts_sha256"] = tree_hashes(output)
        write_json(output / "receipt.json", record)
    return record["ok"]


def _collect_case_results(bundle, results, cases, *, solvers=SOLVERS, mem_cap_bytes=CONTAINER_MEM_CAP_BYTES):
    bundle_hashes = tree_hashes(bundle)
    receipts, fields_by_case, stacks_by_case, refused_by_case, pairwise_by_case = {}, {}, {}, {}, {}
    for mesh_case in cases:
        stack = model.load(bundle / mesh_case / "stack.yaml")
        stacks_by_case[mesh_case] = stack
        case_fields = {}
        control_ok = set()
        for kind in ("control", "nominal"):
            for solver in solvers:
                folder = results / mesh_case / kind / solver
                receipt = json.loads((folder / "receipt.json").read_text(encoding="utf-8"))
                need(receipt.get("image") == IMAGE, "unpinned image in receipt")
                need(receipt.get("mesh_case") == mesh_case and receipt.get("case") == kind
                     and receipt.get("solver") == solver, "receipt case or solver differs from folder")
                need(receipt.get("bundle_sha256") == bundle_hashes, "input bundle differs from the one this unit solved")
                actual = tree_hashes(folder)
                del actual["receipt.json"]
                need(actual == receipt["artifacts_sha256"], "solver artifacts changed since receipt")
                if receipt.get("status") == "refused-by-budget":
                    proj = project_cost(stack, solver, mem_cap_bytes=mem_cap_bytes)
                    need(proj["exceeds_cap"], f"{mesh_case}/{kind}/{solver}: refused-by-budget without cap breach")
                    need(not receipt.get("ok"), f"{mesh_case}/{kind}/{solver}: refused receipt cannot be ok")
                    receipts[f"{mesh_case}/{kind}/{solver}"] = receipt
                    if kind == "nominal":
                        refused_by_case[(mesh_case, solver)] = receipt
                    continue
                need(receipt.get("ok") is True and receipt.get("status") == "ok", "missing or failed solver/control receipt")
                with np.load(folder / "source_fields_K.npz", allow_pickle=False) as data:
                    maps = {key: data[key] for key in data.files}
                if kind == "control":
                    check_control(maps, stack)
                    control_ok.add(solver)
                else:
                    need(solver in control_ok, f"{mesh_case}/{solver}: nominal present without passing control")
                    case_fields[solver] = maps
                receipts[f"{mesh_case}/{kind}/{solver}"] = receipt
        present_solvers = tuple(s for s in solvers if s in case_fields)
        pairwise_by_case[mesh_case] = pairwise(case_fields, stack, solvers=present_solvers)
        fields_by_case[mesh_case] = case_fields
    return receipts, fields_by_case, stacks_by_case, refused_by_case, pairwise_by_case


def summarize(bundle, results, *, cases=CASES, solvers=SOLVERS, mem_cap_bytes=CONTAINER_MEM_CAP_BYTES):
    bundle, results = Path(bundle), Path(results)
    cases, solvers = tuple(cases), tuple(solvers)
    need(cases and all(c in CASES for c in cases) and len(set(cases)) == len(cases),
         f"cases must be a non-empty subset of {CASES} without repeats")
    need("ice" in solvers and len(set(solvers)) == len(solvers) >= 2 and set(solvers) <= set(SOLVERS),
         f"solvers must include ice and at least one more of {SOLVERS}")
    receipts, fields_by_case, stacks_by_case, refused_by_case, pairwise_by_case = _collect_case_results(
        bundle, results, cases, solvers=solvers, mem_cap_bytes=mem_cap_bytes
    )
    mesh_rows = mesh_comparison(fields_by_case, stacks_by_case, refused_by_case, solvers=solvers)
    write_json(results / "comparison.json", {
        "status": "REPORTED_ONLY", "bars": None, "cases": list(cases), "solvers": list(solvers),
        "receipts": receipts, "pairwise": pairwise_by_case, "mesh": mesh_rows,
    })


def summarize_sensitivity(bundle, results, *, cases=SENS_CASES, mem_cap_bytes=CONTAINER_MEM_CAP_BYTES):
    bundle, results = Path(bundle), Path(results)
    cases = tuple(cases)
    need(cases and all(c in SENS_CASES for c in cases) and len(set(cases)) == len(cases),
         f"cases must be a non-empty subset of {SENS_CASES} without repeats")
    receipts, fields_by_case, stacks_by_case, refused_by_case, pairwise_by_case = _collect_case_results(
        bundle, results, cases, mem_cap_bytes=mem_cap_bytes
    )
    peaks, deltas = sensitivity_comparison(fields_by_case, stacks_by_case, refused_by_case, cases)
    write_json(results / "sensitivity.json", {
        "status": "REPORTED_ONLY", "bars": None,
        "scope_note": "One-at-a-time material/boundary sensitivity on n16 (sublayer_factor=1), reported separately from v3 mesh error.",
        "cases": list(cases),
        "peak_rise_K": peaks,
        "pairwise": pairwise_by_case,
        "sensitivity_vs_nominal": deltas,
        "receipts": receipts,
    })


def _load_verified_unit(results, bundle_hashes, mesh_case, case, solver):
    folder = results / mesh_case / case / solver
    receipt = json.loads((folder / "receipt.json").read_text(encoding="utf-8"))
    need(receipt.get("image") == IMAGE, "unpinned image in receipt")
    need(
        receipt.get("mesh_case") == mesh_case and receipt.get("case") == case and receipt.get("solver") == solver,
        "receipt case or solver differs from folder",
    )
    need(receipt.get("bundle_sha256") == bundle_hashes, "input bundle differs from the one this unit solved")
    actual = tree_hashes(folder)
    del actual["receipt.json"]
    need(actual == receipt["artifacts_sha256"], "solver artifacts changed since receipt")
    need(receipt.get("ok") is True and receipt.get("status") == "ok", f"missing or failed receipt {mesh_case}/{case}/{solver}")
    with np.load(folder / "source_fields_K.npz", allow_pickle=False) as data:
        maps = {key: data[key] for key in data.files}
    return receipt, maps


def summarize_workload(bundle, results):
    """Aggregate G2 workload mode (16 test windows, 1.10x PACT control, placeholder nominal) into comparison.json."""
    bundle, results = Path(bundle), Path(results)
    bundle_hashes = tree_hashes(bundle)
    model_doc = json.loads((bundle / "model.json").read_text(encoding="utf-8"))
    need(model_doc.get("mode") == "workload", "bundle model.json is not a workload bundle")
    mesh_case = model_doc["mesh_case"]
    stack = model.load(bundle / mesh_case / "stack.yaml")

    receipts = {}
    control_checks = {}
    for solver in SOLVERS:
        rec, maps = _load_verified_unit(results, bundle_hashes, mesh_case, "control", solver)
        control_checks[solver] = check_control(maps, stack)
        receipts[f"{mesh_case}/control/{solver}"] = rec

    pairwise_by_window = {}
    fields_by_window = {}
    for entry in model_doc["workload_cases"]:
        cid = entry["case_id"]
        case_fields = {}
        for solver in SOLVERS:
            rec, maps = _load_verified_unit(results, bundle_hashes, mesh_case, cid, solver)
            case_fields[solver] = maps
            receipts[f"{mesh_case}/{cid}/{solver}"] = rec
        pairwise_by_window[cid] = pairwise(case_fields, stack, solvers=SOLVERS)
        fields_by_window[cid] = case_fields

    bc = model_doc["bar_control"]
    bc_rec, bc_maps = _load_verified_unit(results, bundle_hashes, mesh_case, bc["case_id"], bc["solver"])
    receipts[f"{mesh_case}/{bc['case_id']}/{bc['solver']}"] = bc_rec
    bc_pairwise = pairwise({"ice": fields_by_window[bc["base_case_id"]]["ice"], "pact": bc_maps}, stack, solvers=("ice", "pact"))

    nom_fields = {}
    for solver in SOLVERS:
        rec, maps = _load_verified_unit(results, bundle_hashes, mesh_case, "nominal", solver)
        nom_fields[solver] = maps
        receipts[f"{mesh_case}/nominal/{solver}"] = rec
    nom_pairwise = pairwise(nom_fields, stack, solvers=SOLVERS)

    write_json(results / "comparison.json", {
        "status": "REPORTED_ONLY",
        "mode": "workload",
        "bars": None,
        "mesh_case": mesh_case,
        "solvers": list(SOLVERS),
        "g3_source": model_doc["g3_source"],
        "workload_cases": model_doc["workload_cases"],
        "control_checks": control_checks,
        "pairwise": pairwise_by_window,
        "bar_control": {**bc, "pairwise": bc_pairwise},
        "placeholder_nominal": {"pairwise": nom_pairwise},
        "n16v3_status": model_doc["n16v3_status"],
        "receipts": receipts,
    })


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    prep = sub.add_parser("prepare")
    prep.add_argument("stage", type=Path)
    prep.add_argument("bundle", type=Path)
    prep_s = sub.add_parser("prepare-sensitivity")
    prep_s.add_argument("stage", type=Path)
    prep_s.add_argument("bundle", type=Path)
    prep_w = sub.add_parser("prepare-workload")
    prep_w.add_argument("stage", type=Path)
    prep_w.add_argument("g3_power_dir", type=Path)
    prep_w.add_argument("bundle", type=Path)
    proj = sub.add_parser("project")
    proj.add_argument("bundle", type=Path)
    proj.add_argument("mesh_case", choices=ALL_CASES)
    proj.add_argument("solver", choices=SOLVERS)
    worker = sub.add_parser("solve")
    worker.add_argument("bundle", type=Path)
    worker.add_argument("mesh_case", choices=ALL_CASES)
    worker.add_argument("solver", choices=SOLVERS)
    worker.add_argument("case")
    worker.add_argument("output", type=Path)
    worker.add_argument("--timeout", type=float, required=True)
    summary = sub.add_parser("summarize")
    summary.add_argument("bundle", type=Path)
    summary.add_argument("results", type=Path)
    summary.add_argument("--cases", nargs="+", choices=CASES, default=list(CASES))
    summary.add_argument("--solvers", nargs="+", choices=SOLVERS, default=list(SOLVERS))
    sum_s = sub.add_parser("summarize-sensitivity")
    sum_s.add_argument("bundle", type=Path)
    sum_s.add_argument("results", type=Path)
    sum_s.add_argument("--cases", nargs="+", choices=SENS_CASES, default=list(SENS_CASES))
    sum_w = sub.add_parser("summarize-workload")
    sum_w.add_argument("bundle", type=Path)
    sum_w.add_argument("results", type=Path)
    args = parser.parse_args(argv)
    if args.command == "prepare":
        prepare(args.stage, args.bundle)
    elif args.command == "prepare-sensitivity":
        prepare_sensitivity(args.stage, args.bundle)
    elif args.command == "prepare-workload":
        prepare_workload(args.stage, args.g3_power_dir, args.bundle)
    elif args.command == "project":
        stack = model.load(args.bundle / args.mesh_case / "stack.yaml")
        p = project_cost(stack, args.solver)
        print(
            f"EXPECTED_COST {args.mesh_case}/{args.solver}: solver_nodes={p['solver_grid_nodes']} "
            f"projected_peak_GiB={p['projected_peak_gib']:.2f} (1.5x node-linear) "
            f"cap_GiB={p['cap_gib']:.2f} projected_wall_s={p['projected_wall_s']:.1f} exceeds_cap={p['exceeds_cap']}"
        )
    elif args.command == "solve":
        ok = solve(args.bundle, args.mesh_case, args.solver, args.case, args.output, args.timeout)
        if ok:
            return 0
        receipt = json.loads((args.output / "receipt.json").read_text(encoding="utf-8"))
        return 2 if receipt.get("status") == "refused-by-budget" else 1
    elif args.command == "summarize":
        summarize(args.bundle, args.results, cases=args.cases, solvers=args.solvers)
    elif args.command == "summarize-sensitivity":
        summarize_sensitivity(args.bundle, args.results, cases=args.cases)
    else:
        summarize_workload(args.bundle, args.results)
    return 0


if __name__ == "__main__":
    sys.exit(main())
