"""Summarise a C7d run: per config and backside stack, the BS/FS ratio range and how many cells run away as built.

    python -B dry/c7/summarize_c7d.py dry/c7/runs/c7d_v1 > dry/c7/runs/c7d_v1/summary.md
"""
import json
import sys
from pathlib import Path


def main(run):
    run = Path(run)
    print("| Config | BS stack | max BS/FS | min | substituted / excluded | cells with s_crit < 1: FS, BS (of 192) |")
    print("|---|---|---|---|---|---|")
    for d in sorted(p for p in run.iterdir() if (p / "result.json").is_file()):
        r = json.loads((d / "result.json").read_text(encoding="utf-8"))
        cases = json.loads((d / "c7.json").read_text(encoding="utf-8"))["cases"]
        for bs, s in sorted(r["per_stack"].items()):
            def runaway(stack):
                return sum(1 for c in cases if c["stack"] == stack and c.get("s_crit_thermal") is not None
                           and c["s_crit_thermal"] < 1.0)
            print(f"| {d.name} | `{bs}` | {s['max']:.3f} | {s['min']:.3f} | "
                  f"{s['twin_substituted_cells']} / {s['excluded_cells']} | "
                  f"{runaway(s['fs_stack'])}, {runaway(bs)} |")
        print(f"| {d.name} | verdict | {r['kind']} {r['verdict']} | reproduction ok: {r['reproduction']['ok']} | | |")


if __name__ == "__main__":
    main(sys.argv[1])
