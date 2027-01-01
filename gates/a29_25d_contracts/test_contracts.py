"""Unit and record-replay tests for gates/a29_25d_contracts."""
from __future__ import annotations

import json
from pathlib import Path

from gates.a29_25d_contracts import contracts_gate as g29

RECORD = Path(__file__).resolve().parent / "record" / "2026-12-23_gate_v1" / "result.json"


def test_local_contract_is_sound_on_small_25d_package():
    """Local 4x4 contract never exceeds full-package s_hi and passes full-package audit."""
    _, curve, _ = g29.load_leak_curve(g29.geom.G92E)
    boxes = [(2, 10, 2, 10), (2, 10, 12, 20)]
    R, ch = g29.build_25d_package((22, 12), 1.0e-3, boxes, 1.0, 3500.0)
    dyn = g29.np.full(len(R), 20.0 / 64.0)
    anchor = g29.np.full(len(R), 0.08 / 64.0)
    full = g29.full_certified_bracket(R, dyn, anchor, curve)
    c4 = g29.contract_max_safe(R, ch, dyn, anchor, curve, zn=4, ch_dim=8, s_hi_hint=full["s_hi"])
    assert c4["local_ok"] and c4["full_audit_ok"]
    assert c4["s_contract"] <= full["s_hi"]


def test_record_replay():
    """Recorded gate v1 JSON is complete, strict, and matches evaluate()."""
    if not RECORD.is_file():
        return
    doc = json.loads(RECORD.read_text(encoding="utf-8"))
    assert doc["complete"] is True
    ev = g29.evaluate(doc["b1_unseen_25d"], doc["b2_routed_25d"], doc["b3_privacy_transcript"])
    assert ev == doc["evaluation"]
    assert ev["b1_unsafe_count"] == 0 and ev["b2_unsafe_count"] == 0
