"""Print the numbers the G4c README cites, from a run directory and its verdict.json.
Usage: python summarize_verdict.py <run dir>"""
import json
import sys
from pathlib import Path

d = Path(sys.argv[1])
v = json.loads((d / "verdict.json").read_bytes())
print("verdict", v["verdict"], v["bars"], "delay_sign", v["delay_sign"])
print("evaluator", v["evaluator_sha256"][:8], "registration", v["registration_sha256"][:8])
print("gated arms", len(v["gated_arms"]), "x10 reported only", v["x10_reported_only"])
w = v["x10_worst_node_V"]
print("x10 worst node V max", max(w.values()), "min", min(w.values()), "argmax", max(w, key=w.get))
print("B1 all", all(v["B1"].values()), "arms", len(v["B1"]))
its = []
for u in sorted({k.split("|")[0] for k in v["B1"]}):
    for amb in ("nominal", "hot"):
        doc = json.loads((d / "results" / u / f"{amb}.json").read_bytes())
        for a, r in doc["arms"].items():
            its.append((len(r["iterations"]), r["status"]))
print("loops", len(its), "statuses", sorted({s for _, s in its}), "iterations", min(i for i, _ in its),
      max(i for i, _ in its))
b2 = v["B2"]
print("B2 ok", sum(r["ok"] for r in b2.values()), "of", len(b2))
g = [r["gap_ps"] for r in v["B3"].values()]
fg = [r["final_gap_ps"] for r in v["B3"].values()]
hb = sorted({r["hot_bound"] for r in v["B3"].values()})
print("B3 gap ps", round(min(g), 3), round(max(g), 3), "final gap ps", round(min(fg), 3), round(max(fg), 3),
      "hot bounds", hb, "n", len(g))
c5 = [t for c in v["C5"].values() if c for t in c.values()]
print("C5 max dev", max(t["max_rel_dev"] for t in c5), "min other", min(t["other_bound_rel"] for t in c5))
print("reported", json.dumps(v["reported"]))
per, peaks, dt = {}, [], []
for k, r in b2.items():
    u, a = k.split("|")
    for pt in ("single_pass", "final"):
        per.setdefault((a, pt), []).append(r[pt]["period_min_ps"])
    for amb in ("nominal", "hot"):
        arm = json.loads((d / "results" / u / f"{amb}.json").read_bytes())["arms"][a]
        peaks += [max(it["T"]["bot_peak_K"], it["T"]["up_peak_K"]) for it in arm["iterations"]]
        dt.append(arm["single_pass"]["T"]["bot_mean_K"] - arm["single_pass"]["T"]["up_mean_K"])
for (a, pt), ps in sorted(per.items()):
    print("period_min ps", a, pt, *(f"{n} {min(p[i] for p in ps)}-{max(p[i] for p in ps)}"
                                    for i, n in enumerate(("base", "nominal", "hot"))))
print("tier peak K", round(min(peaks), 2), round(max(peaks), 2),
      "bot-up mean K single pass", round(min(dt), 2), round(max(dt), 2))
