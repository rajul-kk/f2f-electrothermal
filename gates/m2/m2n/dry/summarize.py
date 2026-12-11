"""Summarise a downloaded M2n dry-run record (tpu unswapped, full routing, 1.00x then 1.10x upper-tier derate)
and optionally measure TT 25 C min periods the exact same way M2g measures them (G4c state runner, vectorless,
with M2a's upper-cell derate via gates/g4c/sta_ir.py).

    python -B gates/m2/m2n/dry/summarize.py gates/m2/m2n/dry/runs/m2n-dry-v1-r1
    python -B gates/m2/m2n/dry/summarize.py gates/m2/m2n/dry/runs/m2n-dry-v1-r1 --measure-tt gates/m2/m2n/dry/runs/tt-v1
"""
import argparse
import hashlib
import importlib.util
import json
import math
import re
import shutil
import sys
import tarfile
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]


def _load(name, path):
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


if str(ROOT / "gates" / "g1") not in sys.path:
    sys.path.insert(0, str(ROOT / "gates" / "g1"))

p1 = _load("_m2n_probe1_summarize", HERE.parent / "probe1" / "summarize.py")
p2 = _load("_m2n_probe2_summarize", HERE.parent / "probe2" / "summarize.py")
wd = _load("_m2n_probe2_watchdog", HERE.parent / "probe2" / "drt_watchdog.py")
g1_dl = _load("_m2n_g1_check_download", ROOT / "gates" / "g1" / "check_download.py")
g1 = _load("_m2n_g1_evaluate", ROOT / "gates" / "g1" / "evaluate.py")

ARMS = (("1p00", "1.00x"), ("1p10", "1.10x"))
STAGES = p2.STAGES + (("6_report.log", "final"),)
STAGE_GROUP = dict(STAGES)

STEP_START = re.compile(r"^\[(\S+)\] start tpu_asap7_3D_(1p00|1p10) ", re.M)
STEP_END = re.compile(r"^\[(\S+)\] end tpu_asap7_3D_(1p00|1p10) rc=(\d+) after (\d+)s$", re.M)
_NUM = r"[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?"
PMIN_RE = re.compile(rf"^(\S+)\s+period_min\s*=\s*({_NUM})\s+fmax\s*=\s*({_NUM})", re.M)
FLOW_DONE_MARK = "[run] flow completed for asap7_3D/tpu (openroad)"
SEAL_HEADER_RE = re.compile(r"^M2n Dry record complete: (m2n-dry-v1-r\d+)$")
SEAL_ENTRY_RE = re.compile(r"^([0-9a-f]{64})  (.+)$")

# Pinned G4c TT 25 C ASAP7 RVT stage libraries (same pin as gates/g4c/dry_probe.py:80-81).
G3_STAGE_DIR = ROOT / "gates" / "g3" / "record" / "2026-11-23_power_v3" / "stage"
G3_STAGE_SHA = ROOT / "gates" / "g3" / "record" / "2026-11-23_power_v3" / "stage.sha256"
G3_STAGE_LIST_SHA = "2293648fc2b821060f0a55070604251846a63cc284a4fd9722f5c5edf0ad78a6"
TPU_RESULTS = "results/asap7_3D/tpu/openroad/"
FINAL_FILES = ("6_final.odb", "6_final.sdc", "6_final.spef")
FACTOR = 1.10


def _sha256_bytes(data):
    return hashlib.sha256(data).hexdigest()


def parse_arm_rcs(rc_txt):
    """{arm: rc} from rs_lib.sh's rc.txt for tpu_asap7_3D_{1p00,1p10}, last line per arm winning."""
    out = {}
    prefix = "tpu_asap7_3D_"
    for line in rc_txt.splitlines():
        name, _, code = line.partition(" ")
        code = code.strip()
        if name.startswith(prefix) and code:
            arm = name[len(prefix):]
            if code in p1.RC_CODE:
                out[arm] = p1.RC_CODE[code]
            elif code.isdigit():
                out[arm] = int(code)
    return out


