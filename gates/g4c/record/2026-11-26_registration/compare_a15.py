"""A15 check for the Source refactor: every number in the rerun's files equals dry v2 (same unit, controls).
Usage: python compare_a15.py <dry_v2 dir> <rerun dir>"""
import json
import sys
from pathlib import Path

SKIP = ("wall_s", "peak_bytes", "settings_hash")


def numbers(doc, prefix=""):
    if isinstance(doc, dict):
        for k, v in doc.items():
            if k not in SKIP:
                yield from numbers(v, f"{prefix}.{k}")
    elif isinstance(doc, list):
        for i, v in enumerate(doc):
            yield from numbers(v, f"{prefix}[{i}]")
    elif not isinstance(doc, (dict, list)):
        yield prefix, doc


a, b = Path(sys.argv[1]), Path(sys.argv[2])
files = sorted(p.relative_to(b) for p in (b / "results").rglob("*.json")) + [Path("controls.json")]
bad = 0
for rel in files:
    na, nb = dict(numbers(json.loads((a / rel).read_bytes()))), dict(numbers(json.loads((b / rel).read_bytes())))
    diff = [k for k in sorted(set(na) | set(nb)) if na.get(k) != nb.get(k)]
    bad += len(diff)
    print(rel, len(nb), "leaves,", len(diff), "differ", diff[:5])
print("TOTAL DIFFERING", bad)
