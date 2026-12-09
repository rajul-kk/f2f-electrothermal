"""Build Kaggle kernel folders for M2j arm A (reusing dry/rs/make_notebooks.py without modifying it).

    python -B gates/m2/m2j/make_notebook.py <kernel dir parent> <run_id...> [--owner OWNER]

Example:
    python -B gates/m2/m2j/make_notebook.py gates/m2/m2j/runs/kernels m2j-a-v1-r1
"""
import argparse
import importlib.util
import re
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
M2J_SCRIPT = HERE / "run_m2j.sh"
M2J_RUN_ID = re.compile(r"m2j-a-v1-r\d+(?:-a2)?")


def load_make_notebooks():
    spec = importlib.util.spec_from_file_location("_m2j_make_notebooks", ROOT / "dry" / "rs" / "make_notebooks.py")
    mn = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mn)
    return mn


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("parent", help="Directory under which open3d-<run_id>/ kernel folders are created")
    ap.add_argument("run_ids", nargs="+", metavar="RUN_ID", help="Run id(s), e.g. m2j-a-v1-r1")
    ap.add_argument("--owner", default="rajulkabir")
    args = ap.parse_args(argv)
    mn = load_make_notebooks()
    mn.g1_kernels(args.parent, args.owner, args.run_ids, M2J_SCRIPT, mn.M2B_LIBS, M2J_RUN_ID)


if __name__ == "__main__":
    main()