def parse_stop_reason_file(path):
    """Read record/stop_reason_<arm>.txt; returns (reason, detail) or (None, None)."""
    p = Path(path)
    if not p.is_file():
        return None, None
    kv = {}
    for line in p.read_text(encoding="utf-8", errors="replace").splitlines():
        if ":" in line:
            k, _, v = line.partition(":")
            kv[k.strip()] = v.strip()
    return kv.get("reason", "stopped"), kv.get("detail")


def parse_ff_period_min(text):
    """Extract (clock_name, period_min_ps, fmax_MHz) from OpenROAD 6_report.log."""
    m = PMIN_RE.search(text)
    if not m:
        return None, None, None
    return m.group(1), float(m.group(2)), float(m.group(3))


def parse_drc_report(report_text):
    """Parse OpenROAD 5_route_drc.rpt using G1's marker patterns, split into hb_layer and non_hb_layer."""
    if not report_text.strip():
        return {"total": 0, "hb_layer": 0, "non_hb_layer": 0, "by_layer": {}}
    heads = len(g1_dl.DRC_HEAD.findall(report_text))
    matches = list(g1_dl.DRC_BLOCK.finditer(report_text))
    if heads != len(matches):
        raise ValueError(f"DRC report has {heads} headers vs {len(matches)} complete markers")
    if g1_dl.DRC_BLOCK.sub("", report_text).strip():
        raise ValueError("DRC report has lines outside complete markers")
    by_layer = {}
    for m in matches:
        rule = m[1].strip()
        layer = m[0].splitlines()[-1].split()[-1]
        by_layer.setdefault(layer, Counter())[rule] += 1
    layers = {k: dict(v) for k, v in by_layer.items()}
    hb_count = sum(layers.get("hb_layer", {}).values())
    return {
        "total": len(matches),
        "hb_layer": hb_count,
        "non_hb_layer": len(matches) - hb_count,
        "by_layer": layers,
    }


def _read_hashes_file(path):
    p = Path(path)
    if not p.is_file():
        return None
    out = {}
    for line in p.read_text(encoding="utf-8", errors="replace").splitlines():
        parts = line.split(maxsplit=1)
        if len(parts) == 2:
            out[parts[1].lstrip("*")] = parts[0]
    return out


def _read_evidence_issues(path):
    p = Path(path)
    if not p.is_file():
        return []
    issues = []
    for line in p.read_text(encoding="utf-8", errors="replace").splitlines():
        if ": FAIL" in line or ": MISSING" in line:
            issues.append(line.strip())
    return issues


def verify_record_seal(run):
    """Verify record/complete.txt exists, has a valid header, and every sealed file matches its SHA-256.

    Returns (run_id, sealed_dict). Raises ValueError on missing/malformed seal or any hash mismatch.
    """
    run = Path(run)
    seal_path = run / "record" / "complete.txt"
    if not seal_path.is_file():
        raise ValueError(f"missing record seal: {seal_path}")
    lines = seal_path.read_text(encoding="utf-8", errors="replace").splitlines()
    if not lines:
        raise ValueError("record/complete.txt is empty")
    hm = SEAL_HEADER_RE.fullmatch(lines[0])
    if not hm:
        raise ValueError(f"invalid record/complete.txt header: {lines[0]!r}")
    run_id = hm.group(1)
    sealed = {}
    for line in lines[1:]:
        m = SEAL_ENTRY_RE.fullmatch(line)
        if not m:
            raise ValueError(f"malformed line in record/complete.txt: {line!r}")
        digest, rel = m.group(1), m.group(2).lstrip("*")
        sealed[rel] = digest
    for req in ("record/steps.log", "record/rc.txt", "record/exit_status.txt"):
        if req not in sealed:
            raise ValueError(f"record/complete.txt does not seal required file {req}")
    bad = []
    for rel, expected in sealed.items():
        fp = run / rel
        if not fp.is_file():
            bad.append(f"missing {rel}")
        elif _sha256_bytes(fp.read_bytes()) != expected:
            bad.append(f"sha256 mismatch for {rel}")
    if bad:
        raise ValueError("record seal verification failed: " + "; ".join(bad[:5]))
    return run_id, sealed


