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

import numpy as np
import yaml
from opentsense.stack import model

import inspect_tiers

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
SOLVERS = ("ice", "pact", "hotspot")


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


def build_stack(n, package_root):
    """G71 bulk materials and subdivisions; G93 air/interface cv and subtract().

    A9: repeat only G93's packaging pattern: packaged() is coupled to its own
    material factory (including k(T)) and cannot accept G71's linear materials
    or the two different BEOL films. No converter corrections are duplicated.
    """
    need(n in GRIDS, "only the nested 16/32 die grids are supported")
    package_root = Path(package_root)
    priors = model.load(package_root / "configs/stacks/g71_3d.yaml")
    g93 = load_module(package_root / "gates/g93/stacks.py", "g2_g93_stacks")
    mats = {name: dataclasses.replace(priors.materials[name]) for name in ("silicon", "tim", "copper")}
    mats.update(air=dataclasses.replace(g93.BULK["air"]),
                beol=model.Material(2.0, g93.BEOL_CV),
                hybrid=model.Material(1e-6 / 1.2e-6, g93.CV["hybrid_bond"]))
    prior = {layer.name: layer for layer in priors.layers}
    layers = [model.Layer("lid", "copper", 500, n_sub=prior["spreader"].n_sub),
              model.Layer("tim", "tim", 25, n_sub=prior["tim"].n_sub),
              model.Layer("upper", "silicon", 50, die=True, source_um=2, source_side="bottom",
                          n_sub=prior["top"].n_sub),
              model.Layer("upper_beol", "beol", 0.6),
              model.Layer("hybrid", "hybrid", 1),
              model.Layer("bottom_beol", "beol", 0.7),
              model.Layer("bottom", "silicon", 100, die=True, source_um=2, source_side="top",
                          n_sub=prior["bot"].n_sub)]
    foot = [PAD_UM, PAD_UM, PAD_UM, PAD_UM]
    for layer in layers[1:]:
        layer.regions = [model.Region(layer.material, tuple(rect)) for rect in g93.subtract(foot, [])]
        layer.material = "air"
    side = 3 * PAD_UM
    stack = model.Stack(f"g2_ibex_n{n}", (side, side), (3 * n, 3 * n), 300,
                        1 / (0.5 * side**2 * 1e-12), mats, layers).validate()
    # Match the 3D-ICE writer's floor-to-nm arithmetic exactly (A19/A22).
    pitch = math.floor(side / (3 * n) * 1000) / 1000
    need(abs(pitch * 3 * n - side) < 1e-10, "3D-ICE effective grid differs from the common grid")
    return stack


def embed(stack, local):
    foot = (PAD_UM, PAD_UM, PAD_UM, PAD_UM)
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
    n = stack.grid[0] // 3
    expected = (n + 2, n + 1)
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


def pairwise(fields, stack):
    """Report-only, all pairs on the same die support; 3D-ICE is the relative denominator."""
    need(set(fields) == set(SOLVERS), "comparison requires every solver")
    for value in fields.values():
        validate_fields(value, stack)
    n = stack.grid[0] // 3
    weights = support_areas(n)["active_area_um2"]
    support = weights > 0
    out = []
    for die in stack.dies:
        crop = {key: value[die.name][n:2*n, n:2*n] - stack.ambient_K for key, value in fields.items()}
        reference = float(crop["ice"][support].max())
        mean_rise = float(np.average(crop["ice"], weights=weights))
        need(reference > 0 and mean_rise > 0, "unresolved reference rise")
        for a, b in itertools.combinations(SOLVERS, 2):
            delta = abs(float(crop[a][support].max()) - float(crop[b][support].max()))
            rms = float(np.sqrt(np.average((crop[a] - crop[b])**2, weights=weights)))
            out.append({"die": die.name, "pair": [a, b], "absolute_peak_rise_difference_K": delta,
                        "relative_peak_rise_difference": delta / reference,
                        "relative_reference": "3D-ICE peak rise on this die",
                        "field_rms_K": rms, "field_rms_over_ice_mean_rise": rms / mean_rise,
                        "support_um2": float(weights.sum())})
    return out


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
    grids = {}
    for n in GRIDS:
        local, shares = area_map(rows, n)
        stack = build_stack(n, stage / "pkg")
        folder = bundle / f"n{n}"
        atomic_bytes(folder / "stack.yaml", yaml.safe_dump(stack_document(stack), sort_keys=False).encode("utf-8"))
        # Exercise the serialized contract actually consumed by all workers.
        loaded = model.load(folder / "stack.yaml")
        write_npz(folder / "power.npz", embed(loaded, local))
        write_npz(folder / "control.npz", embed(loaded, asymmetric_control(n)))
        pitch = PAD_UM / n
        write_npz(folder / "support.npz", support_areas(n))
        grids[str(n)] = {"grid": list(stack.grid), "die_grid": [n, n], "pitch_um": pitch,
                         "footprint_um": [PAD_UM, PAD_UM, PAD_UM, PAD_UM], "tier_power_W": shares,
                         "thermal_planes": sum(1 for _ in stack.sublayers())}
    write_json(bundle / "model.json", {"power_model": "LEF footprint area over ALL placed components, including SOURCE TIMING",
               "total_W": TOTAL_W, "die_um": DIE_UM, "padded_die_um": PAD_UM,
               "padding_source_W": 0, "boundary_approximation": "partial-edge cells average only intersected component W over the full cell",
               "hybrid_R_m2K_W": 1.2e-6, "hybrid_k_W_mK": 1e-6 / 1.2e-6,
               "beol_plus_hybrid_R_m2K_W": 0.6e-6 / 2 + 1.2e-6 + 0.7e-6 / 2,
               "package_pattern": "G93 subtract reused; packaging repeated to allow G71 linear materials and distinct BEOL films (A9)",
               "source_sampling": "one 2 um source plane per die; existing converters retain their native sampling conventions",
               "odb_inventory": "member retained and hashed; no independent OpenDB check in the thermal image; no utilization claim",
               "grids": grids, "members": members})
    check_tree(stage, initial)
    return tree_hashes(bundle)


