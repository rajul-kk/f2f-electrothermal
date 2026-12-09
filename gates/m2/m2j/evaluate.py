"""M2j arm A evaluator: M2g's inverted-orientation Ibex flow with the hybrid-bond pitch set to 0.200 um via M2c's
tech-LEF patch mechanism (`platforms/asap7_3D/config.mk` and `HB_LAYER_SPACING_UM=0.968` unchanged, as M2c).

    PYTHONPATH=gates/g5/runs/otsnap python -B gates/m2/m2j/evaluate.py RUN_DIR OUT   -> OUT/result.json (+ stages)

RUN_DIR is the downloaded Kaggle output of run_m2j.sh (record/, flow_results.tgz, flow_logs.tgz) plus launch.json.
Design: `gates/m2/m2j/draft.md`; owner decision 18: PASS iff 0 final `hb_layer` DRC markers (non-bond markers are
reported, not barred). Computes two verdicts side by side:
  - `hb_layer_markers_zero`: PASS iff final Ibex `hb_layer` DRC markers == 0 (active bar);
  - `all_markers_zero`: PASS iff total final Ibex DRC markers == 0 (all layers and rules).
`BAR_MODE` selects the gate's active bar (defaults to `"hb_layer_markers_zero"`).

Reported, not barred: DRC markers split into `hb_layer` and `non_hb_layer` (totals, by type, and by layer); TT 25 C
period at df_up 1.10 and 1.00 (G4c's state runner, vectorless, as M2g/M2h), recovery against M2a, bond via count,
and delta vs M2g. G1b anchors (1574.83, 1725.61 ps) are re-measured on G4c's stage and required to equal M2a's and
M2f's (mismatch -> INVALID).

INVALID when a control fails: M2g's controls (M2b v2's sealed download controls with S8 config.mk, scaled upper libs,
split pass-through, TritonPart's own partition equal to G1b's/M2g's and final, orientation patch line 897,
2_3d_views.log, 2_4_floorplan_io.log and 2_3_floorplan_3d.v inverted tier counts), plus the LEF before/after checks,
diff and bytes (`tech_lef_after.lef`), `5_1_grt.log` and `6_report.log` showing the patched LEF loaded,
`5_route_drc.rpt` present and reconciling with `final_route_drc.tsv`, `final_summary.txt` and `5_2_route.log`, S8 RCX
rules verified, and bond vias >= cross-tier nets > 0.
"""
from collections import Counter
import importlib.util
import json
import math
import re
import sys
import tarfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "m2e"))   # diag.py, as M2g/M2h
_spec_g = importlib.util.spec_from_file_location("m2g_evaluate_for_m2j", HERE.parent / "m2g" / "evaluate.py")
m2g = importlib.util.module_from_spec(_spec_g)   # private M2g/M2f/M2e/M2b chain
_spec_g.loader.exec_module(m2g)
m2f, m2e, m2b = m2g.m2f, m2g.m2e, m2g.m2b
download = m2b.g1.download

_spec_c = importlib.util.spec_from_file_location("m2c_evaluate_for_m2j", HERE.parent / "m2c" / "evaluate.py")
m2c = importlib.util.module_from_spec(_spec_c)   # reuse M2c's LEF check constants
_spec_c.loader.exec_module(m2c)

# Single named constant selecting the gate's active bar (owner decision 18: hb_layer markers == 0).
BAR_MODE = "hb_layer_markers_zero"   # "hb_layer_markers_zero" or "all_markers_zero"
BAR_DESCRIPTIONS = {
    "all_markers_zero": "ibex final DRC markers == 0 (all layers)",
    "hb_layer_markers_zero": "ibex final hb_layer DRC markers == 0",
}
PITCH_UM = 0.200
RUNNER_SHA256 = "ebd9a6dc1023af24ac707088753bb928b8f1a4a2f75cc054e35118c598ea1ca6"   # run_m2j.sh

