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
import dry_stack as dry
from opentsense.stack import model, to_3dice, to_hotspot, to_pact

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
            assert dry.solve(bundle, "n16", solver, case, results / "n16" / case / solver, 10,
                             run_solver=fake_solver, memory_peak=lambda: 1234, image=dry.IMAGE)
    dry.summarize(bundle, results, cases=("n16",))
    record = json.loads((results / "comparison.json").read_text(encoding="utf-8"))
    assert record["status"] == "REPORTED_ONLY" and record["bars"] is None
    receipt = record["receipts"]["n16/nominal/ice"]
    assert receipt["peak_container_bytes"] == 1234 and receipt["wall_s"] >= 0
    assert receipt["thermal_grid_nodes"] > 0
    assert receipt["artifacts_sha256"]["source_fields_K.npz"] == dry.digest(results / "n16/nominal/ice/source_fields_K.npz")
    stack_yaml = bundle / "n16/stack.yaml"
    original = stack_yaml.read_bytes()
    stack_yaml.write_bytes(original.replace(b"ambient_K: 300", b"ambient_K: 299"))
    with pytest.raises(ValueError, match="input bundle differs"):
        dry.summarize(bundle, results, cases=("n16",))
    stack_yaml.write_bytes(original)
    (results / "n16/control/ice/work/deck.txt").write_text("edited", encoding="utf-8")
    with pytest.raises(ValueError, match="artifacts changed"):
        dry.summarize(bundle, results, cases=("n16",))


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
    assert not dry.solve(bundle, "n16", "ice", "control", output, 0 if fault == "timeout" else 10, **options)
    receipt = json.loads((output / "receipt.json").read_text(encoding="utf-8"))
    assert not receipt["ok"] and receipt["wall_s"] >= 0
    assert receipt.get("error") or receipt.get("memory_error")
    with pytest.raises(FileExistsError):
        dry.solve(bundle, "n16", "ice", "control", output, 10, **options)


def test_bad_control_receipt_prevents_any_pairwise_output(bundle, tmp_path):
    results = tmp_path / "results"
    for case in ("control", "nominal"):
        for solver in dry.SOLVERS:
            dry.solve(bundle, "n16", solver, case, results / "n16" / case / solver, 10,
                      run_solver=fake_solver, memory_peak=lambda: 1234, image=dry.IMAGE)
    receipt_path = results / "n16/control/pact/receipt.json"
    receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
    receipt["ok"] = False
    receipt["status"] = "failed"
    dry.write_json(receipt_path, receipt)
    with pytest.raises(ValueError, match="failed solver/control"):
        dry.summarize(bundle, results, cases=("n16",))
    assert not (results / "comparison.json").exists()


MESH_V3 = ("n16", "n16v2", "n32")


def _mesh_bundle(tmp_path):
    root = tmp_path / "mesh_bundle"
    _, rows = population()
    area_cache = {n: dry.area_map(rows, n) for n in dry.GRIDS}
    for case_name, (n, sublayer_factor) in dry.CASE_SPECS.items():
        st = dry.build_stack(n, PACKAGE, sublayer_factor=sublayer_factor)
        folder = root / case_name
        folder.mkdir(parents=True)
        (folder / "stack.yaml").write_text(yaml.safe_dump(dry.stack_document(st)), encoding="utf-8")
        local, _ = area_cache[n]
        dry.write_npz(folder / "power.npz", dry.embed(st, local))
        dry.write_npz(folder / "control.npz", dry.embed(st, dry.asymmetric_control(n)))
        dry.write_npz(folder / "support.npz", dry.support_areas(n))
    return root