def cgroup_peak_bytes():
    """A private per-solver container cgroup, not host-wide /proc/meminfo or process RSS."""
    location = Path("/proc/self/cgroup").read_text(encoding="utf-8").strip()
    need(location == "0::/", "peak RAM requires a private cgroup v2 namespace")
    return int(Path("/sys/fs/cgroup/memory.peak").read_text(encoding="utf-8").strip())


def solve(bundle, solver, case, output, timeout, *, run_solver=None, memory_peak=cgroup_peak_bytes, image=None):
    from opentsense.thermal import run

    bundle, output = Path(bundle), Path(output)
    output.mkdir(parents=True, exist_ok=False)
    stack = model.load(bundle / "n16/stack.yaml")
    with np.load(bundle / "n16" / ("control.npz" if case == "control" else "power.npz"), allow_pickle=False) as data:
        power = {name: data[name] for name in data.files}
    record = {"solver": solver, "case": case, "ok": False,
              "image": os.environ.get("OPENTSENSE_IMAGE") if image is None else image,
              "common_grid": list(stack.grid), "thermal_grid_nodes": math.prod(stack.grid) * sum(1 for _ in stack.sublayers()),
              "source_layer_indices_from_adiabatic_face": {layer.name: i for i, (layer, kind, _) in enumerate(stack.sublayers()) if kind == "src"},
              "source_sampling": {"ice": "3D-ICE source-layer thermal node (center)",
                                  "pact": "PACT Solid virtual_node=bottom_center",
                                  "hotspot": "HotSpot detailed_3D source-layer grid node (center)"}[solver],
              "coordinate_frame": "lower-edge row-major [y,x], um, K; converters own row flips and all solver corrections",
              "bundle_sha256": tree_hashes(bundle)}
    start = time.monotonic()
    try:
        need(record["image"] == IMAGE, "unpinned OpenTSense image")
        need(math.isfinite(timeout) and timeout > 0, "solver timeout must be positive")
        memory_peak()  # refuse unmeasurable RAM before spending this unit
        runner = run_solver or {"ice": run.run_3dice, "pact": run.run_pact, "hotspot": run.run_hotspot}[solver]
        fields = runner(stack, power, str(output / "work"), timeout=timeout)
        validate_fields(fields, stack)
        write_npz(output / "source_fields_K.npz", fields)
        if case == "control":
            record["mapping_check"] = check_control(fields, stack)
        # Distinguish the common physical grid from solver auxiliary planes/nodes.
        planes = sum(1 for _ in stack.sublayers())
        record["solver_grid_nodes"] = math.prod(stack.grid) * (planes + {"ice": 0, "pact": 1, "hotspot": 2}[solver])
        record["auxiliary_node_note"] = "PACT adds one NoPackage film; HotSpot adds two thin planes; peripheral HotSpot nodes are not in grid count"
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
        record["scratch_bytes"] = sum(p.stat().st_size for p in output.rglob("*") if p.is_file())
        record["artifacts_sha256"] = tree_hashes(output)
        write_json(output / "receipt.json", record)
    return record["ok"]


def summarize(bundle, results):
    bundle, results = Path(bundle), Path(results)
    stack = model.load(bundle / "n16/stack.yaml")
    bundle_hashes = tree_hashes(bundle)
    receipts = {}
    fields = {}
    for case in ("control", "nominal"):
        for solver in SOLVERS:
            folder = results / case / solver
            receipt = json.loads((folder / "receipt.json").read_text(encoding="utf-8"))
            need(receipt["ok"] and receipt["image"] == IMAGE, "missing or failed solver/control receipt")
            need(receipt.get("bundle_sha256") == bundle_hashes, "input bundle differs from the one this unit solved")
            actual = tree_hashes(folder)
            del actual["receipt.json"]
            need(actual == receipt["artifacts_sha256"], "solver artifacts changed since receipt")
            with np.load(folder / "source_fields_K.npz", allow_pickle=False) as data:
                maps = {key: data[key] for key in data.files}
            if case == "control":
                check_control(maps, stack)
            else:
                fields[solver] = maps
            receipts[f"{case}/{solver}"] = receipt
    write_json(results / "comparison.json", {"status": "REPORTED_ONLY", "bars": None,
               "receipts": receipts, "pairwise": pairwise(fields, stack)})


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    prep = sub.add_parser("prepare")
    prep.add_argument("stage", type=Path)
    prep.add_argument("bundle", type=Path)
    worker = sub.add_parser("solve")
    worker.add_argument("bundle", type=Path)
    worker.add_argument("solver", choices=SOLVERS)
    worker.add_argument("case", choices=("control", "nominal"))
    worker.add_argument("output", type=Path)
    worker.add_argument("--timeout", type=float, required=True)
    summary = sub.add_parser("summarize")
    summary.add_argument("bundle", type=Path)
    summary.add_argument("results", type=Path)
    args = parser.parse_args(argv)
    if args.command == "prepare":
        prepare(args.stage, args.bundle)
    elif args.command == "solve":
        return 0 if solve(args.bundle, args.solver, args.case, args.output, args.timeout) else 1
    else:
        summarize(args.bundle, args.results)
    return 0


if __name__ == "__main__":
    sys.exit(main())
