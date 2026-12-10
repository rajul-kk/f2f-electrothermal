"""C7d (dry): C7's loop at other power densities and with Ibex tiled as a many-core die instead of stretched.

    python -B c7d.py <g3_dir> <leak> <pdn> <c7c_ref> <workdir> <out_dir> CONFIG [CONFIG ...] [run_c7.py options]

CONFIG is <pattern>@<density>: pattern `stretch` (C7's: the 52.352 um map stretched onto the 1 mm die) or `tile`
(the map repeated at its own size, about 19 x 19 copies, binned onto the 16 x 16 tiles); density in W/mm^2, or `own`
for each window's own dynamic power over its 52.352 um footprint (about 1.9-2.3 W/mm^2 for G3's programs).
`stretch@0.5` is C7's input exactly (the control). Each config writes <out_dir>/<pattern>_<density>/c7.json.
run_c7.py and the files it imports are used unchanged; only its map conversion is swapped per config.
"""
import sys

import numpy as np

import c6
import run_c7

MAP_UM = 52.352   # G3 maps span G2's padded die (gates/g2/dry_stack.py PAD_UM)
STRETCH = run_c7.g3_dynamic_map_to_tiles   # C7's conversion: input checks, orientation, stretch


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


def make_converter(pattern, density):
    """Return a replacement for run_c7.g3_dynamic_map_to_tiles at the given pattern and density."""
    def convert(arrays, grid=run_c7.GRID):
        stretched = STRETCH(arrays, grid=grid)
        fine = sum(np.asarray(arrays[k], dtype=float) for k in run_c7.DYN_KEYS)
        tile_mm2 = (c6.SIZE_UM / grid / 1000.0) ** 2
        target = fine.sum() / (MAP_UM / 1000.0) ** 2 if density == "own" else float(density)
        if pattern == "stretch":
            return stretched * (target / c6.DYN_W_MM2)   # exactly C7's input at 0.5
        n = fine.shape[0]
        m = overlap_matrix(grid, n, c6.SIZE_UM / grid, MAP_UM)
        w = (m @ (fine / (MAP_UM / n) ** 2) @ m.T).ravel()   # rows are y, as the stretched map
        return w / w.mean() * target * tile_mm2
    return convert


def parse_config(text):
    pattern, _, density = text.partition("@")
    if pattern not in ("stretch", "tile") or not density:
        raise ValueError(f"bad config {text!r}: want stretch|tile @ <W/mm^2>|own")
    if density != "own" and not 0 < float(density) < float("inf"):
        raise ValueError(f"bad density in {text!r}")
    return pattern, density


def main(argv):
    fixed, rest = argv[:6], argv[6:]
    configs = [a for a in rest if "@" in a]
    options = [a for a in rest if "@" not in a]
    if len(fixed) < 6 or not configs:
        sys.exit(__doc__)
    parsed = [parse_config(c) for c in configs]
    for pattern, density in parsed:
        run_c7.g3_dynamic_map_to_tiles = make_converter(pattern, density)   # load_g3_windows looks it up by name
        out = f"{fixed[5]}/{pattern}_{density}"
        print(f"c7d: {pattern}@{density} -> {out}", flush=True)
        run_c7.main(["run", *fixed[:5], out, *options])


if __name__ == "__main__":
    main(sys.argv[1:])