def test_vertical_variant_doubles_every_sublayer_and_conserves_power():
    st1 = dry.build_stack(16, PACKAGE, sublayer_factor=1)
    st2 = dry.build_stack(16, PACKAGE, sublayer_factor=2)
    assert st2.name == "g2_ibex_n16v2"
    assert [layer.name for layer in st2.layers] == [layer.name for layer in st1.layers]
    for l1, l2 in zip(st1.layers, st2.layers, strict=True):
        assert l2.n_sub == 2 * l1.n_sub
    _, rows = population()
    local, shares = dry.area_map(rows, 16)
    p1 = dry.embed(st1, local)
    p2 = dry.embed(st2, local)
    for tier in dry.inspect_tiers.TIERS:
        np.testing.assert_array_equal(p2[tier], p1[tier])
        assert float(p2[tier].sum()) == pytest.approx(shares[tier], rel=1e-12)
    for bad in (0, -1, True, 1.5):
        with pytest.raises(ValueError, match="sublayer_factor"):
            dry.build_stack(16, PACKAGE, sublayer_factor=bad)


def test_coarsen_die_field_conserves_area_weighted_mean_on_synthetic_field():
    rng = np.random.default_rng(2026)
    fine = 20.0 + rng.uniform(0.0, 40.0, size=(32, 32))
    # Strongly weight the high-edge partial boundary cells so unweighted averaging fails.
    fine[31, :] += 100.0
    fine[:, 31] += 50.0
    coarse = dry.coarsen_die_field(fine, 16)
    assert coarse.shape == (16, 16)
    w32 = dry.support_areas(32)["active_area_um2"]
    w16 = dry.support_areas(16)["active_area_um2"]
    assert float(np.average(coarse, weights=w16)) == pytest.approx(float(np.average(fine, weights=w32)), rel=1e-13)
    # Constant field is preserved identically.
    np.testing.assert_allclose(dry.coarsen_die_field(np.full((32, 32), 42.5), 16), 42.5, rtol=0, atol=1e-14)
    # Invalid shape or NaN must be refused.
    with pytest.raises(ValueError):
        dry.coarsen_die_field(np.ones((16, 16)), 16)
    bad = fine.copy()
    bad[0, 0] = np.nan
    with pytest.raises(ValueError):
        dry.coarsen_die_field(bad, 16)


def test_budget_refusal_fires_for_hotspot_n32_and_writes_cost_receipt(tmp_path):
    mb = _mesh_bundle(tmp_path)

    def must_not_run(*args, **kwargs):
        raise AssertionError("solver must not be invoked when projected peak exceeds cap")

    out = tmp_path / "n32_hotspot"
    ok = dry.solve(mb, "n32", "hotspot", "nominal", out, 900,
                   run_solver=must_not_run, memory_peak=lambda: 1234, image=dry.IMAGE)
    assert ok is False
    receipt = json.loads((out / "receipt.json").read_text(encoding="utf-8"))
    assert receipt["status"] == "refused-by-budget"
    assert receipt["ok"] is False
    assert receipt["refused_by_budget"] is True
    assert receipt["cost_projection"]["exceeds_cap"] is True
    assert receipt["cost_projection"]["ram_multiplier"] == dry.L88_RAM_MULTIPLIER
    assert receipt["cost_projection"]["node_linear_peak_gib"] == pytest.approx(6.67, abs=0.05)
    assert receipt["cost_projection"]["projected_peak_gib"] == pytest.approx(10.0, abs=0.1)
    assert not (out / "source_fields_K.npz").exists()


