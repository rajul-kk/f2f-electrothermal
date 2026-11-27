"""Inventory the flat Pin-3D output against the FYP's functional Verilog models."""

import argparse
import json
import re
from collections import Counter
from hashlib import sha256
from pathlib import Path

IDENTIFIER = r"[A-Za-z_$][A-Za-z_0-9$]*"
INSTANCE = re.compile(rf"({IDENTIFIER})\s+(\\\S+|{IDENTIFIER})\s*\((.*)\)", re.DOTALL)
MODEL = re.compile(rf"^\s*module\s+({IDENTIFIER})\b", re.MULTILINE)
DECLARATIONS = {"assign", "input", "inout", "output", "wire"}
TIERS = ("bottom", "upper")


def one_group(ports):
    """True when the text inside an instance's outer parentheses never closes them early."""
    depth = 0
    for char in ports:
        depth += {"(": 1, ")": -1}.get(char, 0)
        if depth < 0:
            return False
    return depth == 0


def instances(text):
    """Read the OpenROAD writer's flat structural subset, preserving escaped names."""
    design = re.fullmatch(rf"\s*module\s+({IDENTIFIER})\s*\([^;]*\)\s*;(.*)\bendmodule\s*", text, re.DOTALL)
    if design is None:
        raise ValueError("expected one flat OpenROAD module")
    if re.search(r"(?m)^\s*(?:module|endmodule)\b", design[2]):
        raise ValueError("expected one flat OpenROAD module")
    *statements, tail = design[2].split(";")
    if tail.strip():
        raise ValueError("unterminated statement before endmodule")
    placed = {}
    for statement in statements:
        statement = statement.strip()
        if not statement:
            raise ValueError("empty netlist statement")
        if statement.split(maxsplit=1)[0] in DECLARATIONS:
            continue
        match = INSTANCE.fullmatch(statement)
        if not match:
            raise ValueError(f"unsupported netlist statement: {statement[:100]!r}")
        master, name, ports = match.groups()
        if not one_group(ports):
            raise ValueError(f"{name}: expected one named-port list")
        pins =re.findall(rf"(?:^|,)\s*\.({IDENTIFIER})\s*\(", ports)
        if not pins or len(pins) != len(set(pins)):
            raise ValueError(f"{name}: expected unique named pin connections")
        name = name.removeprefix("\\")
        if name in placed:
            raise ValueError(f"duplicate instance {name}")
        placed[name] = (master, pins)
    if not placed:
        raise ValueError("no cell instances found")
    return design[1], placed


def model_ports(text):
    """Read the generated G81b model bundle's module names and formal pin lists."""
    models = {}
    for match in MODEL.finditer(text):
        name = match[1]
        ports = re.match(r"\s*\(([^;]*)\)\s*;", text[match.end():])
        if ports is None or name in models:
            raise ValueError(f"{name}: expected one model with a simple port list")
        pins = [pin.strip() for pin in ports[1].split(",")]
        if any(not re.fullmatch(IDENTIFIER, pin) for pin in pins) or len(pins) != len(set(pins)):
            raise ValueError(f"{name}: unsupported model port list")
        models[name] = set(pins)
    if not models:
        raise ValueError("no model declarations found")
    return models


def model_name(master):
    base, _, suffix = master.rpartition("_")
    return (suffix, base) if suffix in TIERS else ("unassigned", master)


def inspect(netlist, functional_model):
    design, placed = instances(netlist)
    models = model_ports(functional_model)
    counts = Counter(master for master, _ in placed.values())
    tiers = Counter()
    aliases, missing, exact_missing = {}, {}, {}
    for master, count in counts.items():
        tier, base = model_name(master)
        tiers[tier] += count
        if master not in models:
            exact_missing[master] = count
        if base not in models:
            missing[master] = count
        elif base != master:
            aliases[master] = base
    bad_pins, unconnected = {}, {}
    for inst, (master, pins) in placed.items():
        _, base = model_name(master)
        if base not in models:
            continue
        if unknown := set(pins) - models[base]:
            bad_pins[inst] = sorted(unknown)
        if omitted := models[base] - set(pins):
            unconnected[inst] = sorted(omitted)
    split_buffers = Counter(model_name(master)[0] for name, (master, _) in placed.items()
                            if "__SPLITBUF__" in name)
    return {
        "design": design,
        "instances": len(placed),
        "distinct_masters": len(counts),
        "distinct_base_masters": len({model_name(m)[1] for m in counts}),
        "cell_counts": dict(sorted(counts.items())),
        "instances_by_tier": dict(tiers),
        "split_buffer_instances_by_tier": dict(split_buffers),
        "functional_model_modules": len(models),
        "missing_exact_module_counts": exact_missing,
        "required_tier_aliases": aliases,
        "missing_base_module_counts": missing,
        "instances_with_unknown_model_pins": bad_pins,
        "instances_with_omitted_model_pins": unconnected,
    }


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("netlist", type=Path)
    ap.add_argument("models", type=Path, help="generated G81b functional models.v bundle")
    args = ap.parse_args()
    inputs = {key: getattr(args, key).read_bytes() for key in ("netlist", "models")}
    try:
        result = inspect(*(data.decode("ascii") for data in inputs.values()))
    except ValueError as exc:
        ap.error(str(exc))
    result["inputs_sha256"] = {key: sha256(data).hexdigest() for key, data in inputs.items()}
    print(json.dumps(result, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
