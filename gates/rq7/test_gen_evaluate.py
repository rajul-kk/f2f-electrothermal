"""gen_evaluate.py on the w000 dry record relabelled as the three held-out windows."""
import copy
import gzip
import json
import os
from pathlib import Path

import pytest

import gen_evaluate

REC = os.path.join(os.path.dirname(os.path.abspath(__file__)), "record", "2026-12-14_gen_dry")


def write_windows(tmp_path, spoil=None):
    paths = []
    for c in ("busy32", "half16", "hot358", "adverse"):
        base = json.loads(gzip.decompress(Path(REC, f"{c}.json.gz").read_bytes()))
        for w in sorted(gen_evaluate.WINDOWS):
            doc = copy.deepcopy(base)
            doc["window"] = w
            if spoil and (c, w) == spoil:
                for st in doc["stacks"].values():
                    st["random"]["n"] = 99
            paths.append(str(tmp_path / f"{c}_{w}.json"))
            Path(paths[-1]).write_text(json.dumps(doc), encoding="utf-8")
    return paths


def run(tmp_path, paths):
    out = str(tmp_path / "result.json")
    gen_evaluate.main([out, *paths])
    return json.loads(Path(out).read_text(encoding="utf-8"))["verdicts"]


def test_dry_data_gives_the_predicted_verdicts(tmp_path):
    v = run(tmp_path, write_windows(tmp_path))
    assert v == {"adverse/f2f_adverse": "PASS", "busy32/f2f": "FAIL", "busy32/m3d_f0": "FAIL",
                 "half16/f2f": "FAIL", "half16/m3d_f0": "FAIL", "hot358/f2f": "PASS", "hot358/m3d_f0": "PASS"}


def test_one_invalid_window_makes_the_cell_invalid(tmp_path):
    v = run(tmp_path, write_windows(tmp_path, spoil=("hot358", "w002")))
    assert v["hot358/f2f"] == v["hot358/m3d_f0"] == "INVALID" and v["adverse/f2f_adverse"] == "PASS"


def test_missing_window_is_refused(tmp_path):
    with pytest.raises(ValueError, match="the gate needs"):
        run(tmp_path, [p for p in write_windows(tmp_path) if not p.endswith("half16_w003.json")])
