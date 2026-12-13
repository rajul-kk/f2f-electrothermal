"""Build private CPU kernel folders for D1 without submitting them."""

import argparse
import importlib.util
import re
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
M2N = HERE.parents[1] / "m2n"
RUN_ID = re.compile(r"miv-d1-v1-r[0-9]+")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("parent", type=Path)
    parser.add_argument("run_ids", nargs="+", metavar="RUN_ID")
    parser.add_argument("--owner", default="rajulkabir")
    args = parser.parse_args(argv)
    spec = importlib.util.spec_from_file_location("rs_make_notebooks", ROOT / "dry/rs/make_notebooks.py")
    notebooks = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(notebooks)
    sidecars = notebooks.M2B_LIBS + (
        HERE.parent / "m3d_view.py",
        M2N / "probe2/probe_lib.sh",
        M2N / "dry/dry_control.py",
        M2N / "probe2/drt_watchdog.py",
    )
    notebooks.g1_kernels(args.parent, args.owner, args.run_ids, HERE / "run_d1.sh", sidecars, RUN_ID)


if __name__ == "__main__":
    main()
