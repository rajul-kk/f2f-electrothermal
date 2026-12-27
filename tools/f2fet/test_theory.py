"""Numerical verification of Theorems 2, 3, and 4 in docs/theory.md."""
import numpy as np
from opentsense.thermal import electrothermal as et
from opentsense.thermal import runaway

from f2fet import _g4 as g4
from f2fet import _g4b as dp
from f2fet import default_opentsense_root
from f2fet.margin import load_leak_curve

G92E = str(default_opentsense_root() / "gates/g92e/record/asap7/result.json")


def _solve_s_and_z(R, dyn, an, curve, t_amb=358.15):
    r_op = runaway.operator(R)
    n = len(dyn)
    mk = lambda s: et.LeakModel(g4.TEMPS_C, an[:, None] * curve[None, :], np.arange(n), n, s)
    b = g4._certified_bracket(r_op, dyn, mk, t_amb, lo=1e-4, hi=1e5, rtol=1e-5, max_it=800, t_cap=dp.T_CAP)
    o = runaway.classify(r_op, dyn, mk(b["s_lo"]), t_amb, max_it=800, T_cap=dp.T_CAP)
    _, D = et.rho(r_op, mk(b["s_lo"]), o.T)
    J = r_op * D[None, :]
    # Left-Perron z of J satisfies z^T J = rho z^T -> J^T z = rho z
    _, _, z = et.perron(J.T)
    z = np.asarray(z, dtype=float)
    w = R.T @ z
    w = np.abs(w) / float(np.sum(np.abs(w)))
    return float(b["s_star"]), w, o.T, mk(b["s_lo"]).tiles(o.T)


def test_theorem2_perron_gradient_matches_finite_diff():
    """Theorem 2: w = R^-T z predicts d(ln s*)/dP_dyn accurately on a coupled 4-node stack."""
    _, curve, _ = load_leak_curve(G92E)
    R = np.array([
        [0.050, 0.015, 0.010, 0.005],
        [0.015, 0.060, 0.012, 0.008],
        [0.010, 0.012, 0.085, 0.025],
        [0.005, 0.008, 0.025, 0.095],
    ])
    dyn = np.array([400.0, 350.0, 300.0, 250.0])
    an = np.array([3.0, 3.0, 4.0, 4.0])
    _, w, _, leak_star = _solve_s_and_z(R, dyn, an, curve)
    # Theorem 2 prediction: d(ln s*) / dP_i = -w_i / <w, s* L(T*)>
    pred = -w / float(np.dot(w, leak_star))
    eps = 1.0
    fd = np.zeros(4)
    for i in range(4):
        dp_v = np.zeros(4)
        dp_v[i] = eps
        sp_v, _, _, _ = _solve_s_and_z(R, dyn + dp_v, an, curve)
        sm_v, _, _, _ = _solve_s_and_z(R, dyn - dp_v, an, curve)
        fd[i] = (np.log(sp_v) - np.log(sm_v)) / (2.0 * eps)
    rel_err = float(np.max(np.abs(pred - fd)) / np.max(np.abs(fd)))
    assert rel_err < 0.05


def test_theorem3_two_tier_orientation_flip():
    """Theorem 3: flipping a 2-tier stack improves s* when far-tier leakage sensitivity dominates."""
    _, curve, _ = load_leak_curve(G92E)
    # Tier 0 closer to sink (R=0.05), Tier 1 farther from sink (R=0.10), coupling 0.03
    R = np.array([[0.05, 0.03], [0.03, 0.10]])
    # Low-leakage tier B on top -> tier A (hot logic) near sink is better
    s_a_near, _, _, _ = _solve_s_and_z(R, np.array([400.0, 100.0]), np.array([4.0, 1.0]), curve)
    s_b_near, _, _, _ = _solve_s_and_z(R, np.array([100.0, 400.0]), np.array([1.0, 4.0]), curve)
    assert s_a_near > s_b_near
    # High-leakage tier B (10x leaky) -> putting leaky tier B near sink flips the winner!
    s_a_near_leaky, _, _, _ = _solve_s_and_z(R, np.array([400.0, 100.0]), np.array([4.0, 40.0]), curve)
    s_b_near_leaky, _, _, _ = _solve_s_and_z(R, np.array([100.0, 400.0]), np.array([40.0, 4.0]), curve)
    assert s_b_near_leaky > s_a_near_leaky


def test_theorem4_exact_implicit_spectral_adjoint():
    """Theorem 4: d(rho)/dx = (z^T (dJ/dx) v) / (z^T v) matches central finite differences to < 1e-8."""
    R = np.array([[1.2, 0.3, 0.1], [0.3, 1.1, 0.25], [0.1, 0.25, 1.4]])
    x = np.array([0.8, 1.3, 0.9])

    def J_of(xv):
        return R * np.exp(0.5 * xv)[None, :]

    def rho_of(xv):
        return float(np.max(np.real(np.linalg.eigvals(J_of(xv)))))

    J = J_of(x)
    evals, evecs = np.linalg.eig(J)
    idx = int(np.argmax(np.real(evals)))
    v = np.real(evecs[:, idx])
    evals_l, evecs_l = np.linalg.eig(J.T)
    z = np.real(evecs_l[:, int(np.argmax(np.real(evals_l)))])
    # Exact Theorem 4 adjoint
    grad_adj = np.zeros(3)
    zv = float(np.dot(z, v))
    for k in range(3):
        dJ = np.zeros_like(J)
        dJ[:, k] = R[:, k] * (0.5 * np.exp(0.5 * x[k]))
        grad_adj[k] = float(z @ dJ @ v) / zv
    # Central finite differences
    eps = 1e-6
    grad_fd = np.zeros(3)
    for k in range(3):
        e = np.zeros(3)
        e[k] = eps
        grad_fd[k] = (rho_of(x + e) - rho_of(x - e)) / (2.0 * eps)
    assert np.max(np.abs(grad_adj - grad_fd)) / np.max(np.abs(grad_fd)) < 1e-8
