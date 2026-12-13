"""Do two layouts' critical tpu PEs coincide? Per-PE worst slack (relative to the layout's worst) from two census logs.

    python -B gates/m2/m2m/dry/pe_overlap.py CENSUS_LOG_A CENSUS_LOG_B > pe_overlap.json
"""
import json
import sys
from pathlib import Path

import cone_census as cc


def pe_gaps(log):
    """{PE: its worst endpoint's slack minus the layout's worst slack (ps)}, from the report order."""
    paths = cc.parse_paths(Path(log).read_text(encoding="utf-8"))
    gaps = {}
    for p in paths:
        if p["pe"] and p["pe"] not in gaps:
            gaps[p["pe"]] = p["slack"] - paths[0]["slack"]
    return gaps


def main():
    a, b = pe_gaps(sys.argv[1]), pe_gaps(sys.argv[2])
    bands = {}
    for band in (25, 50, 100, 150):
        sa, sb = {k for k, v in a.items() if v <= band}, {k for k, v in b.items() if v <= band}
        bands[f"{band}ps"] = {"a": len(sa), "b": len(sb), "both": len(sa & sb)}
    top = {k: sorted(d, key=d.get)[:10] for k, d in (("a", a), ("b", b))}
    print(json.dumps({"a": sys.argv[1], "b": sys.argv[2], "bands": bands, "top10": top,
                      "top10_both": len(set(top["a"]) & set(top["b"]))}, indent=1))


if __name__ == "__main__":
    main()