def test_mesh_slice_summarize_handles_refused_hotspot_n32_and_refuses_genuine_failure(tmp_path):
    mb = _mesh_bundle(tmp_path)
    results = tmp_path / "results"
    for mesh_case in MESH_V3:
        for kind in ("control", "nominal"):
            for solver in dry.SOLVERS:
                ok = dry.solve(mb, mesh_case, solver, kind, results / mesh_case / kind / solver, 900,
                               run_solver=fake_solver, memory_peak=lambda: 1234, image=dry.IMAGE)
                if mesh_case == "n32" and solver == "hotspot":
                    assert ok is False
                else:
                    assert ok is True

    dry.summarize(mb, results, cases=MESH_V3)
    comp = json.loads((results / "comparison.json").read_text(encoding="utf-8"))
    assert comp["status"] == "REPORTED_ONLY" and comp["bars"] is None
    assert comp["cases"] == list(MESH_V3) and comp["solvers"] == list(dry.SOLVERS)
    # Pairwise at n32 must exclude hotspot completely.
    assert len(comp["pairwise"]["n16"]) == 6
    assert len(comp["pairwise"]["n16v2"]) == 6
    assert len(comp["pairwise"]["n32"]) == 2
    assert all("hotspot" not in row["pair"] for row in comp["pairwise"]["n32"])
    # Mesh section: 12 rows (2 transitions x 3 solvers x 2 dies); hotspot n16->n32 is unmeasured.
    assert len(comp["mesh"]) == 12
    hs_lat = [r for r in comp["mesh"] if r["solver"] == "hotspot" and r["transition"] == "n16->n32"]
    assert len(hs_lat) == 2 and all(r["status"] == "unmeasured" and r["reason"] == "refused-by-budget" for r in hs_lat)
    lat_measured = [r for r in comp["mesh"] if r["solver"] != "hotspot" and r["transition"] == "n16->n32"]
    assert len(lat_measured) == 4 and all(r["status"] == "measured" and r["coarsening"] == "area-weighted" for r in lat_measured)
    vert_measured = [r for r in comp["mesh"] if r["transition"] == "n16->n16v2"]
    assert len(vert_measured) == 6 and all(r["status"] == "measured" and r["coarsening"] == "native" for r in vert_measured)

    # Spoofing refused-by-budget on an in-budget unit (n16/nominal/ice) must fail summarize.
    ice_rec_path = results / "n16/nominal/ice/receipt.json"
    orig_ice = ice_rec_path.read_bytes()
    spoof = json.loads(orig_ice)
    spoof["status"] = "refused-by-budget"
    spoof["ok"] = False
    dry.write_json(ice_rec_path, spoof)
    with pytest.raises(ValueError, match="without cap breach"):
        dry.summarize(mb, results, cases=MESH_V3)
    ice_rec_path.write_bytes(orig_ice)

    # Genuine failure on a budgeted unit (n32/nominal/pact) must fail summarize.
    pact_rec_path = results / "n32/nominal/pact/receipt.json"
    pact_rec = json.loads(pact_rec_path.read_text(encoding="utf-8"))
    pact_rec["status"] = "failed"
    pact_rec["ok"] = False
    dry.write_json(pact_rec_path, pact_rec)
    with pytest.raises(ValueError, match="failed solver/control"):
        dry.summarize(mb, results, cases=MESH_V3)


def test_vertical_mode_summarizes_ice_pact_over_three_sublayer_factors(tmp_path):
    st3 = dry.build_stack(16, PACKAGE, sublayer_factor=3)
    st1 = dry.build_stack(16, PACKAGE, sublayer_factor=1)
    assert st3.name == "g2_ibex_n16v3"
    assert [l3.n_sub for l3 in st3.layers] == [3 * l1.n_sub for l1 in st1.layers]
    mb = _mesh_bundle(tmp_path)
    results = tmp_path / "results"
    cases, solvers = ("n16", "n16v2", "n16v3"), ("ice", "pact")
    for mesh_case in cases:
        for kind in ("control", "nominal"):
            for solver in solvers:
                assert dry.solve(mb, mesh_case, solver, kind, results / mesh_case / kind / solver, 600,
                                 run_solver=fake_solver, memory_peak=lambda: 1234, image=dry.IMAGE)
    dry.summarize(mb, results, cases=cases, solvers=solvers)
    comp = json.loads((results / "comparison.json").read_text(encoding="utf-8"))
    assert comp["cases"] == list(cases) and comp["solvers"] == list(solvers)
    assert not any("hotspot" in key for key in comp["receipts"])
    assert all(len(comp["pairwise"][c]) == 2 and comp["pairwise"][c][0]["pair"] == ["ice", "pact"] for c in cases)
    transitions = sorted({row["transition"] for row in comp["mesh"]})
    assert transitions == ["n16->n16v2", "n16->n16v3", "n16v2->n16v3"]
    assert len(comp["mesh"]) == 3 * 2 * 2
    assert all(r["status"] == "measured" and r["coarsening"] == "native" and r["base_peak_rise_K"] > 0
               for r in comp["mesh"])
    # The stepwise row compares against n16v2, not n16: perturb n16 only and the n16v2->n16v3 rows stay put.
    path = results / "n16/nominal/pact/source_fields_K.npz"
    with np.load(path, allow_pickle=False) as data:
        maps = {key: data[key] + 1.0 for key in data.files}
    dry.write_npz(path, maps)
    rec_path = results / "n16/nominal/pact/receipt.json"
    rec = json.loads(rec_path.read_text(encoding="utf-8"))
    rec["artifacts_sha256"]["source_fields_K.npz"] = dry.digest(path)
    dry.write_json(rec_path, rec)
    dry.summarize(mb, results, cases=cases, solvers=solvers)
    moved = json.loads((results / "comparison.json").read_text(encoding="utf-8"))["mesh"]
    by_key = {(r["solver"], r["die"], r["transition"]): r for r in comp["mesh"]}
    for r in moved:
        before = by_key[(r["solver"], r["die"], r["transition"])]
        if r["solver"] == "pact" and r["transition"].startswith("n16->"):
            assert r["absolute_peak_rise_change_K"] != pytest.approx(before["absolute_peak_rise_change_K"])
        else:
            assert r == before
    with pytest.raises(ValueError, match="solvers must include ice"):
        dry.summarize(mb, results, cases=cases, solvers=("pact", "hotspot"))
    with pytest.raises(ValueError, match="solvers must include ice"):
        dry.summarize(mb, results, cases=cases, solvers=("ice", "ice"))
    with pytest.raises(ValueError, match="solvers must include ice"):
        dry.summarize(mb, results, cases=cases, solvers=("ice", "pact", "pact"))
    with pytest.raises(ValueError, match="without repeats"):
        dry.summarize(mb, results, cases=("n16", "n16v2", "n16v2"), solvers=solvers)
    # Asking for a solver the run never produced fails on its missing receipt.
    with pytest.raises(FileNotFoundError):
        dry.summarize(mb, results, cases=cases, solvers=dry.SOLVERS)


