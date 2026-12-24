"""Build private CPU kernel folders for the m3d partition flow runs without submitting them.
Usage: python -B gates/m3d_part/make_notebook.py <parent dir> <candidates dir> m3d-part-v1-r<n> ...
"""

import argparse
import importlib.util
import re
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
M2N = ROOT / "gates/m2/m2n"
RUN_ID = re.compile(r"m3d-part-v1-r[0-9]+")
ARMS = ("k0.25", "k0.1", "k0.05")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("parent", type=Path)
    parser.add_argument("cands", type=Path)
    parser.add_argument("run_ids", nargs="+", metavar="RUN_ID")
    parser.add_argument("--owner", default="rajulkabir")
    args = parser.parse_args(argv)
    spec = importlib.util.spec_from_file_location("rs_make_notebooks", ROOT / "dry/rs/make_notebooks.py")
    notebooks = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(notebooks)
    sidecars = notebooks.M2B_LIBS + (
        ROOT / "gates/m2/miv/m3d_view.py",
        M2N / "probe2/probe_lib.sh",
        M2N / "dry/dry_control.py",
        M2N / "probe2/drt_watchdog.py",
    ) + tuple(args.cands / f"partition_{a}.txt" for a in ARMS)
    notebooks.g1_kernels(args.parent, args.owner, args.run_ids, HERE / "run_part.sh", sidecars, RUN_ID)


if __name__ == "__main__":
    main()
