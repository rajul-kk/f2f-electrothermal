"""Unit test for #1 dry run (gates/a26_floorplan/floorplan_dry.py)."""
import json
from pathlib import Path

import pytest


def test_a26_dry_record_schema():
    p = Path(__file__).parent / "record/2026-12-21_dry_v1/result.json"
    if not p.exists():
        pytest.skip(f"missing dry record: {p}")
    d = json.loads(p.read_text(encoding="utf-8"))
    assert d["complete"] is True
    assert all(r["certified"] for r in d["native_regime_rows"])
    assert d["pdn_mesh_consistency"]["within_1pp"] is True
