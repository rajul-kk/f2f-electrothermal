"""Synthetic geometry and paired acceptance/rejection checks; never invoke solvers."""

import hashlib
import io
import itertools
import json
import os
import sys
import tarfile
from pathlib import Path

import numpy as np
import pytest
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))
from opentsense.stack import model, to_3dice, to_hotspot, to_pact

import dry_stack as dry

PACKAGE = Path(os.environ.get("OPENTSENSE_ROOT", "D:/Work/FYP-search/fyp/opentsense"))
LEFS = {"bottom": "MACRO wide_bottom\n ORIGIN 0 0 ;\n SIZE 3 BY 1 ;\nEND wide_bottom\n",
        "upper": "MACRO square_upper\n SIZE 2 BY 2 ;\nEND square_upper\n"}
COMPONENTS = ["rot wide_bottom + PLACED ( 3000 3000 ) E",
              "top square_upper + FIXED ( 10000 10000 ) FS",
              "timing wide_bottom + SOURCE TIMING + PLACED ( 20000 1000 ) N"]


def definition(components=COMPONENTS, edge=52323):
    return ("DESIGN test ;\nUNITS DISTANCE MICRONS 1000 ;\n"
            f"DIEAREA ( 0 0 ) ( {edge} {edge} ) ;\nCOMPONENTS {len(components)} ;\n"
            + "".join(f" - {row} ;\n" for row in components) + "END COMPONENTS\n")


def population(components=COMPONENTS, edge=52323):
    sizes = dry.dimensions(LEFS)
    inv = dry.inspect_tiers.inspect(definition(components, edge), sizes)
    return inv, dry.rectangles(inv, sizes)


def fields_at_control(stack):
    n = stack.grid[0] // 3
    fields = {d.name: np.full(stack.grid[::-1], 300.0) for d in stack.dies}
    fields["bottom"][n + 2, n + 1] = 310
    fields["upper"][n + 2, n + 1] = 301
    return fields


@pytest.fixture
def stack():
    return dry.build_stack(16, PACKAGE)


def test_shared_inventory_includes_timing_cells_and_rotated_bounds():
    inv, rows = population()
    assert inv["declared_components"] == len(COMPONENTS) == len(rows)
    assert inv["source_tags"] == {"TIMING": 1}
    assert rows[0]["rect_um"] == [3, 3, 1, 3]
    maps, shares = dry.area_map(rows, 16, total_W=1)
    assert shares == pytest.approx({"bottom": 0.6, "upper": 0.4})
    assert maps["bottom"][0, 0] == pytest.approx((3.272 - 3)**2 / 10)
    assert sum(float(v.sum()) for v in maps.values()) == pytest.approx(1, rel=1e-12)


@pytest.mark.parametrize("orientation", dry.inspect_tiers.ORIENTATIONS)
def test_each_orientation_swaps_only_the_quarter_turns(orientation):
    _, rows = population([f"rot wide_bottom + PLACED ( 3000 3000 ) {orientation}", COMPONENTS[1]])
    expected = [1, 3] if orientation in ("E", "W", "FE", "FW") else [3, 1]
    assert rows[0]["rect_um"][2:] == expected


def test_overlap_maps_are_nested_and_each_tier_conserves_its_entire_share():
    _, rows = population()
    coarse, shares = dry.area_map(rows, 16)
    fine, _ = dry.area_map(rows, 32)
    for tier in dry.inspect_tiers.TIERS:
        assert fine[tier].reshape(16, 2, 16, 2).sum((1, 3)) == pytest.approx(coarse[tier], abs=1e-18)
        for maps in (coarse, fine):
            assert float(maps[tier].sum()) == pytest.approx(shares[tier], rel=1e-12)


def test_padding_receives_no_power_including_a_partial_boundary_cell():
    # Whole padding cells are empty; partial cells contain exactly the footprint
    # intersection watts, without allocating any of the padding's area power.
    components = ["a wide_bottom + PLACED ( 5000 6000 ) N", "b square_upper + PLACED ( 0 0 ) N"]
    _, rows = population(components, edge=8000)
    maps, _ = dry.area_map(rows, 16, total_W=7)
    assert np.all(maps["bottom"][3:, :] == 0)
    assert np.all(maps["bottom"][:, 3:] == 0)
    assert maps["bottom"].sum() == pytest.approx(3)
    assert maps["upper"].sum() == pytest.approx(4)
    edge_cell = maps["bottom"][2, 2]
    assert edge_cell == pytest.approx((8 - 2 * 3.272) * (7 - 2 * 3.272))