def test_sha_guard_matches_actual_bytes(tmp_path):
    path = tmp_path / "input"
    path.write_bytes(b"data")
    pin = hashlib.sha256(b"data").hexdigest()
    assert dry.verify_digest(path, pin) == pin
    path.write_bytes(b"changed")
    with pytest.raises(ValueError, match="mismatch"):
        dry.verify_digest(path, pin)


def test_all_14_sensitivity_cases_build_and_validate():
    assert len(dry.SENS_SPECS) == 14
    nom = dry.build_stack(16, PACKAGE, params=dry.NOMINAL)
    nom_planes = sum(1 for _ in nom.sublayers())
    for case_name, overrides in dry.SENS_SPECS.items():
        params = dry.dataclasses.replace(dry.NOMINAL, **overrides)
        st = dry.build_stack(16, PACKAGE, params=params, name=f"g2_ibex_n16_{case_name}")
        assert st.validate() is st
        side = params.lid_widths * dry.PAD_UM
        assert st.size_um == pytest.approx((side, side))
        assert st.htc == pytest.approx(1.0 / (params.cooler_R_K_W * side**2 * 1e-12), rel=1e-12)
        for d in st.dies:
            assert d.source_um == 2
        if case_name in ("tim_R_0p5", "tim_R_2p0"):
            # TIM area-resistance sweep keeps the exact mesh and changes only k_tim.
            assert st.grid == nom.grid
            assert sum(1 for _ in st.sublayers()) == nom_planes
            assert st.materials["tim"].k == pytest.approx(nom.materials["tim"].k / params.tim_R_scale)
            assert [l.thickness_um for l in st.layers] == [l.thickness_um for l in nom.layers]
        if case_name == "hybrid_R_2p5":
            assert st.materials["hybrid"].k == pytest.approx(1e-6 / 2.5e-6)


