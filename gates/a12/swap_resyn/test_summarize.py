"""Tests for summarize.py on r2's recorded arm files."""
import importlib.util
import json
import shutil
from pathlib import Path

HERE = Path(__file__).parent
R2 = HERE.parent / "resyn" / "record" / "2026-12-06_resyn-tpu-v1-r2"
spec = importlib.util.spec_from_file_location("swap_summarize", HERE / "summarize.py")
summarize = importlib.util.module_from_spec(spec)
spec.loader.exec_module(summarize)


def arm(record, name, run, src, pin=None):
    judge = record / f"arms_{name}" / run / "judge"
    judge.mkdir(parents=True)
    for f in ("signoff.txt", "hbt.json"):
        shutil.copy(R2 / src / f, judge)
    if run == "resynp3d":
        doc = json.loads((R2 / src / "hook_summary_iter1.json").read_text())
        if pin:
            doc["retier"]["info"]["fast_tier_pin"] = pin
        (judge / "hook_summary_iter1.json").write_text(json.dumps(doc))


def test_reads_r2_numbers_and_checks_each_arm(tmp_path):
    rec = tmp_path / "record"
    arm(rec, "B", "resynp3d", "resynp3d_110")
    arm(rec, "C", "resynp3d", "resynp3d_110", pin={"crit": 0.9, "w_min": 829, "n_cells": 40, "n_moved": 30})
    arm(rec, "R0", "resynp3d", "resynp3d_110", pin={"crit": 0.9, "w_min": 829, "n_cells": 40, "n_moved": 30})
    for name in ("B", "C"):
        (rec / f"orientation_{name}.txt").write_text("835: swap\n")
        (rec / f"upper_libs_{name}_scaled.sha256").write_text("")
    (rec / "arms_A" / "pin3d" / "judge").mkdir(parents=True)
    summarize.main(str(tmp_path / "out.json"), str(rec))
    rows = {r["arm"]: r for r in json.loads((tmp_path / "out.json").read_text())}
    assert rows["B"]["wns_ps"] == -585.7311 and abs(rows["B"]["min_period_ps"] - 1365.7311) < 1e-9
    assert rows["B"]["cross_tier_nets"] == 323 and rows["B"]["problems"] == []
    assert rows["C"]["problems"] == []
    assert rows["R0"]["problems"] == ["fast-tier pin does not match the arm"]
    assert rows["A"]["problems"] == ["no sign-off: the arm did not finish"]
