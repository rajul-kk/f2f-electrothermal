"""Supply network coupled into the certified runaway margin (cert-pdn, gates/cert/pdn_draft.md).

State per tile: temperature T (K) and cell-supply deficit d (V, VDD drop plus VSS rise). Units: V, A, W, K, ohm.
"""
import numpy as np
import scipy.sparse as sp
import scipy.sparse.linalg as spla

V_NOM, V_FLOOR = 0.70, 0.50
TCR_PER_K, T_REF_K = 0.0039, 298.15     # G4c's bulk-Cu TCR, referenced to 25 C


def transfer(n_nodes, edges, sources, nodes, tile, amp, n_tiles, chunk=16):
    """Tile transfer resistance A (n_tiles x n_tiles, ohm) of one net and its current per tile: A[k, t] is the
    current-weighted mean drop over tile k's sink nodes per ampere drawn from tile t, spread over t's sinks in
    proportion to amp. nodes, tile, amp: one entry per sink node."""
    i, j, g = edges
    L = sp.csr_matrix((np.concatenate([-g, -g, g, g]), (np.concatenate([i, j, i, j]), np.concatenate([j, i, i, j]))),
                      shape=(n_nodes, n_nodes))
    free = np.setdiff1d(np.arange(n_nodes), np.fromiter(sources, int))
    pos = np.full(n_nodes, -1)
    pos[free] = np.arange(len(free))
    if (pos[nodes] < 0).any():
        raise ValueError("a sink sits on a source node")
    per_tile = np.bincount(tile, weights=amp, minlength=n_tiles)
    w = amp / per_tile[tile]
    B = sp.csc_matrix((w, (pos[nodes], tile)), shape=(len(free), n_tiles))
    C = sp.csr_matrix((w, (tile, pos[nodes])), shape=(n_tiles, len(free)))
    lu = spla.splu(L[free][:, free].tocsc())
    A = np.zeros((n_tiles, n_tiles))
    for t0 in range(0, n_tiles, chunk):                      # chunks keep the dense right-hand side small
        A[:, t0:t0 + chunk] = C @ lu.solve(B[:, t0:t0 + chunk].toarray())
    return A, per_tile


class Coupled:
    """The coupled map on G4b's tile operator R (tiles bottom then upper) with per-tier transfer A (block diagonal)."""

    def __init__(self, R, A, dyn, leak, t_amb, kappa=0.0):
        self.R, self.A, self.dyn, self.leak, self.t_amb, self.kappa = R, A, dyn, leak, t_amb, kappa
        self.half = len(dyn) // 2

    def _w(self, T):
        hot = np.array([T[:self.half].max(), T[self.half:].max()])
        return np.repeat(1.0 + TCR_PER_K * (hot - T_REF_K), self.half)

    def current(self, T, d, d_leak):
        """Supply current per tile; leakage sees the deficit d_leak (the anti-monotone argument)."""
        g = 10.0 ** (-self.kappa * d_leak)
        return self.dyn / (V_NOM - d) + self.leak.tiles(T) * g / V_NOM

    def step(self, x, y):
        """D(x, y): the map with leakage voltage taken from y; D(x, x) is the coupled map itself."""
        T, d = x
        i = self.current(T, d, y[1])
        return self.t_amb + self.R @ (V_NOM * i), self._w(T) * (self.A @ i)


def _admissible(x, t_cap):
    T, d = x
    return bool(np.all(np.isfinite(T)) and np.all(np.isfinite(d)) and T.max() <= t_cap and d.max() <= V_NOM - V_FLOOR)


def iterate(c, y_fn, t_cap, tol=1e-10, max_it=200_000):
    """Monotone iteration x <- D(x, y_fn(x)) from (T_amb, 0): ("converged" | "runaway" | "not_converged", x)."""
    x = (np.full(len(c.dyn), float(c.t_amb)), np.zeros(len(c.dyn)))
    with np.errstate(over="ignore", invalid="ignore", divide="ignore"):
        for _ in range(max_it):
            xn = c.step(x, y_fn(x))
            if not _admissible(xn, t_cap):
                return "runaway", xn
            step = max(np.abs(xn[0] - x[0]).max(), 1e3 * np.abs(xn[1] - x[1]).max())
            x = xn
            if step < tol:
                return "converged", x
    return "not_converged", x


