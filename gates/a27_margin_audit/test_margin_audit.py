"""Unit tests for tools/f2fet/margins_ext.py and strict-JSON record replay for gates/a27_margin_audit."""
from __future__ import annotations

import gzip
import json
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "tools")]
from f2fet import _g4 as g4
from f2fet import default_opentsense_root
from f2fet import margins_ext as mext
from f2fet.margin import load_leak_curve
from opentsense.thermal import runaway

RECORD_V2 = ROOT / "gates/a27_margin_audit/record/2026-12-22_audit_v2/result.json.gz"


def _toy_system(grid_n=4, n_tiers=2):
    n = n_tiers * grid_n * grid_n
    G = np.eye(n) * 0.25
    for t in range(n_tiers):
        off = t * grid_n * grid_n
        for r in range(grid_n):
            for c in range(grid_n):
                i = off + r * grid_n + c
                for dr, dc in ((1, 0), (0, 1)):
                    nr, nc = r + dr, c + dc
                    if nr < grid_n and nc < grid_n:
                        j = off + nr * grid_n + nc
                        G[i, j] -= 0.05
                        G[j, i] -= 0.05
                        G[i, i] += 0.05
                        G[j, j] += 0.05
        if t + 1 < n_tiers:
            for k in range(grid_n * grid_n):
                i, j = off + k, off + grid_n * grid_n + k
                G[i, j] -= 0.08
                G[j, i] -= 0.08
                G[i, i] += 0.08
                G[j, j] += 0.08
    R = runaway.operator(np.linalg.inv(G))
    dyn = np.full(n, 0.05)
    dyn[0] = 0.25
    an = np.full(n, 0.002)
    _, curve, _ = load_leak_curve(
        default_opentsense_root() / "gates/g92e/record/asap7/result.json",
        expected_sha=g4.G92E_ASAP7_RESULT_SHA,
    )
    return R, dyn, an, curve


def test_reliability_le_runaway_and_local_ge_global():
    R, dyn, an, curve = _toy_system()
    rr = mext.reliability_vs_runaway(R, dyn, an, curve, 318.15)
    assert rr["runaway"]["certified"]
    assert rr["reliability"]["105C"]["certified"]
    assert rr["reliability"]["125C"]["certified"]
    assert rr["reliability"]["105C"]["s_star"] <= rr["reliability"]["125C"]["s_star"] <= rr["runaway"]["s_star"]
    json.dumps(rr, allow_nan=False)

    lh = mext.local_hotspot_margin(R, dyn, an, curve, 318.15, n_tiers=2, grid_n=4, patch_sizes=(1, 2))
    assert lh["nom_safe"]
    assert lh["patches"]["1x1"]["s_star"] >= lh["patches"]["2x2"]["s_star"] >= lh["global"]["s_star"]


def test_coupled_voltage_and_correlated_pvt_cross_tier():
    R, dyn, an, curve = _toy_system()
    v2 = mext.voltage_margin(R, dyn, an, curve, 318.15, p_exp=2.0)
    v3 = mext.voltage_margin(R, dyn, an, curve, 318.15, p_exp=3.0)
    assert v2["runaway"]["certified"] and v2["reliability_105C"]["certified"]
    assert v2["reliability_105C"]["v_star"] <= v2["runaway"]["v_star"]
    assert v3["runaway"]["v_star"] <= v2["runaway"]["v_star"]

    cp = mext.correlated_pvt_variance(
        R, dyn, an, curve, 318.15, n_tiers=2, grid_n=4, sigma_ln=0.25,
        corr_lens_frac=(0.0, 0.5, float("inf")), cross_tier_rhos=(0.0, 0.5, 1.0), n_mc=32, seed=7,
    )
    r_unc = cp["regimes"]["uncorrelated"]
    r_cor = cp["regimes"]["lc_0.5L"]
    r_glb = cp["regimes"]["global"]
    assert r_unc["mc_rho0"]["all_certified"] and r_cor["mc_rho0"]["all_certified"]
    # Increasing spatial or cross-tier correlation strictly increases predicted variance
    assert r_unc["pred_sigma_ln_s_rho0"] < r_cor["pred_sigma_ln_s_rho0"] < r_glb["by_cross_tier_rho"]["rho_1"]["pred_sigma_ln_s"]
    assert r_cor["by_cross_tier_rho"]["rho_0"]["eta_pred"] < r_cor["by_cross_tier_rho"]["rho_0.5"]["eta_pred"] < r_cor["by_cross_tier_rho"]["rho_1"]["eta_pred"]
    assert abs(r_glb["by_cross_tier_rho"]["rho_1"]["eta_pred"] - 1.0) < 1e-4


def test_audit_v2_record_replay():
    if not RECORD_V2.is_file():
        return
    txt = gzip.decompress(RECORD_V2.read_bytes()).decode("utf-8")
    assert "Infinity" not in txt and "NaN" not in txt
    doc = json.loads(txt)
    assert doc["complete"] is True
    assert len(doc["reliability_vs_runaway"]) == 120
    assert all(r["runaway"]["certified"] for r in doc["reliability_vs_runaway"])
    # Check 25C & 45C have real non-zero s*_rel(105C)
    nonzero_105 = sum(1 for r in doc["reliability_vs_runaway"] if r["reliability"]["105C"]["s_star"] > 0)
    assert nonzero_105 >= 10
    # Check n_mc = 200 draws on 2T stacks are 100% certified
    mc_rows = [r for r in doc["correlated_pvt"] if r["n_mc"] == 200]
    assert len(mc_rows) == 2
    assert all(
        reg["mc_rho0"]["all_certified"]
        for row in mc_rows
        for reg in row["regimes"].values()
        if "mc_rho0" in reg
    )
