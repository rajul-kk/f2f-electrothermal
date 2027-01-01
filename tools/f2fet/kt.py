"""Certified runaway margin on the sparse network with temperature-dependent conductivity k(T) = k0 (T / 300)^-a.

Each edge carries one material, so its flux is G0 (psi(Ti) - psi(Tj)) with psi the Kirchhoff transform of k / k0.
The conduction map N(T) (net outflow per node) is then an M-function: inverse-isotone, so with leakage increasing
in T both proofs rest on evaluating N on the full network, never on trusting a solve:
- safe side: an upper solution U <= T_cap, N(U) >= dyn + leak(U), means an operating point exists below U;
- runaway side: lower solutions L_0 = T_amb, N(L_{k+1}) <= dyn + leak(L_k) bound every operating point from below;
  once L passes T_cap there is none at or below it.
Both checks carry a rounding bound. Above t_cap k is frozen at k(t_cap): operating points at or below t_cap (every
node, by the maximum principle, once every tile is) see the same N, so the proofs still hold for the real model.
Solves are Newton steps on the k(T) nodes alone, the linear rest of the network condensed out (Schur complement).
Method and sources: gates/cert/README.md.
"""

from __future__ import annotations

import math

import numpy as np
import scipy.linalg as la
import scipy.sparse as sp
from opentsense.thermal.electrothermal import segment

from .network import factor

T_REF = 300.0
EPS64 = 64 * np.finfo(float).eps
SPARSE_K_THRESHOLD = 512