def _jacobian(c, x, h=1e-7):
    """Forward-difference Jacobian of D(x, y) at y = x in x plus the magnitude of its Jacobian in y, in the stacked
    (T, d) coordinates: how fast a box [x - u, x + u] grows under D."""
    n = len(c.dyn)
    z = np.concatenate(x)
    f0 = np.concatenate(c.step(x, x))
    J = np.empty((2 * n, 2 * n))
    for k in range(2 * n):
        zk = z.copy()
        e = h * max(1.0, abs(z[k])) if k < n else 1e-9
        zk[k] += e
        xk = (zk[:n], zk[n:])
        J[:, k] = (np.concatenate(c.step(xk, x)) - f0) / e + np.abs(np.concatenate(c.step(x, xk)) - f0) / e
    return J


def safe(c, t_cap):
    """Certified safe: an invariant box below T_cap and above V_floor, from the two coupled monotone chains."""
    n = len(c.dyn)
    lo = (np.full(n, float(c.t_amb)), np.zeros(n))
    hi = lo
    with np.errstate(over="ignore", invalid="ignore", divide="ignore"):
        for _ in range(200_000):
            hi_n, lo_n = c.step(hi, lo), c.step(lo, hi)
            if not _admissible(hi_n, t_cap):
                return False, hi_n
            done = max(np.abs(hi_n[0] - hi[0]).max(), np.abs(lo_n[0] - lo[0]).max()) < 1e-10
            hi, lo = hi_n, lo_n
            if done:
                break
        else:
            return False, hi
        J = _jacobian(c, hi)
        try:
            u = np.linalg.solve(np.eye(2 * n) - J, np.ones(2 * n))
        except np.linalg.LinAlgError:
            return False, hi
        if not np.all(u > 0):
            return False, hi
        for delta in (1e-6, 1e-5, 1e-4, 1e-3, 1e-2, 1e-1):
            up = np.concatenate(hi) + delta * u
            dn = np.concatenate(lo) - delta * u
            U, Lw = (up[:n], up[n:]), (dn[:n], np.maximum(dn[n:], 0.0))
            if not _admissible(U, t_cap):
                return False, hi
            fu, fl = np.concatenate(c.step(U, Lw)), np.concatenate(c.step(Lw, U))
            slack = 64 * np.finfo(float).eps * (np.abs(fu) + 1.0)
            lw = np.concatenate(Lw)
            floor = np.concatenate([np.full(n, float(c.t_amb)), np.zeros(n)])   # every state is above these
            if np.all(fu + slack <= up) and np.all((fl - slack >= lw) | (lw <= floor)):
                return True, hi
    return False, hi


def runaway(c, t_cap):
    """Certified runaway: the lower chain, with leakage at V_floor (every admissible state's lowest voltage), leaves
    the admissible box, so no admissible fixed point exists."""
    floor = np.full(len(c.dyn), V_NOM - V_FLOOR)
    st, x = iterate(c, lambda x: (x[0], floor), t_cap)
    return st == "runaway", x


def critical_scale(make, *, lo, hi, rtol, t_cap=1000.0):
    """(s_lo, s_top, s_hi) for make(s) -> Coupled, bisection in log s on the safe certificate: s_lo is certified
    safe, s_top (within rtol of s_lo) is not, s_hi the smallest probe certified runaway. s_top < s_hi where the
    runaway side is loose (leakage at V_floor)."""
    if not safe(make(lo), t_cap)[0] or not runaway(make(hi), t_cap)[0]:
        raise RuntimeError(f"bracket [{lo:g}, {hi:g}] does not contain the boundary")
    top, s_hi = hi, hi
    while top / lo - 1 > rtol:
        mid = float(np.sqrt(lo * top))
        c = make(mid)
        if safe(c, t_cap)[0]:
            lo = mid
        else:
            top = mid
            if runaway(c, t_cap)[0]:
                s_hi = mid
    return float(lo), float(top), float(s_hi)
