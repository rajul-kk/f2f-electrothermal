"""Exercise G1's verdict with artifact bundles built from the S8 summaries and DRC evidence."""

import hashlib
import json
import re
import subprocess
import sys
import tarfile

import evaluate as g1
import pytest
from test_g1_package import (
    HERE,
    S8,
    chk,
    fake_replicate,
    mk,
    seal,
    sha,
    tgz,
    write_logs,
)

IDS = ("g1-v1-r1", "g1-v1-r2", "g1-v1-r3")


def put_json(path, value):
    path.write_text(json.dumps(value), encoding="utf-8")


def write_receipt(root, **updates):
    launch = json.loads((root / "launch.json").read_text(encoding="utf-8"))
    run_id = launch["env"]["G1_RUN_ID"]
    path = root / "session.json"
    receipt = {"run_id": run_id, "kernel": launch["kernel"], "job_id": f"{launch['kernel']}@v12",
               "image_id": None, "fresh_cpu_session": True}
    if path.exists():
        receipt = json.loads(path.read_text(encoding="utf-8"))
    receipt["complete_sha256"] = sha(root / "record" / "complete.txt")
    put_json(path, {**receipt, **updates})


@pytest.fixture(scope="module")
def s8_logs():
    members = {}
    with tarfile.open(S8 / "flow_logs.tgz", "r:gz") as archive:
        for case in chk.CASES:
            names = chk.logs(case)
            for key in ("summary", "route", "extraction"):
                name = names[key]
                with archive.extractfile(name) as fh:
                    members[name] = fh.read()
            floorplan = f"flow_logs/asap7_3D/{case}/openroad/2_1_floorplan.log"
            with archive.extractfile(floorplan) as fh:
                members[floorplan] = fh.read()
            members[names["drc_report"]] = (S8 / "route_drc" / f"{case}_5_route_drc.rpt").read_bytes()
    return members


def write_finals(root, period=1200):
    finals = {n: n.encode() for n in chk.FINALS}
    finals["results/asap7_3D/ibex/openroad/6_final.sdc"] = (
        f"# Created by write_sdc\ncreate_clock -name core_clock -period {period:.4f} [get_ports {{clk_i}}]\n"
        f"create_clock -name vclk_core_clock -period {period:.4f}\n").encode()
    (root / "record" / "final_outputs.sha256").write_text(
        "".join(f"{hashlib.sha256(data).hexdigest()}  {n}\n" for n, data in finals.items()), encoding="utf-8")
    tgz(root / "flow_results.tgz", finals)


@pytest.fixture
def replicates(tmp_path, s8_logs):
    mk.g1_kernels(tmp_path / "kernels", "owner", IDS)
    roots = []
    for run_id in IDS:
        root = tmp_path / run_id
        launch = (tmp_path / "kernels" / f"open3d-{run_id}" / "launch.json").read_bytes()
        fake_replicate(root, json.loads(launch), run_id)
        (root / "launch.json").write_bytes(launch)
        rec = root / "record"
        for name in ("commits.txt", "build_identity.txt", "exit_status.txt", "machine.txt", "steps.log",
                     "gcd_asap7_3D.log", "ibex_asap7_3D.log"):
            (rec / name).write_bytes((S8 / name).read_bytes())
        set_hostname(root, f"container-{run_id}")
        (rec / "cpu.txt").write_text("  Model name: Intel(R) Xeon(R) CPU @ 2.20GHz\n  Flags: fpu avx2\n", encoding="utf-8")
        (rec / "packages_before_setup.tsv").write_text("libc6\t1\n", encoding="utf-8")
        (rec / "packages_after_setup.tsv").write_text("libc6\t1\nlibyaml-cpp\t2\n", encoding="utf-8")
        (rec / "linked_libraries.sha256").write_text(f"{'a' * 64}  /lib/libc.so.6\n", encoding="utf-8")
        (rec / "final_route_drc.tsv").write_text("gcd\t72\nibex\t99\n", encoding="utf-8")
        write_logs(root, s8_logs)
        write_finals(root)
        reseal(root)
        roots.append(root)
    return roots


