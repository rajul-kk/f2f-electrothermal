"""Build the Kaggle kernel folder for M2n Dry Run (reusing dry/rs/make_notebooks.py without modifying it).

    python -B gates/m2/m2n/dry/make_notebook.py gates/m2/m2n/dry/runs/kernels m2n-dry-v1-r1
"""
import argparse
import importlib.util
import re
from pathlib import Path

HERE = Path(__file__).resolve().parent
PROBE2 = HERE.parent / "probe2"
ROOT = HERE.parents[3]
SCRIPT = HERE / "run_dry.sh"
RUN_ID = re.compile(r"m2n-dry-v1-r\d+")   # run_dry.sh's own rule


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("parent", help="Directory under which the open3d-<run_id>/ kernel folder is created")
    ap.add_argument("run_ids", nargs="+", metavar="RUN_ID")
    ap.add_argument("--owner", default="rajulkabir")
    args = ap.parse_args(argv)
    spec = importlib.util.spec_from_file_location("_m2n_make_notebooks", ROOT / "dry" / "rs" / "make_notebooks.py")
    mn = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mn)
    libs = mn.M2B_LIBS + (PROBE2 / "probe_lib.sh", PROBE2 / "drt_watchdog.py", HERE / "dry_control.py")
    mn.g1_kernels(args.parent, args.owner, args.run_ids, SCRIPT, libs, RUN_ID)


if __name__ == "__main__":
    main()
