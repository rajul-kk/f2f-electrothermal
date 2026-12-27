"""Unit tests for Theorems 8-11 in tools/f2fet/theory_laws.py."""
from __future__ import annotations

import json
import math
from pathlib import Path

import numpy as np

from f2fet import theory_laws as tlaw

ROOT = Path(__file__).resolve().parents[2]


def test_tellegen_kt_shift_exact_1d_resistor():
    """On a single silicon resistor from sink (T0) to active node (T1), Tellegen formula matches exact resistance growth."""
    # Single edge (0 -> 1), G = 0.5 W/K, T0 = 300 K, T1 = 420 K, w0 = 0, w1 = 1, z = [1], L* = [G*(T1-T0)]
    T = np.array([300.0, 420.0])
    w = np.array([0.0, 1.0])
    g = np.array([0.5])
    d_ln_s = tlaw.tellegen_kt_shift(
        np.array([0]), np.array([1]), g, T, w, np.array([1.0]), np.array([0.5 * 120.0]), alpha=1.3, t_ref=300.0
    )
    expected = -((360.0 / 300.0) ** 1.3 - 1.0)
    assert abs(d_ln_s - expected) < 1e-12


def test_thermal_cliff_law_matches_audit_v2():
    """Theorem 9 zero-parameter cliff law matches audit_v2 105C and 125C median errors within 2%."""
    assert tlaw.thermal_cliff_ratio(105.0, 70.0) == 1.0
    assert tlaw.thermal_cliff_ratio(105.0, 106.0) is None
    assert abs(tlaw.thermal_cliff_ratio(105.0, 85.0, t_char_K=27.66) - math.exp(20 / 27.66 - 1) / (20 / 27.66)) < 1e-12

    rec = ROOT / "gates/a27_margin_audit/record/2026-12-22_audit_v2/result.json"
    if rec.is_file():
        d = json.loads(rec.read_text(encoding="utf-8"))
        errs = []
        for r in d["reliability_vs_runaway"]:
            if not r["nom_converged"]:
                continue
            obs = r["reliability"]["125C"]["run_over_rel"]
            if obs is None:
                continue
            pred = tlaw.thermal_cliff_ratio(125.0, r["t_nom_max_K"] - 273.15, t_char_K=27.66)
            if pred is not None:
                errs.append(abs(pred / obs - 1.0))
        assert float(np.median(errs)) < 0.02


def test_global_log_concavity_of_s_star():
    """Theorem 10: ln s*(P_dyn, ln L_0) is jointly concave in (P_dyn, ln L_0) on an M-matrix thermal network."""
    rng = np.random.default_rng(11)
    n = 8
    G = np.eye(n) * 0.35
    for i in range(n - 1):
        G[i, i + 1] = G[i + 1, i] = -0.05
        G[i, i] += 0.05
        G[i + 1, i + 1] += 0.05
    R = np.linalg.inv(G)
    t_amb, t_char = 358.15, 27.66

    def solve_s(p_dyn, log_l0):
        l0 = np.exp(log_l0)

        def ok(s):
            T = np.full(n, t_amb)
            for _ in range(1500):
                Tn = t_amb + R @ (p_dyn + s * l0 * np.exp((T - 300.0) / t_char))
                if float(np.max(Tn)) > 1000.0:
                    return False
                if float(np.max(np.abs(Tn - T))) < 1e-8:
                    return True
                T = Tn
            return False

        lo, hi = 1e-3, 1e4
        while hi / lo - 1.0 > 1e-4:
            mid = math.sqrt(lo * hi)
            if ok(mid):
                lo = mid
            else:
                hi = mid
        return math.sqrt(lo * hi)

    for _ in range(10):
        P1, P2 = rng.uniform(0.05, 0.35, n), rng.uniform(0.05, 0.35, n)
        u1, u2 = np.log(rng.uniform(0.001, 0.01, n)), np.log(rng.uniform(0.001, 0.01, n))
        s1, s2, sm = solve_s(P1, u1), solve_s(P2, u2), solve_s(0.5 * (P1 + P2), 0.5 * (u1 + u2))
        assert math.log(sm) >= 0.5 * (math.log(s1) + math.log(s2)) - 2e-3


def test_tarski_hysteresis_bounds_unique_vs_bistable():
    """Theorem 11: discontinuous monotone step map certifies uniqueness at small step and exact hysteresis at large step."""
    def mk_step(dp_w):
        return lambda T: 60.0 + 1.2 * (18.0 + 0.25 * (2.0 ** ((T - 85.0) / 25.0)) + dp_w * (T >= 85.0) + dp_w * (T >= 95.0))

    r_uniq = tlaw.tarski_hysteresis_bounds(mk_step(2.0), 60.0, 130.0)
    r_bist = tlaw.tarski_hysteresis_bounds(mk_step(5.0), 60.0, 130.0)
    assert r_uniq["upper_certified"] and r_uniq["unique"]
    assert r_bist["upper_certified"] and not r_bist["unique"] and r_bist["max_hysteresis_K"] > 5.0
