import gzip
import json
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).parent
DRY = HERE / "record/2026-12-14_tpu_mix/tpu6.json.gz"


def run(tmp_path, scale_best=1.0, scale_checker=1.0):
    doc = json.loads(gzip.decompress(DRY.read_bytes()))
    for st in doc["stacks"].values():
        st["random"]["max"] *= scale_best
        st["rules"]["checkerboard"] *= scale_checker
    paths = []
    for w in ("w001", "w002", "w003"):
        p = tmp_path / f"{w}.json"
        p.write_text(json.dumps(dict(doc, window=w)), encoding="utf-8")
        paths.append(str(p))
    subprocess.run([sys.executable, "-B", str(HERE / "mix_evaluate.py"), str(tmp_path / "result.json"), *paths],
                   cwd=HERE, check=True, capture_output=True)
    return json.loads((tmp_path / "result.json").read_text(encoding="utf-8"))


def test_the_w000_dry_relabelled_passes_at_the_gate_bars(tmp_path):
    res = run(tmp_path)
    assert res["bars"]["best_random_gain"] == 0.05 and res["bars"]["checkerboard_gain"] == 0.10
    assert res["verdict"] == "PASS"


def test_a_one_point_closer_best_random_fails_m3d(tmp_path):
    res = run(tmp_path, scale_best=1.01)
    assert res["verdict"] == "FAIL" and not res["cells"]["w001/m3d_f0"]["pass"] and res["cells"]["w001/f2f"]["pass"]


def test_a_five_percent_better_checkerboard_fails_m3d(tmp_path):
    res = run(tmp_path, scale_checker=1.05)
    assert res["verdict"] == "FAIL" and not res["cells"]["w001/m3d_f0"]["pass"] and res["cells"]["w001/f2f"]["pass"]


def test_importing_leaves_the_rq7_gate_bars_alone():
    import evaluate
    import mix_evaluate  # noqa: F401
    assert (evaluate.BEST_RANDOM_GAIN, evaluate.CHECKER_GAIN) == (0.01, 0.05)
