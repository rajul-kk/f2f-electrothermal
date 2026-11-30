"""G3 stage 2: OpenSTA per-window power extraction, annotation audit, and 32x32 tier binning.

Paired arms on one pinned OpenSTA/ORFS image:
  - default: r1 scripted vectorless activity (0.2 / duty 0.5 on inputs and register outputs)
  - VCD windows: crc32/w000..w003 and idle/w000..w003 from G3 dry smoke v1 (hash-verified)

Reuses dry_adapter (archive extraction, DEF-escape decoding, atomic writes) and imports
gates/g2/dry_stack (PAD_UM, DIE_UM, dimensions, rectangles, support_areas).
"""

import argparse
import hashlib
import importlib.util
import io
import json
import math
import os
import re
import subprocess
import sys
import time
from pathlib import Path

import numpy as np

_G3_DIR = Path(__file__).resolve().parent
_G2_DIR = _G3_DIR.parent / "g2"


def _load_mod(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


adapter = _load_mod(_G3_DIR / "dry_adapter.py", "g3_power_adapter")
if str(_G2_DIR) not in sys.path:
    sys.path.insert(0, str(_G2_DIR))
dry_stack = _load_mod(_G2_DIR / "dry_stack.py", "g3_power_g2_dry_stack")

# Pinned ORFS image used by G81b (FYP docker/versions.env:9 and gates/g81b/record/manifest.json:10).
ORFS_IMAGE = "openroad/orfs@sha256:55266bc72fd67238407fa0c60da5a7f83c25ea14123829df769437d0dd0649ed"
OPENROAD_BIN = "/OpenROAD-flow-scripts/tools/install/OpenROAD/bin/openroad"
ARCHIVE_SHA = "afa5157fb45e0c8038d9dcb4d0e5771ffc2264617829fea1f338df92bb0aee08"
PIN3D_COMMIT = "51a19d6ffa8e4483a1a3357fb69c5038d720b0b8"
VCD_SCOPE = "tb/dut"
BIN_GRID = 32
CATEGORIES = ("internal", "switching", "leakage", "total")
ANNOTATION_PROPOSED_MIN = 0.99
CONSERVATION_MAX_REL = 0.001  # 0.1% bar from gates/g3/draft.md:38
CONTAINER_MEM_CAP_BYTES = 6 * 1024**3
L88_MARGIN = 1.5
# Prior from G81b timing.json (8,983 s / 419 windows = 21.4 s/window); peak RAM unmeasured prior (1.0 GiB nominal).
G81B_POWER_PRIOR = {
    "source": "FYP gates/g81b/runs/main/timing.json (8983 s / 419 windows); peak RAM prior is an unmeasured assumption",
    "wall_s_per_window": 8983.0 / 419.0,
    "assumed_peak_bytes": int(1.0 * 1024**3),
}

# Pinned r1 tier Liberty SHA-256 digests from Pin-3D commit 51a19d6f (gates/g1/runs/g1-v1-r1/record/asap7_3D_config.mk:62-73).
TIER_LIBERTY_PINS = {
    "asap7sc7p5t_AO_RVT_FF_nldm_211120.bottom.lib": "b65b988020859408c5d8333ff42ffc713edb831cccf461afd07d30a4c477f3ae",
    "asap7sc7p5t_INVBUF_RVT_FF_nldm_220122.bottom.lib": "6f7be2d7861954eeeea68d5bd99fa798ba96b94550f0188616bd0fd5a4c6a569",
    "asap7sc7p5t_OA_RVT_FF_nldm_211120.bottom.lib": "0368bb74f49de2893de0d453c34b88fd0c94a09daec5937e99de7854f4e9fc7f",
    "asap7sc7p5t_SIMPLE_RVT_FF_nldm_211120.bottom.lib": "47c233f7552c99aabffa00f757eab216f90284aac04e15b0fdfe2bb065683968",
    "asap7sc7p5t_SEQ_RVT_FF_nldm_220123.bottom.lib": "82955ffc2d92c8a7e3f9a6df9242eac1fecd738f4ef1b2cc4d238de097ef5413",
    "asap7sc7p5t_AO_RVT_FF_nldm_211120.upper.lib": "869908629332611f99f38548ae931f9ebc774a3557c56260031e39202cdb746d",
    "asap7sc7p5t_INVBUF_RVT_FF_nldm_220122.upper.lib": "2176b1233cab3547e56a5e2d55237a01fe6fa065fab40542729470c77c2c0afe",
    "asap7sc7p5t_OA_RVT_FF_nldm_211120.upper.lib": "99cb20b0e6fd9e45a7e4a424e0c6077e48872db29e077d2a8bea5b85d63a5cd2",
    "asap7sc7p5t_SIMPLE_RVT_FF_nldm_211120.upper.lib": "303c4d3c114989b2d7414d7e90c0f8df6379087ca2eae7d603f1ed709d945d64",
    "asap7sc7p5t_SEQ_RVT_FF_nldm_220123.upper.lib": "a44833d5b839c0b455f43bb42b0a41f80610bb9106e944e94f176c4d20dfab14",
}

DEFAULT_ACTIVITY = {"input_activity": 0.2, "input_duty": 0.5, "reg_activity": 0.2, "reg_duty": 0.5}

_NUM = r"[-+]?\d+\.?\d*(?:[eE][-+]?\d+)?"
_TOTAL_RE = re.compile(rf"^Total\s+({_NUM})\s+({_NUM})\s+({_NUM})\s+({_NUM})\b", re.MULTILINE)
_ANN_TOTAL_RE = re.compile(r"Annotated\s+(\d+)\s+pin\s+activities", re.IGNORECASE)
_ANN_VCD_RE = re.compile(r"^\s*vcd\s+(\d+)\s*$", re.MULTILINE | re.IGNORECASE)
_ANN_UNANN_RE = re.compile(r"^\s*unannotated\s+(\d+)\s*$", re.MULTILINE | re.IGNORECASE)
_UNMATCHED_RE = re.compile(r"^.*(?:unmatched|scope\b.*not\s+found|cannot\s+find\s+scope).*$", re.MULTILINE | re.IGNORECASE)
_ACT_SETTINGS_RE = re.compile(
    r"^ACTIVITY_SETTINGS\s+mode=(\S+)\s+input_activity=(\S+)\s+input_duty=(\S+)\s+"
    r"reg_out_pins=(\d+)\s+reg_activity=(\S+)\s+reg_duty=(\S+)\s*$",
    re.MULTILINE,
)


def digest_file(path):
    h = hashlib.sha256()
    with Path(path).open("rb") as fh:
        for block in iter(lambda: fh.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def verify_file(path, expected):
    got = digest_file(path)
    if got != expected:
        raise ValueError(f"{path}: SHA-256 mismatch: got {got}, expected {expected}")
    return got


def write_npz_atomic(path, **arrays):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    buf = io.BytesIO()
    np.savez_compressed(buf, **arrays)
    tmp = path.with_name(path.name + ".partial")
    with tmp.open("wb") as fh:
        fh.write(buf.getvalue())
        fh.flush()
        os.fsync(fh.fileno())
    os.replace(tmp, path)


def cgroup_peak_bytes():
    loc = Path("/proc/self/cgroup").read_text(encoding="utf-8").strip()
    if loc != "0::/":
        raise ValueError("peak RAM requires a private cgroup v2 namespace")
    return int(Path("/sys/fs/cgroup/memory.peak").read_text(encoding="utf-8").strip())


def project_unit_cost(*, mem_cap_bytes=CONTAINER_MEM_CAP_BYTES, margin=L88_MARGIN, prior=G81B_POWER_PRIOR):
    """A10/L88: project OpenSTA per-window wall time and peak RAM with 1.5x margin."""
    proj_wall = float(prior["wall_s_per_window"] * margin)
    proj_peak = round(prior["assumed_peak_bytes"] * margin)
    return {
        "basis": prior["source"],
        "margin": float(margin),
        "projected_wall_s": proj_wall,
        "projected_peak_bytes": proj_peak,
        "projected_peak_gib": proj_peak / (1024**3),
        "cap_bytes": int(mem_cap_bytes),
        "cap_gib": mem_cap_bytes / (1024**3),
        "exceeds_cap": proj_peak > mem_cap_bytes,
    }


def render_opensta_tcl(odb_path, sdc_path, spef_path, lib_paths, *, vcd_path=None, vcd_scope=VCD_SCOPE):
    """Build a deterministic OpenSTA Tcl script for either default-activity or VCD power extraction."""
    lines = [
        f"read_db {Path(odb_path).as_posix()}",
        *[f"read_liberty {Path(p).as_posix()}" for p in sorted(lib_paths)],
        f"read_sdc {Path(sdc_path).as_posix()}",
        f"read_spef {Path(spef_path).as_posix()}",
    ]
    if vcd_path is None:
        # Reproduce r1 6_report.log:78-79 scripted vectorless activity (0.2 / duty 0.5).
        lines += [
            "set reg_pins [get_pins -of_objects [all_registers] -filter \"direction == output\"]",
            f"set_power_activity -input -activity {DEFAULT_ACTIVITY['input_activity']} -duty {DEFAULT_ACTIVITY['input_duty']}",
            f"set_power_activity -pins $reg_pins -activity {DEFAULT_ACTIVITY['reg_activity']} -duty {DEFAULT_ACTIVITY['reg_duty']}",
            (
                'puts "ACTIVITY_SETTINGS mode=default '
                f"input_activity={DEFAULT_ACTIVITY['input_activity']} input_duty={DEFAULT_ACTIVITY['input_duty']} "
                f'reg_out_pins=[llength $reg_pins] reg_activity={DEFAULT_ACTIVITY["reg_activity"]} '
                f'reg_duty={DEFAULT_ACTIVITY["reg_duty"]}"'
            ),
        ]
    else:
        lines += [
            f"read_vcd -scope {vcd_scope} {Path(vcd_path).as_posix()}",
            "report_activity_annotation",
        ]
    lines += [
        "report_power -digits 8",
        "report_power -instances [get_cells *] -digits 8",
        "puts POWER_COMPLETE",
    ]
    return "\n".join(lines) + "\n"


def parse_annotation_coverage(report_text):
    """Parse OpenSTA report_activity_annotation counts and any unmatched scope warnings."""
    m_ann = _ANN_TOTAL_RE.search(report_text)
    m_unann = _ANN_UNANN_RE.search(report_text)
    if m_ann is None or m_unann is None:
        raise ValueError("OpenSTA VCD report missing activity annotation counts")
    annotated = int(m_ann.group(1))
    unannotated = int(m_unann.group(1))
    m_vcd = _ANN_VCD_RE.search(report_text)
    if m_vcd is None:
        raise ValueError("OpenSTA VCD report missing the vcd annotation count")
    vcd_pins = int(m_vcd.group(1))
    total_pins = annotated + unannotated
    if total_pins <= 0:
        raise ValueError("OpenSTA activity annotation reports zero pins")
    unmatched = [line.strip() for line in _UNMATCHED_RE.findall(report_text)]
    # Only pins annotated from the VCD count; the aggregate also includes default/propagated activity.
    coverage = vcd_pins / total_pins
    return {
        "annotated_pins": annotated,
        "vcd_pins": vcd_pins,
        "unannotated_pins": unannotated,
        "total_pins": total_pins,
        "coverage_fraction": coverage,
        "meets_99pct_proposal": bool(coverage >= ANNOTATION_PROPOSED_MIN and not unmatched),
        "unmatched_scopes": unmatched,
    }


def parse_power_report(report_text, *, is_vcd):
    """Parse OpenSTA design total, per-instance W (internal, switching, leakage, total), and markers (L67/L72)."""
    if "POWER_COMPLETE" not in report_text:
        raise ValueError("OpenSTA report missing positive POWER_COMPLETE marker")
    m_tot = _TOTAL_RE.search(report_text)
    if m_tot is None:
        raise ValueError("OpenSTA report missing design Total power line")
    design_total = {cat: float(m_tot.group(i + 1)) for i, cat in enumerate(CATEGORIES)}
    if any(not math.isfinite(v) or v < 0 for v in design_total.values()):
        raise ValueError("OpenSTA design Total power contains negative or nonfinite values")

    instances = {}
    for line in report_text.splitlines():
        parts = line.split()
        if len(parts) == 5 and all(re.fullmatch(_NUM, tok) for tok in parts[:4]):
            vals = tuple(float(tok) for tok in parts[:4])
            if any(not math.isfinite(v) or v < 0 for v in vals):
                raise ValueError(f"negative or nonfinite power on instance {parts[4]!r}")
            raw_name = parts[4]
            if raw_name in instances:
                raise ValueError(f"duplicate instance power row for {raw_name!r}")
            instances[raw_name] = vals
    if not instances:
        raise ValueError("OpenSTA report contains zero per-instance power rows")

    meta = {"design_total_W": design_total, "instance_count": len(instances)}
    if is_vcd:
        meta["annotation"] = parse_annotation_coverage(report_text)
    else:
        m_act = _ACT_SETTINGS_RE.search(report_text)
        if m_act is None:
            raise ValueError("default-activity report missing ACTIVITY_SETTINGS line")
        meta["activity_settings"] = {
            "mode": m_act.group(1),
            "input_activity": float(m_act.group(2)),
            "input_duty": float(m_act.group(3)),
            "reg_out_pins": int(m_act.group(4)),
            "reg_activity": float(m_act.group(5)),
            "reg_duty": float(m_act.group(6)),
        }
    return instances, meta


def join_power_to_tiers(raw_instances, rect_rows):
    """Join OpenSTA instance power rows to placed tier rectangles using dry_adapter.decode_def_name."""
    by_canonical = {}
    for raw_name, vals in raw_instances.items():
        canon = adapter.decode_def_name(raw_name.removeprefix("\\"))
        if canon in by_canonical:
            raise ValueError(f"canonical name collision after DEF-escape decoding: {canon!r}")
        by_canonical[canon] = vals

    # G2's inventory keeps DEF-escaped names (q\[0\]); OpenSTA reports them decoded (q[0]).
    placed_names = {adapter.decode_def_name(row["name"]) for row in rect_rows}
    if len(placed_names) != len(rect_rows):
        raise ValueError("duplicate instance names in placed rectangle inventory after DEF-escape decoding")
    unmatched_power = sorted(set(by_canonical) - placed_names)
    missing_power = sorted(placed_names - set(by_canonical))
    if unmatched_power or missing_power:
        raise ValueError(
            f"power-to-placement join mismatch: unmatched_power={unmatched_power[:5]} ({len(unmatched_power)}), "
            f"missing_power={missing_power[:5]} ({len(missing_power)})"
        )

    joined = []
    tier_totals = {tier: dict.fromkeys(CATEGORIES, 0.0) for tier in ("bottom", "upper")}
    for row in rect_rows:
        vals = by_canonical[adapter.decode_def_name(row["name"])]
        entry = {**row, "power_W": dict(zip(CATEGORIES, vals, strict=True))}
        joined.append(entry)
        for cat, v in entry["power_W"].items():
            tier_totals[row["tier"]][cat] += v
    return joined, tier_totals


def bin_tier_power_maps(joined_rows, n=BIN_GRID, *, padded_um=dry_stack.PAD_UM):
    """Conservative footprint-overlap binning onto n x n die tiles over G2's padded_um square.

    Note: dry_stack.area_map allocates a single scalar total_W proportional to footprint area
    and requires both tiers per call, so it cannot weight instances by per-instance OpenSTA W
    directly. This function reuses dry_stack.PAD_UM and the exact same rectangle-intersection
    geometry across all four power categories (internal, switching, leakage, total).
    """
    if not (isinstance(n, int) and not isinstance(n, bool) and n > 0):
        raise ValueError(f"invalid bin grid n={n!r}")
    if not joined_rows:
        raise ValueError("joined_rows must be non-empty")

    pitch = padded_um / n
    maps = {tier: {cat: np.zeros((n, n), dtype=np.float64) for cat in CATEGORIES} for tier in ("bottom", "upper")}
    leaf_sums = {tier: dict.fromkeys(CATEGORIES, 0.0) for tier in ("bottom", "upper")}

    for row in joined_rows:
        x, y, w, h = row["rect_um"]
        tier = row["tier"]
        cell_area = w * h
        if tier not in maps or cell_area <= 0 or min(x, y) < 0 or max(x + w, y + h) > padded_um + 1e-10:
            raise ValueError(f"invalid rectangle for {row['name']!r}: {row['rect_um']}")
        i0, i1 = max(0, math.floor(y / pitch)), min(n, math.ceil((y + h) / pitch))
        j0, j1 = max(0, math.floor(x / pitch)), min(n, math.ceil((x + w) / pitch))
        for cat in CATEGORIES:
            leaf_sums[tier][cat] += row["power_W"][cat]
        for i in range(i0, i1):
            dy = max(0.0, min(y + h, (i + 1) * pitch) - max(y, i * pitch))
            if dy <= 0:
                continue
            for j in range(j0, j1):
                dx = max(0.0, min(x + w, (j + 1) * pitch) - max(x, j * pitch))
                if dx <= 0:
                    continue
                frac = (dx * dy) / cell_area
                for cat in CATEGORIES:
                    maps[tier][cat][i, j] += row["power_W"][cat] * frac

    conservation = {}
    for tier in ("bottom", "upper"):
        conservation[tier] = {}
        for cat in CATEGORIES:
            tile_sum = float(maps[tier][cat].sum())
            leaf_sum = leaf_sums[tier][cat]
            rel_err = abs(tile_sum - leaf_sum) / leaf_sum if leaf_sum > 0 else abs(tile_sum)
            if rel_err > CONSERVATION_MAX_REL:
                raise ValueError(
                    f"{tier}/{cat}: binned sum {tile_sum:.6e} differs from leaf sum {leaf_sum:.6e} "
                    f"(rel={rel_err:.4e} > {CONSERVATION_MAX_REL})"
                )
            conservation[tier][cat] = {"leaf_W": leaf_sum, "tile_W": tile_sum, "rel_err": rel_err}
    return maps, conservation


def verify_inputs(smoke_record_dir, tgz_path, liberty_dir, *, archive_sha=ARCHIVE_SHA, liberty_pins=TIER_LIBERTY_PINS):
    """L85: authenticate smoke record (manifest, receipts, VCDs), r1 archive, and all 10 tier Liberties."""
    smoke_dir = Path(smoke_record_dir)
    tgz_path = Path(tgz_path)
    lib_dir = Path(liberty_dir)

    verify_file(tgz_path, archive_sha)
    lib_hashes = {}
    lib_paths = []
    for name, exp_sha in sorted(liberty_pins.items()):
        p = lib_dir / name
        lib_hashes[name] = verify_file(p, exp_sha)
        lib_paths.append(p)

    manifest = json.loads((smoke_dir / "manifest.json").read_bytes())
    plan_path = smoke_dir / "plan/dry_plan.json"
    plan_sha = verify_file(plan_path, manifest["dry_plan_sha256"])
    plan_doc = json.loads(plan_path.read_bytes())

    vcd_units = {}
    for prog in manifest["programs"]:
        prog_dir = smoke_dir / "results" / prog
        rec = json.loads((prog_dir / "receipt.json").read_bytes())
        if rec.get("ok") is not True or rec.get("dry_plan_sha256") != plan_sha:
            raise ValueError(f"smoke receipt for {prog!r} is failed or mismatched")
        n_win = len(plan_doc["programs"][prog]["windows"])
        for idx in range(n_win):
            fname = f"w{idx:03d}.vcd"
            vcd_path = prog_dir / fname
            exp_vcd_sha = rec.get("artifacts_sha256", {}).get(fname)
            if not exp_vcd_sha:
                raise ValueError(f"smoke receipt for {prog!r} missing hash for {fname}")
            vcd_sha = verify_file(vcd_path, exp_vcd_sha)
            vcd_units[f"{prog}/w{idx:03d}"] = {"program": prog, "window_index": idx, "vcd_path": vcd_path, "vcd_sha256": vcd_sha}
    return {
        "archive_sha256": archive_sha,
        "dry_plan_sha256": plan_sha,
        "liberty_sha256": lib_hashes,
        "liberty_paths": lib_paths,
        "vcd_units": vcd_units,
    }


def _default_run_opensta(tcl_path, log_path, *, timeout):
    with Path(log_path).open("w", encoding="utf-8", newline="\n") as fh:
        proc = subprocess.run(
            [OPENROAD_BIN, "-no_init", "-exit", str(tcl_path)],
            stdout=fh,
            stderr=subprocess.STDOUT,
            timeout=timeout,
            check=False,
        )
    return proc.returncode


def run_power_unit(
    unit_id,
    odb_path,
    sdc_path,
    spef_path,
    lib_paths,
    rect_rows,
    out_dir,
    *,
    vcd_path=None,
    vcd_sha256=None,
    liberty_pins=None,
    timeout=600.0,
    run_sta=None,
    memory_peak=cgroup_peak_bytes,
    image=None,
    mem_cap_bytes=CONTAINER_MEM_CAP_BYTES,
):
    """Run one OpenSTA power unit (default or one VCD window), resume if pinned receipt matches (A16/A17/L86)."""
    out_dir = Path(out_dir)
    is_vcd = vcd_path is not None
    receipt_path = out_dir / "receipt.json"
    maps_path = out_dir / "maps_32x32.npz"
    img = os.environ.get("ORFS_IMAGE") if image is None else image

    # Re-verify Liberty and VCD bytes on every call (L85).
    lib_hashes = {Path(p).name: digest_file(p) for p in sorted(lib_paths)}
    if liberty_pins is not None:
        for name, exp in liberty_pins.items():
            if lib_hashes.get(name) != exp:
                raise ValueError(f"Liberty {name!r} SHA-256 mismatch: got {lib_hashes.get(name)}, expected {exp}")
    actual_vcd_sha = None
    if is_vcd:
        actual_vcd_sha = verify_file(vcd_path, vcd_sha256) if vcd_sha256 else digest_file(vcd_path)

    # A17: resume only if existing receipt is ok and matches image, Liberty, VCD, and maps_32x32.npz bytes.
    if receipt_path.is_file():
        prev = json.loads(receipt_path.read_bytes())
        if (
            prev.get("ok") is True
            and prev.get("image") == ORFS_IMAGE
            and prev.get("unit_id") == unit_id
            and prev.get("liberty_sha256") == lib_hashes
            and prev.get("vcd_sha256") == actual_vcd_sha
            and maps_path.is_file()
            and digest_file(maps_path) == prev.get("maps_sha256")
        ):
            print(f"RESUME power/{unit_id}: verified existing maps match pins", flush=True)
            return True

    proj = project_unit_cost(mem_cap_bytes=mem_cap_bytes)
    print(
        f"EXPECTED_COST power/{unit_id}: projected_wall_s={proj['projected_wall_s']:.1f} "
        f"projected_peak_GiB={proj['projected_peak_gib']:.2f} (1.5x margin) cap_GiB={proj['cap_gib']:.2f}",
        flush=True,
    )
    out_dir.mkdir(parents=True, exist_ok=True)
    record = {
        "stage": "power",
        "unit_id": unit_id,
        "arm": "vcd" if is_vcd else "default",
        "status": "failed",
        "ok": False,
        "image": img,
        "liberty_sha256": lib_hashes,
        "vcd_sha256": actual_vcd_sha,
        "cost_projection": proj,
    }
    start = time.monotonic()
    try:
        if img != ORFS_IMAGE:
            raise ValueError(f"unpinned ORFS image {img!r}; expected {ORFS_IMAGE!r}")
        if not (math.isfinite(timeout) and timeout > 0):
            raise ValueError("timeout must be positive")
        memory_peak()
        if proj["exceeds_cap"]:
            record["status"] = "refused-by-budget"
            record["refused_by_budget"] = True
        else:
            tcl_path = out_dir / "power.tcl"
            log_path = out_dir / "sta.log"
            adapter.write_text_atomic(
                render_opensta_tcl(odb_path, sdc_path, spef_path, lib_paths, vcd_path=vcd_path), tcl_path
            )
            runner = _default_run_opensta if run_sta is None else run_sta
            rc = runner(tcl_path, log_path, timeout=timeout)
            record["returncode"] = int(rc)
            if rc != 0:
                raise RuntimeError(f"OpenSTA exited with rc={rc}")
            report_text = log_path.read_text(encoding="utf-8")
            raw_inst, meta = parse_power_report(report_text, is_vcd=is_vcd)
            joined, tier_totals = join_power_to_tiers(raw_inst, rect_rows)
            maps, conservation = bin_tier_power_maps(joined, n=BIN_GRID)
            npz_arrays = {f"{tier}_{cat}_W": maps[tier][cat] for tier in ("bottom", "upper") for cat in CATEGORIES}
            write_npz_atomic(maps_path, **npz_arrays)
            leaf_total_W = tier_totals["bottom"]["total"] + tier_totals["upper"]["total"]
            design_total_W = meta["design_total_W"]["total"]
            record.update(
                meta=meta,
                tier_totals_W=tier_totals,
                leaf_total_W=leaf_total_W,
                design_minus_leaf_W=design_total_W - leaf_total_W,
                conservation=conservation,
                maps_sha256=digest_file(maps_path),
                status="ok",
                ok=True,
            )
    except Exception as exc:  # noqa: BLE001 - retain failed-unit cost receipt (L86)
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
        record["scratch_bytes"] = sum(p.stat().st_size for p in out_dir.rglob("*") if p.is_file())
        adapter.write_json_atomic(record, receipt_path)
    return record["ok"]


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    sub = ap.add_subparsers(dest="stage", required=True)

    p_proj = sub.add_parser("project")
    p_proj.add_argument("unit_id")

    p_ver = sub.add_parser("verify")
    p_ver.add_argument("smoke_record", type=Path)
    p_ver.add_argument("tgz", type=Path)
    p_ver.add_argument("liberty_dir", type=Path)
    p_ver.add_argument("out_manifest", type=Path)

    p_unit = sub.add_parser("unit")
    p_unit.add_argument("unit_id")
    p_unit.add_argument("odb", type=Path)
    p_unit.add_argument("sdc", type=Path)
    p_unit.add_argument("spef", type=Path)
    p_unit.add_argument("liberty_dir", type=Path)
    p_unit.add_argument("inventory_json", type=Path)
    p_unit.add_argument("out_dir", type=Path)
    p_unit.add_argument("--vcd", type=Path, default=None)
    p_unit.add_argument("--vcd-sha256", default=None)
    p_unit.add_argument("--timeout", type=float, default=600.0)

    args = ap.parse_args(argv)
    if args.stage == "project":
        p = project_unit_cost()
        print(
            f"EXPECTED_COST power/{args.unit_id}: projected_wall_s={p['projected_wall_s']:.1f} "
            f"projected_peak_GiB={p['projected_peak_gib']:.2f} (1.5x margin) cap_GiB={p['cap_gib']:.2f}"
        )
    elif args.stage == "verify":
        info = verify_inputs(args.smoke_record, args.tgz, args.liberty_dir)
        serializable = {
            "orfs_image": ORFS_IMAGE,
            "archive_sha256": info["archive_sha256"],
            "dry_plan_sha256": info["dry_plan_sha256"],
            "liberty_sha256": info["liberty_sha256"],
            "vcd_units": {k: {"program": v["program"], "window_index": v["window_index"], "vcd_sha256": v["vcd_sha256"]}
                          for k, v in info["vcd_units"].items()},
        }
        adapter.write_json_atomic(serializable, args.out_manifest)
    else:
        inv = json.loads(args.inventory_json.read_bytes())
        lib_paths = [args.liberty_dir / name for name in sorted(TIER_LIBERTY_PINS)]
        ok = run_power_unit(
            args.unit_id, args.odb, args.sdc, args.spef, lib_paths, inv["rectangles"], args.out_dir,
            vcd_path=args.vcd, vcd_sha256=args.vcd_sha256, liberty_pins=TIER_LIBERTY_PINS, timeout=args.timeout,
        )
        return 0 if ok else 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
