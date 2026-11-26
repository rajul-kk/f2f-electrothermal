"""Evaluate three G1 downloads without writing into their records."""

import argparse
import json
import re
import tarfile
from collections import Counter
from decimal import Decimal
from fractions import Fraction
from math import isfinite
from pathlib import Path, PurePosixPath

import check_download as download

EVALUATOR_SHA256 = download.sha256(Path(__file__).resolve())
CHECKER_SHA256 = download.sha256(Path(download.__file__).resolve())
RUN_ID = re.compile(r"(g1-v1-r[123])(?:-a(?:[2-9]|[1-9][0-9]+))?")
SCRIPT_SHA256 = {
    "run_g1.sh": "52d72ebbe66c493999b9040cde3d8684b51e06e50213da1879dc2b630aef5c70",
    "rs_lib.sh": "43bddc33bf472264c177e2295fd810deaa7f908d143f0afb08108cbcb3920522",
    "add_layers.py": "ee3ca9c1241ed36f9170bd3761009cb7712c344da79d7e5f21f42a4860a9a950",
}
COMMITS = {"ORFS-Research": "568eb04da9173695d6bfc1b10ba868e0b6b8a9fa",
           "TaiWei-Pin-3D": "51a19d6ffa8e4483a1a3357fb69c5038d720b0b8"}
INSTALL_SHA = "b003f6fcf73a5d96ee38bc14124d44976a8b47e69b1444f823d631e76ec78fed"
BINARIES = {"openroad": "5dacbf4700823c5ef87186910ab97d1f921c925245f32c8ced02161916801e3b",
            "yosys": "af7339bae0527cdb4ca9d70895eadca8e0e133e05f78e21cdbf6e496136abc75"}

# Label in the S8 final summary, output field, spread unit, inclusive limit.
BARS = (
    ("Core Area", "core_area_um2", "exact", "0"),
    ("StdCell Area", "stdcell_area_um2", "percent", "0.1"),
    ("Total Power", "total_power_W", "percent", "1.0"),
    ("Wire Length", "routed_wirelength_um", "percent", "0.5"),
    ("WNS", "setup_wns_ps", "ps", "1"),
    ("TNS", "setup_tns_ps", "ps", "10"),
    ("DRC Violations", "drc_markers", "exact", "0"),
    ("FEP Violations", "failing_endpoints", "exact", "0"),
    ("HB VIA Count (Phys)", "bond_vias", "exact", "0"),
    ("Cross-Tier Nets (All)", "cross_tier_all", "exact", "0"),
)
HEADER = "=== OpenROAD Pin3DFlow – Final Metrics ==="
BREAKDOWN = ("Upper_Bottom", "Upper_IO", "Bottom_IO", "Upper_Bottom_IO", "Unknown_Tier")
NUMBER = r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?"


def metric(lines, label, *, count=False, positive=False):
    rows = [m[1] for line in lines if (m := re.fullmatch(re.escape(label) + r"[ \t]+(.*)", line))]
    token = rows[0].strip() if len(rows) == 1 else ""
    if not re.fullmatch(r"[0-9]+" if count else NUMBER, token):
        raise ValueError(f"expected one numeric {label} row")
    if count:
        return int(token)
    value = Decimal(token)
    if not isfinite(float(value)) or (value and not float(value)) or (positive and value <= 0):
        raise ValueError(f"{label} is outside its numeric domain")
    return value


def final_summary(text, case):
    lines = text.splitlines()
    if lines.count(HEADER) != 1 or lines.count(f"Out dir     : ./logs/asap7_3D/{case}/openroad") != 1:
        raise ValueError(f"{case}: expected one final summary with the matching case path")
    scores = {key: metric(lines, label, count=i >= 6, positive=i < 4)
              for i, (label, key, _, _) in enumerate(BARS)}
    breakdown = {label: metric(lines, label, count=True) for label in BREAKDOWN}
    return scores, breakdown


def sealed_text(rec, bound, name):
    value = download.text(rec / name)
    if f"record/{name}" not in bound or value is None:
        raise ValueError(f"record/{name} is missing, unreadable or unsealed")
    return value