def verify_arm_for_tt(run, arm, sealed, summary_data):
    """Verify an arm's sealed archive hash and clean completion before measuring TT 25 C periods.

    Returns (ok, reasons, archive_path).
    """
    run = Path(run)
    reasons = []
    arm_summary = summary_data["arms"][arm]["summary"]
    if arm_summary["rc"] != 0:
        reasons.append(f"rc={arm_summary['rc']}")
    if not arm_summary["drt_complete"]:
        reasons.append("DRT incomplete (missing DRT-0198)")
    if not arm_summary["final_complete"]:
        reasons.append("ord-final incomplete (missing 6_report.log / final_summary.txt / period_min)")
    if arm_summary["stop_reason"] != "none":
        reasons.append(f"stop_reason={arm_summary['stop_reason']}")

    # Every file used to establish clean completion must be listed in (and therefore hash-verified by) complete.txt.
    required_sealed = (
        f"record/arm_{arm}/flow_logs/asap7_3D/tpu/openroad/5_2_route.log",
        f"record/arm_{arm}/flow_logs/asap7_3D/tpu/openroad/6_report.log",
        f"record/arm_{arm}/flow_logs/asap7_3D/tpu/openroad/final_summary.txt",
    )
    for rel in required_sealed:
        if rel not in sealed:
            reasons.append(f"{rel} is not sealed in record/complete.txt")

    sha_rel = f"record/flow_results_{arm}.sha256"
    archive_name = f"flow_results_{arm}.tgz"
    archive_path = run / archive_name
    if sha_rel not in sealed:
        reasons.append(f"{sha_rel} is not sealed in record/complete.txt")
    else:
        hashes = _read_hashes_file(run / sha_rel) or {}
        expected_archive_sha = hashes.get(archive_name)
        if not expected_archive_sha:
            reasons.append(f"{sha_rel} lacks digest for {archive_name}")
        elif not archive_path.is_file():
            reasons.append(f"missing {archive_name}")
        elif _sha256_bytes(archive_path.read_bytes()) != expected_archive_sha:
            reasons.append(f"{archive_name} sha256 differs from sealed {sha_rel}")
        else:
            try:
                with tarfile.open(archive_path, "r:gz") as tar:
                    names = set(tar.getnames())
                missing_members = [f for f in FINAL_FILES if (TPU_RESULTS + f) not in names]
                if missing_members:
                    reasons.append(f"{archive_name} missing final timing members: {missing_members}")
            except (OSError, tarfile.TarError) as exc:
                reasons.append(f"{archive_name} unreadable: {exc}")

    return (len(reasons) == 0), reasons, archive_path