class Conduction:
    """N(T) for a network with per-material exponents `k_T_exp` (absent: fixed k), sink to `t_amb`, sources on `tiles`."""

    def __init__(self, net, k_T_exp, t_amb, tiles, t_cap=1000.0, like=None, sparse=None):
        """`like`: a Conduction on the same network, tiles and k(T) edge set, whose condensation is reused.
        `sparse`: True uses direct sparse LU on the full Jacobian (fast for large K); None auto-selects on K > 512."""
        self.net, self.t_amb, self.t_cap, self.tiles = net, float(t_amb), float(t_cap), np.asarray(tiles)
        self.a = np.array([float(k_T_exp.get(m, 0.0)) for m in net.mat])
        if (self.a < 0).any():
            raise ValueError("k_T_exp must be >= 0 (k non-increasing in T keeps psi increasing)")
        self.G0 = net.k0 * net.g
        nl = self.a > 0
        self.ni, self.nj, self.nG, self.na = net.i[nl], net.j[nl], self.G0[nl], self.a[nl]
        self._lu = None
        if like is not None:
            if like.net is not net or not np.array_equal(like.a > 0, nl) or not np.array_equal(like.tiles, self.tiles):
                raise ValueError("`like` must share the network, the tiles and the k(T) edge set")
            self.sparse = like.sparse
            if self.sparse:
                self.lin_A = like.lin_A
                return
            self.K, self.E, self.li, self.lj = like.K, like.E, like.li, like.lj
            self.A_KE, self.A_EK, self.lu_E, self.C = like.A_KE, like.A_EK, like.lu_E, like.C
            return
        K = np.unique(np.r_[self.ni, self.nj, self.tiles])
        self.sparse = (len(K) > SPARSE_K_THRESHOLD) if sparse is None else bool(sparse)
        A = net.matrix(np.where(nl, 0.0, self.G0)).tocsc()
        if self.sparse:
            self.lin_A = A
            return
        E = np.setdiff1d(np.arange(net.n), K)
        loc = np.full(net.n, -1)
        loc[K] = np.arange(len(K))
        self.K, self.E, self.li, self.lj = K, E, loc[self.ni], loc[self.nj]
        A_csr = A.tocsr()
        self.A_KE, A_EK = A_csr[K][:, E].tocsc(), A_csr[E][:, K].tocsc()
        self.lu_E = factor(A_csr[E][:, E])
        C = A_csr[K][:, K].toarray()
        cols = np.flatnonzero(np.diff(A_EK.indptr))  # only k(T) nodes that touch the linear part get a Schur term
        for s in range(0, len(cols), 256):
            c = cols[s:s + 256]
            C[:, c] -= self.A_KE @ self.lu_E.solve(A_EK[:, c].toarray())
        self.A_EK, self.C = A_EK, C

    def k_ratio(self, T, a):
        """k(T) / k0 for exponents a, frozen above t_cap."""
        return (np.minimum(T, self.t_cap) / T_REF) ** -a

    def psi(self, T, a=None):
        """Kirchhoff potential per edge end, in K: integral of k / k0 from T_REF to T, k frozen above t_cap."""
        a = self.a if a is None else a
        Tc = np.minimum(T, self.t_cap)
        lx = np.log1p((Tc - T_REF) / T_REF)  # log1p/expm1: psi's relative error stays a few ulp near T_REF
        one = a == 1.0
        b = np.where(one, 1.0, 1.0 - a)
        out = np.where(a == 0, Tc - T_REF, T_REF / b * np.expm1(b * lx))
        out = np.where(one, T_REF * lx, out)
        return out + self.k_ratio(Tc, a) * (T - Tc)

    def outflow(self, T):
        """(N(T), bound on its rounding error), W per node, on the full network."""
        net = self.net
        pi, pj = self.G0 * self.psi(T[net.i]), self.G0 * self.psi(T[net.j])
        q = pi - pj
        N = np.bincount(net.i, q, net.n) - np.bincount(net.j, q, net.n)
        s = np.abs(pi) + np.abs(pj)
        err = np.bincount(net.i, s, net.n) + np.bincount(net.j, s, net.n)
        sink = net.g_sink * (T[net.sink_nodes] - self.t_amb)
        N[net.sink_nodes] += sink
        err[net.sink_nodes] += np.abs(sink)
        return N, EPS64 * err

    def _jacobian(self, T, dP):
        """dN/dT - dP/dT: direct sparse LU when self.sparse, else dense Schur complement on k(T) nodes."""
        gi, gj = self.nG * self.k_ratio(T[self.ni], self.na), self.nG * self.k_ratio(T[self.nj], self.na)
        if self.sparse:
            rows = np.r_[self.ni, self.nj, self.ni, self.nj]
            cols = np.r_[self.ni, self.nj, self.nj, self.ni]
            vals = np.r_[gi, gj, -gj, -gi]
            J = self.lin_A + sp.coo_matrix((vals, (rows, cols)), shape=(self.net.n, self.net.n)).tocsc()
            if dP is not None:
                J = J - sp.diags(np.bincount(self.tiles, dP, self.net.n), format="csc")
            return factor(J)
        J = self.C.copy()
        np.add.at(J, (self.li, self.li), gi)
        np.add.at(J, (self.li, self.lj), -gj)
        np.add.at(J, (self.lj, self.li), -gi)
        np.add.at(J, (self.lj, self.lj), gj)
        if dP is not None:
            J[np.searchsorted(self.K, self.tiles), np.searchsorted(self.K, self.tiles)] -= dP
        return la.lu_factor(J)

    def newton(self, F, T0, tol, dP=None, max_it=60):
        """Newton on F(T) = source(T) - N(T) from T0 to |F| <= tol per node; (T, converged)."""
        T, last = T0.copy(), np.inf
        for _ in range(max_it):
            r = F(T)
            now = float(np.abs(r).max())
            if not np.isfinite(now):
                return T, False
            if now <= tol:
                return T, True
            if self._lu is None or now > 0.25 * last:  # reuse the factor while it still contracts
                self._lu = self._jacobian(T, None if dP is None else dP(T))
            last = now
            if self.sparse:
                T = T + self._lu.solve(r)
            else:
                rK = r[self.K] - self.A_KE @ self.lu_E.solve(r[self.E])
                dK = la.lu_solve(self._lu, rK)
                T = T.copy()
                T[self.K] += dK
                T[self.E] += self.lu_E.solve(r[self.E] - self.A_EK @ dK)
        return T, False


