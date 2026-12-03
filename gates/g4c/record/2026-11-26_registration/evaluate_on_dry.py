"""Sanity check: the evaluator's controls, validity and bars (score) on dry v2's 9 v3-tt units. Explore only: the
unit lists are swapped for the dry ones; pins and completeness (load_run) are not exercised here.
Usage: python evaluate_on_dry.py <dry dir>"""
import importlib.util
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("g4c_evaluate", HERE / "evaluate.py")
ev = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ev)

d = Path(sys.argv[1])
ev.UNITS = ("default", *(f"{p}/w{i:03d}" for p in ("crc32", "idle") for i in range(4)))
ev.GATED_UNITS = tuple(u for u in ev.UNITS if u not in ev.REPORTED_UNITS)
cases = {(u, n): json.loads((d / "results" / u / f"{n}.json").read_bytes())
         for u in ev.UNITS for n in ("base", *ev.AMBIENTS)}
controls = json.loads((d / "controls.json").read_bytes())
sign = ev.delay_sign(ev.DERATE_TV, "3d3ac25a4528d2c72b43fb977e95f04ce6b2ba80aba303f3a63d0ce728f9b4e0")
try:
    body = ev.score(cases, controls, sign)
except ev.Invalid as exc:
    print("INCONCLUSIVE", exc)
    sys.exit(0)
print("verdict", body["verdict"], body["bars"], "sign", sign)
print("x10 reported only", body["x10_reported_only"], "max x10 worst node V", max(body["x10_worst_node_V"].values()))
g = [r["gap_ps"] for r in body["B3"].values()]
fg = [r["final_gap_ps"] for r in body["B3"].values()]
print("B3 gap ps", min(g), max(g), "final gap ps", min(fg), max(fg))
print("C5 max dev", max(t["max_rel_dev"] for c in body["C5"].values() for t in c.values()),
      "min other", min(t["other_bound_rel"] for c in body["C5"].values() for t in c.values()))
print("B2 failing", [k for k, r in body["B2"].items() if not r["ok"]])
print("reported", json.dumps(body["reported"]))
