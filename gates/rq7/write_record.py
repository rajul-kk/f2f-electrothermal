"""Write an RQ7 record (summary.json with analysis and hashes, pairs.csv) from a sweep JSON.
Usage: python -B gates/rq7/write_record.py <sweep.json> <record dir>
"""
import csv
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import analyse  # noqa: E402

src, out = sys.argv[1], sys.argv[2]
d = json.load(open(src, encoding="utf-8"))
summ = {k: d[k] for k in ("t_amb_K", "rtol", "window", "leak_curve_sha256", "operator_sha256", "maps_sha256", "summary")}
summ["analysis"] = analyse.analyse(d["pairs"])
with open(f"{out}/summary.json", "w", encoding="utf-8", newline="\n") as f:
    json.dump(summ, f, indent=1)
    f.write("\n")
cols = ["stack", "orient", "bottom", "upper", "total_W", "column_max_W", "overlap_W2", "s_star", "certified"]
with open(f"{out}/pairs.csv", "w", encoding="utf-8", newline="\n") as f:
    w = csv.writer(f, lineterminator="\n")
    w.writerow(cols)
    for r in d["pairs"]:
        w.writerow([r[c] if not isinstance(r[c], float) else f"{r[c]:.6g}" for c in cols])
