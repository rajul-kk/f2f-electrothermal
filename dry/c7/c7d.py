"""C7d/C7e (dry): C7's loop at other power densities and patterns (stretched, tiled, uniform, or centred hot cluster).

    python -B c7d.py <g3_dir> <leak> <pdn> <c7c_ref> <workdir> <out_dir> CONFIG [CONFIG ...] [run_c7.py options]

CONFIG is <pattern>@<density>: pattern `stretch` (C7's: the 52.352 um map stretched onto the 1 mm die), `tile`
(the map repeated at its own size, about 19 x 19 copies, binned onto the 16 x 16 tiles), `uniform` (flat map, c=1),
or `cluster-c<C>-f<F>` (centred square hot cluster of area F% of the die, F in 5..50, contrast C in 2..20; tiles
the square's edge cuts get area-weighted power, so more than F% of tiles are above background);
density in W/mm^2, or `own` for each window's own dynamic power over its 52.352 um footprint (about 1.9-2.3 W/mm^2).
`stretch@0.5` is C7's input exactly (the control). Each config writes <out_dir>/<pattern>_<density>/c7.json.
run_c7.py and the files it imports are used unchanged; only its map conversion is swapped per config (and linear
thermal operators R are cached across configs within one invocation).
"""
import math
import re
import sys

import numpy as np

import c6
import run_c7

MAP_UM = 52.352   # G3 maps span G2's padded die (gates/g2/dry_stack.py PAD_UM)
STRETCH = run_c7.g3_dynamic_map_to_tiles   # C7's conversion: input checks, orientation, stretch
CLUSTER_RE = re.compile(r"^cluster-c(\d+(?:\.\d+)?)-f(\d+(?:\.\d+)?)$")


def overlap_matrix(n_coarse, n_fine, coarse_um, period_um):
    """M[i, j] = length (um) of coarse tile i covered by fine cell j of a map repeated every period_um."""
    cell = period_um / n_fine
    m = np.zeros((n_coarse, n_fine))
    for i in range(n_coarse):
        a, b = i * coarse_um, (i + 1) * coarse_um
        for k in range(int(a // period_um), int(b // period_um) + 1):
            for j in range(n_fine):
                lo, hi = k * period_um + j * cell, k * period_um + (j + 1) * cell
                m[i, j] += max(0.0, min(b, hi) - max(a, lo))
    return m


def parse_cluster(pattern):
    """Parse `cluster-c<C>-f<F>` (C in 2..20, F in 5..50 %) into (contrast, area_frac), or None if not a cluster."""
    if not pattern.startswith("cluster"):
        return None
    m = CLUSTER_RE.match(pattern)
    if not m:
        raise ValueError(f"bad cluster pattern {pattern!r}: want cluster-c<2..20>-f<5..50>")
    c, f_pct = float(m.group(1)), float(m.group(2))
    if not (2.0 <= c <= 20.0 and 5.0 <= f_pct <= 50.0):
        raise ValueError(f"cluster out of range in {pattern!r}: need c in 2..20, f in 5..50")
    return c, f_pct / 100.0


def cluster_weights(grid, contrast, frac):
    """(grid*grid,) row-major weights for a centred square covering fraction frac of the grid at contrast c."""
    side = grid * math.sqrt(frac)
    lo, hi = (grid - side) / 2.0, (grid + side) / 2.0
    idx = np.arange(grid, dtype=float)
    ov = np.clip(np.minimum(idx + 1.0, hi) - np.maximum(idx, lo), 0.0, 1.0)
    return (1.0 + (contrast - 1.0) * np.outer(ov, ov)).ravel()


def make_converter(pattern, density):
    """Return a replacement for run_c7.g3_dynamic_map_to_tiles at the given pattern and density."""
    cluster = parse_cluster(pattern)
    if pattern not in ("stretch", "tile", "uniform") and cluster is None:
        raise ValueError(f"bad pattern {pattern!r}")

    def convert(arrays, grid=run_c7.GRID):
        stretched = STRETCH(arrays, grid=grid)
        fine = sum(np.asarray(arrays[k], dtype=float) for k in run_c7.DYN_KEYS)
        tile_mm2 = (c6.SIZE_UM / grid / 1000.0) ** 2
        target = fine.sum() / (MAP_UM / 1000.0) ** 2 if density == "own" else float(density)
        if pattern == "stretch":
            return stretched * (target / c6.DYN_W_MM2)   # exactly C7's input at 0.5
        if pattern == "uniform":
            return np.full(grid * grid, target * tile_mm2)
        if cluster is not None:
            w = cluster_weights(grid, *cluster)
            return w / w.mean() * target * tile_mm2
        n = fine.shape[0]
        m = overlap_matrix(grid, n, c6.SIZE_UM / grid, MAP_UM)
        w = (m @ (fine / (MAP_UM / n) ** 2) @ m.T).ravel()   # rows are y, as the stretched map
        return w / w.mean() * target * tile_mm2
    return convert


def parse_config(text):
    pattern, _, density = text.partition("@")
    if not density or (pattern not in ("stretch", "tile", "uniform") and parse_cluster(pattern) is None):
        raise ValueError(f"bad config {text!r}: want stretch|tile|uniform|cluster-c<2..20>-f<5..50> @ <W/mm^2>|own")
    if density != "own" and not 0 < float(density) < float("inf"):
        raise ValueError(f"bad density in {text!r}")
    return pattern, density


def _cache_op(fn):
    """Cache linear thermal operator R by (stack.name, grid) across configs in one invocation."""
    cache = {}

    def wrapped(stack, grid, *args):
        key = (stack.name, grid)
        if key not in cache:
            cache[key] = fn(stack, grid, *args)
        return cache[key].copy()
    return wrapped


def main(argv):
    fixed, rest = argv[:6], argv[6:]
    configs = [a for a in rest if "@" in a]
    options = [a for a in rest if "@" not in a]
    if len(fixed) < 6 or not configs:
        sys.exit(__doc__)
    parsed = [parse_config(c) for c in configs]
    orig_pact, orig_ice, orig_map = c6.operator, run_c7.c7c.build_ice_operator, run_c7.g3_dynamic_map_to_tiles
    c6.operator = _cache_op(orig_pact)
    run_c7.c7c.build_ice_operator = _cache_op(orig_ice)
    try:
        for pattern, density in parsed:
            run_c7.g3_dynamic_map_to_tiles = make_converter(pattern, density)   # load_g3_windows looks it up by name
            out = f"{fixed[5]}/{pattern}_{density}"
            print(f"c7d: {pattern}@{density} -> {out}", flush=True)
            run_c7.main(["run", *fixed[:5], out, *options])
    finally:
        c6.operator, run_c7.c7c.build_ice_operator, run_c7.g3_dynamic_map_to_tiles = orig_pact, orig_ice, orig_map


if __name__ == "__main__":
    main(sys.argv[1:])
