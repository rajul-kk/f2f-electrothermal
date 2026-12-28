"""Unit test for a19 etm-pareto-gate v3 free-edge Kirchhoff dome parity."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import etm_gate_v3 as eg3


def test_free_edge_timoshenko_dome_parity():
    assert eg3.free_edge_dome_parity() < 1e-12


def test_free_edge_nonuniform_cosine_eigenmode_parity():
    """L160: test the spatially varying Neumann-Poisson term against its exact analytical cosine eigenmode."""
    import numpy as np

    nx, die_mm = 16, 20.0
    L = die_mm * 1e-3
    dx = L / nx
    W_free, coeff = eg3.build_free_edge_plate_operator(nx=nx, die_mm=die_mm)
    pts = np.linspace(dx / 2.0, L - dx / 2.0, nx)
    X, _ = np.meshgrid(pts, pts, indexing="ij")
    dT = np.cos(np.pi * X / L).ravel()
    lam1 = (2.0 - 2.0 * np.cos(np.pi / nx)) / (dx ** 2)
    w_exact = -coeff * dT / lam1
    w_got = W_free @ dT
    rel_err = float(np.max(np.abs(w_got - w_exact)) / np.max(np.abs(w_exact)))
    assert rel_err < 1e-12


def test_deep_runaway_probe_is_certified_runaway():
    """At 1.25x the fixed-k margin, the k(T) lower chain jumps far past t_cap; it must still end as runaway."""
    import numpy as np
    from f2fet import _g4 as g4
    from f2fet import kt
    from opentsense.thermal import electrothermal as et

    grids = []
    eg3.eval_exact_kt_sstar, keep = (lambda cond, dyn, an, curve, s: grids.append((dyn, an, s)) or (None, False),
                                     eg3.eval_exact_kt_sstar)
    try:
        _, curve, _ = eg3.load_leak_curve(eg3.eg.G92E)
        eg3.optimize_free_edge(3, 3, "peakT_only", eg3.eg.build_interposer_fv(), eg3.build_free_edge_plate_operator()[0],
                               None, curve)
    finally:
        eg3.eval_exact_kt_sstar = keep
    dyn, an, s_fix = grids[0]
    net = eg3._InterposerNet()
    n = len(dyn)
    leak = et.LeakModel(g4.TEMPS_C, an[:, None] * curve[None, :], np.arange(n), n, 1.25 * s_fix)
    st, T, _ = kt.classify(kt.Conduction(net, {"silicon": 1.3}, eg3.eg.T_AMB_K, net.active_tiles), dyn, leak, max_links=400)
    assert st == "runaway" and T[net.active_tiles].max() > 1000.0
