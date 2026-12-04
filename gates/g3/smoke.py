"""G3 dry-smoke runner: thin CLI over dry_adapter for prepare, Verilator build/run, and check.

No simulation runs at import time (A8). Every stage pins input/artifact bytes (L85),
writes strict UTF-8 JSON atomically (L9/L31/L42), keeps failed-unit costs (L86),
fails per unit (A16), and resumes completed units only when pinned hashes match (A17).
"""

import argparse
import importlib.util
import json
import math
import os
import subprocess
import sys
import time
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location("g3_dry_adapter", Path(__file__).with_name("dry_adapter.py"))
adapter = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(adapter)

ARCHIVE_SHA = "afa5157fb45e0c8038d9dcb4d0e5771ffc2264617829fea1f338df92bb0aee08"
# Pinned opentsense:g93a image ID from FYP gates/g81b/record/manifest.json:9 (Verilator 5.032).
IMAGE = "sha256:76e2685256694157a3b1937008377de4f8554be7b712776f88dbbde878716e98"
PROGRAMS = ("crc32", "idle")
TEST_PROGRAMS = ("matmult-int", "md5sum", "nsichneu", "qrduino")
# G5 estimator population (G84 programs_by_split): the other train programs and the cal programs.
TRAIN_PROGRAMS = ("aha-mont64", "edn", "huffbench", "nettle-aes", "nettle-sha256", "picojpeg",
                  "sglib-combined", "statemate", "tarfind", "ud")
CAL_PROGRAMS = ("depthconv", "slre", "wikisort", "xgboost")
ALL_PROGRAMS = PROGRAMS + TEST_PROGRAMS + TRAIN_PROGRAMS + CAL_PROGRAMS
MAX_CYCLES = 6_000_000  # FYP gates/g81b/run.sh:13

# Pinned G81b harness, functional models, and software images from FYP gates/g81b/.
G81B_COMMON_PINS = {
    "ibex_tb_g81b.v": "6507d8e7fc25c6661b0319604c48a9cdc263beef5adcfa17426a760cb53184e4",
    "main.cpp": "048839c9e07d9164cedb785ca3ae81174368ce2d411833823879d1c1db502c4f",
    "models.v": "de2fcc583f2d4a4da353582145c0f1f825f041214b24c3b86cc162396c1e6b88",
}
G81B_HEX_PINS = {
    "crc32": "0ece44f4a9421d7c2b8a88a380f0619ba91f785b8ac6bc617044f166e2876850",
    "idle": "76db504e55a4859fb3750767a1c2b656c899dc1424720dcde7ee2fa70e3c368f",
    "matmult-int": "352f4935813361bc2f728f35192895c4b5fff4041acf532355f2439e543cf864",
    "md5sum": "7588031b2305b8e0de7a113507cda25c11c0fd9ae5ecf22eced1c5b51eee49dd",
    "nsichneu": "3c580a14b7215b20ddffb85362f90858255ea327742ef04d951d96225eb241b4",
    "qrduino": "dcc0a09931e88cbbbc298f9a1eb481c15d14b3b5a41daf350e94761567d008e0",
    # G5: sha256 of FYP gates/g81b/runs/main/sw/<program>.hex (26 Nov 2026).
    "aha-mont64": "7a85c67f73a8acf7adcea0b7db26ab234e651fbc535d1c18443b7ec0866d95be",
    "edn": "485c56f523b3b91bef1a1ff45662cb9b16ddd57c257ddf7fc7787b9d9c6f5c2b",
    "huffbench": "0bae0460b7adfce986736e66274e105a30f7ba1a4ecffeabf2ff2aa3300c552e",
    "nettle-aes": "5c905ac56372f4875642d2b9fa693c20a7a608cde1606d6cc5022a6c5562a859",
    "nettle-sha256": "605c1acfd58f3aad59122be4a8bbb3f66ce449d1bc50929f79bb10703b0951d6",
    "picojpeg": "237471cf4c578e1e8c04e4b5d88d3408ad7294e75e1d2d5b8ea8b1e7c8018813",
    "sglib-combined": "d4da67e12f7b88f95f0f538aa201347e4279f11d48240ee1b8f788bac281c2bc",
    "statemate": "30de76fd0a25964fdc6f4ba8ef191c60f78a8ad8887350ed9971a1eedd24f0ab",
    "tarfind": "625dbf3a3ce9d0e5b87815275123fbc70d5af03ba604925c70f810c689048ec7",
    "ud": "8ffcc06dd76134ea93aec3c39f007cc793caab032e9ec3faa7c4ad93c5287608",
    "depthconv": "97b14678ff38a3930566ce96a2aadd238b5e808c7d3270fc8e0b7d63bcfb118b",
    "slre": "f83a9168895ade2ae5d99c23f5e5239feacd80954c053c298fc82cdadfd47fb3",
    "wikisort": "6a2b87b51963753fbb7067fa13a7d4f2b363d3d27a1e087576c37c683c2ebc85",
    "xgboost": "a736b06f75cac67043af841ee062a77eb623b66d7cc343b83fb6a9ba071f8b0c",
}
G81B_INPUT_PINS = {**G81B_COMMON_PINS, "crc32.hex": G81B_HEX_PINS["crc32"], "idle.hex": G81B_HEX_PINS["idle"]}

