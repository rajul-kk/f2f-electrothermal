"""RQ7 tpu mix dry: array_map.py's search on an array of Ibex and tpu cores, the frozen script unchanged.
Jobs: 14 Ibex programs (seeded draw), the 3 tpu program windows twice each, 12 gated cores; each core at its own
design's power density, so a tpu core differs from an Ibex one in its map and total, not in density alone.
Usage: python -B gates/rq7/tpu_mix.py <probe run dir> <tpu power dir> <out.json> <die side um> [workers] [n random]
       [window]   (tpu power dir: gates/rq1 tpu_program.sh's power/, one f2fet power folder per window)
"""
import sys
from pathlib import Path

import array_map as am
import gen_dry as gd
import numpy as np
import pairing_sweep as ps
from f2fet.margin import load_power_verified

TPU_SIDE_UM = 64.8  # the tpu layout's die side (gates/rq1 tpu_program.sh)
TPU_WINDOWS = ("W1", "W2", "W3")
N_IBEX, TPU_COPIES = 14, 2


def tpu_maps(power_dir):
    """Whole tpu cores (both tiers folded, as ps.core_maps), rescaled so array_map's Ibex-side scaling leaves each at
    tpu's own power density."""
    s = (ps.IBEX_SIDE_UM / TPU_SIDE_UM) ** 2
    out = {}
    for w in TPU_WINDOWS:
        dyn, an, n, info = load_power_verified(Path(power_dir, w))
        if n != am.N:
            raise ValueError(f"tpu {w}: {n} x {n} tiles, the array needs {am.N}")
        m = n * n
        out[f"tpu_{w}"] = ((dyn[:m] + dyn[m:]) * s, (an[:m] + an[m:]) * s, info["power_sha256"])
    return out


def mix_jobs(maps, _filler):
    """14 seeded Ibex programs, every tpu window TPU_COPIES times, gated cores in the rest."""
    ibex = sorted(k for k in maps if not k.startswith("tpu_"))
    busy = sorted(np.random.default_rng(gd.MIX_SEED).choice(ibex, N_IBEX, replace=False))
    busy += sorted(k for k in maps if k.startswith("tpu_")) * TPU_COPIES
    return busy + ["gated"] * (am.SLOTS - len(busy))


def main(argv):
    run, tpu_dir, out, side = argv[:4]
    workers, n_rand, window = (argv[4:] + ["6", "120", "w000"][len(argv[4:]):])[:3]
    ibex_maps = ps.core_maps
    ps.core_maps = lambda w: {**ibex_maps(w), **tpu_maps(tpu_dir)}
    am.jobs = mix_jobs
    am.main([run, out, side, workers, n_rand, "tpu6", window])  # the mix name goes in the "filler" field


if __name__ == "__main__":
    main(sys.argv[1:])