def summarize_arm(rec, arm, derate_label, starts, ends, rcs, base_mem):
    arm_dir = rec / f"arm_{arm}"
    logs = arm_dir / "flow_logs" / "asap7_3D" / "tpu" / "openroad"
    texts = {p.name: p.read_text(encoding="utf-8", errors="replace") for p in sorted(logs.glob("*.log"))} \
        if logs.is_dir() else {}
    partial = sorted(p.name[:-4] for p in logs.glob("*.log.tmp") if p.name[:-4] not in texts) if logs.is_dir() else []
    partial_set = set(partial)
    texts.update({name: (logs / f"{name}.tmp").read_text(encoding="utf-8", errors="replace") for name in partial})

    grt_text = texts.get("5_1_grt.log", "")
    drt_text = texts.get("5_2_route.log", "")
    rep_text = texts.get("6_report.log", "")
    grt = p2.parse_grt_log(grt_text)
    drt = wd.parse_drt_log(drt_text)
    ff_clk, ff_pmin, ff_fmax = parse_ff_period_min(rep_text)

    ff_scores = None
    ff_summary_err = None
    summary_path = logs / "final_summary.txt"
    if summary_path.is_file():
        try:
            ff_scores, _ = g1.final_summary(summary_path.read_text(encoding="utf-8", errors="replace"), "tpu")
        except ValueError as exc:
            ff_summary_err = str(exc)

    drc_split = None
    drc_err = None
    drc_rpt = arm_dir / "flow_reports" / "asap7_3D" / "tpu" / "openroad" / "5_route_drc.rpt"
    if drc_rpt.is_file():
        try:
            drc_split = parse_drc_report(drc_rpt.read_text(encoding="utf-8", errors="replace"))
        except ValueError as exc:
            drc_err = str(exc)

    final_complete = (
        "6_report.log" in texts
        and "6_report.log" not in partial_set
        and ff_scores is not None
        and ff_pmin is not None
    )

    ordered = [name for name, _ in STAGES if name in texts] + sorted(name for name in texts if name not in STAGE_GROUP)
    stages = []
    for name in ordered:
        costs = p1.stage_costs(texts[name])
        if not costs and name not in STAGE_GROUP:
            continue
        if name == "5_2_route.log":
            status = "complete" if drt["complete"] else "interrupted"
        elif name == "6_report.log":
            status = "partial" if name in partial_set else ("complete" if final_complete else "interrupted")
        else:
            status = "partial" if name in partial_set else "complete"
        stages.append({
            "stage": name,
            "group": STAGE_GROUP.get(name, "other"),
            "elapsed_s": round(sum(s for s, _ in costs), 2) if costs else None,
            "peak_MiB": round(max(p for _, p in costs)) if costs else None,
            "status": status,
        })

    def group_stats(grp):
        rows = [r for r in stages if r["group"] == grp and r["elapsed_s"] is not None]
        if not rows:
            return None, None
        return round(sum(r["elapsed_s"] for r in rows)), max(r["peak_MiB"] for r in rows)

    fe_s, _ = group_stats("frontend_pdn")
    pl_s, pl_peak = group_stats("placement")
    cts_s, cts_peak = group_stats("cts")
    grt_s, grt_peak = group_stats("grt")
    drt_s, drt_peak = group_stats("drt")
    fin_s, fin_peak = group_stats("final")

    completed_iters = [it for it in drt["iterations"] if it["complete"]]
    last_viol = next((it["violations"] for it in reversed(drt["iterations"]) if it["violations"] is not None), None)
    drt_log_peaks = [it["peak_MB"] for it in drt["iterations"] if it["peak_MB"] is not None]
    if drt["total_peak_MB"] is not None:
        drt_log_peaks.append(drt["total_peak_MB"])

    die = p1.DIE.search(texts.get("2_3_floorplan_3d.log", ""))
    cut = p1.CUT.search(texts.get("2_tritonpart.log", ""))
    secs, t_end = ends.get(arm, (None, None))
    run_log = arm_dir / "flow_run_logs" / "asap7_3D" / "ord" / "run" / "tpu_run.log"
    flow_completed = run_log.is_file() and FLOW_DONE_MARK in run_log.read_text(encoding="utf-8", errors="replace")

    stop_reason, stop_detail = parse_stop_reason_file(rec / f"stop_reason_{arm}.txt")
    arm_mem = list(base_mem) + p2.read_ram_samples(rec / f"watchdog_memory_{arm}.log")
    window = [mib for t, mib in arm_mem if arm in starts and starts[arm] <= t <= (t_end or float("inf"))]
    pdn = p1.pdn_checks(texts)

    grt_tot = grt["total"]
    grt_overflow = f"{grt_tot['max_h']}/{grt_tot['max_v']}/{grt_tot['total_overflow']}" if grt_tot else None
    drc_hb_str = f"{drc_split['hb_layer']}/{drc_split['non_hb_layer']}" if drc_split is not None else None

    summary = {
        "arm": arm,
        "derate": derate_label,
        "rc": rcs.get(arm),
        "wall_s": secs,
        "flow_completed": flow_completed,
        "drt_complete": drt["complete"],
        "final_complete": final_complete,
        "stop_reason": stop_reason or "none",
        "machine_sampled_peak_MiB": max(window, default=None),
        "die_um": (float(die[3]) - float(die[1]), float(die[4]) - float(die[2])) if die else None,
        "cut": int(cut[1]) if cut else None,
        "area_ratio": (float(cut[2]), float(cut[3])) if cut else None,
        "std_cells_up_bot": pdn["std_cells_up_bot"],
        "cross_tier_nets_pdn": pdn["cross_tier_nets"],
        "pg_check": pdn["pg_check"],
        "frontend_pdn_s": fe_s,
        "placement_s": pl_s,
        "cts_s": cts_s,
        "grt_s": grt_s,
        "drt_s": drt_s,
        "final_s": fin_s,
        "grt_usage_pct": grt_tot["usage_pct"] if grt_tot else None,
        "grt_overflow_H_V_tot": grt_overflow,
        "drt_iters_done": len(completed_iters),
        "drt_last_markers": last_viol,
        "drt_log_peak_MB": round(max(drt_log_peaks), 2) if drt_log_peaks else None,
        "drc_total": ff_scores["drc_markers"] if ff_scores else None,
        "drc_hb_nonhb": drc_hb_str,
        "ff_period_min_ps": round(ff_pmin, 2) if ff_pmin is not None else None,
        "ff_wns_ps": str(ff_scores["setup_wns_ps"]) if ff_scores else None,
        "ff_tns_ps": str(ff_scores["setup_tns_ps"]) if ff_scores else None,
        "ff_fep": ff_scores["failing_endpoints"] if ff_scores else None,
        "bond_vias": ff_scores["bond_vias"] if ff_scores else None,
        "cross_tier_all": ff_scores["cross_tier_all"] if ff_scores else None,
        "wirelength_um": str(ff_scores["routed_wirelength_um"]) if ff_scores else None,
        "partial_logs": partial or None,
    }
    return {
        "arm": arm,
        "summary": summary,
        "stages": stages,
        "drt_iterations": drt["iterations"],
        "grt": grt,
        "drc_split": drc_split,
        "drc_error": drc_err,
        "ff_clock": ff_clk,
        "ff_fmax_MHz": ff_fmax,
        "ff_summary_error": ff_summary_err,
        "stop_detail": stop_detail,
        "evidence_issues": _read_evidence_issues(arm_dir / "evidence_check.txt"),
        "partition_hashes": _read_hashes_file(arm_dir / "partition_inputs.sha256"),
        "final_hashes": _read_hashes_file(arm_dir / "final_outputs.sha256"),
        "stage_peaks_MiB": {
            "placement": pl_peak, "cts": cts_peak, "grt": grt_peak, "drt": drt_peak, "final": fin_peak,
        },
    }


