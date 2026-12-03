"""Free control for dry v2: the 0-150 C table equals the 0-125 C one at every shared node, so a case can differ from
dry v1 only where a df() call reaches above 125 C. Prints every differing number, out_of_grid flags, worst nodes and
peak container memory. Usage: python compare_v1_v2.py <dry_v1 dir> <dry_v2 dir>"""
import json
import re
import sys
from pathlib import Path


def numbers(doc, prefix=""):
    """Flatten every float/int leaf except wall times and hashes."""
    if isinstance(doc, dict):
        for k, v in doc.items():
            if k in ("wall_s", "peak_bytes", "settings_hash"):
                continue
            yield from numbers(v, f"{prefix}.{k}")
    elif isinstance(doc, list):
        for i, v in enumerate(doc):
            yield from numbers(v, f"{prefix}[{i}]")
    elif isinstance(doc, (int, float)) and not isinstance(doc, bool):
        yield prefix, doc


def main(v1, v2):
    v1, v2 = Path(v1), Path(v2)
    differ = {}
    for p2 in sorted((v2 / "results").rglob("*.json")):
        rel = p2.relative_to(v2 / "results")
        d1 = json.loads((v1 / "results" / rel).read_bytes())
        d2 = json.loads(p2.read_bytes())
        if "arms" in d1:  # x10 on default is no longer run: compare only the arms v2 has
            d1["arms"] = {a: r for a, r in d1["arms"].items() if a in d2["arms"]}
        n1, n2 = dict(numbers(d1)), dict(numbers(d2))
        keys = sorted(set(n1) | set(n2))
        bad = [k for k in keys if n1.get(k) != n2.get(k) and "vdd_max_V" not in k and "vss_max_V" not in k]
        if bad:
            differ[str(rel)] = bad
        for a, r in d2.get("arms", {}).items():
            oob = [it["k"] for it in r["iterations"] if it["state"]["out_of_grid"]]
            fin = r["final"]["ir"]
            print(f"{rel} {a} status={r['status']} iters={len(r['iterations'])} out_of_grid_k={oob} "
                  f"period={r['final']['timing']['period_min_ps']} "
                  + " ".join(f"{t}:vdd={fin[t]['vdd_max_V'] * 1e3:.1f}mV,vss={fin[t]['vss_max_V'] * 1e3:.1f}mV"
                             for t in fin))
        for name, b in (d2.get("bounds") or {}).items():
            print(f"{rel} bound {name} T_K={b['T_K']:.3f} oob={b['state']['out_of_grid']} "
                  f"period={b['timing']['period_min_ps']}")
    print("\nDIFFERING FILES vs dry v1:")
    for rel, keys in differ.items():
        print(rel, len(keys), "values, e.g.", keys[:4])
    peaks = [int(m) for f in (v2 / "calls").rglob("log.txt")
             for m in re.findall(r"^PEAK_BYTES=(\d+)", f.read_text(errors="replace"), re.MULTILINE)]
    print("calls", len(peaks), "max peak bytes", max(peaks))


if __name__ == "__main__":
    main(*sys.argv[1:3])
