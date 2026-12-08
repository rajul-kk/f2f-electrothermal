"""M2l: check per-net hybrid-bond via presence on a finished 3D F2F layout.

    python -B gates/m2/m2l/check_bonds.py <flow_results.tgz> <out_dir>

Reads results/asap7_3D/ibex/openroad/6_final.def and 6_final.v directly from the
tarball (no extraction) and writes <out_dir>/nets.csv and <out_dir>/summary.json.

Definitions:
- Component tier is taken from master suffix: _bottom -> bottom, _upper -> upper.
- Top-level ports (DEF PINS) are assigned a tier from their port metal layer
  (M1..M7 -> bottom; M1_m..M6_m, M2_add, M3_add -> upper).
- A net is cross-tier iff it touches >= 1 bottom terminal (cell pin or port) and
  >= 1 upper terminal (cell pin or port).
- A net has a bond via iff its routed wiring in NETS contains >= 1 via on hb_layer
  (a DEF VIAS entry using hb_layer, or a tech-LEF hb_layer / hb_layer_* via).
  This checks per-net bond-via presence only; route continuity from every bottom
  pin to every upper pin is not checked.
"""
import csv
import json
import re
import sys
import tarfile
from collections import Counter
from pathlib import Path

DEF_MEMBER = "results/asap7_3D/ibex/openroad/6_final.def"
V_MEMBER = "results/asap7_3D/ibex/openroad/6_final.v"
BOND_LAYER = "hb_layer"
BOTTOM_LAYERS = frozenset(f"M{i}" for i in range(1, 8))
UPPER_LAYERS = frozenset({*(f"M{i}_m" for i in range(1, 7)), "M2_add", "M3_add"})

ROUTE_START = re.compile(r"\s\+\s(?:ROUTED|FIXED|COVER|NOSHIELD)\b")
CONN_RE = re.compile(r"\(\s*(\S+)\s+(\S+)\s*\)")
PARENS_RE = re.compile(r"\([^)]*\)")
V_INST_RE = re.compile(r"^(\S+)\s+(\\\S+|\S+)\s*\(")
V_TOK_RE = re.compile(r'\\\S+|"(?:[^"\\]|\\.)*"|//[^\n]*|/\*[\s\S]*?\*/|/\*[\s\S]*$|;|[^\\/";]+|[\\/"]')
V_SKIP = ("module ", "endmodule", "input ", "output ", "inout ", "wire ", "assign ")
ROUTING_SKIP_NEXT = frozenset({"TAPERRULE", "STYLE", "MASK", "SHAPE"})
ROUTING_KEYWORDS = frozenset({"RECT", "VIRTUAL", "TAPER", "DO", "BY", "STEP",
                              "N", "S", "E", "W", "FN", "FS", "FE", "FW"})


def norm_def(name):
    return re.sub(r"\\(.)", r"\1", name)


def norm_v(name):
    return name[1:] if name.startswith("\\") else name


_LAYER_RE = re.compile(r"^([A-Za-z]+)(\d+)(.*)$")


def _format_layer_set(layers):
    grouped, other = {}, []
    for name in layers:
        m = _LAYER_RE.match(name)
        if m:
            grouped.setdefault((m.group(1), m.group(3)), []).append(int(m.group(2)))
        else:
            other.append(name)
    runs = []
    for (pre, suf), nums in grouped.items():
        nums.sort()
        start = prev = nums[0]
        for n in (*nums[1:], None):
            if n is not None and n == prev + 1:
                prev = n
                continue
            if prev - start >= 2:
                runs.append((start, pre, suf, f"{pre}{start}{suf}-{pre}{prev}{suf}"))
            else:
                for k in range(start, prev + 1):
                    runs.append((k, pre, suf, f"{pre}{k}{suf}"))
            start = prev = n
    runs.sort()
    return ", ".join([*(r[3] for r in runs), *sorted(other)])


def layer_tier(layer):
    if layer in BOTTOM_LAYERS:
        return "bottom"
    if layer in UPPER_LAYERS:
        return "upper"
    raise ValueError(f"unknown pin routing layer: {layer!r}")


def master_tier(master):
    if master.endswith("_bottom"):
        return "bottom"
    if master.endswith("_upper"):
        return "upper"
    raise ValueError(f"component master has neither _bottom nor _upper suffix: {master!r}")