def read_object(path):
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise TypeError(f"{path.name} must contain a JSON object")
    return data


def check_identity(root, launch, run_id):
    match = RUN_ID.fullmatch(run_id)
    kernel = launch.get("kernel", "")
    if not match or not isinstance(kernel, str) or not re.fullmatch(r"[^/]+/open3d-" + re.escape(run_id), kernel):
        raise ValueError("launch.json does not identify a registered replicate or replacement")
    if launch.get("sha256") != SCRIPT_SHA256 or launch.get("attached") != [
        kernel.split("/")[0] + "/open3d-rs-s1-build"
    ]:
        raise ValueError("launch.json differs from the registered scripts or S1 attachment")
    receipt = read_object(root / "session.json")
    job_id = receipt.get("job_id")
    if not isinstance(job_id, str) or not re.fullmatch(re.escape(kernel) + r"@v[1-9][0-9]*", job_id):
        raise ValueError("session.json job_id must match the launch kernel and a positive version (kernel@vN)")
    if (receipt.get("run_id") != run_id or receipt.get("kernel") != kernel
            or receipt.get("complete_sha256") != download.sha256(root / "record" / "complete.txt")
            or receipt.get("fresh_cpu_session") is not True or "image_id" not in receipt
            or (receipt["image_id"] is not None and (
                not isinstance(receipt["image_id"], str) or not receipt["image_id"].strip()))):
        raise ValueError("session.json does not bind a fresh CPU launch and image observation to this record")
    return match[1], job_id, receipt["image_id"]


def check_build(rec):
    commits = download.text(rec / "commits.txt").splitlines()
    if sorted(commits) != sorted(f"{name} {sha}" for name, sha in COMMITS.items()):
        raise ValueError("commits.txt differs from the S8 source pins")
    build = download.text(rec / "build_identity.txt")
    tarball = re.findall(r"^tarball \S+ ([0-9a-f]{64}) \(S1 ([0-9a-f]{64})\)$", build, re.MULTILINE)
    before, sep, after = build.partition("== after setup.sh\n")
    if (not sep or "== before setup.sh\n" not in before or tarball != [(INSTALL_SHA, INSTALL_SHA)] * 2
            or any(re.findall(rf"^([0-9a-f]{{64}})  /tmp/rs/orfs/tools/install/[^/]+/bin/{name}$", part, re.MULTILINE)
                   != [digest] for part in (before, after) for name, digest in BINARIES.items())
            or re.findall(r"^libraries not found: ([0-9]+)$", after, re.MULTILINE) != ["0"]):
        raise ValueError("build_identity.txt differs from the S8 install archive or binary pins")


def environment(rec):
    machine = download.text(rec / "machine.txt")
    cpu = download.text(rec / "cpu.txt")
    os_release = machine.split("\n\n", 1)[0]
    # Require the Linux release after the hostname so a missing hostname cannot shift the fields.
    uname = re.findall(r"^Linux (\S+) ([0-9]\S* .+)$", machine, re.MULTILINE)
    if len(uname) != 1:
        raise ValueError("machine.txt must contain one Linux uname line with a container hostname")
    session_id, kernel = uname[0]
    available = re.findall(r"^([0-9]+)$", machine, re.MULTILINE)
    models = re.findall(r"^[ \t]*Model name:[ \t]*(.+)$", cpu, re.MULTILINE)
    flags = re.findall(r"^[ \t]*Flags:[ \t]*(.+)$", cpu, re.MULTILINE)
    mem = re.findall(r"^Mem:\s+([0-9]+)", machine, re.MULTILINE)
    if (available != ["4"] or len(models) != 1 or len(flags) != 1 or len(mem) != 1
            or 'VERSION_ID="24.04"' not in os_release.splitlines() or "ID=ubuntu" not in os_release.splitlines()):
        raise ValueError("machine.txt and cpu.txt must identify Ubuntu 24.04, four threads, kernel, CPU and memory")
    fingerprints = {name: download.sha256(rec / name) for name in (
        "packages_before_setup.tsv", "packages_after_setup.tsv", "linked_libraries.sha256")}
    libraries = download.read_hashes(download.text(rec / "linked_libraries.sha256"), base_names=False)
    if not libraries or any(not name.startswith("/") for name in libraries):
        raise ValueError("linked_libraries.sha256 lacks valid absolute-path library hashes")
    observed = {"os_release": os_release, "kernel": kernel, "cpu_model": models[0], "cpu_flags": sorted(flags[0].split()),
                "available_threads": 4, **fingerprints}
    return observed, int(mem[0]), session_id