@pytest.mark.parametrize("components", [
    ["a wide_bottom + PLACED ( 51000 1000 ) N", COMPONENTS[1]],
    ["a wide_bottom + PLACED ( 1000 51000 ) E", COMPONENTS[1]],
    ["a missing_bottom + PLACED ( 0 0 ) N", COMPONENTS[1]],
    ["a wide_bottom + UNPLACED", COMPONENTS[1]],
    ["a wide_bottom + PLACED ( 0 0 ) BAD", COMPONENTS[1]],
    [COMPONENTS[0]],
    [COMPONENTS[0], COMPONENTS[0], COMPONENTS[1]],
])
def test_unresolved_populations_or_oriented_bounds_are_rejected(components):
    with pytest.raises(ValueError):
        population(components)


def test_lef_origin_guard_accepts_zero_and_rejects_nonzero():
    dry.dimensions(LEFS)
    with pytest.raises(ValueError, match="ORIGIN"):
        dry.dimensions({**LEFS, "bottom": LEFS["bottom"].replace("ORIGIN 0 0", "ORIGIN 1 0")})


@pytest.mark.parametrize("change", ["duplicate", "empty", "negative", "nonfinite", "outside", "tier"])
def test_raster_guards_fail_closed(change):
    _, rows = population()
    if change == "duplicate":
        rows.append(rows[0])
    elif change == "empty":
        rows = []
    elif change == "tier":
        rows[0]["tier"] = "unknown"
    else:
        rows[0]["rect_um"] = {"negative": [3, 3, -1, 3], "nonfinite": [3, 3, np.nan, 3],
                              "outside": [52, 52, 3, 3]}[change]
    with pytest.raises(ValueError):
        dry.area_map(rows, 16)


@pytest.mark.parametrize("watts", [0, -1, np.nan, np.inf])
def test_power_domain_guards(watts):
    _, rows = population()
    with pytest.raises(ValueError):
        dry.area_map(rows, 16, total_W=watts)


@pytest.mark.parametrize("n", [0, -1, 1.5])
def test_raster_grid_guard(n):
    _, rows = population()
    with pytest.raises(ValueError):
        dry.area_map(rows, n)


@pytest.mark.parametrize("n", dry.GRIDS)
def test_stack_materials_source_faces_package_and_serialized_contract(n, tmp_path):
    stack = dry.build_stack(n, PACKAGE)
    path = tmp_path / "stack.yaml"
    path.write_text(yaml.safe_dump(dry.stack_document(stack)), encoding="utf-8")
    loaded = model.load(path).validate()
    assert loaded.grid == (3*n, 3*n)
    assert loaded.size_um == pytest.approx((3*dry.PAD_UM,) * 2)
    assert loaded.htc * loaded.size_um[0] * loaded.size_um[1] * 1e-12 == pytest.approx(1/0.5)
    assert loaded.sink_side == "top" and loaded.opposite_htc == 0 and loaded.ambient_K == 300
    assert [layer.name for layer in loaded.layers] == ["lid", "tim", "upper", "upper_beol", "hybrid", "bottom_beol", "bottom"]
    assert [(d.name, d.source_side, d.source_um, d.thickness_um) for d in loaded.dies] == [
        ("upper", "bottom", 2, 50), ("bottom", "top", 2, 100)]
    assert loaded.materials["hybrid"].k == pytest.approx(1e-6/1.2e-6)
    assert loaded.materials["beol"].k == 2 and loaded.materials["beol"].cv == 2e6
    assert loaded.materials["silicon"].k == 130 and loaded.materials["silicon"].k_T_exp is None
    for layer in loaded.layers[1:]:
        material = loaded.material_map(layer)
        assert np.all(material[:n] == "air") and np.all(material[2*n:] == "air")
        assert np.all(material[n:2*n, n:2*n] != "air")
    good = dry.embed(loaded, dry.asymmetric_control(n))
    assert good["bottom"][n+2, n+1] == dry.TOTAL_W
    assert good["upper"].sum() == 0


@pytest.mark.parametrize("n", [8, 64])
def test_stack_only_supports_requested_nested_grids(n):
    with pytest.raises(ValueError, match="16/32"):
        dry.build_stack(n, PACKAGE)


def test_embedding_rejects_power_outside_silicon_and_wrong_shape(stack):
    local = dry.asymmetric_control(16)
    dry.embed(stack, local)
    with pytest.raises(ValueError):
        dry.embed(stack, {**local, "upper": np.zeros((15, 16))})
    stack.dies[1].regions[0].material = "air"
    with pytest.raises(ValueError, match="outside silicon"):
        dry.embed(stack, local)


