"""Build the Kaggle kernel folder for M2n Probe 2 (reusing dry/rs/make_notebooks.py without modifying it).

    python -B gates/m2/m2n/probe2/make_notebook.py gates/m2/m2n/probe2/runs/kernels m2n-probe2-v1-r1
"""
import argparse
import importlib.util
import re
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
SCRIPT = HERE / "run_probe2.sh"
RUN_ID = re.compile(r"m2n-probe2-v1-r\d+")   # run_probe2.sh's own rule


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("parent", help="Directory under which the open3d-<run_id>/ kernel folder is created")
    ap.add_argument("run_ids", nargs="+", metavar="RUN_ID")
    ap.add_argument("--owner", default="rajulkabir")
    args = ap.parse_args(argv)
    spec = importlib.util.spec_from_file_location("_m2n_make_notebooks", ROOT / "dry" / "rs" / "make_notebooks.py")
    mn = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mn)
    libs = mn.G1_LIBS + (HERE / "probe_lib.sh", HERE / "drt_watchdog.py")
    mn.g1_kernels(args.parent, args.owner, args.run_ids, SCRIPT, libs, RUN_ID)


if __name__ == "__main__":
    main()
