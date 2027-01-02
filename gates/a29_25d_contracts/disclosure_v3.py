"""How much of a vendor's power map the integrator can recover from the v3 contract's messages (post hoc).

Usage: python -B gates/a29_25d_contracts/disclosure_v3.py <dry|gate> <out.json>

The integrator knows R, the leakage curve, every scale and neighbour heating it sent, and the 16 zone powers returned. It
fits dynamic power and leakage per tile (512 unknowns) through the same electrothermal model the vendor solves.
"""
from __future__ import annotations

import json
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
from f2fet import _g4 as g4
from f2fet import geom
from f2fet.margin import load_leak_curve
from scipy.optimize import lsq_linear

from gates.a29_25d_contracts import contracts_gate as g29
from gates.a29_25d_contracts import contracts_v3 as v3
from gates.a29_25d_contracts import diagnose_v2 as dg

MAX_MSG, HEAT_K = 256, 20.0  # messages the real attack fits at most (`bound` uses all); the active adversary's extra heating
ERR = {"full": 1e-8, "6": 1e-6, "4": 1e-4, "3": 1e-3, "2": 1e-2}  # rms relative error of a message at that many digits
ZONE = np.kron(np.arange(16).reshape(4, 4), np.ones((4, 4), int)).ravel()
Z = (ZONE == np.arange(16)[:, None]).astype(float)
DETAIL = np.eye(256) - Z.T @ Z / 16  # removes zone means: what 16 zone sums can never show
DETAIL2 = np.kron(np.eye(2), DETAIL)


def unit(y, digits):
    """Size of the last kept digit of each value."""
    return 10.0 ** (np.floor(np.log10(y)) - digits + 1)


def round_up(y, digits):
    """y rounded up to `digits` significant digits, so a rounded message is still a safe bound."""
    return np.ceil(y / unit(y, digits) * (1 - 1e-12)) * unit(y, digits)


