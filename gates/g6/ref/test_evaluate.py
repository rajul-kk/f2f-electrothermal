"""Tests for the G6 verdict logic (PYTHONPATH=<G4 stage pkg>)."""
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import evaluate as ev  # noqa: E402


def _w(e_uni, e_map, d_of=30.0, spread=0.0, **meta):
    cell = {"e_uni": e_uni, "e_map": e_map, "closed": (e_uni - e_map) / e_uni if e_uni > ev.LINE else None}
    return {"unit": f"u{e_uni}{e_map}", "dT_OF_K": d_of, "map_spread_K": spread, "meta": meta,
            "solvers": {s: dict(cell) for s in ev.pc.SOLVERS}}


def _ref(path, rise, **meta):
    path.mkdir(parents=True, exist_ok=True)
    (path / "ref.json").write_text(json.dumps({"ok": True, "peak_rise_K": rise, "meta": meta}), encoding="utf-8")
    return path


def test_bar_follows_decision_9_as_read_in_decision_27():
    assert ev.bar({"a": _w(0.04, 0.01), "b": _w(0.05, 0.03)}) == "VOID"           # every baseline within 5%
    assert ev.bar({"a": _w(0.15, 0.02), "b": _w(0.04, 0.04)}) == "PASS"           # closure only where e_uni > 5%
    assert ev.bar({"a": _w(0.15, 0.04)}) == "FAIL"                                  # closes 73% < 80%
    assert ev.bar({"a": _w(0.30, 0.051)}) == "FAIL"                                 # one e_map over 5%


def test_validity_names_each_failed_rule(tmp_path):
    par = _ref(tmp_path / "p", 32.676, kind="parity")                              # within 1% of the pinned peaks
    base, ok = _w(0.15, 0.010), _w(0.15, 0.015, d_of=30.2)
    assert ev.validity(base, ok, ok, par, {"w": _w(0.1, 0.01, d_of=60.0, spread=0.29)})[0] == []
    bad = _w(0.15, 0.030, d_of=30.5)
    reasons, _ = ev.validity(base, bad, bad, _ref(tmp_path / "q", 34.0, kind="parity"),
                             {"w": _w(0.1, 0.01, d_of=60.0, spread=0.31)})
    assert [r.split(":")[0] for r in reasons] == ["parity", "flow model", "mesh", "solver agreement"]


def test_refuses_wrong_inputs(tmp_path):
    with pytest.raises(ValueError):                                                 # non-finite rise
        ev.load_ref(_ref(tmp_path / "n", float("nan")))
    full = dict(kind="full", power="v3-tt", unit="crc32/w000", refine=1, second_order=False)
    par = _ref(tmp_path / "p", 32.676, kind="parity", power="v3-tt", unit="crc32/w000")
    wins = {u: _w(0.1, 0.01, kind="full", power="v4-tt-test", frozen_flow=True,
                  restart_from="gates/g6/runs/ref_full_v1/case") for u in ev.g4.G3_TEST_UNITS}
    for u, w in wins.items():
        w["unit"] = u
    base, flow, mesh = (_w(0.1, 0.01, **{**full, **x}) for x in ({}, {"second_order": True}, {"refine": 2}))
    ev.check_roles(base, flow, mesh, par, wins)
    with pytest.raises(ValueError):                                                 # base passed as its own flow check
        ev.check_roles(base, base, mesh, par, wins)
    with pytest.raises(ValueError):                                                 # a window missing
        ev.check_roles(base, flow, mesh, par, dict(list(wins.items())[1:]))