@pytest.mark.parametrize(("case_name", "expected_lid_w", "expected_offset"), [
    ("lid_w_2", 2, 8),
    ("nominal", 3, 16),
    ("lid_w_4", 4, 24),
])
def test_lid_width_cases_center_die_crop_where_power_sits(case_name, expected_lid_w, expected_offset):
    params = dry.dataclasses.replace(dry.NOMINAL, **dry.SENS_SPECS[case_name])
    st = dry.build_stack(16, PACKAGE, params=params)
    offset, n, (sy, sx), _ = dry.die_slice(st)
    assert n == 16 and offset == expected_offset
    assert st.grid == (expected_lid_w * 16, expected_lid_w * 16)
    _, rows = population()
    local, shares = dry.area_map(rows, 16)
    embedded = dry.embed(st, local)
    for tier in dry.inspect_tiers.TIERS:
        in_crop = float(embedded[tier][sy, sx].sum())
        assert in_crop == pytest.approx(shares[tier], rel=1e-12)
        mask = np.ones_like(embedded[tier], dtype=bool)
        mask[sy, sx] = False
        assert float(embedded[tier][mask].sum()) == 0.0
    # Control peak check also follows die_slice(stack) on all lid widths.
    ctrl_fields = {d.name: np.full(st.grid[::-1], 300.0) for d in st.dies}
    ctrl_fields["bottom"][offset + 2, offset + 1] = 310.0
    ctrl_fields["upper"][offset + 2, offset + 1] = 301.0
    assert dry.check_control(ctrl_fields, st)["package_row_col"] == [offset + 2, offset + 1]


def test_nominal_n16_and_n16v2_match_dry_v3_bundle_bytes_a15(tmp_path):
    v3_bundle = Path(__file__).resolve().parent / "record/2026-11-22_dry_v3/bundle"
    if not v3_bundle.is_dir():
        pytest.skip("G2 dry v3 bundle not present on disk")
    for case_name, sub_f in (("n16", 1), ("n16v2", 2)):
        st = dry.build_stack(16, PACKAGE, sublayer_factor=sub_f, params=dry.NOMINAL)
        rebuilt = tmp_path / f"{case_name}_stack.yaml"
        dry.atomic_bytes(rebuilt, yaml.safe_dump(dry.stack_document(st), sort_keys=False).encode("utf-8"))
        assert dry.digest(rebuilt) == dry.digest(v3_bundle / case_name / "stack.yaml")
    inv_path = v3_bundle / "inventory.json"
    if inv_path.is_file():
        inv = json.loads(inv_path.read_text(encoding="utf-8"))
        local, _ = dry.area_map(inv["rectangles"], 16)
        st16 = dry.build_stack(16, PACKAGE, sublayer_factor=1, params=dry.NOMINAL)
        emb = dry.embed(st16, local)
        with np.load(v3_bundle / "n16/power.npz", allow_pickle=False) as v3_p:
            for tier in dry.inspect_tiers.TIERS:
                np.testing.assert_array_equal(emb[tier], v3_p[tier])


def test_summarize_sensitivity_reports_peaks_pairwise_and_deltas_vs_nominal(tmp_path):
    sens_cases = ("nominal", "lid_w_4", "tim_R_2p0")
    bundle = tmp_path / "sens_bundle"
    _, rows = population()
    local, _ = dry.area_map(rows, 16)
    ctrl_local = dry.asymmetric_control(16)
    for cname in sens_cases:
        params = dry.dataclasses.replace(dry.NOMINAL, **dry.SENS_SPECS[cname])
        st = dry.build_stack(16, PACKAGE, params=params, name=f"g2_ibex_n16_{cname}")
        folder = bundle / cname
        folder.mkdir(parents=True)
        dry.atomic_bytes(folder / "stack.yaml", yaml.safe_dump(dry.stack_document(st), sort_keys=False).encode("utf-8"))
        dry.write_npz(folder / "power.npz", dry.embed(st, local))
        dry.write_npz(folder / "control.npz", dry.embed(st, ctrl_local))

    results = tmp_path / "sens_results"
    for cname in sens_cases:
        scale = 1.2 if cname == "tim_R_2p0" else 1.0
        for kind in ("control", "nominal"):
            for solver in dry.SOLVERS:
                assert dry.solve(
                    bundle, cname, solver, kind, results / cname / kind / solver, 600,
                    run_solver=lambda st, p, wd, timeout, sc=scale: {
                        k: 301.0 + v * 100.0 * sc for k, v in p.items()
                    },
                    memory_peak=lambda: 1234, image=dry.IMAGE,
                )

    dry.summarize_sensitivity(bundle, results, cases=sens_cases)
    out = json.loads((results / "sensitivity.json").read_text(encoding="utf-8"))
    assert out["status"] == "REPORTED_ONLY" and out["bars"] is None
    assert set(out["pairwise"]) == set(sens_cases)
    tim_deltas = [d for d in out["sensitivity_vs_nominal"] if d["case"] == "tim_R_2p0"]
    assert len(tim_deltas) == 6 and all(d["delta_peak_rise_K"] > 0 and d["delta_peak_rise_pct"] > 0 for d in tim_deltas)