# Tech LEF patch (S8 -> 0.200 um pitch: 0.032 cut + 0.168 spacing; via array 0.2 BY 0.2).
LEF_BEFORE_SHA256 = "81f54ec5bcb06fa7dbb03d5036a65bac7f3231cb41485ce26e34ab242110bd1d"
LEF_AFTER = ("tech_lef_after.lef", "ad8c541d2549c36e5f85aaa4b1f9ae29c675b39ab1c9631a580f1f951693310e")
LEF_DIFF = ("476c476\n<   SPACING 0.968 ;\n---\n>   SPACING 0.168 ;\n"
            "1022c1022\n<     SPACING 1.0 BY 1.0 ;\n---\n>     SPACING 0.2 BY 0.2 ;\n"
            "1080c1080\n<   SAMENET hb_layer hb_layer 0.968 ;\n---\n>   SAMENET hb_layer hb_layer 0.168 ;\n")

GRT_LOG = m2b.IBEX_LOGS + "5_1_grt.log"
ROUTE_LOG = m2b.IBEX_LOGS + "5_2_route.log"
DRC_REPORT = "flow_reports/asap7_3D/ibex/openroad/5_route_drc.rpt"
DRC_TSV = "final_route_drc.tsv"
FINAL_ODB = m2b.RESULTS + "6_final.odb"
M2G = HERE.parent / "record" / "2026-11-30_m2g_v1" / "result.json"
M2G_SHA256 = "ac49a3dabf0559505fe39d903efc740134f766eae3e83b1b4be337c3fb6f6190"
M2G_FINAL_ODB_SHA256 = "3334bf4311147fb7138f1794218f81fd9a41e32c89a7991400685acafdc00151"

m2b.RUN_ID = {"run": r"m2j-a-v1-r\d+(-a2)?"}
m2b.SCRIPT_SHA256 = {"run_m2j.sh": RUNNER_SHA256,
                     **{n: d for n, d in m2b.SCRIPT_SHA256.items() if n != "run_m2g.sh"}}
m2b.READ = tuple(dict.fromkeys((*m2b.READ, *m2c.LEF_CHECKS, "hb_spacing_patch.diff", LEF_AFTER[0],
                                DRC_TSV, GRT_LOG, ROUTE_LOG, DRC_REPORT)))


def parse_drc_report(report_text):
    """Parse an OpenROAD 5_route_drc.rpt using G1's marker patterns, split into hb_layer and non_hb_layer."""
    heads = len(download.DRC_HEAD.findall(report_text))
    matches = list(download.DRC_BLOCK.finditer(report_text))
    if heads != len(matches):
        raise ValueError(f"DRC report has {heads} headers vs {len(matches)} complete markers")
    if download.DRC_BLOCK.sub("", report_text).strip():
        raise ValueError("DRC report has lines outside complete markers")
    by_type = Counter()
    by_layer_and_rule = {}
    marker_types = []
    for m in matches:
        rule = m[1].strip()
        layer = m[0].splitlines()[-1].split()[-1]
        marker_types.append(rule)
        by_type[rule] += 1
        by_layer_and_rule.setdefault(layer, Counter())[rule] += 1
    layers = {k: dict(v) for k, v in by_layer_and_rule.items()}
    hb_by_type = dict(layers.get("hb_layer", {}))
    non_hb_layers = {k: v for k, v in layers.items() if k != "hb_layer"}
    non_hb_by_type = dict(sum((Counter(v) for v in non_hb_layers.values()), Counter()))
    return {
        "count": len(matches),
        "by_type": dict(by_type),
        "by_layer_and_rule": layers,
        "hb_layer_markers": sum(hb_by_type.values()),
        "non_hb_layer_markers": sum(non_hb_by_type.values()),
        "hb_layer_by_type": hb_by_type,
        "non_hb_layer_by_type": non_hb_by_type,
        "non_hb_layer_by_layer_and_rule": non_hb_layers,
        "marker_types": marker_types,
    }