# Measured G81b priors (gates/g81b/runs/main/{timing.json,sims.log}, dry/dry_run2.log).
G81B_COST_PRIOR = {
    "source": "FYP gates/g81b/runs/main/{timing.json,sims.log} and gates/g81b/dry/dry_run2.log",
    "build_s": 1129,
    "crc32_main_s": 670,
    "crc32_main_cycles": 983657,
    "crc32_dry_s": 34,
    "crc32_dry_cycles": 32937,
    "idle_main_s": 348,
    "idle_main_cycles": 370965,
    "idle_pass1_s": 153,
    "matmult-int_main_s": 889,
    "matmult-int_main_cycles": 1095382,
    "md5sum_main_s": 877,
    "md5sum_main_cycles": 1029272,
    "nsichneu_main_s": 969,
    "nsichneu_main_cycles": 1001164,
    "qrduino_main_s": 668,
    "qrduino_main_cycles": 836956,
    "aha-mont64_main_s": 675,
    "aha-mont64_main_cycles": 980011,
    "edn_main_s": 727,
    "edn_main_cycles": 1040803,
    "huffbench_main_s": 660,
    "huffbench_main_cycles": 828849,
    "nettle-aes_main_s": 969,
    "nettle-aes_main_cycles": 969935,
    "nettle-sha256_main_s": 1096,
    "nettle-sha256_main_cycles": 986218,
    "picojpeg_main_s": 815,
    "picojpeg_main_cycles": 986201,
    "sglib-combined_main_s": 826,
    "sglib-combined_main_cycles": 1100143,
    "statemate_main_s": 731,
    "statemate_main_cycles": 1016307,
    "tarfind_main_s": 734,
    "tarfind_main_cycles": 1022921,
    "ud_main_s": 705,
    "ud_main_cycles": 984906,
    "depthconv_main_s": 701,
    "depthconv_main_cycles": 991307,
    "slre_main_s": 752,
    "slre_main_cycles": 1008864,
    "wikisort_main_s": 1005,
    "wikisort_main_cycles": 1501084,
    "xgboost_main_s": 3646,
    "xgboost_main_cycles": 4980669,
    "note": "G3 r1 netlist is 22,226 flat routed instances; expect slower build and simulation than G81b.",
}

