"""Write and print summary.json for a downloaded D1 run folder."""

import argparse
import importlib.util
import json
import re
import tarfile
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
ARMS = ("f2f", "m3d", "m3d_slow")
CASE = Path("asap7_3D/ibex/openroad")
STAGES = (
    "1_1_yosys", "2_1_floorplan", "2_2_floorplan_io", "2_tritonpart", "2_3d_views",
    "2_3_floorplan_3d", "2_4_floorplan_io", "2_4_floorplan_split", "2_5_place_macro_upper",
    "2_5_place_macro_bottom", "2_6_floorplan_pdn_bottom", "2_6_floorplan_pdn_upper",
    "3_place_init", "3_place_init_upper", "3_place_init_bottom", "3_place_upper", "3_place_bottom",
    "3_3_gp2lg", "3_5_lg_upper", "3_4_lg_bottom", "4_0_cts", "4_1_cts_post", "5_1_grt", "5_2_route", "6_report",
)


def load_parser(name, relative):
    spec = importlib.util.spec_from_file_location(name, ROOT / relative)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


g1 = load_parser("g1_download", "gates/g1/check_download.py")
n3d = load_parser("n3d_summary", "gates/m2/n3d/summarize.py")
bonds = load_parser("m2l_bonds", "gates/m2/m2l/check_bonds.py")


def drc_markers(text):
    markers = list(g1.DRC_BLOCK.finditer(text))
    if g1.DRC_BLOCK.sub("", text).strip():
        raise ValueError("malformed 5_route_drc.rpt")
    return len(markers), sum(m[0].split()[-1] == "hb_layer" for m in markers)


def def_records(text, section, optional=False):
    head = re.search(rf"^{section}\s+(\d+)[ \t]*;[ \t]*$", text, re.M)
    if head is None and optional and not re.search(rf"^{section}\b", text, re.M):
        return []
    end = re.search(rf"^END {section}[ \t]*$", text, re.M)
    if head is None or end is None or head.end() > end.start():
        raise ValueError(f"missing or malformed DEF {section}")
    records = re.split(r"(?<!\\);", text[head.end():end.start()])
    if records[-1].strip() or len(records) - 1 != int(head[1]):
        raise ValueError(f"DEF {section} count mismatch")
    return records[:-1]


def hb_cut_shapes(text):
    if not re.search(r"^END DESIGN\s*\Z", text, re.M):
        raise ValueError("truncated 6_final.def")
    cuts_per_via = {}
    for via in def_records(text, "VIAS", optional=True):
        if bonds.via_uses_bond_layer(via):
            name = via.split()[1]
            rects = re.findall(r"\+\s+RECT\s+hb_layer\b", via)
            rowcol = re.search(r"\+\s+ROWCOL\s+(\d+)\s+(\d+)", via)
            cuts_per_via[name] = len(rects) or (int(rowcol[1]) * int(rowcol[2]) if rowcol else 1)
    placement = re.compile(
        r"\)[ \t]+([^\s();+]+)(?:[ \t]+(?:N|S|E|W|FN|FS|FE|FW)\b)?"
        r"(?:\s+DO\s+(\d+)\s+BY\s+(\d+)\s+STEP\b)?"
    )
    count = 0
    for section in ("NETS", "SPECIALNETS"):
        for net in def_records(text, section, optional=section == "SPECIALNETS"):
            route = bonds.ROUTE_START.search(net)
            if route:
                for name, nx, ny in placement.findall(net[route.end():]):
                    if bonds.is_bond_via(name, cuts_per_via):
                        count += cuts_per_via.get(name, 1) * int(nx or 1) * int(ny or 1)
            count += len(re.findall(r"\+\s*RECT\s+hb_layer\b", net))
    return count


def final_def(archive):
    with tarfile.open(archive, "r:gz") as tar:
        with tar.extractfile((Path("results") / CASE / "6_final.def").as_posix()) as member:
            return member.read().decode("utf-8").replace("\r\n", "\n")


def value(text, pattern):
    matches = re.findall(pattern, text, re.M)
    return n3d._number(matches[0]) if len(matches) == 1 else None


def final_metrics(logs):
    summary = logs / "final_summary.txt"
    metrics = {}
    if summary.is_file():
        text = summary.read_text(encoding="utf-8")
        reported = n3d.final_summary(summary)
        metrics.update(cross_tier_nets=reported["cross_tier_nets"], reported_drc=reported["drc"],
                       wirelength_um=value(text, r"^Wire Length[ \t]+(\S+)[ \t]*$"),
                       core_area_um2=value(text, r"^Core Area[ \t]+(\S+)[ \t]*$"))
    report = logs / "6_report.log"
    if report.is_file():
        text = report.read_text(encoding="utf-8")
        metrics.update(wns_ps=value(text, r"^wns max[ \t]+(\S+)[ \t]*$"),
                       tns_ps=value(text, r"^tns max[ \t]+(\S+)[ \t]*$"),
                       period_min_ps=value(text, r"^core_clock period_min = (\S+) fmax = \S+[ \t]*$"))
    return metrics


