"""Exercise G1b with sealed synthetic downloads and check the recorded G1 verdict."""

import importlib.util
import json
import re
import subprocess
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
G1_DIR = HERE.parent / "g1"
G1_IDS = ("g1-v1-r1", "g1-v1-r2", "g1-v1-r3")
G1B_IDS = ("g1-b-v1-r1", "g1-b-v1-r2", "g1-b-v1-r3")

# Use the existing S8-based fixtures. Load G1b by path so the two evaluate.py modules cannot shadow one another.
sys.path.insert(0, str(G1_DIR))
try:
    import test_g1_evaluate as fixtures
finally:
    sys.path.pop(0)

g1_replicates = fixtures.replicates
s8_logs = fixtures.s8_logs
g1 = fixtures.g1

spec = importlib.util.spec_from_file_location("g1b_evaluator", HERE / "evaluate.py")
g1b = importlib.util.module_from_spec(spec)
spec.loader.exec_module(g1b)


def set_run_id(root, run_id):
    # These are synthetic bundles. Give each a consistent new launch, sealed run ID and receipt.
    root = root.rename(root.with_name(run_id))
    launch = g1.read_object(root / "launch.json")
    owner = launch["kernel"].split("/")[0]
    launch["kernel"] = f"{owner}/open3d-{run_id}"
    launch["env"]["G1_RUN_ID"] = run_id
    fixtures.put_json(root / "launch.json", launch)
    (root / "record" / "run_id.txt").write_text(f"{run_id}\n", encoding="utf-8")
    fixtures.set_hostname(root, f"container-{run_id}")
    cpu = root / "record" / "cpu.txt"
    cpu.write_text(cpu.read_text(encoding="utf-8"), encoding="utf-8", newline="\n")
    (root / "session.json").unlink()
    fixtures.reseal(root)
    return root


@pytest.fixture
def g1b_replicates(g1_replicates):
    return [set_run_id(root, run_id) for root, run_id in zip(g1_replicates, G1B_IDS, strict=True)]


def assert_verdict(result, expected):
    assert result["verdict"] == expected, result["problems"]
    assert result["evaluator_sha256"] == fixtures.sha(HERE / "evaluate.py")
    assert result["g1_evaluator_sha256"] == fixtures.sha(G1_DIR / "evaluate.py")
    assert result["checker_sha256"] == fixtures.sha(G1_DIR / "check_download.py")
    assert ("bars" in result) is (expected != "INCONCLUSIVE")


@pytest.mark.parametrize(("model", "flags"), [
    ("AMD EPYC 7B12", "fpu avx2"),
    ("Intel(R) Xeon(R) CPU @ 2.20GHz", "fpu sse4_2"),
    ("AMD EPYC 7B12", "fpu sse4_2"),
])
def test_cpu_differences_are_reported_without_invalidating_run(g1b_replicates, model, flags):
    root = g1b_replicates[-1]
    (root / "record" / "cpu.txt").write_text(f"  Model name: {model}\n  Flags: {flags}\n", encoding="utf-8", newline="\n")
    fixtures.reseal(root)
    for observed_root in g1b_replicates[:2]:
        fixtures.write_receipt(observed_root, image_id="image-a")
    result = g1b.evaluate(g1b_replicates)
    assert_verdict(result, "PASS")
    assert result["environment_check"] == "matched observed environment excluding CPU model and flags"
    assert result["runs_without_image_id"] == [G1B_IDS[-1]]
    assert result["replicates"][-1]["reported_cpu"] == {"cpu_model": model, "cpu_flags": sorted(flags.split())}
    assert result["replicates"][-1]["memory_gib"] > 0


@pytest.mark.parametrize(("name", "pattern", "replacement", "problem"), [
    ("machine.txt", r'^PRETTY_NAME=.*$', 'PRETTY_NAME="different point release"', "observed environments differ"),
    ("machine.txt", r'^(Linux \S+) \S+', r'\g<1> 6.99.1+', "observed environments differ"),
    ("machine.txt", r'^4$', '8', "four threads"),
    ("packages_before_setup.tsv", r'1', '3', "observed environments differ"),
    ("packages_after_setup.tsv", r'2', '3', "observed environments differ"),
    ("linked_libraries.sha256", r'^a{64}', 'b' * 64, "observed environments differ"),
])
def test_retained_environment_difference_is_inconclusive(g1b_replicates, name, pattern, replacement, problem):
    root = g1b_replicates[-1]
    path = root / "record" / name
    changed, count = re.subn(pattern, replacement, path.read_text(encoding="utf-8"), count=1, flags=re.MULTILINE)
    assert count == 1
    path.write_text(changed, encoding="utf-8", newline="\n")
    fixtures.reseal(root)
    result = g1b.evaluate(g1b_replicates)
    assert_verdict(result, "INCONCLUSIVE")
    assert len(result["problems"]) == 1
    assert problem in result["problems"][0]


