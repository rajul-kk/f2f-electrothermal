"""Cone census (M2m dry, no bar): how the worst setup paths of a routed two-tier layout split across the tiers.

    python -B gates/m2/m2m/dry/cone_census.py STAGE_DIR OUT_DIR [--paths N] [--df-up 1.1]

STAGE_DIR is a G4c-style stage (6_final.odb/.sdc/.spef, libs/), e.g. M2n's tt-v2/stage_1p10. Timing is G4c's TT
state (gates/g4c/sta_ir.py, upper cells derated by df_up); then the N worst endpoints' paths are reported and each
data-path cell is tagged bottom/upper from its master name. Writes OUT_DIR/census.json and the raw log.
"""
import argparse
import importlib.util
import json
import re
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
_spec = importlib.util.spec_from_file_location("_m2m_sta_ir", ROOT / "gates" / "g4c" / "sta_ir.py")
si = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(si)

PATHS_TCL = """\
puts "== PATHS"
report_checks -path_delay max -group_path_count %(n)d -endpoint_path_count 1 -digits 3
puts "== PATHS END"
"""
_PE = re.compile(r"g_pe_row\[\d+\]\.g_pe_col\[\d+\]")  # tpu's processing-element instance path
_SLACK = re.compile(r"^\s*(-?\d+\.\d+)\s+slack \((?:VIOLATED|MET)\)", re.MULTILINE)


def tier(cell):
    if cell.endswith("_bottom"):
        return "bot"
    if cell.endswith("_upper"):
        return "up"
    raise ValueError(f"untiered master {cell}")


def parse_paths(text):
    """Split the PATHS section into paths: [{'slack', 'cells': [(inst, tier), ...]}] in report order."""
    if "== PATHS\n" not in text or "== PATHS END" not in text:
        raise ValueError("path report missing or truncated")
    body = text.split("== PATHS\n", 1)[1].split("== PATHS END", 1)[0]
    paths = []
    for chunk in body.split("Startpoint:")[1:]:
        m = _SLACK.search(chunk)
        if not m:
            raise ValueError("path without a slack line")
        cells, seen = [], set()
        for line in chunk[:chunk.index("data arrival time")].splitlines():
            row = si._PATH_ROW.match(line)
            if not row or row.group(4) in ("in", "out"):  # top-level ports, not cells
                continue
            inst = row.group(3).rsplit("/", 1)[0]
            if inst not in seen:
                seen.add(inst)
                cells.append((inst, tier(row.group(4))))
        pe = _PE.search(chunk.split("Endpoint:", 1)[1].split("\n", 1)[0])
        paths.append({"slack": float(m.group(1)), "cells": cells, "pe": pe.group(0) if pe else None})
    if not paths:
        raise ValueError("path report has no paths")
    return paths


def summarize(paths):
    """Per-path tier mix and crossings, plus how many distinct cells the worst paths touch per tier."""
    kinds, crossings, union, pe_kind = Counter(), [], {}, {}
    for p in paths:
        tiers = [t for _, t in p["cells"]]
        kind = "bot" if set(tiers) == {"bot"} else "up" if set(tiers) == {"up"} else "mixed"
        kinds[kind] += 1
        if p["pe"]:
            pe_kind.setdefault(p["pe"], kind)  # report order: the PE's worst path
        crossings.append(sum(a != b for a, b in zip(tiers, tiers[1:])))
        union.update(p["cells"])
    up_share = [sum(t == "up" for _, t in p["cells"]) / len(p["cells"]) for p in paths if p["cells"]]
    return {
        "paths": len(paths),
        "slack_ps": [paths[0]["slack"], paths[-1]["slack"]] if paths else None,
        "kind": dict(kinds),
        "crossings_mean": sum(crossings) / len(crossings) if crossings else None,
        "crossings_max": max(crossings, default=None),
        "upper_share_mean": sum(up_share) / len(up_share) if up_share else None,
        "cells_on_paths": dict(Counter(union.values())),
        "pes_by_worst_path_kind": dict(Counter(pe_kind.values())),
    }


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("stage")
    ap.add_argument("out")
    ap.add_argument("--paths", type=int, default=2000)
    ap.add_argument("--df-up", type=float, default=1.1)
    a = ap.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    state = {"df_bot": 1.0, "df_up": a.df_up, "wf_bot": 1.0, "wf_up": 1.0, "wf_hb": 1.0}
    body = si.TIMING_BODY % {**state, "tiers": si.TIERS_TCL} + PATHS_TCL % {"n": a.paths}
    tcl = out / "census.tcl"
    tcl.write_text(si.render(si.vectorless_activity(), body), encoding="utf-8", newline="\n")
    text, wall, peak = si.docker_runner(a.stage, tcl, out / "sta", timeout_s=3600)
    (out / "census.log").write_text(text, encoding="utf-8", newline="\n")
    parsed = si.parse_log(text)
    if not parsed["end_marker"] or parsed["errors"]:
        raise SystemExit(f"incomplete STA run: {parsed['errors'][:3]}")
    paths = parse_paths(text)
    doc = {"stage": str(a.stage), "df_up": a.df_up, "period_min_ps": parsed["timing"]["period_min_ps"],
           "wall_s": wall, "peak_bytes": peak, **summarize(paths)}
    (out / "census.json").write_text(json.dumps(doc, indent=1) + "\n", encoding="utf-8", newline="\n")
    print(json.dumps({k: v for k, v in doc.items() if k != "stage"}))


if __name__ == "__main__":
    main()