def set_hostname(root, hostname):
    path = root / "record" / "machine.txt"
    prefix = b"Linux " + (hostname.encode() + b" " if hostname else b"")
    updated, count = re.subn(rb"(?m)^Linux \S+ ", prefix, path.read_bytes())
    assert count == 1
    path.write_bytes(updated)


def reseal(root):
    seal(root, root.name)
    write_receipt(root)


def change_metric(members, label, token):
    name = chk.logs("ibex")["summary"]
    updated, count = re.subn(rb"(?m)^(" + re.escape(label.encode()) + rb"[ \t]+)\S+$",
                             lambda m: m[1] + token.encode(), members[name])
    assert count == 1
    members[name] = updated


def test_identical_s8_values_pass_and_report_both_cases(replicates):
    result = g1.evaluate(replicates)
    assert result["verdict"] == "PASS", result["problems"]
    assert result["evaluator_sha256"] == sha(HERE / "evaluate.py")
    assert result["environment_check"] == "matched observed environment"
    assert [r["session_id"] for r in result["replicates"]] == [f"container-{run_id}" for run_id in IDS]
    ibex = result["replicates"][0]["cases"]["ibex"]
    scores, report = ibex["metrics"], ibex["reported"]
    assert scores["drc_markers"] == 99
    assert report["drc_by_layer_and_rule"] == {"hb_layer": {"Cut Spacing": 99}}
    assert report["unrouted_warning_lines"] > 0
    assert result["replicates"][0]["cases"]["gcd"]["metrics"]["drc_markers"] == 72
    assert len(result["bars"]) == 10


def test_changed_drc_count_fails_with_consistent_evidence(replicates, s8_logs):
    members = dict(s8_logs)
    change_metric(members, "DRC Violations", "98")
    names = chk.logs("ibex")
    route = members[names["route"]]
    start = list(chk.ROUTE_DRC.finditer(route.decode()))[-1].start()
    # Edit the final count and table together so the bundle remains valid.
    route_text = route.decode()
    tail = route_text[start:].replace("Number of violations = 99.", "Number of violations = 98.", 1)
    tail = tail.replace("Cut Spacing         99", "Cut Spacing         98", 1)
    members[names["route"]] = (route_text[:start] + tail).encode()
    report = members[names["drc_report"]]
    members[names["drc_report"]] = report[:report.rfind(b"violation type:")]
    root = replicates[-1]
    (root / "record" / "final_route_drc.tsv").write_text("gcd\t72\nibex\t98\n", encoding="utf-8")
    write_logs(root, members)
    reseal(root)
    result = g1.evaluate(replicates)
    assert result["verdict"] == "FAIL", result["problems"]
    assert [name for name, bar in result["bars"].items() if not bar["pass"]] == ["drc_markers"]


@pytest.mark.parametrize(("area", "verdict"), [("2524.3961", "PASS"), ("2524.3962", "FAIL")])
def test_relative_area_bar_on_either_side(replicates, s8_logs, area, verdict):
    # With the other two at S8's 2521.87344, the 0.1% boundary is 2524.396154... .
    members = dict(s8_logs)
    change_metric(members, "StdCell Area", area)
    write_logs(replicates[-1], members)
    reseal(replicates[-1])
    result = g1.evaluate(replicates)
    assert result["verdict"] == verdict, result["problems"]
    assert result["bars"]["stdcell_area_um2"]["pass"] is (verdict == "PASS")


@pytest.mark.parametrize(("wns", "verdict"), [("-1.001", "PASS"), ("-1.002", "FAIL")])
def test_negative_wns_near_zero_uses_an_inclusive_absolute_bar(replicates, s8_logs, wns, verdict):
    for root, token in zip(replicates, ("-0.001", "-0.001", wns), strict=True):
        members = dict(s8_logs)
        change_metric(members, "WNS", token)
        write_logs(root, members)
        reseal(root)
    result = g1.evaluate(replicates)
    assert result["verdict"] == verdict, result["problems"]
    assert result["bars"]["setup_wns_ps"]["kind"] == "ps"


