"""M2e: G1b's TritonPart partition with a move set relabelled, and its partition-time cut and area balance.

    python -B gates/m2/m2e/make_partition.py PARTITION_TXT NETLIST_V LEF_DIR OUT_TXT DOWN_TXT [UP_TXT]

PARTITION_TXT is G1b r1's `partition.txt` and NETLIST_V its `2_2_floorplan_io.v` (the netlist TritonPart read), both
hash-pinned. DOWN_TXT lists upper instances to relabel bottom (probe v2's `moved.txt`, OpenSTA spelling), UP_TXT
optional bottom instances to relabel upper. Labels are the file's: 1 upper, 0 bottom (`2_3d_views.log`: partition 0,
pin-heavier, became the bottom tier). Ports are never relabelled, which keeps that orientation.

Only the label byte of a moved line changes. Prints JSON: instance counts per label, the cut (nets joining both
labels, ports included) and the area ratio, before and after. The "before" values must reproduce TritonPart's own
(G1b `partition.result.tcl`: cut 329, ratio 0.5243139899561975 / 0.4756860100438025), or the script stops: that
checks this count is TritonPart's.
"""
import hashlib
import json
import re
import sys
from pathlib import Path

PARTITION_SHA256 = "ae0505e40f68d49811122f037f0c4034b07a8b4ac1d813b9bd6825fd5b91cf2d"
NETLIST_SHA256 = "248919607394a0557f215446bb5865b04260ab17afdb1a2a9799fce712afa561"
TRITONPART = {"cut": 329, "ratio0": 0.5243139899561975}
UPPER, BOTTOM = "1", "0"
LINE = re.compile(r"(\S+)  ([01])  ")
INSTANCE = re.compile(r"^\s*(\w+)\s+(\\\S+|\w+)\s*\((.*)\)\s*$", re.DOTALL)
CONN = re.compile(r"\.\w+\s*\(\s*(\\\S+\s|[^()\s]+)\s*\)")
SIZE = re.compile(r"^MACRO (\S+)$.*?^\s+SIZE ([\d.]+) BY ([\d.]+) ;", re.MULTILINE | re.DOTALL)


def plain(name):
    """One spelling for the three sources: OpenSTA (`a[0]`), partition.txt (`a\\[0\\]`), Verilog (`\\a[0] `)."""
    return name.strip().replace("\\", "")


def pinned(path, digest):
    data = Path(path).read_bytes()
    if hashlib.sha256(data).hexdigest() != digest:
        raise SystemExit(f"{path}: not the pinned G1b file")
    return data.decode("utf-8")


def read_netlist(text, ports):
    """({instance: master}, [set of vertices per net]); a vertex is an instance or a port name."""
    masters, nets = {}, {}
    body = text.split(";")
    for stmt in body:
        m = INSTANCE.match(stmt)
        if not m or m.group(1) in ("module", "input", "output", "wire", "inout", "assign"):
            continue
        inst = plain(m.group(2))
        masters[inst] = m.group(1)
        for net in CONN.findall(m.group(3)):
            if not net.startswith(("1'b", "1'h")):
                nets.setdefault(plain(net), set()).add(inst)
    for net, members in nets.items():
        if net in ports:
            members.add(net)
    return masters, list(nets.values())


def stats(labels, masters, nets, area):
    # Pin-3D's calc_cut_nets_from_solution: a port counts on best_pin_partition (0), whatever its label
    cut = sum(1 for vs in nets if len({labels[v] if v in masters else BOTTOM for v in vs}) > 1)
    a = {lab: sum(area[masters[i]] for i, x in labels.items() if x == lab and i in masters) for lab in (BOTTOM, UPPER)}
    count = {lab: sum(1 for i, x in labels.items() if x == lab and i in masters) for lab in (BOTTOM, UPPER)}
    return {"instances": count, "cut": cut, "area_um2": a, "ratio0": a[BOTTOM] / (a[BOTTOM] + a[UPPER])}


def main(partition, netlist, lef_dir, out, down, up=None):
    lines = pinned(partition, PARTITION_SHA256).splitlines(keepends=True)
    parsed = [LINE.fullmatch(line.rstrip("\n")) for line in lines]
    if not all(parsed) or not all(line.endswith("\n") for line in lines):
        raise SystemExit("partition.txt line format changed")
    labels = {plain(m.group(1)): m.group(2) for m in parsed}
    if len(labels) != len(lines):
        raise SystemExit("partition.txt names collide once unescaped")
    area = {}
    for lef in sorted(Path(lef_dir).glob("*.lef")):
        area |= {n: float(w) * float(h) for n, w, h in SIZE.findall(lef.read_text(encoding="utf-8"))}
    text = pinned(netlist, NETLIST_SHA256)
    header = {plain(p) for p in re.search(r"module \w+ \((.*?)\);", text, re.DOTALL).group(1).split(",")}
    ports = {n for n in labels if n.split("[", 1)[0] in header}   # partition.txt lists bus ports bit by bit
    masters, nets = read_netlist(text, ports)
    if set(masters) | ports != set(labels) or ports & set(masters):
        raise SystemExit("partition.txt and the netlist name different instances or ports")
    before = stats(labels, masters, nets, area)
    if before["cut"] != TRITONPART["cut"] or abs(before["ratio0"] - TRITONPART["ratio0"]) > 1e-9:
        raise SystemExit(f"cannot reproduce TritonPart's cut and balance: {before}")
    moves = {}
    for path, frm, to in ((down, UPPER, BOTTOM), (up, BOTTOM, UPPER)):
        names = Path(path).read_text(encoding="utf-8").split() if path else []
        if len(set(names)) != len(names):
            raise SystemExit(f"{path}: repeated names")
        for n in names:
            if n not in masters or labels[n] != frm or n in moves:
                raise SystemExit(f"{path}: {n} is not a {frm}-labelled instance, or is moved twice")
            moves[n] = to
    new = labels | moves
    after = stats(new, masters, nets, area)
    rows = [m.group(0) + "\n" if plain(m.group(1)) not in moves else f"{m.group(1)}  {moves[plain(m.group(1))]}  \n"
            for m in parsed]
    Path(out).write_text("".join(rows), encoding="utf-8", newline="\n")
    data = Path(out).read_bytes()
    print(json.dumps({"out_sha256": hashlib.sha256(data).hexdigest(), "moved_down": sum(v == BOTTOM for v in
          moves.values()), "moved_up": sum(v == UPPER for v in moves.values()), "before": before, "after": after}))


if __name__ == "__main__":
    main(*sys.argv[1:])
