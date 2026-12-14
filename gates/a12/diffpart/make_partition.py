"""a12-diffpart-flow: TritonPart's tpu partition with the MILP's fast cells on the bottom tier, rebalanced.

The fast cells (from one lp_bound round's verify.tcl) labelled 1 move to 0, the bottom tier. Then non-fast cells
labelled 0 move to 1, best cut gain first, until partition 0's area share is back at TritonPart's. Prints JSON:
moves, cells of the fast set the partition does not know (added after partitioning), cut and balance before and after.

    python -B gates/a12/diffpart/make_partition.py PARTITION_TXT NETLIST_V LEF_DIR VERIFY_TCL CENSUS_LOG OUT_TXT
"""
import hashlib
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
from o3dt import partition as P  # noqa: E402

FAST = re.compile(r"^foreach n \{(.*)\} \{ dict set fast \$n 1 \}$", re.M)
CENSUS_MASTER = re.compile(r"^\s+[-\d.]+\s+[-\d.]+ [v^] (\S+)/\w+ \((\S+)_(bottom|upper)\)$", re.M)


def fast_names(verify_tcl):
    m = FAST.search(Path(verify_tcl).read_text(encoding="utf-8"))
    if not m:
        raise ValueError(f"{verify_tcl}: no fast set")
    return {P.plain(n) for n in re.findall(r"\{([^{}]*)\}", m[1])}


def check_orientation(labels, census_text):
    """Label 0 must be the bottom tier: every census cell the partition knows sits on the tier its label says."""
    seen = {P.plain(i): tier for i, _, tier in CENSUS_MASTER.findall(census_text)}
    known = {i: t for i, t in seen.items() if i in labels}
    wrong = [i for i, t in known.items() if labels[i] != ("0" if t == "bottom" else "1")]
    if not known or wrong:
        raise ValueError(f"orientation check: {len(wrong)} of {len(known)} census cells disagree, e.g. {wrong[:3]}")
    return len(known)


def rebalance(labels, masters, nets, area, fast, ratio0):
    """Moves (instance -> '1') of non-fast label-0 cells, best cut gain first, until partition 0's share <= ratio0."""
    gain = dict.fromkeys((i for i, x in labels.items() if x == "0" and i in masters and i not in fast), 0)
    for vs in nets:
        for v in vs & gain.keys():
            others = {labels[u] if u in masters else "0" for u in vs - {v}}
            gain[v] += (others == {"1"}) - (others == {"0"})
    # shortcut: gains are computed once, not updated after each move (one FM pass without updates); enough to
    # keep the cut near TritonPart's, upgrade if the cut grows much
    total = sum(area[masters[i]] for i in masters)
    a0 = sum(area[masters[i]] for i, x in labels.items() if x == "0" and i in masters)
    moves = {}
    for i in sorted(gain, key=lambda i: (-gain[i], i)):
        if a0 / total <= ratio0:
            break
        moves[i] = "1"
        a0 -= area[masters[i]]
    return moves


def main(partition, netlist, lef_dir, verify_tcl, census, out):
    parsed, labels = P.read_partition(Path(partition).read_text(encoding="utf-8"))
    masters, nets, _ = P.read_netlist(Path(netlist).read_text(encoding="utf-8"), labels)
    area = P.lef_areas(lef_dir)
    checked = check_orientation(labels, Path(census).read_text(encoding="utf-8"))
    before = P.stats(labels, masters, nets, area)
    fast = fast_names(verify_tcl)
    down = {i: "0" for i in fast if labels.get(i) == "1" and i in masters}
    mid = labels | down
    up = rebalance(mid, masters, nets, area, fast, before["ratio0"])
    after = P.stats(mid | up, masters, nets, area)
    P.write(parsed, down | up, out)
    print(json.dumps({"out_sha256": hashlib.sha256(Path(out).read_bytes()).hexdigest(),
                      "orientation_cells_checked": checked, "fast": len(fast),
                      "fast_not_in_partition": len(fast - set(masters)), "moved_down": len(down),
                      "moved_up": len(up), "before": before, "after": after}, indent=1))


if __name__ == "__main__":
    main(*sys.argv[1:])