def ibex_drc_count(tsv_text):
    """Return the integer Ibex DRC count from final_route_drc.tsv, or None if malformed."""
    rows = [line.split("\t") for line in (tsv_text or "").splitlines() if line.strip()]
    if len(rows) != 1 or len(rows[0]) != 2 or rows[0][0] != "ibex" or not re.fullmatch(r"[0-9]+", rows[0][1]):
        return None
    return int(rows[0][1])


def route_hb_markers(tail):
    """Sum the bond-layer column of the route log's final Viol/Layer table (already checked by route_rules)."""
    rows = tail.lstrip("\r\n").splitlines()
    layers = rows[0].split()[1:]
    if "hb..er" not in layers:    # the route log truncates hb_layer to 6 characters
        return 0
    col, total = layers.index("hb..er"), 0
    for row in rows[1:]:
        if not row.strip() or row.startswith("["):
            break
        total += int(row[15:].split()[col])
    return total


def drc_controls(run):
    """Verify Ibex DRC evidence (5_route_drc.rpt required even when 0 markers) and return (problems, info_or_None)."""
    rec = run / "record"
    bad = []
    tsv_text = download.text(rec / DRC_TSV)
    count = ibex_drc_count(tsv_text)
    if count is None:
        bad.append(f"record/{DRC_TSV} does not give one integer ibex DRC count")
    report_path = rec / DRC_REPORT
    report_text = download.text(report_path) if report_path.is_file() else None
    if report_text is None:
        bad.append(f"ibex: missing or unreadable DRC report record/{DRC_REPORT}")
    summary_text = download.text(rec / m2b.SUMMARY)
    route_text = download.text(rec / ROUTE_LOG)
    extraction_text = download.text(rec / m2b.REPORT)
    if summary_text is None or route_text is None or extraction_text is None:
        bad.append("ibex: missing or unreadable summary, route or extraction log")
        return bad, None

    if {line for line in extraction_text.splitlines() if line.startswith(download.RCX_PREFIX)} != {download.RCX_LINE}:
        bad.append("ibex: 6_report.log does not verify the S8 RCX rules and 15 routing layers")

    parsed = None
    if report_text is not None:
        try:
            parsed = parse_drc_report(report_text)
        except ValueError as e:
            bad.append(f"ibex: {e}")

    routes = list(download.ROUTE_DRC.finditer(route_text))
    last = routes[-1] if routes else None
    summary_counts = download.SUMMARY_DRC.findall(summary_text)
    if count is not None:
        if summary_counts != [str(count)] or last is None or last[1] != str(count):
            bad.append(f"ibex: final_route_drc.tsv count {count} differs from summary {summary_counts} or "
                       f"route log's last count {last[1] if last else None}")
        if parsed is not None and parsed["count"] != count:
            bad.append(f"ibex: DRC report has {parsed['count']} markers, not the {count} in final_route_drc.tsv")
    if parsed is not None and last is not None:
        try:
            route_hist = download.route_rules(route_text[last.end():])
        except ValueError as e:
            bad.append(f"ibex: {e}")
        else:
            report_hist = download.report_rules(parsed["marker_types"])
            if route_hist is not None and route_hist != report_hist:
                bad.append(f"ibex: DRC report rule histogram {dict(report_hist)} differs from route log "
                           f"{dict(route_hist)}")
            route_hb = None if route_hist is None else route_hb_markers(route_text[last.end():])
            if route_hb is not None and route_hb != parsed["hb_layer_markers"]:
                bad.append(f"ibex: route log's hb_layer column {route_hb} differs from the DRC report's "
                           f"{parsed['hb_layer_markers']} hb_layer markers")

    scores, breakdown = None, None
    try:
        scores, breakdown = m2b.g1.final_summary(summary_text, "ibex")
    except ValueError as e:
        bad.append(f"ibex: malformed final summary: {e}")
    else:
        crossing = breakdown["Upper_Bottom"] + breakdown["Upper_Bottom_IO"]
        if not 0 < crossing <= scores["bond_vias"]:
            bad.append(f"ibex has {scores['bond_vias']} inter-tier vias for {crossing} nets joining both tiers")

    if bad or parsed is None or scores is None:
        return bad, None
    return [], {
        "drc_markers": parsed["count"],
        "hb_layer_markers": parsed["hb_layer_markers"],
        "non_hb_layer_markers": parsed["non_hb_layer_markers"],
        "drc_by_type": parsed["by_type"],
        "drc_by_layer_and_rule": parsed["by_layer_and_rule"],
        "hb_layer_by_type": parsed["hb_layer_by_type"],
        "non_hb_layer_by_type": parsed["non_hb_layer_by_type"],
        "non_hb_layer_by_layer_and_rule": parsed["non_hb_layer_by_layer_and_rule"],
        "bond_vias": scores["bond_vias"],
        "cross_tier_breakdown": breakdown,
        "scores": scores,
    }


