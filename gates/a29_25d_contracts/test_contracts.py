"""Unit and record-replay tests for gates/a29_25d_contracts."""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np

from gates.a29_25d_contracts import contracts_gate as g29
from gates.a29_25d_contracts import contracts_v3 as v3
from gates.a29_25d_contracts import contracts_validate_v2 as v2
from gates.a29_25d_contracts import diagnose_v2, fold_check
from gates.a29_25d_contracts import disclosure_v3 as dv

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


def test_v2_record_replay():
    """The recorded v2 verdict (FAIL on B1 and B3) follows from its rows."""
    doc = json.loads((RECORD.parents[1] / "2026-12-23_gate_v2" / "result.json").read_text(encoding="utf-8"))
    ev = v2.evaluate(doc["b1_routed_12"], doc["b2_ngspice"], doc["b3_calculix_3d_fem"], doc["b4_nonlinear_kt"])
    assert ev == doc["evaluation"]
    assert ev["bars"] == {"b1": False, "b2": True, "b3": False, "b4": True}


def test_refined_network_and_bracket():
    """Unrefined FVM equals the gate's network; the proven bracket lies above the gate's undecided one."""
    curve = g29.load_leak_curve(g29.geom.G92E)[1]
    grid, boxes = diagnose_v2.boxes_for("2x2", 2)
    R, _ = g29.build_25d_package(grid, diagnose_v2.TILE_M, boxes[:1], 0.5, diagnose_v2.HTC_TOP)
    P = np.linspace(0.01, 0.1, len(R))
    np.testing.assert_allclose(diagnose_v2.fvm_T(grid, boxes[:1], 0.5, 1, 1, P), g29.T_AMB_K + R @ P, atol=1e-5)
    leak = np.full(len(R), 0.08 / len(R))
    old = g29.full_certified_bracket(R, P, leak, curve)
    lo, hi = fold_check.bracket(R, P, leak, curve, old["s_hi"])
    assert old["s_lo"] <= lo < hi <= lo * 1.0101


def test_v3_solves_match_plain_iteration():
    """v3's vendor solve finds a bound wherever the plain chain settles, and its contract is safe and beats static limits."""
    curve = g29.load_leak_curve(g29.geom.G92E)[1]
    R, ch = g29.build_25d_package((22, 12), 1.0e-3, [(2, 10, 2, 10), (2, 10, 12, 20)], 1.0, 3500.0)
    dyn = np.random.default_rng(1).exponential(20.0 / 64.0, len(R))
    p = v3.Pkg(R, np.array(ch), dyn, 0.004 * dyn, curve)
    lo, hi = p.bracket()
    t, amb = np.arange(len(R)), np.full(len(R), g29.T_AMB_K)
    for s in np.linspace(0.05, 0.95, 40) * lo:
        T = amb
        for _ in range(1000):
            T = g29.T_AMB_K + R @ (dyn + p.leak(s, t).tiles(T))
        np.testing.assert_allclose(p.upper(s, t, amb)[0], T, atol=1e-3)
    C, zone = p.coupling(4)
    s = v3.bisect(lambda x: p.contract(x, C, zone) is not None, 1e-3, hi, v3.RTOL)
    assert s <= hi and p.audit(p.contract(s, C, zone)[0], s)
    assert v3.bisect(lambda x: p.static(x, C, zone, True), 1e-3, hi, v3.RTOL) <= s * (1 + v3.RTOL)


def test_v3_record_replay():
    """The recorded v3 verdict follows from its rows, and losing any bar flips it."""
    doc = json.loads((RECORD.parents[1] / "2026-12-23_gate_v3" / "result.json").read_text(encoding="utf-8"))
    assert v3.evaluate(doc) == doc["evaluation"]
    assert doc["evaluation"]["verdict"] == "PASS"
    doc["b3"][0]["rel_diff"] = 0.051
    assert v3.evaluate(doc)["verdict"] == "FAIL"


def test_disclosure_model_and_rounding():
    """The attacker's model reproduces a vendor's message and its slope; rounded messages never understate power."""
    curve = g29.load_leak_curve(g29.geom.G92E)[1]
    grid, boxes = diagnose_v2.boxes_for("2x2", 2)
    R, _ = g29.build_25d_package(grid, diagnose_v2.TILE_M, boxes[:1], 0.5, diagnose_v2.HTC_TOP)
    rng = np.random.default_rng(3)
    dyn, a, base = rng.exponential(0.05, 256), rng.exponential(2e-4, 256), g29.T_AMB_K + rng.uniform(0, 30, 256)
    _, P = v3.Pkg(R, np.arange(256)[None], dyn, a, curve).upper(1.5, np.arange(256), base)
    m = dv.Vendor(R, [1.5], base[None], np.log(curve))
    f, J, _ = m.solve(dyn, a)
    np.testing.assert_allclose(f[0], dv.Z @ P, rtol=1e-7)
    d = 1e-5 * rng.normal(size=512) * np.r_[dyn, a]
    diff = m.solve(dyn + d[:256], a + d[256:])[0] - m.solve(dyn - d[:256], a - d[256:])[0]
    np.testing.assert_allclose(J[0] @ d, diff[0] / 2, rtol=1e-3, atol=1e-10)
    y = dv.round_up(f, 3)
    assert np.all(y >= f * (1 - 1e-11)) and np.all(y <= f * 1.0100001)
    np.testing.assert_allclose(dv.round_up(y, 3), y)