def _delta_row(method, p_base, p_derate):
    if p_base is None or p_derate is None:
        return {"method": method, "P_base_ps": p_base, "P_derate_ps": p_derate, "delta_ps": None, "delta_pct": None}
    delta = p_derate - p_base
    pct = (100.0 * delta / p_base) if p_base else None
    return {
        "method": method,
        "P_base_ps": round(p_base, 2),
        "P_derate_ps": round(p_derate, 2),
        "delta_ps": round(delta, 2),
        "delta_pct": round(pct, 3) if pct is not None else None,
    }


def summarize(run, tt_periods=None):
    rec = Path(run) / "record"
    missing_files = []
    steps = p2._read_optional(rec / "steps.log", missing_files)
    rc_txt = p2._read_optional(rec / "rc.txt", missing_files)
    mem_txt = p2._read_optional(rec / "memory.log", missing_files)

    starts = {arm: p1.epoch(t) for t, arm in STEP_START.findall(steps)}
    ends = {arm: (int(s), p1.epoch(t)) for t, arm, _, s in STEP_END.findall(steps)}
    rcs = parse_arm_rcs(rc_txt)
    base_mem = [tuple(map(int, line.split())) for line in mem_txt.splitlines() if line.strip()]

    arms = {}
    for arm, label in ARMS:
        arms[arm] = summarize_arm(rec, arm, label, starts, ends, rcs, base_mem)

    p100 = arms["1p00"]["partition_hashes"]
    p110 = arms["1p10"]["partition_hashes"]
    part_match = (p100 == p110) if (p100 is not None and p110 is not None) else None

    slowdown = [
        _delta_row(
            "FF flow signoff (6_report.log: 1.10x arm vs 1.00x arm)",
            arms["1p00"]["summary"]["ff_period_min_ps"],
            arms["1p10"]["summary"]["ff_period_min_ps"],
        )
    ]
    if tt_periods is not None:
        slowdown.extend([
            _delta_row(
                "TT 25 C fixed-layout (M2a-style: 1p00 layout, df_up 1.10 vs 1.00)",
                tt_periods.get("p_base_ps"),
                tt_periods.get("p_derate_fixed_ps"),
            ),
            _delta_row(
                "TT 25 C unswapped re-run (M2f-ctl-style: 1p10@1.10 vs 1p00@1.00)",
                tt_periods.get("p_base_ps"),
                tt_periods.get("p_derate_rerun_ps"),
            ),
            _delta_row(
                "TT 25 C layout shift at nominal (1p10@1.00 vs 1p00@1.00)",
                tt_periods.get("p_base_ps"),
                tt_periods.get("p_1p10_at_1p00_ps"),
            ),
        ])

    return {
        "arms": arms,
        "slowdown": slowdown,
        "partition_inputs_match": part_match,
        "missing_record_files": missing_files,
        "tt_periods": tt_periods,
    }