# Candidate spans from G81b record/result.json and runs/main/idle_pass1/run.log.
DEFAULT_CRC32_SPAN = (76, 983624)
DEFAULT_IDLE_MARKERS = (
    1670, 18574, 38598, 55502, 75526, 92430, 112454, 129358, 149382, 166286,
    186310, 203214, 223238, 240142, 260166, 277070, 297094, 313998, 334022, 350926, 370947,
)
DEFAULT_PROGRAM_MARKERS = {
    "crc32": DEFAULT_CRC32_SPAN,
    "idle": DEFAULT_IDLE_MARKERS,
    "matmult-int": (51391, 1072432),
    "md5sum": (4728, 1029239),
    "nsichneu": (138, 1000994),
    "qrduino": (12412, 836576),
    # G5: MARK start/stop from FYP gates/g81b/runs/main/sims.log.
    "aha-mont64": (202, 979980),
    "edn": (2466, 1029231),
    "huffbench": (13133, 822301),
    "nettle-aes": (1556, 964010),
    "nettle-sha256": (104, 986074),
    "picojpeg": (3670, 983617),
    "sglib-combined": (13093, 1087064),
    "statemate": (396, 1015447),
    "tarfind": (13588, 1022890),
    "ud": (2704, 983708),
    "depthconv": (283, 990917),
    "slre": (55, 1008832),
    "wikisort": (4936, 1455024),
    "xgboost": (78, 4980638),
}


def pins_for_programs(programs):
    return {**G81B_COMMON_PINS, **{f"{p}.hex": G81B_HEX_PINS[p] for p in programs}}


def digest_file(path):
    return adapter.sha256_bytes(Path(path).read_bytes())


def verify_file(path, expected):
    got = digest_file(path)
    if got != expected:
        raise ValueError(f"{path}: SHA-256 mismatch: got {got}, expected {expected}")
    return got


def tree_hashes(root):
    root = Path(root)
    if any(p.is_symlink() for p in root.rglob("*")):
        raise ValueError(f"{root}: directory tree contains symlinks")
    return {p.relative_to(root).as_posix(): digest_file(p) for p in sorted(root.rglob("*")) if p.is_file()}


def cgroup_peak_bytes():
    """Private per-container cgroup v2 memory.peak (never host /proc/meminfo)."""
    location = Path("/proc/self/cgroup").read_text(encoding="utf-8").strip()
    if location != "0::/":
        raise ValueError("peak RAM requires a private cgroup v2 namespace")
    return int(Path("/sys/fs/cgroup/memory.peak").read_text(encoding="utf-8").strip())


