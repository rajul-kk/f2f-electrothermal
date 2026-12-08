"""C7b (dry, no bars): c5's backside power grid solved by PDNSim, as a second solver beside c5's own (c4's irmesh).

    python -B c7b_def.py write <c5 case dir> <out dir> <c5 record.json>   host: c5's generated case -> LEF, DEF, Tcl
    python -B c7b_def.py compare <out dir> <c5 record.json> <case> <cmp.json>   host: per-instance drops, both solvers

`write` reads the files c5's generator wrote for one case (dry/c5/gen/<case>: geom_<net>.tsv, iterms_<net>.tsv,
inst_power.tsv, export.log; bsgrid.py) and writes, without changing any shape or value:
- load.lef: one macro, C7BLOAD, 10 sites wide (0.39 x 0.072 um), VDD on BPR at y 0.060-0.084 and VSS at -0.012-0.012,
  the kit cells' power-pin rows (c5 DESIGN.md);
- grid.def: every load as a C7BLOAD instance (N where VDD is above the row, FS where the row is flipped), every wire as
  a special-net RECT, every via as its own DEF VIA with the cut rectangles c5 placed (so PDNSim counts c5's cuts), and
  the source shapes as the net's block-pin ports (PDNSim takes a net's BTerm shapes as its sources);
- setup.tcl: the kit resistances c5 used, as each layer's LEF resistance (ohm per square) and each cut layer's
  (ohm per cut), the backside flag on BSM1-BSM3, the net voltages, and every instance's power.
`compare` reads PDNSim's per-terminal voltage files (v_<net>.csv) and c5's record for the case.
"""
import csv
import json
import math
import re
import statistics
import sys
from collections import defaultdict
from pathlib import Path

DBU = 1000
SITE_W, ROW_H = 39, 72
CELL_W = 10 * SITE_W
VDD_PIN = (0, 60, CELL_W, 84)      # local, from c5's iterms (the kit cells' VDD row, DESIGN.md)
VSS_PIN = (0, -12, CELL_W, 12)
VOLT = {"VDD": 0.7, "VSS": 0.0}
SQ_LAYERS, CUT_LAYERS = {"BPR", "BSM1", "BSM2", "BSM3"}, {"TSV", "BSV1", "BSV2"}


def rows(path):
    with open(path, encoding="utf-8") as f:
        return list(csv.DictReader(f, delimiter="\t"))


def resistances(export_log):
    """{layer: ohm per square} and {cut layer: ohm per cut} from c5's export.log; one via kind per cut layer."""
    sq, cut = {}, {}
    for name, val, unit in re.findall(r"^\s+(\S+): ([0-9.eE+-]+) Ohm per (square|cut)$", export_log, re.M):
        if unit == "square":
            sq[name] = float(val)
        else:
            layer = name.split("@")[0]
            if layer in cut and cut[layer] != float(val):
                raise SystemExit(f"two via resistances on cut layer {layer}: PDNSim takes one per layer")
            cut[layer] = float(val)
    if set(sq) != SQ_LAYERS or set(cut) != CUT_LAYERS:   # a layer left out keeps the LEF's 0 ohm: a silent short
        raise SystemExit(f"export.log resistances: squares {sorted(sq)}, cuts {sorted(cut)}")
    return sq, cut


def placement(vdd_box, vss_box):
    """(x, y, orient) of a C7BLOAD with these VDD and VSS pins (absolute DBU). The row grid cannot tell N from FS
    (60 + 12 = 72), so the pins' order does: VSS below VDD is N; above is FS (local y -> ROW_H - y)."""
    if vss_box[1] < vdd_box[1]:
        return vdd_box[0], vdd_box[1] - VDD_PIN[1], "N"
    return vdd_box[0], vdd_box[1] - (ROW_H - VDD_PIN[3]), "FS"


def lef_text():
    def pin(name, use, box):
        r = " ".join(f"{v / DBU:.3f}" for v in box)
        return (f"  PIN {name}\n    DIRECTION INOUT ;\n    USE {use} ;\n    PORT\n      LAYER BPR ;\n"
                f"        RECT {r} ;\n    END\n  END {name}\n")
    return ("VERSION 5.8 ;\nBUSBITCHARS \"[]\" ;\nDIVIDERCHAR \"/\" ;\n\nMACRO C7BLOAD\n  CLASS CORE ;\n"
            f"  ORIGIN 0 0 ;\n  SIZE {CELL_W / DBU:.3f} BY {ROW_H / DBU:.3f} ;\n  SYMMETRY X Y ;\n  SITE CoreSite ;\n"
            + pin("VDD", "POWER", VDD_PIN) + pin("VSS", "GROUND", VSS_PIN) + "END C7BLOAD\n\nEND LIBRARY\n")