def verify_tt_libs(stage_dir=G3_STAGE_DIR, sha_file=G3_STAGE_SHA, expected_list_sha=G3_STAGE_LIST_SHA):
    """Verify G4c's 10 pinned TT 25 C ASAP7 RVT libraries from stage.sha256 without importing opentsense."""
    sha_path = Path(sha_file)
    if expected_list_sha is not None and _sha256_bytes(sha_path.read_bytes()) != expected_list_sha:
        raise ValueError(f"{sha_path} differs from pinned G4c stage.sha256 ({expected_list_sha})")
    stage = Path(stage_dir)
    libs = {}
    for line in sha_path.read_text(encoding="utf-8").splitlines():
        digest, _, rel = line.partition(" ")
        rel = rel.strip().lstrip("*").removeprefix("./")
        if not rel.startswith("libs/") or not rel.endswith(".lib"):
            continue
        fp = stage / rel
        if not fp.is_file() or _sha256_bytes(fp.read_bytes()) != digest:
            raise ValueError(f"verified TT lib missing or hash mismatch: {fp}")
        libs[rel] = fp
    if len(libs) != 10:
        raise ValueError(f"expected 10 pinned TT libs (5 bottom + 5 upper), found {len(libs)}")
    return libs


def build_tpu_stage(archive_path, out_dir, name, libs):
    """Extract tpu 6_final.{odb,sdc,spef} from flow_results_<arm>.tgz and copy verified TT libs into out_dir/<name>."""
    out_dir = Path(out_dir)
    stage = out_dir / name
    (stage / "libs").mkdir(parents=True, exist_ok=True)
    for rel, src in sorted(libs.items()):
        shutil.copyfile(src, stage / rel)
    with tarfile.open(archive_path, "r:gz") as tar:
        for fname in FINAL_FILES:
            member = TPU_RESULTS + fname
            with tar.extractfile(member) as src, open(stage / fname, "wb") as dst:
                shutil.copyfileobj(src, dst)
    entries = sorted(list(FINAL_FILES) + list(libs))
    listing = "".join(f"{_sha256_bytes((stage / n).read_bytes())}  {n}\n" for n in entries)
    (out_dir / f"{name}.sha256").write_text(listing, encoding="utf-8", newline="\n")
    return stage