def _iter_verilog_statements(v_text):
    """Strip comments and split statements on ';' while preserving whitespace-terminated escaped identifiers."""
    buf = []
    for m in V_TOK_RE.finditer(v_text):
        tok = m.group(0)
        if tok.startswith("/*"):
            if not tok.endswith("*/"):
                raise ValueError("unclosed block comment in Verilog netlist")
            buf.append(" ")
        elif tok.startswith("//"):
            buf.append(" ")
        elif tok == ";":
            stmt = "".join(buf).strip()
            buf = []
            if stmt:
                yield stmt
        else:
            buf.append(tok)
    tail = "".join(buf).strip()
    if tail:
        yield tail


def parse_verilog_instances(v_text):
    """Return {normalized_inst_name: master} from a flat structural Verilog netlist."""
    insts = {}
    for stmt in _iter_verilog_statements(v_text):
        if stmt.startswith(V_SKIP):
            continue
        m = V_INST_RE.match(stmt)
        if not m:
            raise ValueError(f"unparsed Verilog statement: {stmt[:80]!r}")
        master, raw_name = m.group(1), m.group(2)
        name = norm_v(raw_name)
        if name in insts:
            raise ValueError(f"duplicate Verilog instance: {name!r}")
        insts[name] = master
    if not insts:
        raise ValueError("Verilog netlist contains no cell instances")
    return insts


def via_uses_bond_layer(record):
    """True if a DEF VIAS record places cuts on BOND_LAYER."""
    if re.search(rf"\+\s+RECT\s+{re.escape(BOND_LAYER)}\b", record):
        return True
    m = re.search(r"\+\s+LAYERS\s+(\S+)\s+(\S+)\s+(\S+)", record)
    return bool(m and BOND_LAYER in m.groups())


def extract_routing_vias(routing_text):
    """Yield every via name placed in a DEF net's routing section."""
    toks = PARENS_RE.sub(" ", routing_text).split()
    i, n = 0, len(toks)
    in_route = False
    while i < n:
        tok = toks[i]
        if tok == "+":
            if i + 1 >= n:
                break
            kw = toks[i + 1]
            if kw in ("ROUTED", "FIXED", "COVER", "NOSHIELD"):
                if i + 2 >= n:
                    raise ValueError(f"truncated routing clause after + {kw}")
                in_route = True
                i += 3
            else:
                in_route = False
                i += 2
            continue
        if not in_route:
            i += 1
            continue
        if tok == "NEW":
            if i + 1 >= n:
                raise ValueError("truncated routing clause after NEW")
            i += 2
        elif tok in ROUTING_SKIP_NEXT:
            i += 2
        elif tok in ROUTING_KEYWORDS or tok.lstrip("-").isdigit():
            i += 1
        else:
            yield tok
            i += 1


def is_bond_via(via_name, def_bond_vias):
    return via_name in def_bond_vias or via_name == BOND_LAYER or via_name.startswith(BOND_LAYER + "_")


def classify_net(b_inst, u_inst, b_port, u_port):
    has_b_i, has_u_i = b_inst > 0, u_inst > 0
    has_b_p, has_u_p = b_port > 0, u_port > 0
    has_io = has_b_p or has_u_p
    if has_b_i and has_u_i:
        return "upper_bottom_io" if has_io else "upper_bottom"
    if has_b_i and has_u_p:
        return "bottom_cell_upper_port"
    if has_u_i and has_b_p:
        return "upper_cell_bottom_port"
    if has_b_i:
        return "same_tier_bottom_io" if has_b_p else "same_tier_bottom_only"
    if has_u_i:
        return "same_tier_upper_io" if has_u_p else "same_tier_upper_only"
    if has_b_p and has_u_p:
        return "port_both_tiers"
    if has_b_p:
        return "floating_bottom_port"
    if has_u_p:
        return "floating_upper_port"
    return "empty_net"


