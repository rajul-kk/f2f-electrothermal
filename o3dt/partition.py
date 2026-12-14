"""Pin-3D tier partitions: read TritonPart's partition.txt and its netlist, count the cut and area balance, relabel.

Labels are partition.txt's: 0 and 1, with 0 the pin-heavier partition (`best_pin_partition 0`), which Pin-3D's
default orientation puts on the bottom tier. Ports count on partition 0, as Pin-3D's calc_cut_nets_from_solution does.
"""
import re
from pathlib import Path

LINE = re.compile(r"(\S+)  ([01])  ")
INSTANCE = re.compile(r"^\s*(\w+)\s+(\\\S+|\w+)\s*\((.*)\)\s*$", re.DOTALL)
CONN = re.compile(r"\.\w+\s*\(\s*(\\\S+\s|[^()\s]+)\s*\)")
SIZE = re.compile(r"^MACRO (\S+?)(?:_bottom|_upper)?$.*?^\s+SIZE ([\d.]+) BY ([\d.]+) ;", re.M | re.S)


def plain(name):
    """One spelling for OpenSTA (`a[0]`), partition.txt (`a\\[0\\]`) and Verilog (`\\a[0] `)."""
    return name.strip().replace("\\", "")


def read_partition(text):
    """(parsed line matches, {plain name: label}); refuses a changed format or names that collide unescaped."""
    lines = text.splitlines(keepends=True)
    parsed = [LINE.fullmatch(line.rstrip("\n")) for line in lines]
    if not all(parsed) or not all(line.endswith("\n") for line in lines):
        raise ValueError("partition.txt line format changed")
    labels = {plain(m[1]): m[2] for m in parsed}
    if len(labels) != len(lines):
        raise ValueError("partition.txt names collide once unescaped")
    return parsed, labels


def read_netlist(text, labels):
    """({instance: master}, [set of vertices per net], ports) of the netlist TritonPart read; a vertex is an
    instance or a port. Refuses a netlist that names other instances than partition.txt."""
    header = {plain(p) for p in re.search(r"module \w+ \((.*?)\);", text, re.S)[1].split(",")}
    ports = {n for n in labels if n.split("[", 1)[0] in header}     # partition.txt lists bus ports bit by bit
    masters, nets = {}, {}
    for stmt in text.split(";"):
        m = INSTANCE.match(stmt)
        if not m or m[1] in ("module", "input", "output", "wire", "inout", "assign"):
            continue
        inst = plain(m[2])
        masters[inst] = m[1]
        for net in CONN.findall(m[3]):
            if not net.startswith(("1'b", "1'h")):
                nets.setdefault(plain(net), set()).add(inst)
    for net, members in nets.items():
        if net in ports:
            members.add(net)
    if set(masters) | ports != set(labels) or ports & set(masters):
        raise ValueError("partition.txt and the netlist name different instances or ports")
    return masters, list(nets.values()), ports


def lef_areas(lef_dir):
    """{master: area um^2}; tier suffixes (_bottom, _upper) are dropped."""
    out = {}
    for lef in sorted(Path(lef_dir).glob("*.lef")):
        out |= {n: float(w) * float(h) for n, w, h in SIZE.findall(lef.read_text(encoding="utf-8"))}
    return out


def stats(labels, masters, nets, area):
    """Instance counts, cut nets and area per label, and partition 0's area share."""
    cut = sum(1 for vs in nets if len({labels[v] if v in masters else "0" for v in vs}) > 1)
    a = {lab: sum(area[masters[i]] for i, x in labels.items() if x == lab and i in masters) for lab in "01"}
    count = {lab: sum(1 for i, x in labels.items() if x == lab and i in masters) for lab in "01"}
    return {"instances": count, "cut": cut, "area_um2": a, "ratio0": a["0"] / (a["0"] + a["1"])}


def write(parsed, moves, out):
    """partition.txt with only the label byte of each moved instance changed."""
    rows = [m[0] + "\n" if plain(m[1]) not in moves else f"{m[1]}  {moves[plain(m[1])]}  \n" for m in parsed]
    Path(out).write_text("".join(rows), encoding="utf-8", newline="\n")