def prepare(
    tgz_path,
    g81b_dir,
    out_dir,
    *,
    programs=PROGRAMS,
    archive_sha=ARCHIVE_SHA,
    g81b_pins=None,
    crc32_span=DEFAULT_CRC32_SPAN,
    idle_markers=DEFAULT_IDLE_MARKERS,
    program_markers=None,
    window_len=adapter.DEFAULT_WINDOW_LEN,
    min_gap=adapter.DEFAULT_MIN_GAP,
):
    """Stage 1: authenticate r1 archive and G81b inputs, build simulation inputs, and pin dry_plan.json."""
    selected = tuple(programs)
    if not selected or len(set(selected)) != len(selected) or any(p not in ALL_PROGRAMS for p in selected):
        raise ValueError(f"programs must be a non-empty subset of {ALL_PROGRAMS}, got {programs!r}")
    tgz_path = Path(tgz_path)
    g81b_dir = Path(g81b_dir)
    out_dir = Path(out_dir)
    manifest_path = out_dir / "manifest.json"
    if manifest_path.exists():
        raise FileExistsError(f"G3 dry manifest already exists: {manifest_path}")

    pins = pins_for_programs(selected) if g81b_pins is None else g81b_pins
    verify_file(tgz_path, archive_sha)
    g81b_hashes = {}
    for name, expected in pins.items():
        g81b_hashes[name] = verify_file(g81b_dir / name, expected)

    markers = {**DEFAULT_PROGRAM_MARKERS, "crc32": crc32_span, "idle": idle_markers}
    if program_markers is not None:
        markers.update(program_markers)
    selected_spans = {p: markers[p] for p in selected}

    members, member_hashes = adapter.extract_archive_members(tgz_path)
    plan_dir = out_dir / "plan"
    plan_doc = adapter.build_dry_smoke_inputs(
        plan_dir,
        netlist_text=members[f"{adapter.MEMBER_ROOT}/6_final.v"].decode("utf-8"),
        def_text=members[f"{adapter.MEMBER_ROOT}/6_final.def"].decode("utf-8"),
        tb_text=(g81b_dir / "ibex_tb_g81b.v").read_text(encoding="utf-8"),
        sdc_text=members[f"{adapter.MEMBER_ROOT}/6_final.sdc"].decode("utf-8"),
        base_models_text=(g81b_dir / "models.v").read_text(encoding="utf-8"),
        program_spans=selected_spans,
        member_hashes=member_hashes,
        window_len=window_len,
        min_gap=min_gap,
    )
    # Stage the flat netlist, C++ harness, and program hex files inside plan_dir so one tree hash covers all inputs.
    adapter.write_text_atomic(members[f"{adapter.MEMBER_ROOT}/6_final.v"].decode("utf-8"), plan_dir / "6_final.v")
    for name in ("main.cpp", *(f"{p}.hex" for p in selected)):
        adapter.write_text_atomic((g81b_dir / name).read_text(encoding="utf-8"), plan_dir / name)

    plan_sha = digest_file(plan_dir / "dry_plan.json")
    plan_tree = tree_hashes(plan_dir)
    manifest = {
        "image": IMAGE,
        "archive_sha256": archive_sha,
        "archive_members_sha256": member_hashes,
        "g81b_inputs_sha256": g81b_hashes,
        "dry_plan_sha256": plan_sha,
        "plan_tree_sha256": plan_tree,
        "programs": list(selected),
        "window_len_cycles": plan_doc["window_len_cycles"],
        "clock_period_ps": plan_doc["clock_period_ps"],
        "cost_prior": G81B_COST_PRIOR,
        # The windows were placed from G81b's markers; the routed netlist must reproduce them exactly.
        "planned_markers": {p: [int(v) for v in selected_spans[p]] for p in selected},
    }
    adapter.write_json_atomic(manifest, manifest_path)
    return manifest


def load_manifest(manifest_path, plan_dir):
    """L85: authenticate dry_plan.json and the complete staged plan tree against manifest.json."""
    manifest = json.loads(Path(manifest_path).read_bytes())
    plan_dir = Path(plan_dir)
    verify_file(plan_dir / "dry_plan.json", manifest["dry_plan_sha256"])
    actual_tree = tree_hashes(plan_dir)
    if actual_tree != manifest["plan_tree_sha256"]:
        raise ValueError("staged plan directory changed (added, removed, or edited files)")
    plan_doc = json.loads((plan_dir / "dry_plan.json").read_bytes())
    return manifest, plan_doc


def _default_run_cmd(cmd, *, cwd, timeout, log_path):
    with Path(log_path).open("w", encoding="utf-8", newline="\n") as log_fh:
        proc = subprocess.run(cmd, cwd=cwd, stdout=log_fh, stderr=subprocess.STDOUT, timeout=timeout, check=False)
    return proc.returncode