def test_asymmetric_control_accepts_only_the_registered_tier_and_address(stack):
    fields = fields_at_control(stack)
    assert dry.check_control(fields, stack)["die_row_col"] == [2, 1]


@pytest.mark.parametrize("fault", ["flip_x", "flip_y", "transpose", "tier", "tie", "cold", "shape", "nan", "missing"])
def test_asymmetric_control_rejects_mapping_and_field_faults(stack, fault):
    fields = fields_at_control(stack)
    if fault == "flip_x":
        fields = {d: a[:, ::-1] for d, a in fields.items()}
    elif fault == "flip_y":
        fields = {d: a[::-1] for d, a in fields.items()}
    elif fault == "transpose":
        fields = {d: a.T for d, a in fields.items()}
    elif fault == "tier":
        fields["bottom"], fields["upper"] = fields["upper"], fields["bottom"]
    elif fault == "tie":
        fields["bottom"][0, 0] = 310
    elif fault == "cold":
        fields = {d: np.full_like(a, 300) for d, a in fields.items()}
    elif fault == "shape":
        fields["upper"] = fields["upper"][:-1]
    elif fault == "nan":
        fields["bottom"][0, 0] = np.nan
    else:
        del fields["upper"]
    with pytest.raises(ValueError):
        dry.check_control(fields, stack)


def test_native_writer_geometry_and_source_indices_on_asymmetric_input(stack, tmp_path):
    power = dry.embed(stack, dry.asymmetric_control(16))
    ice = Path(to_3dice.write(stack, power, str(tmp_path / "ice"))).read_text(encoding="utf-8")
    assert "chip length 157.056000" in ice and "cell length 3.272000" in ice
    assert 'Tmap ( S_bottom, "tmap_bottom.txt", final )' in ice
    (_, _, _), pact_src = to_pact.write(stack, power, str(tmp_path / "pact"))
    paths, hs_src = to_hotspot.write(stack, power, str(tmp_path / "hotspot"))
    logical = {layer.name: i for i, (layer, kind, _) in enumerate(stack.sublayers()) if kind == "src"}
    assert pact_src == hs_src == logical
    assert to_pact.cell(stack, pact_src["bottom"], 18, 17) == pact_src["bottom"]*48*48 + (48-1-18)*48 + 17
    rhs = to_pact.rhs(stack, power, pact_src)
    assert rhs[to_pact.cell(stack, pact_src["bottom"], 18, 17)] == dry.TOTAL_W
    assert to_pact.rows(to_pact.rows(power["bottom"])) == pytest.approx(power["bottom"])
    name = f"L{hs_src['bottom']}_18_17"
    flp = (tmp_path / f"hotspot/L{hs_src['bottom']}.flp").read_text(encoding="utf-8")
    row = next(line.split() for line in flp.splitlines() if line.startswith(name + "\t"))
    assert list(map(float, row[1:5])) == pytest.approx([3.272e-6, 3.272e-6, 17*3.272e-6, 18*3.272e-6])
    header, watts = Path(paths["ptrace"]).read_text(encoding="utf-8").splitlines()[:2]
    trace = dict(zip(header.split("\t"), map(float, watts.split("\t")), strict=True))
    assert trace.pop(name) == dry.TOTAL_W and not any(trace.values())


def test_pairwise_scores_use_only_common_die_support_and_one_reference(stack):
    fields = {s: {d.name: np.full(stack.grid[::-1], 302.0) for d in stack.dies} for s in dry.SOLVERS}
    fields["pact"]["bottom"][16:32, 16:32] += 1
    fields["hotspot"]["upper"][0, 0] = 10000  # air must not enter die statistics
    scores = dry.pairwise(fields, stack)
    assert len(scores) == len(list(itertools.combinations(dry.SOLVERS, 2))) * len(stack.dies)
    row = next(r for r in scores if r["die"] == "bottom" and r["pair"] == ["ice", "pact"])
    assert row["absolute_peak_rise_difference_K"] == 1
    assert row["relative_peak_rise_difference"] == 0.5
    assert row["field_rms_K"] == 1