def check_layout(def_lines, v_text, source="<inline>"):
    """Stream-parse DEF and verify against Verilog; return (rows, summary)."""
    v_comps = parse_verilog_instances(v_text)

    declared = {}
    seen_sections = set()
    section = None
    buf = []
    end_design = False

    def_vias_count = 0
    def_bond_vias = set()
    comps = {}         # raw DEF name -> master
    comp_tier = {}     # raw DEF name -> "bottom" | "upper"
    pins = {}          # raw pin name -> (raw net name, tier)
    pin_conns_seen = set()
    nets_seen = set()
    rows = []
    breakdown = Counter()
    bond_vias_total = 0
    bond_vias_cross = 0
    bond_vias_non_cross = 0
    cross_tier_nets = 0
    cross_tier_with_bond_via = 0
    cross_tier_without_bond_via = 0
    without_bond_via_names = []
    non_cross_with_vias = []

    def handle_record(sec, rec):
        nonlocal def_vias_count, bond_vias_total, bond_vias_cross, bond_vias_non_cross
        nonlocal cross_tier_nets, cross_tier_with_bond_via, cross_tier_without_bond_via
        body = rec[:-1].strip()
        if not body.startswith("- "):
            raise ValueError(f"{sec} record does not start with '- ': {rec[:80]!r}")
        if sec == "VIAS":
            name = body.split(None, 2)[1]
            def_vias_count += 1
            if via_uses_bond_layer(body):
                def_bond_vias.add(name)
        elif sec == "COMPONENTS":
            parts = body.split(None, 3)
            if len(parts) < 3:
                raise ValueError(f"malformed COMPONENTS record: {rec[:80]!r}")
            name, master = parts[1], parts[2]
            if name in comps:
                raise ValueError(f"duplicate DEF component: {name!r}")
            comps[name] = master
            comp_tier[name] = master_tier(master)
        elif sec == "PINS":
            parts = body.split(None, 2)
            pin_name = parts[1]
            if pin_name in pins:
                raise ValueError(f"duplicate DEF pin: {pin_name!r}")
            m_net = re.search(r"\+\s+NET\s+(\S+)", body)
            net_name = m_net.group(1) if m_net else pin_name
            layers = re.findall(r"\+\s+LAYER\s+(\S+)", body)
            if not layers:
                raise ValueError(f"DEF pin {pin_name!r} has no + LAYER")
            tiers = {layer_tier(lay) for lay in layers}
            if len(tiers) != 1:
                raise ValueError(f"DEF pin {pin_name!r} spans multiple tiers: {sorted(layers)}")
            pins[pin_name] = (net_name, next(iter(tiers)))
        elif sec == "NETS":
            m_rt = ROUTE_START.search(body)
            pre_route = body[:m_rt.start()] if m_rt else body
            routing = body[m_rt.start():] if m_rt else ""
            hdr = pre_route.split(" + ", 1)[0]
            parts = hdr.split(None, 2)
            net_name = parts[1]
            if net_name in nets_seen:
                raise ValueError(f"duplicate DEF net: {net_name!r}")
            nets_seen.add(net_name)
            conn_part = parts[2] if len(parts) > 2 else ""
            conns = CONN_RE.findall(conn_part)
            leftover = CONN_RE.sub("", conn_part).strip()
            if leftover:
                raise ValueError(f"unparsed tokens in net {net_name!r} connections: {leftover[:80]!r}")

            b_inst = u_inst = b_port = u_port = 0
            for inst, pin in conns:
                if inst == "PIN":
                    if pin not in pins:
                        raise ValueError(f"net {net_name!r} references undeclared PIN {pin!r}")
                    pin_net, p_tier = pins[pin]
                    if pin_net != net_name:
                        raise ValueError(f"PIN {pin!r} declared on net {pin_net!r} but connected in {net_name!r}")
                    if pin in pin_conns_seen:
                        raise ValueError(f"PIN {pin!r} connected more than once in NETS")
                    pin_conns_seen.add(pin)
                    if p_tier == "bottom":
                        b_port += 1
                    else:
                        u_port += 1
                else:
                    t = comp_tier.get(inst)
                    if t is None:
                        raise ValueError(f"net {net_name!r} references unknown DEF component {inst!r}")
                    if t == "bottom":
                        b_inst += 1
                    else:
                        u_inst += 1

            n_bond = sum(1 for v in extract_routing_vias(routing) if is_bond_via(v, def_bond_vias)) if routing else 0
            cross = (b_inst + b_port > 0) and (u_inst + u_port > 0)
            cat = classify_net(b_inst, u_inst, b_port, u_port)
            breakdown[cat] += 1
            bond_vias_total += n_bond
            if cross:
                cross_tier_nets += 1
                bond_vias_cross += n_bond
                if n_bond > 0:
                    cross_tier_with_bond_via += 1
                else:
                    cross_tier_without_bond_via += 1
                    without_bond_via_names.append(net_name)
            else:
                bond_vias_non_cross += n_bond
                if n_bond > 0:
                    non_cross_with_vias.append({
                        "net": net_name, "bottom_inst_pins": b_inst, "upper_inst_pins": u_inst,
                        "bottom_ports": b_port, "upper_ports": u_port, "bond_vias": n_bond,
                    })
            if cross or n_bond > 0:
                rows.append({
                    "net": net_name,
                    "bottom_inst_pins": b_inst,
                    "upper_inst_pins": u_inst,
                    "bottom_ports": b_port,
                    "upper_ports": u_port,
                    "cross_tier": "yes" if cross else "no",
                    "bond_vias": n_bond,
                    "has_bond_via": "yes" if n_bond > 0 else "no",
                })

    for raw in def_lines:
        st = raw.strip()
        if not st or st.startswith("#"):
            continue
        if section is None:
            if st == "END DESIGN":
                end_design = True
                continue
            m = re.fullmatch(r"(VIAS|COMPONENTS|PINS|NETS)\s+(\d+)\s*;", st)
            if m:
                sec_name, count = m.group(1), int(m.group(2))
                if sec_name in seen_sections:
                    raise ValueError(f"duplicate DEF section {sec_name}")
                seen_sections.add(sec_name)
                declared[sec_name] = count
                section = sec_name
                buf = []
        else:
            if st == f"END {section}":
                if buf:
                    raise ValueError(f"unterminated record at END {section}")
                section = None
            else:
                if not buf and not st.startswith("- "):
                    raise ValueError(f"unexpected line inside {section}: {st[:80]!r}")
                buf.append(st)
                if st.endswith(";"):
                    handle_record(section, " ".join(buf))
                    buf = []

    if section is not None:
        raise ValueError(f"unclosed DEF section {section}")
    if not end_design:
        raise ValueError("DEF missing END DESIGN")
    for req in ("COMPONENTS", "PINS", "NETS"):
        if req not in declared:
            raise ValueError(f"DEF missing required section {req}")

    # Coverage before statistics: declared vs parsed counts in every section.
    if "VIAS" in declared and def_vias_count != declared["VIAS"]:
        raise ValueError(f"VIAS count mismatch: declared {declared['VIAS']}, parsed {def_vias_count}")
    if len(comps) != declared["COMPONENTS"]:
        raise ValueError(f"COMPONENTS count mismatch: declared {declared['COMPONENTS']}, parsed {len(comps)}")
    if len(pins) != declared["PINS"]:
        raise ValueError(f"PINS count mismatch: declared {declared['PINS']}, parsed {len(pins)}")
    if len(nets_seen) != declared["NETS"]:
        raise ValueError(f"NETS count mismatch: declared {declared['NETS']}, parsed {len(nets_seen)}")
    if pin_conns_seen != set(pins):
        missing = sorted(set(pins) - pin_conns_seen)
        raise ValueError(f"DEF PINS not connected in NETS ({len(missing)}): {missing[:5]}")

    # Reconcile DEF components against Verilog netlist instances (both directions + masters).
    def_norm = {}
    for raw_name, master in comps.items():
        n = norm_def(raw_name)
        if n in def_norm:
            raise ValueError(f"DEF component name collision after unescaping: {n!r}")
        def_norm[n] = master
    only_def = sorted(set(def_norm) - set(v_comps))
    only_v = sorted(set(v_comps) - set(def_norm))
    if only_def or only_v:
        raise ValueError(
            f"DEF/Verilog component mismatch: {len(only_def)} only in DEF ({only_def[:5]}), "
            f"{len(only_v)} only in Verilog ({only_v[:5]})"
        )
    master_diff = sorted(k for k in def_norm if def_norm[k] != v_comps[k])
    if master_diff:
        k = master_diff[0]
        raise ValueError(
            f"DEF/Verilog master mismatch on {len(master_diff)} instances (e.g. {k!r}: "
            f"DEF={def_norm[k]!r} vs V={v_comps[k]!r})"
        )

    # Bond-via presence and arithmetic invariants.
    if bond_vias_total == 0:
        raise ValueError(f"DEF NETS contains no bond-layer ({BOND_LAYER}) vias at all")
    if cross_tier_with_bond_via + cross_tier_without_bond_via != cross_tier_nets:
        raise ValueError("internal count mismatch: cross_tier_with_bond_via + cross_tier_without_bond_via != cross_tier_nets")
    if bond_vias_cross + bond_vias_non_cross != bond_vias_total:
        raise ValueError("internal count mismatch: bond via partition does not sum to total")
    if sum(breakdown.values()) != len(nets_seen):
        raise ValueError("internal count mismatch: breakdown does not sum to parsed nets")

    rows.sort(key=lambda r: (r["cross_tier"] != "yes", r["has_bond_via"] == "yes", r["net"]))
    non_cross_with_vias.sort(key=lambda r: r["net"])
    without_bond_via_names.sort()

    summary = {
        "source": str(source),
        "bond_layer": BOND_LAYER,
        "port_policy": (
            f"top-level DEF PINS classified by port metal layer "
            f"({_format_layer_set(BOTTOM_LAYERS)} bottom; {_format_layer_set(UPPER_LAYERS)} upper)"
        ),
        "coverage": {
            "vias_declared": declared.get("VIAS", 0),
            "vias_parsed": def_vias_count,
            "components_declared": declared["COMPONENTS"],
            "components_parsed": len(comps),
            "verilog_instances": len(v_comps),
            "pins_declared": declared["PINS"],
            "pins_parsed": len(pins),
            "nets_declared": declared["NETS"],
            "nets_parsed": len(nets_seen),
        },
        "cross_tier_nets": cross_tier_nets,
        "cross_tier_with_bond_via": cross_tier_with_bond_via,
        "cross_tier_without_bond_via": cross_tier_without_bond_via,
        "bond_vias_total": bond_vias_total,
        "bond_vias_on_cross_tier_nets": bond_vias_cross,
        "bond_vias_on_non_cross_tier_nets": bond_vias_non_cross,
        "non_cross_tier_nets_with_bond_vias_count": len(non_cross_with_vias),
        "breakdown": dict(sorted(breakdown.items())),
        "cross_tier_nets_without_bond_via": without_bond_via_names,
        "non_cross_tier_nets_with_bond_vias": non_cross_with_vias,
    }
    return rows, summary


