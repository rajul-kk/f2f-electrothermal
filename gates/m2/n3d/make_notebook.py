"""Build the Kaggle kernel folder for the n3d probe (reusing dry/rs/make_notebooks.py without modifying it).

    python -B gates/m2/n3d/make_notebook.py gates/m2/n3d/runs/kernels n3d-v1-r1
"""
import argparse
import importlib.util
import json
import re
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
RUN_ID = re.compile(r"n3d-v1-r\d+")   # run_n3d.sh's own rule
G1B_KERNEL = "open3d-g1-v1-r1"        # its output holds G1b's flow_results.tgz (hash pinned in run_n3d.sh)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("parent")
    ap.add_argument("run_ids", nargs="+", metavar="RUN_ID")
    ap.add_argument("--owner", default="rajulkabir")
    args = ap.parse_args(argv)
    spec = importlib.util.spec_from_file_location("_n3d_make_notebooks", ROOT / "dry" / "rs" / "make_notebooks.py")
    mn = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mn)
    text, sha = mn.script_text(HERE / "run_n3d.sh")
    libs = [(p.name, *mn.script_text(p)) for p in mn.G1_LIBS]
    for run_id in args.run_ids:
        if not RUN_ID.fullmatch(run_id):
            raise SystemExit(f"bad run id {run_id!r}")
        k = mn.write_kernel(args.parent, args.owner, mn.g1_slug(run_id), "run_n3d.sh", text, sha, libs,
                            ["s1_build"], {"G1_RUN_ID": run_id}, notes="notebook")   # run_n3d.sh creates record/
        extra = f"{args.owner}/{G1B_KERNEL}"
        for name, key in (("kernel-metadata.json", "kernel_sources"), ("launch.json", "attached")):
            doc = json.loads((k / name).read_text(encoding="utf-8"))
            doc[key].append(extra)
            (k / name).write_text(json.dumps(doc, indent=1), encoding="utf-8")
        print(k)


if __name__ == "__main__":
    main()