def write(case_dir, out_dir, record):
    case_dir, out = Path(case_dir), Path(out_dir)
    sq, cut_r = resistances((case_dir / "export.log").read_text(encoding="utf-8"))
    geom = {n: rows(case_dir / f"geom_{n}.tsv") for n in VOLT}
    power = {r["inst"]: float(r["power_w"]) for r in rows(case_dir / "inst_power.tsv")}
    ref = record_case(record, case_dir.name)["grid"]   # gen/ is rewritten by every c5 run: check it is the recorded one
    current = sum(power.values()) / VOLT["VDD"]
    if len(power) != ref["cells"] or abs(current - ref["total_current_a"]) > 1e-9 * ref["total_current_a"]:
        raise SystemExit(f"{case_dir}: {len(power)} cells, {current} A; record has {ref['cells']}, "
                         f"{ref['total_current_a']} A")
    out.mkdir(parents=True, exist_ok=True)
    vdd = {r["inst"]: tuple(int(r[k]) for k in ("xlo", "ylo", "xhi", "yhi")) for r in rows(case_dir / "iterms_VDD.tsv")}
    vss = {r["inst"]: tuple(int(r[k]) for k in ("xlo", "ylo", "xhi", "yhi")) for r in rows(case_dir / "iterms_VSS.tsv")}
    if set(vdd) != set(power) or set(vss) != set(power):
        raise SystemExit("instances differ between iterms and inst_power")

    comps = []
    for name in sorted(power):
        x, y, o = placement(vdd[name], vss[name])
        lo = VSS_PIN if o == "N" else (0, ROW_H - VSS_PIN[3], CELL_W, ROW_H - VSS_PIN[1])
        if vss[name] != (x + lo[0], y + lo[1], x + lo[2], y + lo[3]):
            raise SystemExit(f"{name}: VSS pin {vss[name]} does not match a C7BLOAD at {x} {y} {o}")
        comps.append(f"- {name} C7BLOAD + PLACED ( {x} {y} ) {o} ;")

    vias, nets, pins = {}, {}, []
    xs, ys = [], []
    for net, g in geom.items():
        by_via = defaultdict(list)
        for r in g:
            if r["kind"] == "cut":
                by_via[r["via"]].append(r)
        lines, ports = [], []
        for r in g:
            box = [int(r[k]) for k in ("xlo", "ylo", "xhi", "yhi")]
            xs += box[::2]
            ys += box[1::2]
            if r["kind"] == "wire":
                lines.append(f"  + RECT {r['layer']} ( {box[0]} {box[1]} ) ( {box[2]} {box[3]} )")
            elif r["kind"] == "bterm":
                ports.append(f"  + PORT + LAYER {r['layer']} ( {box[0]} {box[1]} ) ( {box[2]} {box[3]} ) "
                             f"+ FIXED ( 0 0 ) N")
            elif r["kind"] == "via":
                cx, cy = int(r["cx"]), int(r["cy"])
                cuts = by_via.pop(r["via"], [])
                if not cuts:
                    raise SystemExit(f"{net} via {r['via']} has no cuts")
                rel = lambda b: (b[0] - cx, b[1] - cy, b[2] - cx, b[3] - cy)  # noqa: E731
                cut_layer = cuts[0]["layer"].split("@")[0]
                key = (r["bottom"], cut_layer, r["top"], rel(box),
                       tuple(sorted(rel([int(c[k]) for k in ("xlo", "ylo", "xhi", "yhi")]) for c in cuts)))
                name = vias.setdefault(key, f"C7BV{len(vias)}")
                lines.append(f"  + ROUTED {r['bottom']} 0 ( {cx} {cy} ) {name}")
        if by_via:
            raise SystemExit(f"{net}: cuts without a via row: {sorted(by_via)[:3]}")
        nets[net] = lines
        pins.append(f"- {net} + NET {net} + SPECIAL + DIRECTION INOUT + USE {'POWER' if net == 'VDD' else 'GROUND'}\n"
                    + "\n".join(ports) + " ;")

    via_text = []
    for (bot, cl, top, enc, cuts), name in vias.items():
        rects = [f"  + RECT {bot} ( {enc[0]} {enc[1]} ) ( {enc[2]} {enc[3]} )",
                 f"  + RECT {top} ( {enc[0]} {enc[1]} ) ( {enc[2]} {enc[3]} )"]
        rects += [f"  + RECT {cl} ( {c[0]} {c[1]} ) ( {c[2]} {c[3]} )" for c in cuts]
        via_text.append(f"- {name}\n" + "\n".join(rects) + " ;")
    insts = {n: [f"( {i} {n} )" for i in sorted(power)] for n in VOLT}
    snets = [f"- {n} ( * {n} ) + USE {'POWER' if n == 'VDD' else 'GROUND'}\n" + "\n".join(nets[n]) + " ;"
             for n in VOLT]
    nets_text = [f"- {n} " + " ".join(insts[n]) + f" + USE {'POWER' if n == 'VDD' else 'GROUND'} ;" for n in VOLT]
    die = (min(xs), min(ys), max(xs), max(ys))
    (out / "load.lef").write_text(lef_text(), encoding="utf-8", newline="\n")
    (out / "grid.def").write_text(
        "VERSION 5.8 ;\nDIVIDERCHAR \"/\" ;\nBUSBITCHARS \"[]\" ;\nDESIGN c7b ;\nUNITS DISTANCE MICRONS 1000 ;\n"
        f"DIEAREA ( {die[0]} {die[1]} ) ( {die[2]} {die[3]} ) ;\n"
        f"VIAS {len(via_text)} ;\n" + "\n".join(via_text) + "\nEND VIAS\n"
        f"COMPONENTS {len(comps)} ;\n" + "\n".join(comps) + "\nEND COMPONENTS\n"
        f"PINS {len(pins)} ;\n" + "\n".join(pins) + "\nEND PINS\n"
        f"SPECIALNETS {len(snets)} ;\n" + "\n".join(snets) + "\nEND SPECIALNETS\n"
        f"NETS {len(nets_text)} ;\n" + "\n".join(nets_text) + "\nEND NETS\nEND DESIGN\n",
        encoding="utf-8", newline="\n")
    tcl = ["set tech [ord::get_db_tech]"]
    tcl += [f"[$tech findLayer {l}] setBackside 1" for l in ("BSM3", "BSM2", "BSM1")]
    tcl += [f"[$tech findLayer {l}] setResistance {v!r}" for l, v in sorted({**sq, **cut_r}.items())]
    tcl += [f"set_pdnsim_net_voltage -net {n} -voltage {v}" for n, v in VOLT.items()]
    tcl += [f"set_pdnsim_inst_power -inst {n} -power {p!r}" for n, p in sorted(power.items())]
    (out / "setup.tcl").write_text("\n".join(tcl) + "\n", encoding="utf-8", newline="\n")
    print(json.dumps({"instances": len(comps), "vias": len(vias), "die_dbu": die,
                      "wires": {n: sum(l.startswith("  + RECT") for l in nets[n]) for n in VOLT}}))