@pytest.mark.parametrize("defect", ["missing", "unsealed", "runtime", "clock", "failed-receipt"])
def test_invalid_replicate_is_inconclusive(replicates, defect):
    root = replicates[-1]
    if defect == "missing":
        replicates[-1] = root / "absent"
    elif defect == "unsealed":
        (root / "record" / "machine.txt").write_text("edited\n", encoding="utf-8")
    elif defect == "runtime":
        (root / "record" / "packages_after_setup.tsv").write_text("libc6\t2\n", encoding="utf-8")
        reseal(root)
    elif defect == "clock":
        write_finals(root, period=1000)
        reseal(root)
    else:
        put_json(root / "check.json", {"ok": False})
    result = g1.evaluate(replicates)
    assert result["verdict"] == "INCONCLUSIVE"
    assert result["evaluator_sha256"] == sha(HERE / "evaluate.py")
    assert result["problems"]
    assert "bars" not in result


def test_same_sealed_hostname_is_inconclusive(replicates):
    root = replicates[-1]
    set_hostname(root, f"container-{IDS[0]}")
    reseal(root)
    result = g1.evaluate(replicates)
    assert result["verdict"] == "INCONCLUSIVE"
    assert result["problems"] == ["replicates must have distinct session_id values"]


def test_missing_sealed_hostname_is_inconclusive(replicates):
    root = replicates[-1]
    set_hostname(root, "")
    reseal(root)
    result = g1.evaluate(replicates)
    assert result["verdict"] == "INCONCLUSIVE"
    assert len(result["problems"]) == 1
    assert "uname line with a container hostname" in result["problems"][0]


@pytest.mark.parametrize("job_id", [f"owner/open3d-{IDS[0]}@v12", f"owner/open3d-{IDS[-1]}@v0"])
def test_invalid_job_id_is_inconclusive(replicates, job_id):
    write_receipt(replicates[-1], job_id=job_id)
    result = g1.evaluate(replicates)
    assert result["verdict"] == "INCONCLUSIVE"
    assert len(result["problems"]) == 1
    assert "job_id must match the launch kernel and a positive version" in result["problems"][0]


def test_cli_accepts_record_children_and_emits_json(replicates):
    command = [sys.executable, "-B", str(HERE / "evaluate.py"), *(str(root / "record") for root in replicates)]
    response = subprocess.run(command, check=True, capture_output=True, text=True, encoding="utf-8")
    assert json.loads(response.stdout)["verdict"] == "PASS"


def test_gcd_change_and_drc_layer_histogram_are_report_only(replicates, s8_logs):
    members = dict(s8_logs)
    gcd = chk.logs("gcd")["summary"]
    members[gcd] = members[gcd].replace(b"35.92512", b"36.92512", 1)
    ibex_report = chk.logs("ibex")["drc_report"]
    members[ibex_report] = members[ibex_report].replace(b"on Layer hb_layer", b"on Layer M4", 1)
    write_logs(replicates[-1], members)
    reseal(replicates[-1])
    result = g1.evaluate(replicates)
    assert result["verdict"] == "PASS", result["problems"]
    cases = result["replicates"][-1]["cases"]
    assert float(cases["gcd"]["metrics"]["core_area_um2"]) == 36.92512
    assert cases["ibex"]["reported"]["drc_by_layer_and_rule"]["M4"] == {"Cut Spacing": 1}


def test_registration_records_the_evaluator_and_checker_hashes():
    registration = (HERE / "registration.md").read_text(encoding="utf-8")
    for name in ("evaluate.py", "check_download.py"):
        assert f"[{name}]({name}) SHA-256 `{sha(HERE / name)}`" in registration