def _source(cond, dyn, leak, T):
    """dyn + leak(T) on the tile nodes, and its rounding bound (log-linear leakage: the log's error grows with the
    table logs and the extrapolation weight w)."""
    Tc = T[cond.tiles][leak.tile] - 273.15
    k, w = segment(leak.t, Tc)
    r = np.arange(len(leak.ln))
    a, c = np.abs(leak.ln[r, k]), np.abs(leak.ln[r, k + 1])
    inst = leak.inst(Tc)
    dy = EPS64 * (1 + np.abs(1 - w) * a + np.abs(w) * (a + c))
    P = dyn + np.bincount(leak.tile, inst, minlength=leak.n)
    b = np.zeros(cond.net.n)
    b[cond.tiles] = P
    e = np.zeros(cond.net.n)
    e[cond.tiles] = EPS64 * np.abs(P) + np.bincount(leak.tile, inst * np.expm1(dy), minlength=leak.n)
    return b, e


def _upper(cond, dyn, leak, T0, eta_rel, h=1e-3):
    """An upper solution near the lowest operating point, checked; None when the check fails."""
    n = cond.net.n
    eta = eta_rel * max(float(_source(cond, dyn, leak, T0)[0].sum()), 1e-30) / n

    def F(T):
        return _source(cond, dyn, leak, T)[0] + eta - cond.outflow(T)[0]

    def dP(T):
        Tt = T[cond.tiles]
        return (leak.tiles(Tt + h) - leak.tiles(Tt - h)) / (2 * h)

    cond._lu = None
    U, ok = cond.newton(F, T0, eta / 4, dP)
    if not ok or U[cond.tiles].max() > cond.t_cap or U.min() < cond.t_amb:
        return None
    b, e = _source(cond, dyn, leak, U)
    N, err = cond.outflow(U)
    return U if np.isfinite(b).all() and np.all(N - err >= b + e) else None


def classify(cond, dyn, leak, *, tol_K=1e-9, max_links=5000, eta_rel=1e-5):
    """'converged' (upper solution certified), 'runaway' (lower chain past t_cap certified) or 'not_converged'."""
    n, tiles = cond.net.n, cond.tiles
    L = np.full(n, cond.t_amb)
    with np.errstate(over="ignore", invalid="ignore"):
        U = _upper(cond, dyn, leak, L, eta_rel)
        if U is not None:
            return "converged", U, 0
        cond._lu = None
        for it in range(1, max_links + 1):
            b, e = _source(cond, dyn, leak, L)
            if not np.isfinite(b).all():
                return "not_converged", L, it
            eta = eta_rel * max(float(b.sum()), 1e-30) / n
            target = b - eta
            Ln, ok = cond.newton(lambda T, t=target: t - cond.outflow(T)[0], L, eta / 4)
            # Deep in runaway the target can lie far past t_cap, where Newton from L overshoots to non-physical T. Any
            # lower target still gives a lower solution, so step part of the way from N(L) instead.
            N_L, w = cond.outflow(L)[0], 1.0
            while not ok and w > 1e-3:
                w /= 4
                cond._lu = None
                Ln, ok = cond.newton(lambda T, t=N_L + w * (target - N_L): t - cond.outflow(T)[0], L, eta / 4)
            N, err = cond.outflow(Ln)
            if not (ok and np.all(N + err <= b - e)):  # the link is not a proven lower bound
                return "not_converged", Ln, it
            step = float(np.abs(Ln - L).max())
            L = Ln
            if L[tiles].max() > cond.t_cap:
                return "runaway", L, it
            if step < tol_K:
                U = _upper(cond, dyn, leak, L, eta_rel)
                return ("converged" if U is not None else "not_converged"), (L if U is None else U), it
    return "not_converged", L, max_links


def critical_scale(cond, dyn, make_leak, *, lo, hi, rtol, **kw):
    """Certified bracket (s_lo safe, s_hi runaway) on the leakage scale, bisection in log s."""
    def status(s):
        st = classify(cond, dyn, make_leak(s), **kw)[0]
        if st == "not_converged":
            raise RuntimeError(f"scale {s:.6g}: neither certificate holds")
        return st
    if status(lo) != "converged" or status(hi) != "runaway":
        raise RuntimeError(f"bracket [{lo:g}, {hi:g}] does not contain the boundary")
    probes = 2
    while hi / lo - 1 > rtol:
        mid = math.sqrt(lo * hi)
        if status(mid) == "converged":
            lo = mid
        else:
            hi = mid
        probes += 1
    return {"s_lo": lo, "s_hi": hi, "s_star": math.sqrt(lo * hi), "probes": probes, "bracket_rel_width": hi / lo - 1}