def check(run):
    """Problems that make the run INVALID; empty list: valid. Download/seal checks stop early as in M2g/M2h;
    otherwise every post-seal failure is reported together (L127)."""
    base = m2b.controls(run, "run")
    if base:
        return base
    bad = list(m2g.check(run))
    rec = run / "record"
    exact = {**{n: (t.encode(), f"{n}: the tech LEF before or after the patch differs from its pin")
                for n, t in m2c.LEF_CHECKS.items()},
             "hb_spacing_patch.diff": (LEF_DIFF.encode(),
                                       "hb_spacing_patch.diff is not the three registered 0.200 um spacing lines")}
    for name, (pin, problem) in exact.items():
        try:
            if (rec / name).read_bytes() != pin:
                bad.append(problem)
        except OSError as e:
            bad.append(f"{name} unreadable: {type(e).__name__}: {e}")
    try:
        if m2b.sha256((rec / LEF_AFTER[0]).read_bytes()) != LEF_AFTER[1]:
            bad.append(f"{LEF_AFTER[0]}: the patched tech LEF's bytes differ from the registered hash")
    except OSError as e:
        bad.append(f"{LEF_AFTER[0]} unreadable: {type(e).__name__}: {e}")
    for log in (GRT_LOG, m2b.REPORT):
        try:
            if m2c.LEF_LOADED not in (rec / log).read_text(encoding="utf-8"):
                bad.append(f"{log} does not show the patched tech LEF loaded")
        except OSError as e:
            bad.append(f"{log} unreadable: {type(e).__name__}: {e}")
    drc_bad, _ = drc_controls(run)
    bad.extend(drc_bad)
    return bad


