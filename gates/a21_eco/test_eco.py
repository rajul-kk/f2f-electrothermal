"""Unit tests for o3dt.eco and its gate on routed cells."""
import copy
import gzip
import json
import sys
from pathlib import Path

import numpy as np
import pytest
from f2fet import _g4 as g4

from o3dt.eco import emit_openroad_eco_tcl, parse_liberty_leakage, run_slack_guarded_eco

sys.path.insert(0, str(Path(__file__).resolve().parent))
import eco_gate

RECORD = Path(__file__).parent / "record/2026-12-21_gate_v2/result.json.gz"


def test_parse_liberty_leakage_reads_cell_totals_and_state_tables():
    txt = ('cell ("A_R") { cell_leakage_power : 2.5e-9; }\n'
           'cell (B_SRAM) { leakage_power () { value : 2.0; when : "A"; } leakage_power () { value : 4.0; } }')
    assert parse_liberty_leakage(txt) == pytest.approx({"A_R": 2.5e-9, "B_SRAM": 3.0})


def _cell(inst, tile, dleak, slack):
    return {"inst": inst, "tile": tile, "rvt": "INVx1_ASAP7_75t_R_upper", "hvt": "INVx1_ASAP7_75t_SRAM_upper",
            "dleak_W": dleak, "slack_ps": slack}


def test_z_rank_prefers_the_sensitive_tile_and_never_breaks_the_guard():
    R = np.array([[60.0, 5.0], [5.0, 20.0]])
    an, dyn = np.array([1e-3, 1e-3]), np.array([0.2, 0.2])
    curve = np.exp(0.04 * (np.array(g4.TEMPS_C) - 25.0))
    cells = [_cell("cool", 1, 5e-4, 900.0), _cell("hot", 0, 4e-4, 150.0), _cell("tight", 0, 9e-4, 99.0)]
    r = run_slack_guarded_eco(R, dyn, an, curve, 300.0, cells, guard_ps=100.0, budget_frac=0.5)
    assert r["eligible_cells"] == 2 and [c["inst"] for c in r["selected_z_cells"]] == ["hot"]
    assert r["arms"]["z_rank"]["s_star"] > r["arms"]["leak_rank"]["s_star"] > r["base_s_star"]
    assert all(a["certified"] and a["min_slack_ps"] >= 100.0 for a in r["arms"].values())
    with pytest.raises(ValueError, match="no cell"):
        run_slack_guarded_eco(R, dyn, an, curve, 300.0, cells, guard_ps=1e4)


def test_emitted_tcl_keeps_escaped_names_and_comments(tmp_path: Path):
    txt = emit_openroad_eco_tcl([_cell(r"u_a\[3\]", 0, 1e-9, 120.0)], tmp_path / "eco.tcl")
    assert r"replace_cell [get_cells {u_a\[3\]}] INVx1_ASAP7_75t_SRAM_upper ;# tile=0" in txt
    assert (tmp_path / "eco.tcl").read_text(encoding="utf-8") == txt and "report_checks" in txt


def test_recorded_verdict_replays_and_each_bar_can_fail():
    doc = json.loads(gzip.decompress(RECORD.read_bytes()))
    rows, pool = doc["scenarios"], doc["retimed_pool"]
    assert eco_gate.evaluate(rows, pool, True, True) == doc["evaluation"]
    late = copy.deepcopy(pool)
    late["tpu"]["period_change_ps"] = 1.5
    assert not eco_gate.evaluate(rows, late, True, True)["bars"]["b1"]
    assert not eco_gate.evaluate(rows, pool, False, True)["bars"]["b3"]
    good = copy.deepcopy(rows)
    for r in good:
        r["gain_z_vs_pct"]["temp_rank"] = 2.5
    assert eco_gate.evaluate(good, pool, True, True)["bars"]["b2"]
