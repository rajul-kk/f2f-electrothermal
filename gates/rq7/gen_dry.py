"""RQ7 generalisation dry: array_map.py's search with another job mix, ambient or stack, the frozen script unchanged.
Mixes: 'base' (20 programs + 12 gated, as the gate), 'busy32' (20 programs + 12 seeded repeats, no idle core),
'half16' (16 seeded programs + 16 gated).
Usage: python -B gates/rq7/gen_dry.py <probe run dir> <out.json> <die side um> <mix> <t_amb K> [workers] [n random]
       [window] [stack=op_dir ...]   (no stack args: the probe's f2f and m3d_f0 operators)
"""
import sys
from functools import partial

import array_map as am
import numpy as np
import pairing_sweep as ps

MIX_SEED = 11
_init = am._init


def mix_jobs(maps, mix):
    """Job list for a mix; seeded so the dry and the gate draw the same programs."""
    progs, rng = sorted(maps), np.random.default_rng(MIX_SEED)
    if mix == "base":
        return progs + ["gated"] * (am.SLOTS - len(progs))
    if mix == "busy32":
        return progs + sorted(rng.choice(progs, am.SLOTS - len(progs), replace=False))
    if mix == "half16":
        return sorted(rng.choice(progs, am.SLOTS // 2, replace=False)) + ["gated"] * (am.SLOTS // 2)
    raise SystemExit(f"unknown mix {mix}")


def init_at(t_amb, op_dir, curve):
    """Worker initialiser: set the ambient before array_map's own initialiser (spawned workers re-import ps)."""
    ps.T_AMB = t_amb
    _init(op_dir, curve)


def main(argv):
    run, out, side, mix, t_amb = argv[:5]
    rest = [a for a in argv[5:] if "=" not in a]
    stacks = dict(a.split("=", 1) for a in argv[5:] if "=" in a)
    ps.T_AMB = float(t_amb)
    am.jobs = mix_jobs
    am._init = partial(init_at, float(t_amb))
    if stacks:
        ps.op_dirs = lambda _run, _side: stacks
    workers = rest[0] if rest else "6"
    n_rand = rest[1] if len(rest) > 1 else "120"
    window = rest[2] if len(rest) > 2 else "w000"
    am.main([run, out, side, workers, n_rand, mix, window])  # the mix goes in the "filler" field


if __name__ == "__main__":
    main(sys.argv[1:])