def test_coarsen_power_map_conserves_total_and_refuses_bad_input():
    rng = np.random.default_rng(42)
    fine = rng.uniform(0.0, 1e-5, size=(32, 32))
    coarse = dry.coarsen_power_map(fine, 16)
    assert coarse.shape == (16, 16)
    assert float(coarse.sum()) == pytest.approx(float(fine.sum()), rel=1e-14)
    np.testing.assert_allclose(coarse[0, 0], fine[:2, :2].sum(), rtol=0, atol=1e-18)
    with pytest.raises(ValueError):
        dry.coarsen_power_map(-fine, 16)
    with pytest.raises(ValueError):
        dry.coarsen_power_map(np.ones((15, 15)), 16)


def test_workload_solve_and_summarize_pipeline(tmp_path):
    # Minimal 2-window synthetic workload bundle on n16v2 verifying solve + summarize_workload.
    bundle = tmp_path / "w_bundle"
    st = dry.build_stack(16, PACKAGE, sublayer_factor=2)
    folder = bundle / "n16v2"
    (folder / "cases").mkdir(parents=True)
    dry.atomic_bytes(folder / "stack.yaml", yaml.safe_dump(dry.stack_document(st), sort_keys=False).encode("utf-8"))
    _, rows = population()
    nom_local, nom_shares = dry.area_map(rows, 16)
    dry.write_npz(folder / "power.npz", dry.embed(st, nom_local))
    dry.write_npz(folder / "control.npz", dry.embed(st, dry.asymmetric_control(16)))
    w_local = {"bottom": np.full((16, 16), 0.004 / 256), "upper": np.full((16, 16), 0.002 / 256)}
    dry.write_npz(folder / "cases/p0__w000.npz", dry.embed(st, w_local))
    dry.write_npz(folder / "cases/bar_control_1p10.npz", dry.embed(st, {t: 1.10 * v for t, v in w_local.items()}))
    dry.write_json(bundle / "model.json", {
        "mode": "workload",
        "mesh_case": "n16v2",
        "g3_source": {"power_manifest_sha256": "a" * 64, "corner": "tt"},
        "workload_cases": [{"case_id": "p0__w000", "unit_id": "p0/w000", "program": "p0", "window_index": 0}],
        "bar_control": {"case_id": "bar_control_1p10", "base_case_id": "p0__w000", "base_unit_id": "p0/w000",
                        "scale_factor": 1.10, "solver": "pact"},
        "placeholder_nominal": {"case_id": "nominal", "tier_power_W": nom_shares},
        "n16v3_status": "skipped-for-budget",
    })

    results = tmp_path / "w_results"
    for case in ("control", "p0__w000", "nominal"):
        for solver in dry.SOLVERS:
            assert dry.solve(bundle, "n16v2", solver, case, results / "n16v2" / case / solver, 600,
                             run_solver=fake_solver, memory_peak=lambda: 1234, image=dry.IMAGE)
    assert dry.solve(bundle, "n16v2", "pact", "bar_control_1p10", results / "n16v2/bar_control_1p10/pact", 600,
                     run_solver=fake_solver, memory_peak=lambda: 1234, image=dry.IMAGE)

    dry.summarize_workload(bundle, results)
    comp = json.loads((results / "comparison.json").read_text(encoding="utf-8"))
    assert comp["mode"] == "workload" and comp["bars"] is None
    assert len(comp["pairwise"]["p0__w000"]) == 6
    assert len(comp["bar_control"]["pairwise"]) == 2
    assert len(comp["placeholder_nominal"]["pairwise"]) == 6
