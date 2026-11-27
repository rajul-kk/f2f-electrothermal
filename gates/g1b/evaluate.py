"""Evaluate three G1b downloads with G1's checks and CPU model and flags as diagnostics."""

import argparse
import hashlib
import importlib.util
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
G1_DIR = HERE.parent / "g1"
EVALUATOR_SHA256 = hashlib.sha256((HERE / "evaluate.py").read_bytes()).hexdigest()
RUN_ID = re.compile(r"(g1-b-v1-r[123])(?:-a(?:[2-9]|[1-9][0-9]+))?")
CPU_FIELDS = ("cpu_model", "cpu_flags")
# G1's registered evaluator; the hooks below rely on its module-level RUN_ID and replicate lookups.
G1_EVALUATOR_SHA256 = "23aad95cf885454b1e0a20b71a10d4265243b4750f5928fd1be80e0418ac1d56"


def load_g1():
    # G1 imports its sibling checker by name. Load a private instance of the evaluator so that
    # changing its run-ID rule and replicate hook cannot affect G1's registered entry point.
    spec = importlib.util.spec_from_file_location("_g1b_g1_evaluator", G1_DIR / "evaluate.py")
    g1 = importlib.util.module_from_spec(spec)
    sys.path.insert(0, str(G1_DIR))
    try:
        spec.loader.exec_module(g1)
    finally:
        sys.path.pop(0)
    return g1


def evaluate(paths):
    g1 = load_g1()
    if g1.EVALUATOR_SHA256 != G1_EVALUATOR_SHA256:
        raise RuntimeError(f"G1 evaluator changed: {g1.EVALUATOR_SHA256}")
    validate_replicate = g1.replicate

    def replicate(root):
        row = validate_replicate(root)
        observed = row["observed_environment"]
        row["reported_cpu"] = {field: observed.pop(field) for field in CPU_FIELDS}
        return row

    g1.RUN_ID = RUN_ID
    g1.replicate = replicate
    result = g1.evaluate(paths)
    result["evaluator_sha256"] = EVALUATOR_SHA256
    result["g1_evaluator_sha256"] = g1.EVALUATOR_SHA256
    result["runs_without_image_id"] = [row["run_id"] for row in result["replicates"] if row["image_id"] is None]
    if "environment_check" in result:
        result["environment_check"] += " excluding CPU model and flags"
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("replicates", nargs="*", type=Path, metavar="REPLICATE")
    args = parser.parse_args()
    print(json.dumps(evaluate(args.replicates), indent=2, default=load_g1().json_value, allow_nan=False))


if __name__ == "__main__":
    main()