@pytest.mark.parametrize(("images", "expected"), [
    (("image-a", "image-a", "image-a"), "PASS"),
    (("image-a", "image-b", "image-a"), "INCONCLUSIVE"),
    (("image-a", "image-b", None), "INCONCLUSIVE"),
])
def test_visible_image_ids_must_agree(g1b_replicates, images, expected):
    for root, image_id in zip(g1b_replicates, images, strict=True):
        fixtures.write_receipt(root, image_id=image_id)
    result = g1b.evaluate(g1b_replicates)
    assert_verdict(result, expected)
    if expected == "PASS":
        assert result["environment_check"] == "matched image and observed environment excluding CPU model and flags"
        assert result["runs_without_image_id"] == []
    else:
        assert result["problems"] == ["exposed Kaggle image IDs differ across replicates"]


def test_g1_identities_are_rejected(g1_replicates):
    assert_verdict(g1b.evaluate(g1_replicates), "INCONCLUSIVE")
    assert g1.evaluate(g1_replicates)["verdict"] == "PASS"


@pytest.mark.parametrize(("run_id", "expected", "problem"), [
    ("g1-b-v1-r3-a2", "PASS", None),
    ("g1-b-v1-r3-a10", "PASS", None),
    ("g1-b-v1-r3-a1", "INCONCLUSIVE", "registered replicate or replacement"),
    ("g1-b-v1-r3-a02", "INCONCLUSIVE", "registered replicate or replacement"),
    ("g1-b-v1-r4", "INCONCLUSIVE", "registered replicate or replacement"),
    ("g1-b-v1-r2-a2", "INCONCLUSIVE", "distinct slot"),
])
def test_replacements_have_to_be_valid_and_occupy_their_slot(g1b_replicates, run_id, expected, problem):
    g1b_replicates[-1] = set_run_id(g1b_replicates[-1], run_id)
    result = g1b.evaluate(g1b_replicates)
    assert_verdict(result, expected)
    if problem is not None:
        assert any(problem in item for item in result["problems"])
    else:
        assert result["replicates"][-1]["slot"] == G1B_IDS[-1]


def test_wrong_replicate_count_reports_hashes():
    assert_verdict(g1b.evaluate([]), "INCONCLUSIVE")


def test_duplicate_sealed_hostname_is_inconclusive(g1b_replicates):
    root = g1b_replicates[-1]
    fixtures.set_hostname(root, f"container-{G1B_IDS[0]}")
    fixtures.reseal(root)
    result = g1b.evaluate(g1b_replicates)
    assert_verdict(result, "INCONCLUSIVE")
    assert result["problems"] == ["replicates must have distinct session_id values"]


@pytest.mark.parametrize(("label", "value", "field", "expected"), [
    ("FEP Violations", "45", "failing_endpoints", "FAIL"),
    ("WNS", "-11.931", "setup_wns_ps", "FAIL"),
    ("WNS", "-11.930", "setup_wns_ps", "PASS"),
])
def test_ibex_spread_reuses_the_inclusive_g1_bars(g1b_replicates, s8_logs, label, value, field, expected):
    members = dict(s8_logs)
    fixtures.change_metric(members, label, value)
    root = g1b_replicates[-1]
    fixtures.write_logs(root, members)
    fixtures.reseal(root)
    result = g1b.evaluate(g1b_replicates)
    assert_verdict(result, expected)
    assert {key for key, bar in result["bars"].items() if not bar["pass"]} == (
        {field} if expected == "FAIL" else set()
    )
    if expected == "PASS":
        assert result["bars"][field]["spread"] == result["bars"][field]["limit"]


def test_cli_accepts_record_children_and_emits_json(g1b_replicates):
    command = [sys.executable, "-B", str(HERE / "evaluate.py"), *(str(root / "record") for root in g1b_replicates)]
    response = subprocess.run(command, check=True, capture_output=True, text=True, encoding="utf-8")
    assert_verdict(json.loads(response.stdout), "PASS")


def test_recorded_g1_verdict_still_reproduces_with_g1_evaluator():
    paths = [G1_DIR / "runs" / run_id for run_id in G1_IDS]
    if any(not (root / name).is_file() for root in paths for name in ("launch.json", "session.json")):
        pytest.skip("G1 downloads or their launch/session receipts are absent")
    if any(g1.download.not_downloaded(root) for root in paths):
        pytest.skip("G1 download files are absent")
    recorded = g1.read_object(G1_DIR / "record" / "result.json")
    actual = g1.evaluate(paths)
    assert actual["verdict"] == "INCONCLUSIVE"
    assert actual["problems"] == ["observed environments differ across replicates"]
    assert json.loads(json.dumps(actual, default=g1.json_value)) == recorded