def smoke_build(
    manifest_path,
    plan_dir,
    sim_dir,
    *,
    timeout=2400.0,
    run_cmd=None,
    memory_peak=cgroup_peak_bytes,
    image=None,
):
    """Stage 2a: build Verilator simv once with G81b flags, resuming if valid build_receipt exists."""
    manifest, _ = load_manifest(manifest_path, plan_dir)
    plan_dir, sim_dir = Path(plan_dir), Path(sim_dir)
    receipt_path = sim_dir / "build_receipt.json"
    img = os.environ.get("OPENTSENSE_IMAGE") if image is None else image
    simv_path = sim_dir / "obj/simv"

    # A17: resume only if existing build receipt matches current manifest, image, and simv bytes.
    if receipt_path.is_file():
        prev = json.loads(receipt_path.read_bytes())
        if (
            prev.get("ok") is True
            and prev.get("image") == IMAGE
            and prev.get("dry_plan_sha256") == manifest["dry_plan_sha256"]
            and prev.get("plan_tree_sha256") == manifest["plan_tree_sha256"]
            and simv_path.is_file()
            and digest_file(simv_path) == prev.get("simv_sha256")
        ):
            print("RESUME build: verified existing simv matches pinned manifest", flush=True)
            return True

    print(
        f"EXPECTED_COST build: G81b prior={G81B_COST_PRIOR['build_s']}s "
        f"(r1 22,226-inst flat netlist expected slower; timeout={timeout:.0f}s)",
        flush=True,
    )
    sim_dir.mkdir(parents=True, exist_ok=True)
    record = {
        "stage": "build",
        "ok": False,
        "image": img,
        "dry_plan_sha256": manifest["dry_plan_sha256"],
        "plan_tree_sha256": manifest["plan_tree_sha256"],
    }
    start = time.monotonic()
    try:
        if img != IMAGE:
            raise ValueError(f"unpinned image {img!r}; expected {IMAGE!r}")
        if not (math.isfinite(timeout) and timeout > 0):
            raise ValueError("build timeout must be positive")
        memory_peak()
        cmd = [
            "verilator", "--cc", "--exe", "--build", "--timing", "--trace", "--trace-underscore",
            "-j", "1", "--output-split", "2000", "--output-split-cfuncs", "2000",
            "-MAKEFLAGS", "OPT_FAST=-O1 -j 1", "-Wno-fatal", "-Wno-lint", "-Wno-style",
            "--top-module", "tb", f"-I{plan_dir}", "-Mdir", str(sim_dir / "obj"), "-o", "simv",
            str(plan_dir / "tier_models.v"), str(plan_dir / "6_final.v"),
            str(plan_dir / "ibex_tb_g3.v"), str(plan_dir / "main.cpp"),
        ]
        runner = _default_run_cmd if run_cmd is None else run_cmd
        rc = runner(cmd, cwd=sim_dir, timeout=timeout, log_path=sim_dir / "build.log")
        record["returncode"] = int(rc)
        if rc != 0:
            raise RuntimeError(f"verilator build exited with rc={rc}")
        if not simv_path.is_file():
            raise RuntimeError(f"verilator build did not produce {simv_path}")
        record["simv_sha256"] = digest_file(simv_path)
        record["ok"] = True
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
        record["scratch_bytes"] = sum(p.stat().st_size for p in sim_dir.rglob("*") if p.is_file())
        adapter.write_json_atomic(record, receipt_path)
    return record["ok"]