def main(run, out):
    if BAR_MODE not in BAR_DESCRIPTIONS:
        raise ValueError(f"unknown BAR_MODE {BAR_MODE!r}; choose from {sorted(BAR_DESCRIPTIONS)}")
    run, out = Path(run), Path(out)
    if out.exists():
        raise SystemExit(f"{out} exists: use a new directory")
    out.mkdir(parents=True)
    rows = {r["state"]: r for r in json.loads(m2e.pinned(m2b.M2A, m2b.M2A_SHA256))["rows"]}
    p_base_m2a, p_m2a_m2a = rows["df_up_1"]["period_min_ps"], rows["df_up_1.1"]["period_min_ps"]
    ref_m2f = json.loads(m2e.pinned(m2g.M2F, m2g.M2F_SHA256))
    ref_m2g = json.loads(m2e.pinned(M2G, M2G_SHA256))
    p_ctl = ref_m2f["reported"]["control_p_ps"]
    problems = check(run)
    doc = {"bar_mode": BAR_MODE, "bar": BAR_DESCRIPTIONS[BAR_MODE], "arm": "A", "pitch_um": PITCH_UM,
           "factor": m2b.FACTOR, "problems": problems, "verdict": "INVALID"}
    if not problems:
        _, drc_info = drc_controls(run)
        with tarfile.open(run / "flow_results.tgz", "r:gz") as tar:
            odb_sha = m2b.sha256(tar.extractfile(FINAL_ODB).read())
        m2b.dp.verify_stage()
        base = {f: m2b.period(m2b.dp.STAGE_DIR, out, f) for f in (1.0, m2b.FACTOR)}
        p_base, p_m2a = base[1.0]["period_min_ps"], base[m2b.FACTOR]["period_min_ps"]
        stage = m2b.build_stage(run, out, "run")
        new = {f: m2b.period(stage, out, f) for f in (m2b.FACTOR, 1.0)}
        (out / "diag").mkdir()
        p_new = new[m2b.FACTOR]["period_min_ps"]
        scores = drc_info["scores"]
        doc.update({
            "drc_markers": drc_info["drc_markers"],
            "hb_layer_drc_markers": drc_info["hb_layer_markers"],
            "non_hb_layer_drc_markers": drc_info["non_hb_layer_markers"],
            "p_base_ps": p_base, "p_m2a_ps": p_m2a, "p_new_ps": p_new,
            "reported": {
                "drc_by_type": drc_info["drc_by_type"],
                "drc_by_layer_and_rule": drc_info["drc_by_layer_and_rule"],
                "drc_split": {
                    "hb_layer_markers": drc_info["hb_layer_markers"],
                    "non_hb_layer_markers": drc_info["non_hb_layer_markers"],
                    "hb_layer_by_type": drc_info["hb_layer_by_type"],
                    "non_hb_layer_by_type": drc_info["non_hb_layer_by_type"],
                    "non_hb_layer_by_layer_and_rule": drc_info["non_hb_layer_by_layer_and_rule"],
                },
                "bond_vias": drc_info["bond_vias"],
                "cross_tier_breakdown": drc_info["cross_tier_breakdown"],
                **{f"df_up_{f:g}_on_run_layout": new[f] for f in new},
                "control_m2f_ctl_p_ps": p_ctl, "control_m2f_ctl_recovery": ref_m2f["reported"]["control_recovery"],
                "gain_over_control_ps": p_ctl - p_new,
                "m2g_p_new_ps": ref_m2g["p_new_ps"], "m2g_recovery": ref_m2g["recovery"],
                "delta_vs_m2g_ps": p_new - ref_m2g["p_new_ps"],
                "m2f_p_new_ps": ref_m2f["p_new_ps"],
                "swap_probe_fixed_layout_ps": m2g.SWAP_PROBE_PS,
                "final_odb_sha256": odb_sha, "m2g_final_odb_sha256": M2G_FINAL_ODB_SHA256,
                "diag_df_up_1.0": m2f.diag.run("run", stage, out / "diag"),
                "flow_final_metrics_ff_run": {k: str(v) for k, v in scores.items()},
            },
        })
        if (p_base, p_m2a) != (p_base_m2a, p_m2a_m2a) or (p_base, p_m2a) != (ref_m2f["p_base_ps"], ref_m2f["p_m2a_ps"]):
            doc["problems"].append(f"G1b's periods {p_base}, {p_m2a} differ from M2a's or M2f's")
        elif not all(map(math.isfinite, (p_base, p_m2a, p_new))) or p_m2a <= p_base:
            doc["problems"].append("a period is not finite or G1b's layout shows no loss")
        else:
            doc["recovery"] = (p_m2a - p_new) / (p_m2a - p_base)
            verdicts = {
                "all_markers_zero": "PASS" if doc["drc_markers"] == 0 else "FAIL",
                "hb_layer_markers_zero": "PASS" if doc["hb_layer_drc_markers"] == 0 else "FAIL",
            }
            doc["verdicts"] = verdicts
            doc["verdict"] = verdicts[BAR_MODE]
    (out / "result.json").write_text(json.dumps(m2b._finite(doc), indent=1, allow_nan=False) + "\n",
                                     encoding="utf-8", newline="\n")
    print(json.dumps({k: doc[k] for k in ("verdict", "problems")}
                     | {"verdicts": doc.get("verdicts"), "drc_markers": doc.get("drc_markers"),
                        "hb_layer_drc_markers": doc.get("hb_layer_drc_markers"),
                        "non_hb_layer_drc_markers": doc.get("non_hb_layer_drc_markers"),
                        "recovery": doc.get("recovery")}))


if __name__ == "__main__":
    main(*sys.argv[1:3])