def measure_tt_periods(
    run,
    out_dir,
    *,
    factor=FACTOR,
    runner_fn=None,
    stage_dir=G3_STAGE_DIR,
    sha_file=G3_STAGE_SHA,
    expected_list_sha=G3_STAGE_LIST_SHA,
):
    """Measure TT 25 C vectorless min period via gates/g4c/sta_ir.py (exact M2b/M2g state runner).

    Verifies record/complete.txt seal, each arm's sealed flow_results_<arm>.tgz hash, and clean arm
    completion (rc=0, DRT-0198, ord-final complete, no stop_reason) before measuring or publishing a
    comparable cross-arm delta. Any single verified completed arm is still measured and reported.
    """
    si = _load("_m2n_g4c_sta_ir", ROOT / "gates" / "g4c" / "sta_ir.py")
    run, out_dir = Path(run), Path(out_dir)
    run_id, sealed = verify_record_seal(run)
    summary_data = summarize(run)
    libs = verify_tt_libs(stage_dir=stage_dir, sha_file=sha_file, expected_list_sha=expected_list_sha)
    out_dir.mkdir(parents=True, exist_ok=True)
    run_docker = runner_fn or si.docker_runner

    def eval_period(stage, df_up):
        state = {"df_bot": 1.0, "df_up": df_up, "wf_bot": 1.0, "wf_up": 1.0, "wf_hb": 1.0}
        tag = f"{stage.name}_df_up_{df_up:g}"
        tcl = out_dir / "sta" / f"{tag}.tcl"
        tcl.parent.mkdir(parents=True, exist_ok=True)
        tcl.write_text(si.render(si.vectorless_activity(), si.state_body(state)), encoding="utf-8", newline="\n")
        text, wall, peak = run_docker(stage, tcl, out_dir / "sta" / tag)
        (out_dir / "sta" / f"{tag}.log").write_text(text, encoding="utf-8", newline="\n")
        parsed = si.parse_log(text)
        if not parsed["end_marker"] or parsed["errors"] or "timing" not in parsed:
            raise RuntimeError(f"{tag}: incomplete state (marker {parsed['end_marker']}, errors {parsed['errors'][:3]})")
        return {**parsed["timing"], "power_total_W": parsed["power_total_W"], "wall_s": wall, "peak_bytes": peak}

    measured = {}
    arm_verification = {}
    for arm, _ in ARMS:
        ok, reasons, archive_path = verify_arm_for_tt(run, arm, sealed, summary_data)
        arm_verification[arm] = {"verified": ok, "reasons": reasons}
        if not ok:
            continue
        stage = build_tpu_stage(archive_path, out_dir, f"stage_{arm}", libs)
        measured[arm] = {f"df_up_{f:g}": eval_period(stage, f) for f in (1.0, factor)}

    both_verified = arm_verification["1p00"]["verified"] and arm_verification["1p10"]["verified"]
    p_base = measured.get("1p00", {}).get("df_up_1", {}).get("period_min_ps")
    p_derate_fixed = measured.get("1p00", {}).get(f"df_up_{factor:g}", {}).get("period_min_ps")
    p_derate_rerun = measured.get("1p10", {}).get(f"df_up_{factor:g}", {}).get("period_min_ps")
    p_1p10_at_1p00 = measured.get("1p10", {}).get("df_up_1", {}).get("period_min_ps")

    def _diff(a, b):
        if a is None or b is None or not (math.isfinite(a) and math.isfinite(b)):
            return None
        return round(a - b, 4)

    warnings = []
    if both_verified and summary_data["partition_inputs_match"] is False:
        warnings.append("1p00 and 1p10 partition_inputs.sha256 differ")

    doc = {
        "run_id": run_id,
        "seal_verified": True,
        "comparable_delta": both_verified,
        "arm_verification": arm_verification,
        "warnings": warnings,
        "factor": factor,
        "p_base_ps": p_base,
        "p_derate_fixed_ps": p_derate_fixed,
        "delta_fixed_ps": _diff(p_derate_fixed, p_base),
        "p_derate_rerun_ps": p_derate_rerun,
        "delta_rerun_ps": _diff(p_derate_rerun, p_base) if both_verified else None,
        "p_1p10_at_1p00_ps": p_1p10_at_1p00,
        "layout_shift_1p00_ps": _diff(p_1p10_at_1p00, p_base) if both_verified else None,
        "arms": measured,
    }
    (out_dir / "tt_periods.json").write_text(json.dumps(doc, indent=1, allow_nan=False) + "\n", encoding="utf-8", newline="\n")
    return doc


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("run", help="Downloaded Kaggle run directory containing record/ and flow_results_*.tgz")
    ap.add_argument("--measure-tt", metavar="OUT_DIR", default=None,
                    help="Run G4c TT 25 C vectorless OpenROAD state runner (same as M2g) and write OUT_DIR/tt_periods.json")
    ap.add_argument("--tt-json", metavar="JSON_PATH", default=None,
                    help="Load previously measured tt_periods.json instead of running Docker")
    args = ap.parse_args(argv)
    if args.measure_tt and args.tt_json:
        ap.error("pass at most one of --measure-tt and --tt-json")

    tt_periods = None
    if args.measure_tt:
        tt_periods = measure_tt_periods(args.run, args.measure_tt)
    elif args.tt_json:
        tt_periods = json.loads(Path(args.tt_json).read_text(encoding="utf-8"))

    data = summarize(args.run, tt_periods=tt_periods)
    rec = Path(args.run) / "record"
    if data["missing_record_files"]:
        print("WARNING: missing record file(s): " + ", ".join(data["missing_record_files"]))
    failed_copy = rec / "record_copy_failed.txt"
    if failed_copy.is_file():
        print("WARNING: record copy failed; values below may be missing, not absent: "
              + failed_copy.read_text(encoding="utf-8").strip().replace("\n", "; "))
    if data["partition_inputs_match"] is False:
        print("WARNING: 1p00 and 1p10 partition_inputs.sha256 differ (2_2_floorplan_io.v or partition.txt changed)")
    for arm, _ in ARMS:
        arm_data = data["arms"][arm]
        wd_exit = rec / f"watchdog_exit_{arm}.txt"
        if wd_exit.is_file():
            print(f"WARNING ({arm}): dry_control.py watch exited unexpectedly: "
                  + wd_exit.read_text(encoding="utf-8").strip().replace("\n", "; "))
        arch_fail = rec / f"archive_failure_{arm}.txt"
        if arch_fail.is_file():
            print(f"WARNING ({arm}): archive failure/fallback recorded: "
                  + arch_fail.read_text(encoding="utf-8").strip().replace("\n", "; "))
        if arm_data["evidence_issues"]:
            print(f"WARNING ({arm}): evidence check issues: " + "; ".join(arm_data["evidence_issues"]))
        if arm_data["ff_summary_error"]:
            print(f"WARNING ({arm}): final_summary.txt parse error: {arm_data['ff_summary_error']}")
        if arm_data["drc_error"]:
            print(f"WARNING ({arm}): 5_route_drc.rpt parse error: {arm_data['drc_error']}")
        if arm_data["stop_detail"]:
            print(f"STOP/SKIP ({arm}, {arm_data['summary']['stop_reason']}): {arm_data['stop_detail']}")
    if tt_periods is not None:
        for arm, info in (tt_periods.get("arm_verification") or {}).items():
            if not info.get("verified"):
                print(f"WARNING (TT {arm}): skipped TT measurement: " + "; ".join(info.get("reasons", [])))

    print("## Arm Summary\n")
    p2._print_table([data["arms"][arm]["summary"] for arm, _ in ARMS])
    print("\n## Slowdown Comparison\n")
    p2._print_table(data["slowdown"])
    for arm, label in ARMS:
        print(f"\n## Stages ({arm}, {label})\n")
        p2._print_table(data["arms"][arm]["stages"])
        print(f"\n## DRT Iterations ({arm}, {label})\n")
        p2._print_table(data["arms"][arm]["drt_iterations"])


if __name__ == "__main__":
    main()
