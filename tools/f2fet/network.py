"""Own sparse thermal network of an OpenTSense stack in PACT's resistor layout, one material per edge."""

from __future__ import annotations

import numpy as np
import scipy.sparse as sp
import scipy.sparse.linalg as sla

from .operator import DIES, _die_window

SINK_FILM_M, SINK_FILM_K = 1e-9, 400.0  # opentsense to_pact's NoPackage film: 1 nm, resistivity 0.0025 m K/W
FILM = "_film"


class Network:
    """Nodes: one per (plane, row, col), planes away from the sink first and the sink film last (PACT's order),
    then one interface node per lateral edge joining two materials, so every edge is a single material and its
    conductance is k(material) * g (g in m)."""

    def __init__(self, stack):
        self.stack = stack
        nx, ny = stack.grid
        self.nx, self.ny = nx, ny
        cx, cy = (s * 1e-6 / n for s, n in zip(stack.size_um, stack.grid))
        planes = list(stack.sublayers())
        n_planes = len(planes) + 1
        mats = [stack.material_map(l) for l, _, _ in planes] + [np.full((ny, nx), FILM, dtype=object)]
        ths = [th * 1e-6 for _, _, th in planes] + [SINK_FILM_M]
        self.src = {l.name: p for p, (l, kind, _) in enumerate(planes) if kind == "src"}
        idx = np.arange(n_planes * nx * ny).reshape(n_planes, ny, nx)
        self.n = idx.size
        a, b, g, m = [], [], [], []

        def add(i, j, gg, mm):
            a.append(i); b.append(j); g.append(np.broadcast_to(gg, i.shape)); m.append(mm)

        def lateral(i, j, half_g, mi, mj):
            i, j, mi, mj = i.ravel(), j.ravel(), mi.ravel(), mj.ravel()
            same = mi == mj
            add(i[same], j[same], half_g / 2, mi[same])  # two half-cell resistances in series, as PACT's Rw/Re
            k = np.arange(self.n, self.n + (~same).sum())
            self.n += k.size
            add(i[~same], k, half_g, mi[~same])
            add(k, j[~same], half_g, mj[~same])

        for p, (M, th) in enumerate(zip(mats, ths)):
            lateral(idx[p, :, :-1], idx[p, :, 1:], 2 * cy * th / cx, M[:, :-1], M[:, 1:])
            lateral(idx[p, :-1, :], idx[p, 1:, :], 2 * cx * th / cy, M[:-1, :], M[1:, :])
            if p + 1 < n_planes:  # PACT's bottom_center nodes: the whole of this plane's Rz on the edge
                add(idx[p].ravel(), idx[p + 1].ravel(), cx * cy / th, M.ravel())
        self.i, self.j = np.concatenate(a), np.concatenate(b)
        self.g, self.mat = np.concatenate(g).astype(float), np.concatenate(m)
        self.g_sink = stack.htc * cx * cy  # film node to ambient, W/K
        self.sink_nodes = idx[-1].ravel()
        k = {mm: v.k for mm, v in stack.materials.items()} | {FILM: SINK_FILM_K}
        self.k0 = np.array([k[x] for x in self.mat])

    def matrix(self, G=None):
        """Sparse conductance matrix (edge Laplacian plus the sink conductance), CSC; G defaults to k0 * g."""
        G = self.k0 * self.g if G is None else G
        L = sp.coo_matrix((np.r_[-G, -G], (np.r_[self.i, self.j], np.r_[self.j, self.i])), shape=(self.n, self.n))
        d = np.bincount(self.i, G, self.n) + np.bincount(self.j, G, self.n)
        d[self.sink_nodes] += self.g_sink
        return (L + sp.diags(d)).tocsc()

    def tiles(self):
        """Flat node index of every die tile, die-major then row-major over the die window (f2fet's R order)."""
        i0, i1, j0, j1, _ = _die_window(self.stack)
        r, c = np.meshgrid(np.arange(i0, i1), np.arange(j0, j1), indexing="ij")
        return np.concatenate([((self.src[d] * self.ny + r) * self.nx + c).ravel() for d in DIES])


def tile_operator(net):
    """Dense tile R[i, j] = dT_i / dP_j (K/W) from the sparse network, for parity with f2fet's PACT R."""
    t = net.tiles()
    B = np.zeros((net.n, len(t)))
    B[t, np.arange(len(t))] = 1.0
    return factor(net.matrix()).solve(B)[t]


def factor(A):
    """Sparse LU of a network matrix; the symmetric ordering fills 2.4x less than SuperLU's COLAMD default."""
    return sla.splu(A.tocsc(), permc_spec="MMD_AT_PLUS_A")