def record_case(record, case):
    return next(c for c in json.loads(Path(record).read_text(encoding="utf-8"))["cases"] if c["case"] == case)


def compare(out_dir, record, case, cmp_path):
    ref = record_case(record, case)
    doc = {"case": case, "nets": {}}
    for net, v0 in VOLT.items():
        worst = defaultdict(float)
        with open(Path(out_dir) / f"v_{net}.csv", encoding="utf-8") as f:
            for r in csv.DictReader(f):
                d = abs(float(r["Voltage"]) - v0) * 1e3
                worst[r["Instance"]] = max(worst[r["Instance"]], d)
        drops = list(worst.values())
        if len(drops) != ref["grid"]["cells"] or not all(map(math.isfinite, drops)):   # extrema of a subset mislead
            raise SystemExit(f"{case} {net}: {len(drops)} instances in v_{net}.csv, record has {ref['grid']['cells']}")
        c5 = ref["nets"][net]
        doc["nets"][net] = {
            "instances": len(drops), "pdnsim_worst_mv": max(drops), "pdnsim_median_mv": statistics.median(drops),
            "pdnsim_worst_instance": max(worst, key=worst.get),
            "c5_worst_mv": c5["worst_mv"], "c5_median_mv": c5["median_mv"], "c5_worst_instance": c5["worst_instance"],
            "pdnsim_at_c5_worst_mv": worst.get(c5["worst_instance"]),
            "worst_rel_diff": (c5["worst_mv"] - max(drops)) / max(drops)}
    Path(cmp_path).write_text(json.dumps(doc, indent=1) + "\n", encoding="utf-8")
    print(json.dumps(doc, indent=1))


if __name__ == "__main__":
    {"write": write, "compare": compare}[sys.argv[1]](*sys.argv[2:])