def check_ibex_clock(root):
    # The pinned final stage writes OpenSTA's SDC. The sealed floorplan log establishes ps units.
    name = "results/asap7_3D/ibex/openroad/6_final.sdc"
    with tarfile.open(root / "flow_results.tgz", "r|gz") as archive:
        for member in archive:
            if member.name != name:
                continue
            with archive.extractfile(member) as sdc:
                clocks = [line.decode("utf-8") for line in sdc if line.lstrip().startswith(b"create_clock ")]
            periods = [p[1] for line in clocks if re.search(r"\s-name\s+\{?core_clock\}?(?=\s)", line)
                       and (p := re.search(r"\s-period\s+(" + NUMBER + r")(?=\s|$)", line))]
            if len(periods) == 1 and Decimal(periods[0]) == 1200:
                return
            break
    raise ValueError("ibex/6_final.sdc lacks a single 1.200 ns core_clock")


def case_result(rec, bound, case):
    run_log = sealed_text(rec, bound, f"{case}_asap7_3D.log")
    statuses = list(re.finditer(r"^\[STATUS\].*$", run_log, re.MULTILINE))
    if (not statuses or not re.fullmatch(r"\[STATUS\] ok=[1-9][0-9]*\s*", statuses[-1][0])
            or not re.search(r"^\[MAIN\] All experiments completed", run_log[statuses[-1].end():], re.MULTILINE)):
        raise ValueError(f"{case}: missing positive final Pin-3D completion status")
    names = download.logs(case)
    log_dir = (rec / names["summary"]).parent
    stage_logs = {p.name: sealed_text(rec, bound, p.relative_to(rec).as_posix()) for p in log_dir.glob("*.log")}
    threads = {n for text in stage_logs.values() for n in re.findall(r"^\[INFO ORD-0030\] Using ([0-9]+) thread\(s\)\.",
                                                                    text, re.MULTILINE)}
    if threads != {"4"}:
        raise ValueError(f"{case}: stage logs do not consistently report four OpenROAD threads")
    if not re.search(r"^\s*time 1ps\s*$", stage_logs.get("2_1_floorplan.log", ""), re.MULTILINE):
        raise ValueError(f"{case}: floorplan log does not establish ps timing units")
    scores, breakdown = final_summary(download.text(rec / names["summary"]), case)
    report = download.text(rec / names["drc_report"]) or ""
    layer_rules = {}
    for match in download.DRC_BLOCK.finditer(report):
        layer = match[0].splitlines()[-1].split()[-1]
        layer_rules.setdefault(layer, Counter())[match[1]] += 1
    iterations = re.findall(r"^\[INFO DRT-0195\] Start ([0-9]+)\w+ .* iteration\.",
                            stage_logs["5_2_route.log"], re.MULTILINE)
    diagnostics = {"drc_by_layer_and_rule": layer_rules, "cross_tier_breakdown": breakdown,
                   "last_logged_route_iteration": int(iterations[-1]) if iterations else None,
                   "unrouted_warning_lines": sum(len(re.findall(r"^\[WARNING GRT-0239\]", text, re.MULTILINE))
                                                 for text in stage_logs.values()),
                   "setup_wns_negative": scores["setup_wns_ps"] < 0}
    return {"metrics": scores, "reported": diagnostics}