class Tap(v3.Pkg):
    """A package whose vendors round their zone powers up to `digits` (0: no rounding), keeping every message."""

    def upper(self, s, t, base, start=None):
        """The vendor solve; the powers it reports are scaled so each zone total is the rounded one."""
        got = super().upper(s, t, base, start)
        if got is None or len(t) != 256:
            return got
        exact = Z @ got[1]
        self.log.setdefault(int(t[0]) // 256, []).append((s, base))
        return (got[0], got[1] * (round_up(exact, self.digits) / exact)[ZONE]) if self.digits else got


class Vendor:
    """The integrator's model of one chiplet over a batch of messages."""

    def __init__(self, R, s, base, ln_curve):
        self.R, self.s, self.base = R, np.asarray(s)[:, None], np.asarray(base)
        self.t = np.array(g4.TEMPS_C) + 273.15
        self.ln, self.slope = ln_curve, np.diff(ln_curve) / np.diff(self.t)

    def curve(self, T):
        """Leakage per unit anchor at T, and its slope."""
        k = np.clip(np.searchsorted(self.t, T) - 1, 0, len(self.t) - 2)
        c = self.s * np.exp(self.ln[k] + self.slope[k] * (T - self.t[k]))
        return c, c * self.slope[k]

    def solve(self, dyn, a, T0=None):
        """(zone powers, Jacobian to (dyn, a), T) for every message; None when a message has no operating point."""
        T, eye = (self.base if T0 is None else T0).copy(), np.eye(256)
        for it in range(60):  # Newton, then plain steps where the leakage table's kinks make it cycle
            c, dc = self.curve(T)
            F = self.base + (dyn + a * c) @ self.R.T + 2 * g29.EPS_OUT - T
            if np.abs(F).max() < 1e-9:
                break
            T = T + (np.linalg.solve(eye - self.R * (a * dc)[:, None, :], F[..., None])[..., 0] if it < 40 else F)
            if not np.isfinite(T).all() or T.max() > g29.T_CAP_K or T.min() < 250:
                return None
        else:
            return None
        ZD = Z * (a * dc)[:, None, :]
        X = np.linalg.solve(np.swapaxes(eye - self.R * (a * dc)[:, None, :], 1, 2), np.swapaxes(ZD, 1, 2))
        W = Z + np.swapaxes(X, 1, 2) @ self.R
        return (dyn + a * c) @ Z.T, np.concatenate([W, W * c[:, None, :]], 2), T


def rows(J, y, err, spread):
    """Least-squares rows for messages at relative error `err`, then a prior on within-zone detail; unknowns in units of `spread`."""
    return np.vstack([(J * spread / (err * y)[..., None]).reshape(-1, 512), DETAIL2])


def bound(J, y, err, spread):
    """Share of within-zone detail (dynamic, leakage) a linearised estimate recovers. Not a limit: the real attack also
    uses that powers are >= 0, and can beat it."""
    inv = np.linalg.inv(np.linalg.qr(rows(J, y, err, spread), mode="r"))
    return [float(1 - np.sum((DETAIL @ inv[k]) ** 2) / 240) for k in (slice(0, 256), slice(256, 512))]


def attack(model, y, sigma, spread):
    """(dyn, a, misfit) by damped Gauss-Newton from zone means, tightening the assumed error from 1% to `sigma`."""
    i0, hot = int(np.argmin(model.s)), model.s[:, 0] > 0.3 * model.s.max()
    c = model.curve(model.base + (y @ Z / 16) @ model.R.T)[0] @ Z.T / 16
    d, a = y[i0][ZONE] / 16, np.maximum(np.median((y - y[i0])[hot] / c[hot], 0), 1e-9)[ZONE] / 16
    while (cur := model.solve(d, a)) is None:
        a = 0.9 * a
    x = np.r_[d, a]

    def cost(f, x, sg):
        return (((y - f) / (sg * y)) ** 2).sum() + ((DETAIL2 @ (x / spread)) ** 2).sum()

    for sg in [e for e in 10.0 ** np.arange(-2, -10, -1) if e > 1.01 * sigma] + [sigma]:
        for _ in range(15):
            f, J, T = cur
            r = np.r_[((y - f) / (sg * y)).ravel(), -DETAIL2 @ (x / spread)]
            q, up = np.linalg.qr(rows(J, y, sg, spread))
            step = spread * lsq_linear(up, q.T @ r, (-x / spread - 1e-12, np.inf), method="bvls").x  # powers stay >= 0
            old = cost(f, x, sg)
            for h in 0.5 ** np.arange(8):
                new = np.maximum(x + h * step, 0)
                nxt = model.solve(new[:256], new[256:], T)
                if nxt is not None and cost(nxt[0], new, sg) < old:
                    break
            else:
                break
            x, cur = new, nxt
            if cost(cur[0], x, sg) > old * 0.99:
                break
    return x[:256], x[256:], float(np.sqrt(np.mean(((y - cur[0]) / (sigma * y)) ** 2)))


def score(p, q):
    """Attack result against the truth; `detail` is the share of within-zone variation recovered (0: zone means)."""
    flat = q - DETAIL @ q
    return {"l2_err": float(np.linalg.norm(p - q) / np.linalg.norm(q)),
            "zone_mean_l2_err": float(np.linalg.norm(flat - q) / np.linalg.norm(q)),
            "peak_tile_found": bool(np.argmax(p) == np.argmax(q)),
            "detail": float(1 - np.sum((p - q) ** 2) / np.sum((flat - q) ** 2))}


def job(args):
    """One vendor and adversary: the linearised estimate at every precision, and one real attack at 3 digits and at full precision."""
    name, chip, kind, R, s, base, dyn, a = args
    t0, ln = time.perf_counter(), np.log(load_leak_curve(geom.G92E)[1])
    spread = np.repeat([np.linalg.norm(DETAIL @ q) / 240**0.5 for q in (dyn, a)], 256)  # told to the attacker
    if kind == "active":  # heats one tile per message, all 256 in turn, at the accepted scale
        s, base = np.full(256, s[0]), base[0] + HEAT_K * np.eye(256)
    got = Vendor(R, s, base, ln).solve(dyn, a)
    if got is None:
        raise RuntimeError(f"{chip} {kind}: a message has no operating point")
    f, J, _ = got
    row = {"package": name, "chip": chip, "adversary": kind, "messages": len(s),
           "bound": {k: bound(J, f, e, spread) for k, e in ERR.items()}, "attack": {}}
    keep = np.unique(np.linspace(0, len(s) - 1, MAX_MSG).astype(int))
    for k, digits in (("3", 3), ("full", 0)):
        y = round_up(f[keep], digits) - unit(f[keep], digits) / 2 if digits else f[keep]
        d, b, misfit = attack(Vendor(R, s[keep], base[keep], ln), y, ERR[k], spread)
        row["attack"][k] = {"messages": len(keep), "misfit": misfit, "dynamic": score(d, dyn), "leakage": score(b, a)}
    return row | {"wall_s": time.perf_counter() - t0}


def tap(pkg, mesh, n_chips):
    """(attack jobs for the first `n_chips` chiplets, kept margin per message precision) from the v3 protocol on one package."""
    grid, boxes, tiles, dyn, a = v3.load(pkg)
    R, curve = dg.fvm_R(grid, boxes, pkg[3], *mesh), load_leak_curve(geom.G92E)[1]
    hi, kept, jobs = v3.Pkg(R, tiles, dyn, a, curve).bracket()[1], {"package": pkg[0]}, []
    for digits in (0, 3, 2):
        p = Tap(R, tiles, dyn, a, curve)
        p.log, p.digits = {}, digits
        C, zone = p.coupling(4)
        s_c = v3.bisect(lambda x, p=p, C=C, z=zone: p.contract(x, C, z) is not None, 1e-3, hi, v3.RTOL)
        kept[str(digits or "full")] = s_c / hi
        if not digits:
            for v, chip in enumerate(pkg[4][:n_chips]):
                t, m = tiles[v], sorted(p.log[v], key=lambda x: abs(x[0] - s_c))
                s, base = np.array([x[0] for x in m]), np.array([x[1] for x in m])
                jobs += [(pkg[0], chip[0], kind, R[np.ix_(t, t)], s, base, dyn[t], a[t]) for kind in ("passive", "active")]
    return jobs, kept


def main(mode, out_path):
    """Tap the packages, run every attack in parallel and write the record."""
    t0, pk = time.perf_counter(), v3.packages(mode)
    # gate: W2, crc32 and idle from the first package, `default` from the ninth; W3 is close to W2 (correlation 0.99)
    pk, mesh, chips = ([pk[0]], (1, 1), [2]) if mode == "dry" else ([pk[0], pk[8]], v3.MESH, [3, 1])
    with ProcessPoolExecutor(3) as ex:
        tapped = list(ex.map(tap, pk, [mesh] * len(pk), chips))
        print(round(time.perf_counter() - t0), json.dumps([k for _, k in tapped]), flush=True)
        done = []
        for r in ex.map(job, [j for js, _ in tapped for j in js]):
            done.append(r)
            print(round(time.perf_counter() - t0), json.dumps(r), flush=True)
    out = {"post_hoc": True, "mode": mode, "mesh": mesh, "kept": [k for _, k in tapped], "rows": done,
           "wall_s": time.perf_counter() - t0, "complete": True}
    Path(out_path).parent.mkdir(parents=True, exist_ok=True)
    Path(out_path).write_text(json.dumps(out, indent=1) + "\n", encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main(*sys.argv[1:])