def smoke_program(
    manifest_path,
    plan_dir,
    sim_dir,
    program,
    out_dir,
    *,
    timeout=2400.0,
    max_cycles=MAX_CYCLES,
    run_cmd=None,
    memory_peak=cgroup_peak_bytes,
    image=None,
):
    """Stage 2b: run one program in isolation (A16), resuming if valid receipt matches pins (A17)."""
    manifest, plan_doc = load_manifest(manifest_path, plan_dir)
    if program not in manifest["programs"]:
        raise ValueError(f"unsupported G3 program {program!r}; expected one of {manifest['programs']}")
    plan_dir, sim_dir, out_dir = Path(plan_dir), Path(sim_dir), Path(out_dir)
    build_rec = json.loads((sim_dir / "build_receipt.json").read_bytes())
    simv_path = sim_dir / "obj/simv"
    if (
        build_rec.get("ok") is not True
        or build_rec.get("dry_plan_sha256") != manifest["dry_plan_sha256"]
        or not simv_path.is_file()
        or digest_file(simv_path) != build_rec.get("simv_sha256")
    ):
        raise ValueError("missing or mismatched Verilator build_receipt.json / simv")

    receipt_path = out_dir / "receipt.json"
    img = os.environ.get("OPENTSENSE_IMAGE") if image is None else image

    # A17: resume only if previous receipt is ok and matches current manifest, simv, image, and artifact bytes.
    if receipt_path.is_file():
        prev = json.loads(receipt_path.read_bytes())
        actual = tree_hashes(out_dir)
        actual.pop("receipt.json", None)
        if (
            prev.get("ok") is True
            and prev.get("image") == IMAGE
            and prev.get("dry_plan_sha256") == manifest["dry_plan_sha256"]
            and prev.get("simv_sha256") == build_rec["simv_sha256"]
            and prev.get("artifacts_sha256") == actual
        ):
            print(f"RESUME {program}: verified existing receipt and artifacts match pins", flush=True)
            return True

    prior_s = G81B_COST_PRIOR[f"{program}_main_s"]
    prior_cyc = G81B_COST_PRIOR[f"{program}_main_cycles"]
    print(
        f"EXPECTED_COST {program}: G81b prior={prior_s}s ({prior_cyc} cycles; "
        f"r1 22,226-inst flat netlist expected slower; timeout={timeout:.0f}s)",
        flush=True,
    )
    out_dir.mkdir(parents=True, exist_ok=True)
    prog_spec = plan_doc["programs"][program]
    record = {
        "stage": "smoke",
        "program": program,
        "ok": False,
        "image": img,
        "dry_plan_sha256": manifest["dry_plan_sha256"],
        "simv_sha256": build_rec["simv_sha256"],
        "expected_windows": len(prog_spec["windows"]),
    }
    start = time.monotonic()
    try:
        if img != IMAGE:
            raise ValueError(f"unpinned image {img!r}; expected {IMAGE!r}")
        if not (math.isfinite(timeout) and timeout > 0):
            raise ValueError("program timeout must be positive")
        memory_peak()
        cmd = [
            str(simv_path),
            f"+hex={plan_dir / f'{program}.hex'}",
            f"+max={max_cycles}",
            f"+windows={plan_dir / prog_spec['windows_file']}",
            f"+win_len={plan_doc['window_len_cycles']}",
            "+vcd_prefix=w",
        ]
        runner = _default_run_cmd if run_cmd is None else run_cmd
        rc = runner(cmd, cwd=out_dir, timeout=timeout, log_path=out_dir / "run.log")
        record["returncode"] = int(rc)
        if rc != 0:
            raise RuntimeError(f"simv {program} exited with rc={rc}")
        record["ok"] = True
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
        record["scratch_bytes"] = sum(p.stat().st_size for p in out_dir.rglob("*") if p.is_file())
        artifacts = tree_hashes(out_dir)
        artifacts.pop("receipt.json", None)
        record["artifacts_sha256"] = artifacts
        adapter.write_json_atomic(record, receipt_path)
    return record["ok"]