def check_archive(tgz_path):
    tgz = Path(tgz_path)
    with tarfile.open(tgz, "r:gz") as tf:
        try:
            v_f = tf.extractfile(V_MEMBER)
            def_f = tf.extractfile(DEF_MEMBER)
        except KeyError as e:
            raise ValueError(f"missing archive member in {tgz}: {e}") from e
        if v_f is None or def_f is None:
            raise ValueError(f"archive member is not a regular file in {tgz}")
        v_text = v_f.read().decode("utf-8")
        def_lines = (raw.decode("utf-8") for raw in def_f)
        return check_layout(def_lines, v_text, source=tgz.as_posix())


def write_outputs(out_dir, rows, summary):
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    fields = ["net", "bottom_inst_pins", "upper_inst_pins", "bottom_ports", "upper_ports",
              "cross_tier", "bond_vias", "has_bond_via"]
    with (out / "nets.csv").open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields, lineterminator="\n")
        w.writeheader()
        w.writerows(rows)
    (out / "summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8", newline="\n")


def main(argv=None):
    args = sys.argv[1:] if argv is None else argv
    if len(args) != 2:
        raise SystemExit("usage: python -B gates/m2/m2l/check_bonds.py <flow_results.tgz> <out_dir>")
    try:
        rows, summary = check_archive(args[0])
        write_outputs(args[1], rows, summary)
    except (ValueError, OSError, tarfile.TarError, UnicodeDecodeError) as e:
        raise SystemExit(f"ERROR: {e}") from e
    print(json.dumps({k: summary[k] for k in (
        "cross_tier_nets", "cross_tier_with_bond_via", "cross_tier_without_bond_via",
        "bond_vias_total", "bond_vias_on_cross_tier_nets", "bond_vias_on_non_cross_tier_nets",
        "non_cross_tier_nets_with_bond_vias_count")}))


if __name__ == "__main__":
    main()