def stage_seconds(stage, text):
    if stage == "2_tritonpart":
        stamps = re.findall(r"^(?:INFO|STAT) (\d{4}-\d\d-\d\d \d\d:\d\d:\d\d):", text, re.M)
        if len(stamps) >= 2:
            return (datetime.fromisoformat(stamps[-1]) - datetime.fromisoformat(stamps[0])).total_seconds()
        return None
    elapsed = re.findall(r"^Elapsed:[ \t]+(\S+)[ \t]+CPU:", text, re.M)
    if len(elapsed) != 1 or not re.fullmatch(r"(?:\d+:)?\d+:\d+(?:\.\d+)?", elapsed[0]):
        return None
    return sum(float(part) * 60**i for i, part in enumerate(reversed(elapsed[0].split(":"))))


def peak_mib(path):
    samples = [line.split() for line in path.read_text(encoding="utf-8").splitlines()]
    if samples and all(len(row) == 2 and all(token.isdecimal() for token in row) for row in samples):
        return max(int(row[1]) for row in samples)
    return None


def lef_hash(path, arm):
    name = "asap7_tech_1x_2A6M7M" + ("_add" if arm.startswith("f2f") else "") + ".lef"
    hashes = g1.read_hashes(g1.text(path), base_names=False)
    if hashes and set(hashes) == {name} and hashes[name] == g1.sha256(path.parent / name):
        return hashes[name]
    return None


def arm_row(run, arm):
    record = run / "record" / arm
    logs = record / "flow_logs" / CASE
    drc = record / "flow_reports" / CASE / "5_route_drc.rpt"
    archive = record / "flow_results.tgz"
    rc = g1.text(record / "exit_status.txt")
    reason = (g1.text(record / "stop_reason.txt") or "").strip()
    if rc and rc.strip() == "skipped" and reason:
        return {"arm": arm, "status": "skipped", "rc": None, "reason": reason}

    missing, invalid = [], []

    def read(path, parse):
        try:
            return parse(path)
        except FileNotFoundError as error:
            missing.append(Path(error.filename).name if error.filename else path.name)
        except (OSError, ValueError, KeyError, EOFError, tarfile.TarError) as error:
            invalid.append(f"{path.name}: {error}")
        return None

    required = (record / "exit_status.txt", logs / "final_summary.txt", logs / "6_report.log")
    missing.extend(path.name for path in required if not path.is_file())
    stages = {stage: read(logs / f"{stage}.log", lambda path: stage_seconds(stage, path.read_text(encoding="utf-8")))
              for stage in STAGES}
    drc_counts = read(drc, lambda path: drc_markers(path.read_text(encoding="utf-8")))
    metrics = final_metrics(logs)
    total, hb = drc_counts or (None, None)
    if total is not None and total != metrics.get("reported_drc"):
        invalid.append("final_summary.txt DRC total differs from 5_route_drc.rpt")
    numeric = {"rc": int(rc) if rc and rc.strip().isascii() and rc.strip().isdecimal() else None,
               "peak_ram_mib": read(record / "memory.log", peak_mib),
               "drc_markers_total": total, "drc_markers_hb_layer": hb,
               "hb_layer_cut_shapes": read(archive, lambda path: hb_cut_shapes(final_def(path))),
               **{key: metrics.get(key) for key in ("cross_tier_nets", "wns_ps", "tns_ps", "period_min_ps",
                                                    "wirelength_um", "core_area_um2")}}
    # r3 lets post-repair overflow through (-allow_congestion): GRT-0115 marks an arm that used it
    congested = read(logs / "5_1_grt.log", lambda path: "[WARNING GRT-0115]" in path.read_text(encoding="utf-8"))
    digest = read(record / "tech_lef.sha256", lambda path: lef_hash(path, arm))
    invalid.extend(key for key, val in numeric.items() if val is None)
    invalid.extend(f"stage_seconds.{stage}" for stage, val in stages.items() if val is None or val < 0)
    if digest is None:
        invalid.append("tech_lef_sha256")
    status = "incomplete" if missing or invalid else ("failed" if numeric["rc"] else "ok")
    return {"arm": arm, "status": status, **numeric, "grt_congested": congested, "stage_seconds": stages,
            "tech_lef_sha256": digest,
            "reason": reason or None, "missing": sorted(set(missing)), "invalid": invalid}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run", type=Path)
    parser.add_argument("--arms", nargs="+", default=ARMS, help=f"the run's arms (default r1/r2: {' '.join(ARMS)})")
    args = parser.parse_args(argv)
    rows = [arm_row(args.run, arm) for arm in args.arms]
    body = json.dumps(rows, indent=2, allow_nan=False) + "\n"
    (args.run / "summary.json").write_text(body, encoding="utf-8", newline="\n")
    print(body, end="")
    return int(any(row["status"] in {"incomplete", "failed"} for row in rows))


if __name__ == "__main__":
    raise SystemExit(main())
