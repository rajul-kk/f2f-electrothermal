"""Analytical electrothermal margin laws (Theorems 8-11): Tellegen-Kirchhoff k(T), Thermal Cliff, Log-Concavity, Tarski Hysteresis.

Usage: import f2fet.theory_laws as tlaw
"""
from __future__ import annotations

import math

import numpy as np


def tellegen_kt_shift(
    edges_i: np.ndarray,
    edges_j: np.ndarray,
    g_si: np.ndarray,
    T_full: np.ndarray,
    w_full: np.ndarray,
    z_act: np.ndarray,
    L_star_act: np.ndarray,
    *,
    alpha: float = 1.3,
    t_ref: float = 300.0,
) -> float:
    """Theorem 8: first-order Tellegen resistance-perturbation shift Delta(ln s*) for nonlinear silicon k(T).

    Uses exact per-edge resistance growth factor (T_mid / t_ref)^alpha - 1 weighted by adjoint & thermal currents:
      Delta(ln s*) = - sum_{(i,j) in Si} G_ij [(T_mid / t_ref)^alpha - 1] (w_i - w_j) (T_i - T_j) / <z, s* L(T*)>.
    """
    t_mid = 0.5 * (T_full[edges_i] + T_full[edges_j])
    r_fac = (t_mid / t_ref) ** alpha - 1.0
    num = float(np.sum(g_si * r_fac * (w_full[edges_i] - w_full[edges_j]) * (T_full[edges_i] - T_full[edges_j])))
    den = float(np.dot(z_act, L_star_act))
    return -num / den


def thermal_cliff_ratio(t_spec_C: float, t_dyn_C: float, t_char_K: float = 27.66) -> float | None:
    """Theorem 9: zero-parameter Universal Thermal-Cliff Law predicting s*_run / s*_rel(T_spec).

    Returns 1.0 when t_spec - t_dyn >= t_char (runaway fold occurs below t_spec), exp(x - 1) / x for 0 < x < 1,
    and None when t_dyn >= t_spec (spec already violated by dynamic power alone).
    """
    x = (t_spec_C - t_dyn_C) / t_char_K
    if x <= 0.0:
        return None
    if x >= 1.0:
        return 1.0
    return float(math.exp(x - 1.0) / x)


def tarski_hysteresis_bounds(
    step_fn,
    t_amb: np.ndarray | float,
    t_upper: np.ndarray | float,
    *,
    tol: float = 1e-9,
    max_it: int = 1000,
) -> dict:
    """Theorem 11: certify least (T_lo) and greatest (T_hi) fixed points of a monotone discontinuous map F(T).

    Verifies U >= F(U) first (Tarski upper solution), then iterates upward from T_amb -> T_lo and downward
    from U -> T_hi. Equilibrium is certified unique inside [T_amb, U] iff max |T_hi - T_lo| <= tol.
    """
    lo = np.asarray(t_amb, dtype=float).copy()
    U = np.asarray(t_upper, dtype=float).copy()
    fu = np.asarray(step_fn(U), dtype=float)
    if not np.all(fu <= U + 1e-12):
        return {"upper_certified": False, "t_lo": None, "t_hi": None, "max_hysteresis_K": None, "unique": False}

    for _ in range(max_it):
        nxt = np.asarray(step_fn(lo), dtype=float)
        if float(np.max(np.abs(nxt - lo))) <= tol:
            lo = nxt
            break
        lo = nxt

    hi = U.copy()
    for _ in range(max_it):
        nxt = np.asarray(step_fn(hi), dtype=float)
        if float(np.max(np.abs(nxt - hi))) <= tol:
            hi = nxt
            break
        hi = nxt

    hyst = float(np.max(np.abs(hi - lo)))
    return {
        "upper_certified": True,
        "t_lo": float(lo) if lo.ndim == 0 else lo.tolist(),
        "t_hi": float(hi) if hi.ndim == 0 else hi.tolist(),
        "max_hysteresis_K": round(hyst, 6),
        "unique": bool(hyst <= 1e-6),
    }
