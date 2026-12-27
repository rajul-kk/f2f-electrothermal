"""rq7-ntier-map dry: array_map.py's search on the M3D stack folded into 2, 3 and 4 tiers (no bar).

The array is folded as rq9 split folds one core: the die side shrinks to 3200 um x sqrt(2 / n), so power density is
held, the lid is round(3 x 3200 um / side) die widths (9600, 10451, 9051 um; stack_meta.json) and each tier is a
4 x 4 core array (16n slots, core power scaled by area). The busy share stays the gate's 20 of 32: 10n program cores (programs repeated in name order), the rest gated.
R comes from the own network on rq9's n-tier stack (ntier.ntier, ntier.tile_operator); the 2-tier stack must equal
the a12 probe's m3d_3200 byte for byte. array_map.py runs unchanged, its 2-tier globals set per n as gen_dry.py does.
Usage: python -B gates/rq7/ntier_map.py <a12 probe run dir> <out dir> [workers] [n random] [tiers ...]
       [--window w000] [--t-amb 300]
       (stacks and operators go to <out dir>/work; one n<tiers>.json per tier count)
"""
import sys
from functools import partial
from pathlib import Path

import array_map as am
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "rq9"))
import ntier
from f2fet import _g4 as g4
from f2fet import network as nw
from f2fet.stack_power import build_m3d_stack
from opentsense.stack import model

SIDE_UM, LID_WIDTHS = 3200.0, 3
_init = am._init


def side_um(n):
    """Die side for n tiers, its tile pitch rounded to 1 nm (as rq9 split.side_um)."""
    return round(SIDE_UM * (2 / n) ** 0.5 / am.N, 3) * am.N


def jobs(maps, _filler, n):
    progs = sorted(maps)
    busy = (progs * 2)[: 10 * n]
    return busy + ["gated"] * (n * am.C * am.C - len(busy))


def rules(js, cores, n):
    """Hand mappings: the n hottest jobs stacked over each other per column, and hottest first from the bottom up."""
    by = sorted(js, key=lambda j: -(cores[j][0].sum() + cores[j][1].sum()))
    stacked = [None] * len(by)
    for k, j in enumerate(by):
        stacked[k // n + (k % n) * am.C * am.C] = j
    return {"stack_hot": stacked, "hot_bottom": by}


def assemble(order, cores):
    """array_map.assemble sized by the slot count instead of two tiers."""
    dyn, an = np.zeros(am.TILES.size), np.zeros(am.TILES.size)
    for s, j in enumerate(order):
        dyn[am.TILES[s]], an[am.TILES[s]] = cores[j]
    return dyn, an


def load_r(op_dir):
    """R.npy verified against its sidecar; the meta carries the sha as load_operator_verified's does."""
    sha = Path(op_dir, "R.npy.sha256").read_text().split()[0]
    g4.verify_file(Path(op_dir, "R.npy"), sha)
    return np.load(Path(op_dir, "R.npy")), am.N, {"R_sha256": sha}


def set_tiers(n):
    am.SLOTS = n * am.C * am.C
    am.TILES = np.array([am.slot_tiles(s) for s in range(am.SLOTS)])
    am.jobs, am.rules = partial(jobs, n=n), partial(rules, n=n)
    am.assemble, am.load_operator_verified = assemble, load_r


def init_n(n, t_amb, op_dir, curve):
    """Worker initialiser: spawned workers re-import array_map, so set its globals before its own initialiser."""
    set_tiers(n)
    am.ps.T_AMB = t_amb
    _init(op_dir, curve)


def operator(probe, work, n):
    """Build and save the n-tier own-network tile operator; returns its directory."""
    side, d = side_um(n), Path(work) / f"op_n{n}"
    lid = round(LID_WIDTHS * SIDE_UM / side)
    meta = build_m3d_stack(Path(work) / f"stack_n{n}", n=am.N, die_side_um=side, lid_widths=lid)
    if n == 2 and meta["stack_sha256"] != g4.digest_file(f"{probe}/stack_m3d_3200/stack.yaml"):
        raise SystemExit("control: the 2-tier stack differs from the a12 probe's m3d_3200")
    net = nw.Network(ntier.ntier(model.load(str(Path(work) / f"stack_n{n}" / "stack.yaml")), n))
    d.mkdir(parents=True, exist_ok=True)
    np.save(d / "R.npy", ntier.tile_operator(net, ntier.dies(n)))
    (d / "R.npy.sha256").write_text(g4.digest_file(d / "R.npy") + "\n")
    return d


def main(argv):
    opts = {}
    for k in ("--window", "--t-amb"):
        if k in argv:
            i = argv.index(k)
            opts[k], argv = argv[i + 1], argv[:i] + argv[i + 2:]
    window, t_amb = opts.get("--window", "w000"), float(opts.get("--t-amb", 300.0))
    am.ps.T_AMB = t_amb
    probe, out = argv[:2]
    workers = argv[2] if len(argv) > 2 else "6"
    n_rand = argv[3] if len(argv) > 3 else "120"
    tiers = [int(a) for a in argv[4:]] or [2, 3, 4]
    Path(out).mkdir(parents=True, exist_ok=True)
    for n in tiers:
        op_dir = operator(probe, Path(out) / "work", n)
        set_tiers(n)
        am._init = partial(init_n, n, t_amb)
        am.ps.op_dirs = lambda _run, _side, d=str(op_dir): {"m3d": d}
        am.main([probe, f"{out}/n{n}.json", str(side_um(n)), workers, n_rand, f"busy{10 * n}of{16 * n}", window])


if __name__ == "__main__":
    main(sys.argv[1:])
