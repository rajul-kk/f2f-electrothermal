"""Inventory the folded Pin-3D DEF using the two standard-cell LEFs from its run."""

import argparse
import hashlib
import json
import re
from collections import Counter
from decimal import Decimal
from pathlib import Path

TIERS = ("bottom", "upper")
ORIENTATIONS = ("N", "S", "E", "W", "FN", "FS", "FE", "FW")
PLACEMENT = re.compile(r"\+\s+(PLACED|FIXED|COVER)\s+\(\s*(-?\d+)\s+(-?\d+)\s*\)\s+(\w+)\s*$")


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def one(pattern, text, label):
    hits = list(re.finditer(pattern, text, re.MULTILINE))
    if len(hits) != 1:
        raise ValueError(f"expected one {label}, found {len(hits)}")
    return hits[0]


def lef_sizes(text, tier):
    sizes = {}
    macros = re.finditer(r"^MACRO\s+(\S+)[ \t]*\n([\s\S]*?)^END[ \t]+\1[ \t]*$", text, re.MULTILINE)
    for macro in macros:
        name, body = macro.groups()
        if name in sizes or not name.endswith(f"_{tier}"):
            raise ValueError(f"duplicate or unexpected {tier} LEF master: {name}")
        match = one(r"^\s*SIZE\s+(\S+)\s+BY\s+(\S+)\s*;", body, f"SIZE for {name}")
        size = tuple(map(Decimal, match.groups()))
        if not all(v.is_finite() and v > 0 for v in size):
            raise ValueError(f"{name}: expected positive LEF dimensions")
        sizes[name] = size
    if not sizes:
        raise ValueError(f"{tier} LEF has no master dimensions")
    return sizes


def inspect(definition, dimensions):
    design = one(r"^DESIGN\s+(\S+)\s*;", definition, "DESIGN")[1]
    dbu = int(one(r"^UNITS\s+DISTANCE\s+MICRONS\s+([1-9]\d*)\s*;", definition, "DEF units")[1])
    box = one(r"^DIEAREA\s+\(\s*(-?\d+)\s+(-?\d+)\s*\)\s+\(\s*(-?\d+)\s+(-?\d+)\s*\)\s*;",
              definition, "rectangular DIEAREA")
    x0, y0, x1, y1 = map(int, box.groups())
    if x1 <= x0 or y1 <= y0:
        raise ValueError("invalid DIEAREA")
    section = one(r"^COMPONENTS\s+(\d+)\s*;([\s\S]*?)^END[ \t]+COMPONENTS[ \t]*$", definition, "COMPONENTS")
    *records, tail = section[2].split(";")
    if tail.strip() or len(records) != int(section[1]) or not records:
        raise ValueError("component records differ from declared count")

    instances = {}
    counts = {tier: Counter() for tier in TIERS}
    orientations = Counter()
    source_tags = Counter()
    for rec in records:
        match = re.fullmatch(r"\s*-\s+(\S+)\s+(\S+)\s+(.*?)\s*", rec, re.DOTALL)
        if match is None:
            raise ValueError("malformed COMPONENT record")
        name, master, fields = match.groups()
        tier = master.rsplit("_", 1)[-1]
        if name in instances or tier not in dimensions or master not in dimensions[tier]:
            raise ValueError(f"{name}: duplicate instance or unmapped master {master}")
        place = PLACEMENT.search(fields)
        if place is None or place[4] not in ORIENTATIONS:
            raise ValueError(f"{name}: missing or unsupported physical placement")
        attrs = fields[:place.start()].strip()
        source = re.fullmatch(r"\+\s+SOURCE\s+(\w+)", attrs)
        if attrs and source is None:
            raise ValueError(f"{name}: unsupported component fields {attrs!r}")
        if source:
            source_tags[source[1]] += 1
        x, y = int(place[2]), int(place[3])
        if not (x0 <= x < x1 and y0 <= y < y1):
            raise ValueError(f"{name}: placement anchor is outside DIEAREA")
        instances[name] = {"tier": tier, "master": master, "location_dbu": [x, y], "orientation": place[4]}
        counts[tier][master] += 1
        orientations[place[4]] += 1
    if not all(counts.values()):
        raise ValueError("both tiers must contain placed instances")

    tiers = {}
    for tier, masters in counts.items():
        area = sum(dimensions[tier][name][0] * dimensions[tier][name][1] * n for name, n in masters.items())
        tiers[tier] = {"instances": masters.total(), "distinct_masters": len(masters),
                       "summed_lef_footprint_um2": float(area)}
    return {"design": design, "dbu_per_um": dbu, "diearea_dbu": [x0, y0, x1, y1],
            "diearea_um": [v / dbu for v in (x0, y0, x1, y1)], "declared_components": int(section[1]),
            "orientation_counts": dict(orientations), "source_tags": dict(source_tags),
            "region_group_sections": re.findall(r"^(REGIONS|GROUPS)[ \t]+\d+", definition, re.MULTILINE),
            "tiers": tiers, "instances": instances}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("def_file", type=Path)
    parser.add_argument("--bottom-lef", type=Path, required=True)
    parser.add_argument("--upper-lef", type=Path, required=True)
    parser.add_argument("--instances", action="store_true", help="include the per-instance mapping")
    args = parser.parse_args()
    source = args.def_file.read_bytes()
    lefs = {tier: getattr(args, f"{tier}_lef").read_bytes() for tier in TIERS}
    try:
        result = inspect(source.decode("ascii"), {tier: lef_sizes(b.decode("ascii"), tier) for tier, b in lefs.items()})
    except (ValueError, ArithmeticError) as exc:
        parser.error(str(exc))
    if not args.instances:
        del result["instances"]
    result["inputs_sha256"] = {"def": sha256(source), **{f"{tier}_lef": sha256(b) for tier, b in lefs.items()}}
    print(json.dumps(result, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