def check(manifest_path, plan_dir, results_dir, *, programs=None):
    """Stage 3: verify positive completion markers and VCD timestamps against pinned dry_plan.json."""
    manifest, plan_doc = load_manifest(manifest_path, plan_dir)
    selected = tuple(manifest["programs"]) if programs is None else tuple(programs)
    plan_dir, results_dir = Path(plan_dir), Path(results_dir)
    plan_sha = manifest["dry_plan_sha256"]
    checked_programs = {}
    receipts = {}

    for program in selected:
        prog_dir = results_dir / program
        receipt_path = prog_dir / "receipt.json"
        if not receipt_path.is_file():
            raise ValueError(f"{program}: missing smoke receipt {receipt_path}")
        receipt = json.loads(receipt_path.read_bytes())
        if (
            receipt.get("ok") is not True
            or receipt.get("image") != IMAGE
            or receipt.get("dry_plan_sha256") != plan_sha
        ):
            raise ValueError(f"{program}: failed, unpinned, or mismatched smoke receipt")
        actual = tree_hashes(prog_dir)
        actual.pop("receipt.json", None)
        if actual != receipt.get("artifacts_sha256"):
            raise ValueError(f"{program}: smoke artifacts changed since receipt")

        prog_spec = plan_doc["programs"][program]
        log_path = prog_dir / "run.log"
        if not log_path.is_file():
            raise ValueError(f"{program}: missing run.log")
        log_report = adapter.check_sim_log(
            log_path.read_text(encoding="utf-8"),
            program,
            prog_spec["expected_result"],
            expected_windows=len(prog_spec["windows"]),
        )
        vcd_reports = []
        for idx in range(len(prog_spec["windows"])):
            vcd_path = prog_dir / f"w{idx:03d}.vcd"
            if not vcd_path.is_file():
                raise ValueError(f"{program}: missing VCD window file {vcd_path.name}")
            vcd_reports.append(
                adapter.check_vcd_timestamps(
                    vcd_path.read_text(encoding="utf-8"),
                    plan_dir,
                    program,
                    idx,
                    plan_sha,
                )
            )
        planned = manifest["planned_markers"][program]
        if program == "idle":
            observed = [cycle for _, cycle in log_report["phase_markers"]]
        else:
            observed = [log_report["start_marker_cycle"], log_report["stop_marker_cycle"]]
        if observed != planned:
            raise ValueError(f"{program}: observed markers {observed} differ from the planned {planned}; "
                             "windows may straddle phases")
        checked_programs[program] = {"log": log_report, "windows": vcd_reports, "markers_match_plan": True}
        receipts[program] = receipt

    result = {
        "status": "COMPLETE",
        "bars": None,
        "dry_plan_sha256": plan_sha,
        "programs": checked_programs,
        "receipts": receipts,
    }
    adapter.write_json_atomic(result, results_dir / "result.json")
    return result


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    sub = ap.add_subparsers(dest="stage", required=True)

    p_prep = sub.add_parser("prepare")
    p_prep.add_argument("tgz", type=Path)
    p_prep.add_argument("g81b_dir", type=Path)
    p_prep.add_argument("out_dir", type=Path)
    p_prep.add_argument("--programs", nargs="+", choices=ALL_PROGRAMS, default=list(PROGRAMS))

    p_build = sub.add_parser("build")
    p_build.add_argument("manifest", type=Path)
    p_build.add_argument("plan_dir", type=Path)
    p_build.add_argument("sim_dir", type=Path)
    p_build.add_argument("--timeout", type=float, default=2400.0)

    p_run = sub.add_parser("run")
    p_run.add_argument("manifest", type=Path)
    p_run.add_argument("plan_dir", type=Path)
    p_run.add_argument("sim_dir", type=Path)
    p_run.add_argument("program", choices=ALL_PROGRAMS)
    p_run.add_argument("out_dir", type=Path)
    p_run.add_argument("--timeout", type=float, default=2400.0)
    p_run.add_argument("--max-cycles", type=int, default=MAX_CYCLES)

    p_chk = sub.add_parser("check")
    p_chk.add_argument("manifest", type=Path)
    p_chk.add_argument("plan_dir", type=Path)
    p_chk.add_argument("results_dir", type=Path)

    args = ap.parse_args(argv)
    if args.stage == "prepare":
        prepare(args.tgz, args.g81b_dir, args.out_dir, programs=args.programs)
    elif args.stage == "build":
        return 0 if smoke_build(args.manifest, args.plan_dir, args.sim_dir, timeout=args.timeout) else 1
    elif args.stage == "run":
        ok = smoke_program(
            args.manifest, args.plan_dir, args.sim_dir, args.program, args.out_dir,
            timeout=args.timeout, max_cycles=args.max_cycles,
        )
        return 0 if ok else 1
    else:
        check(args.manifest, args.plan_dir, args.results_dir)
    return 0


if __name__ == "__main__":
    sys.exit(main())
