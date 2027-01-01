import numpy as np
import pytest

pytest.importorskip("opentsense")
from f2fet import _g4 as g4  # noqa: E402
from f2fet import kt  # noqa: E402
from f2fet import network as nw  # noqa: E402
from f2fet.test_network import _stack  # noqa: E402
from opentsense.thermal import electrothermal as et  # noqa: E402
from opentsense.thermal import runaway  # noqa: E402


def _case(tmp_path):
    net = nw.Network(_stack(tmp_path, die_patch=False))
    n_t = len(net.tiles())
    dyn = np.linspace(1e-6, 2e-6, n_t)
    curve = np.exp(0.03 * (np.array(g4.TEMPS_C) - 25.0))  # leakage x e per 33 K
    mk = lambda s: et.LeakModel(g4.TEMPS_C, np.full(n_t, 1e-7)[:, None] * curve, np.arange(n_t), n_t, s)  # noqa: E731
    return net, dyn, mk


def test_psi_is_the_integral_of_k_ratio_frozen_above_the_cap():
    cond = kt.Conduction.__new__(kt.Conduction)
    cond.a, cond.t_cap = np.array([1.3, 0.0]), 1000.0
    T = np.array([380.0, 380.0])
    t = np.linspace(300.0, 380.0, 200001)
    want = np.trapezoid((t / 300.0) ** -1.3, t)
    assert cond.psi(T)[0] == pytest.approx(want, rel=1e-9) and cond.psi(T)[1] == 80.0
    cond.a = np.array([1.0, 1.0])
    assert cond.psi(T)[0] == pytest.approx(300.0 * np.log(380.0 / 300.0), rel=1e-12)
    hot = cond.psi(np.array([1100.0, 1100.0])) - cond.psi(np.array([1000.0, 1000.0]))
    assert hot[0] == pytest.approx(100.0 * (1000.0 / 300.0) ** -1.0, rel=1e-12)


def test_fixed_k_matches_the_dense_operator_certificate(tmp_path):
    net, dyn, mk = _case(tmp_path)
    R = runaway.operator(nw.tile_operator(net))
    ref = g4._certified_bracket(R, dyn, mk, 300.0, lo=1e-2, hi=1e6, rtol=1e-3)
    got = kt.critical_scale(kt.Conduction(net, {}, 300.0, net.tiles()), dyn, mk, lo=1e-2, hi=1e6, rtol=1e-3)
    assert got["s_star"] == pytest.approx(ref["s_star"], rel=2e-3)


def test_falling_silicon_k_lowers_the_margin(tmp_path):
    net, dyn, mk = _case(tmp_path)
    tiles = net.tiles()
    fixed = kt.critical_scale(kt.Conduction(net, {}, 300.0, tiles), dyn, mk, lo=1e-2, hi=1e6, rtol=1e-3)
    var = kt.critical_scale(kt.Conduction(net, {"silicon": 1.3}, 300.0, tiles), dyn, mk, lo=1e-2, hi=1e6, rtol=1e-3)
    assert var["s_hi"] < fixed["s_lo"]
    st, T, _ = kt.classify(kt.Conduction(net, {"silicon": 1.3}, 300.0, tiles), dyn, mk(var["s_lo"]))
    assert st == "converged" and T[tiles].max() <= 1000.0


def test_sparse_and_dense_conduction_agree(tmp_path):
    """Direct sparse LU path matches dense Schur complement on k(T) critical_scale."""
    net, dyn, mk = _case(tmp_path)
    tiles = net.tiles()
    c_dense = kt.Conduction(net, {"silicon": 1.3}, 300.0, tiles, sparse=False)
    c_sparse = kt.Conduction(net, {"silicon": 1.3}, 300.0, tiles, sparse=True)
    r_d = kt.critical_scale(c_dense, dyn, mk, lo=1e-2, hi=1e6, rtol=1e-3)
    r_s = kt.critical_scale(c_sparse, dyn, mk, lo=1e-2, hi=1e6, rtol=1e-3)
    assert r_s["s_star"] == pytest.approx(r_d["s_star"], rel=2e-3)
    assert r_s["s_lo"] <= r_d["s_hi"] and r_d["s_lo"] <= r_s["s_hi"]