def test_partial_edge_cells_use_real_die_area_in_field_rms(stack):
    fields = {s: {d.name: np.full(stack.grid[::-1], 302.0) for d in stack.dies} for s in dry.SOLVERS}
    fields["pact"]["bottom"][16:32, 31] += 1
    row = next(r for r in dry.pairwise(fields, stack) if r["die"] == "bottom" and r["pair"] == ["ice", "pact"])
    assert row["field_rms_K"] == pytest.approx(np.sqrt((dry.DIE_UM - 15*dry.PAD_UM/16) / dry.DIE_UM))
    assert row["support_um2"] == pytest.approx(dry.DIE_UM**2)
    areas = dry.support_areas(16)
    assert areas["padding_area_um2"].sum() == pytest.approx(dry.PAD_UM**2 - dry.DIE_UM**2)


@pytest.mark.parametrize("fault", ["reference", "missing", "nan"])
def test_pairwise_rejects_unresolved_or_incomplete_comparisons(stack, fault):
    fields = {s: {d.name: np.full(stack.grid[::-1], 302.0) for d in stack.dies} for s in dry.SOLVERS}
    if fault == "reference":
        fields["ice"]["bottom"][:] = 300
    elif fault == "missing":
        del fields["hotspot"]
    else:
        fields["pact"]["upper"][0, 0] = np.nan
    with pytest.raises(ValueError):
        dry.pairwise(fields, stack)


def archive_fixture(path, names=dry.MEMBERS):
    with tarfile.open(path, "w:gz") as archive:
        for name in names:
            content = (name + "\n").encode("utf-8")
            member = tarfile.TarInfo(name)
            member.size = len(content)
            archive.addfile(member, io.BytesIO(content))
    return dry.digest(path)


def test_archive_members_are_authenticated_before_parsing_and_not_scratch(tmp_path):
    archive = tmp_path / "results.tgz"
    pin = archive_fixture(archive)
    result = dry.copy_members(archive, tmp_path / "members", pin)
    assert set(result) == set(dry.MEMBERS)
    assert (tmp_path / "members/6_final.def").read_text(encoding="utf-8") == dry.MEMBER_ROOT + "6_final.def\n"
    archive.write_bytes(b"different bytes with old recorded hash")
    with pytest.raises(ValueError, match="SHA-256"):
        dry.copy_members(archive, tmp_path / "rejected", pin)
    assert not (tmp_path / "rejected").exists()


@pytest.mark.parametrize("fault", ["missing", "duplicate", "link", "empty"])
def test_archive_member_completeness_and_regular_file_guards(tmp_path, fault):
    archive = tmp_path / "results.tgz"
    if fault in ("missing", "duplicate"):
        names = dry.MEMBERS[:-1] if fault == "missing" else dry.MEMBERS + dry.MEMBERS[:1]
        pin = archive_fixture(archive, names)
    else:
        with tarfile.open(archive, "w:gz") as tar:
            entry = tarfile.TarInfo(dry.MEMBERS[0])
            if fault == "link":
                entry.type = tarfile.SYMTYPE
                entry.linkname = "/other/run/6_final.def"
            tar.addfile(entry)
        pin = dry.digest(archive)
    with pytest.raises(ValueError):
        dry.copy_members(archive, tmp_path / "members", pin)


def test_hash_listings_accept_unique_entries_and_reject_malformed_or_duplicate():
    text = "a"*64 + "  record/a\n"
    assert dry.hash_listing(text) == {"record/a": "a"*64}
    for bad in (text + text, "bad  record/a\n"):
        with pytest.raises(ValueError):
            dry.hash_listing(bad)


@pytest.mark.parametrize("mutation", ["edit", "add", "remove"])
def test_tree_guard_hashes_bytes_and_detects_population_changes(tmp_path, mutation):
    path = tmp_path / "input"
    path.write_bytes(b"source")
    manifest = dry.tree_hashes(tmp_path)
    dry.check_tree(tmp_path, manifest)
    if mutation == "edit":
        path.write_bytes(b"changed")
    elif mutation == "add":
        (tmp_path / "extra").write_bytes(b"code")
    else:
        path.unlink()
    with pytest.raises(ValueError, match="tree changed"):
        dry.check_tree(tmp_path, manifest)


def test_atomic_json_is_strict_utf8_and_replaces_complete_content(tmp_path):
    path = tmp_path / "record.json"
    dry.write_json(path, {"value": "µm"})
    assert json.loads(path.read_text(encoding="utf-8")) == {"value": "µm"}
    dry.write_json(path, {"value": 2})
    assert json.loads(path.read_text(encoding="utf-8")) == {"value": 2}
    with pytest.raises(ValueError):
        dry.write_json(path, {"value": np.nan})
    assert json.loads(path.read_text(encoding="utf-8")) == {"value": 2}


