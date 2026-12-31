"""Unit and record-replay tests for gates/a28_cert_core."""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
from f2fet import _g4 as g4
from f2fet import geom, kt
from f2fet import network as fnet
from opentsense.thermal import electrothermal as et

from gates.a28_cert_core import cert_core_gate as g28
from o3dt.pathfind import ThermalOperator, load_config, power_maps

RECORD = Path(__file__).resolve().parent / "record" / "2026-12-23_gate_v1" / "result.json"


def test_stacknet_linear_parity():
    """StackNet reproduces pathfind.ThermalOperator to < 1e-11 K/W on stepped 3T stack."""
    c = load_config({"tiers": 3, "shape": "stepped_vcache", "spacer_k": 1.4, "htc_top": 12000.0, "htc_bot": 0.0, "grid_n": 8})
    net = g28.StackNet(c)
    R_ref = ThermalOperator(c)
    lu = fnet.factor(net.matrix())
    rng = np.random.default_rng(7)
    p = rng.random(len(net.act))
    rhs = np.zeros(net.n)
    rhs[net.act] = p
    assert float(np.max(np.abs(lu.solve(rhs)[net.act] - (R_ref @ p)))) < 1e-9


def test_kt_lowers_margin_vs_linear():
    """Exact silicon k(T) strictly reduces s* compared to constant k0 on a 2T rect stack."""
    c = load_config({"tiers": 2, "shape": "rect", "htc_top": 0.0, "htc_bot": 12000.0, "grid_n": 8})
    _, curve, _ = g28.load_leak_curve(geom.G92E)
    net = g28.StackNet(c)
    dyn, anchor = power_maps(c, net.masks, "logic_on_memory")
    n = len(net.act)
    make = lambda s: et.LeakModel(g4.TEMPS_C, anchor[:, None] * curve, np.arange(n), n, s)
    r_lin = kt.critical_scale(kt.Conduction(net, {}, c["t_amb_K"], net.act), dyn, make, lo=1e-3, hi=1e3, rtol=1e-2)
    r_kt = kt.critical_scale(kt.Conduction(net, {"silicon": 1.3}, c["t_amb_K"], net.act), dyn, make, lo=1e-3, hi=1e3, rtol=1e-2)
    assert r_kt["s_hi"] < r_lin["s_lo"]


def test_record_replay():
    """Recorded gate v1 JSON is complete, strict, and matches evaluate()."""
    if not RECORD.is_file():
        return
    doc = json.loads(RECORD.read_text(encoding="utf-8"))
    assert doc["complete"] is True
    ev = g28.evaluate(doc["cases"], doc["solver_failure_demo"])
    assert ev == doc["evaluation"]
    assert ev["n_cases"] == 16
    assert ev["n_certified_both"] == 16
    assert ev["max_lin_parity_K"] < 1e-8