def replicate(root):
    launch = read_object(root / "launch.json")
    env = launch.get("env")
    if not isinstance(env, dict) or not isinstance(env.get("G1_RUN_ID"), str):
        raise TypeError("launch.json lacks G1_RUN_ID")
    run_id = env["G1_RUN_ID"]
    if (root / "check.json").exists() and read_object(root / "check.json").get("ok") is not True:
        raise ValueError("check.json already records a failed download check")
    rec = root / "record"
    marker = (download.text(rec / "complete.txt") or "").splitlines()
    bound = download.read_hashes("\n".join(marker[1:]), base_names=False) or {}
    for name in bound:
        p = PurePosixPath(name)
        if name not in download.ARCHIVES and (not name.startswith("record/") or p.as_posix() != name
                                             or ".." in p.parts or "\\" in name or ":" in name):
            raise ValueError("end marker contains a path outside the download evidence layout")
    bad = download.not_downloaded(root)
    if bad:
        raise ValueError("incomplete download: " + ", ".join(bad[:5]))
    slot, job_id, image_id = check_identity(root, launch, run_id)
    bad = download.problems(launch, root)
    if bad:
        raise ValueError("; ".join(bad))
    check_build(rec)
    observed, memory_gib, session_id = environment(rec)
    if sealed_text(rec, bound, "exit_status.txt").strip() != "0":
        raise ValueError("runner exit status is not zero")
    check_ibex_clock(root)
    cases = {case: case_result(rec, bound, case) for case in download.CASES}
    steps = download.text(rec / "steps.log")
    peaks = re.findall(r"^peak machine memory in use MiB ([0-9]+)$", steps, re.MULTILINE)
    return {"slot": slot, "run_id": run_id, "job_id": job_id, "session_id": session_id, "image_id": image_id,
            "observed_environment": observed, "memory_gib": memory_gib,
            "complete_sha256": download.sha256(rec / "complete.txt"), "cases": cases,
            "final_outputs_sha256": download.read_hashes(download.text(rec / "final_outputs.sha256"), base_names=False),
            "step_wall_s": {name: int(seconds) for name, seconds in re.findall(r"\] end (\S+) rc=0 after ([0-9]+)s$",
                                                                                    steps, re.MULTILINE)},
            "sampled_peak_machine_mib": int(peaks[0]) if len(peaks) == 1 else None}


def spread(rows):
    result = {}
    for _, key, unit, limit in BARS:
        values = [Fraction(row[key]) for row in rows]
        delta = max(values) - min(values)
        measured = 100 * delta / (sum(values) / len(values)) if unit == "percent" else delta
        result[key] = {"spread": float(measured), "kind": unit, "limit": float(limit),
                       "pass": measured <= Fraction(limit)}
    return result


def evaluate(paths):
    result = {"verdict": "INCONCLUSIVE", "evaluator_sha256": EVALUATOR_SHA256,
              "checker_sha256": CHECKER_SHA256, "problems": [], "replicates": []}
    bad = result["problems"]
    rows = result["replicates"]
    if len(paths) != 3:
        bad.append("expected exactly three replicate directories")
        return result
    for path in paths:
        root = Path(path)
        if root.name == "record" and (root.parent / "launch.json").is_file():
            root = root.parent
        try:
            rows.append(replicate(root))
        except (ValueError, OSError, KeyError, TypeError, ArithmeticError, tarfile.TarError, EOFError) as exc:
            bad.append(f"{root}: {exc}")
    if bad:
        return result
    for key in ("slot", "job_id", "session_id"):
        if len({r[key] for r in rows}) != 3:
            bad.append(f"replicates must have distinct {key} values")
    if any(r["observed_environment"] != rows[0]["observed_environment"] for r in rows[1:]):
        bad.append("observed environments differ across replicates")
    images = {r["image_id"] for r in rows}
    if len(images - {None}) > 1:
        bad.append("exposed Kaggle image IDs differ across replicates")
    if bad:
        return result
    result["environment_check"] = "matched observed environment" if None in images else "matched image and observed environment"
    result["bars"] = spread([r["cases"]["ibex"]["metrics"] for r in rows])
    result["verdict"] = "PASS" if all(b["pass"] for b in result["bars"].values()) else "FAIL"
    return result


def json_value(value):
    if isinstance(value, Decimal):
        return float(value)
    raise TypeError(f"Cannot serialize {type(value).__name__}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("replicates", nargs=3, type=Path)
    args = parser.parse_args()
    print(json.dumps(evaluate(args.replicates), indent=2, default=json_value, allow_nan=False))


if __name__ == "__main__":
    main()