@pytest.fixture
def bundle(stack, tmp_path):
    root = tmp_path / "bundle"
    (root / "n16").mkdir(parents=True)
    (root / "n16/stack.yaml").write_text(yaml.safe_dump(dry.stack_document(stack)), encoding="utf-8")
    control = dry.embed(stack, dry.asymmetric_control(16))
    for name in ("control", "power"):
        dry.write_npz(root / f"n16/{name}.npz", control)
    return root


def fake_solver(stack, power, workdir, timeout):
    assert timeout > 0
    Path(workdir).mkdir(parents=True)
    (Path(workdir) / "deck.txt").write_text("synthetic solver, no external process\n", encoding="utf-8")
    return {name: 301 + values * 100 for name, values in power.items()}


def test_worker_and_summary_retain_fields_costs_and_all_pairs(bundle, tmp_path):
    results = tmp_path / "results"
    for case in ("control", "nominal"):
        for solver in dry.SOLVERS:
            assert dry.solve(bundle, solver, case, results / case / solver, 10,
                             run_solver=fake_solver, memory_peak=lambda: 1234, image=dry.IMAGE)
    dry.summarize(bundle, results)
    record = json.loads((results / "comparison.json").read_text(encoding="utf-8"))
    assert record["status"] == "REPORTED_ONLY" and record["bars"] is None
    receipt = record["receipts"]["nominal/ice"]
    assert receipt["peak_container_bytes"] == 1234 and receipt["wall_s"] >= 0
    assert receipt["thermal_grid_nodes"] > 0
    assert receipt["artifacts_sha256"]["source_fields_K.npz"] == dry.digest(results / "nominal/ice/source_fields_K.npz")
    stack_yaml = bundle / "n16/stack.yaml"
    original = stack_yaml.read_bytes()
    stack_yaml.write_bytes(original.replace(b"ambient_K: 300", b"ambient_K: 299"))
    with pytest.raises(ValueError, match="input bundle differs"):
        dry.summarize(bundle, results)
    stack_yaml.write_bytes(original)
    (results / "control/ice/work/deck.txt").write_text("edited", encoding="utf-8")
    with pytest.raises(ValueError, match="artifacts changed"):
        dry.summarize(bundle, results)


@pytest.mark.parametrize("fault", ["solver", "image", "memory", "timeout", "mapping"])
def test_failed_worker_keeps_a_failed_cost_receipt(bundle, tmp_path, fault):
    def fail(*args, **kwargs):
        raise RuntimeError("injected failure")

    options = {"run_solver": fake_solver, "memory_peak": lambda: 1234, "image": dry.IMAGE}
    if fault == "solver":
        options["run_solver"] = fail
    elif fault == "image":
        options["image"] = "different-image"
    elif fault == "memory":
        def missing_memory():
            raise ValueError("unavailable private cgroup")
        options["memory_peak"] = missing_memory
    elif fault == "mapping":
        options["run_solver"] = lambda stack, *args, **kwargs: {d: a[:, ::-1] for d, a in fields_at_control(stack).items()}
    output = tmp_path / "unit"
    assert not dry.solve(bundle, "ice", "control", output, 0 if fault == "timeout" else 10, **options)
    receipt = json.loads((output / "receipt.json").read_text(encoding="utf-8"))
    assert not receipt["ok"] and receipt["wall_s"] >= 0
    assert receipt.get("error") or receipt.get("memory_error")
    with pytest.raises(FileExistsError):
        dry.solve(bundle, "ice", "control", output, 10, **options)


def test_bad_control_receipt_prevents_any_pairwise_output(bundle, tmp_path):
    results = tmp_path / "results"
    for case in ("control", "nominal"):
        for solver in dry.SOLVERS:
            dry.solve(bundle, solver, case, results / case / solver, 10,
                      run_solver=fake_solver, memory_peak=lambda: 1234, image=dry.IMAGE)
    receipt_path = results / "control/pact/receipt.json"
    receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
    receipt["ok"] = False
    dry.write_json(receipt_path, receipt)
    with pytest.raises(ValueError, match="failed solver/control"):
        dry.summarize(bundle, results)
    assert not (results / "comparison.json").exists()


def test_sha_guard_matches_actual_bytes(tmp_path):
    path = tmp_path / "input"
    path.write_bytes(b"data")
    pin = hashlib.sha256(b"data").hexdigest()
    assert dry.verify_digest(path, pin) == pin
    path.write_bytes(b"changed")
    with pytest.raises(ValueError, match="mismatch"):
        dry.verify_digest(path, pin)
