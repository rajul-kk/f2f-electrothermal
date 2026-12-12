"""Evaluate M2n recovery and write OUT/result.json.

    python -B gates/m2/m2n/gated/evaluate.py RUN_DIR OUT
"""
import argparse
import importlib.util
import json
import math
import re
import tarfile
from decimal import Decimal
from pathlib import Path

HERE = Path(__file__).resolve().parent
DRY = HERE.parent / "dry"
_spec = importlib.util.spec_from_file_location("_m2n_gated_dry_summarize", DRY / "summarize.py")
dry = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(dry)

ARM = "1p10s"
RUN_ID = r"m2n-gated-v1-r[0-9]+"
DRY_RUN = DRY / "runs" / "m2n-dry-v1-r1"
DRY_TT = DRY / "runs" / "tt-v2" / "tt_periods.json"
DRY_TT_SHA256 = "7643238141608a18f9099e9b00cf55a73cdd185674e2222c742455268cc9590d"
BAR = Decimal("0.50")
FLOOR_PS = Decimal("18.1")
PATCH_LINE = ("897:  set adjusted_part_map [::pin3d::swap_partition_labels [::pin3d::choose_partition_orientation "
              "$part_map $cell_map $norm_to_base $top_pins]]\n")
FLOW_CASE = "asap7_3D/tpu/openroad"


def read_controls():
    data = DRY_TT.read_bytes()
    if dry._sha256_bytes(data) != DRY_TT_SHA256:
        raise ValueError(f"{DRY_TT} differs from its registered SHA-256")
    doc = json.loads(data)
    return doc["p_base_ps"], doc["p_derate_rerun_ps"]


def verify_gated_seal(run):
    rec = run / "record"
    header, _, listing = (rec / "complete.txt").read_text(encoding="utf-8").partition("\n")
    match = re.fullmatch(rf"M2n Gated record complete: ({RUN_ID})", header)
    if not match:
        raise ValueError(f"invalid record/complete.txt header: {header!r}")
    sealed = dry.g1_dl.read_hashes(listing, base_names=False)
    if not sealed:
        raise ValueError("empty or malformed record/complete.txt hash listing")
    for rel, expected in sealed.items():
        parts = rel.split("/")
        if parts[0] != "record" or len(parts) < 2 or any(
            p in ("", ".", "..") or "\\" in p or ":" in p for p in parts
        ):
            raise ValueError(f"invalid sealed path: {rel!r}")
        if dry.g1_dl.sha256(run / rel) != expected:
            raise ValueError(f"record seal SHA-256 mismatch for {rel}")
    return match[1], sealed


def verify_orientation(rec, sealed):
    text = dry.g1.sealed_text(rec, sealed, "orientation_patch.txt")
    if text != PATCH_LINE:
        raise ValueError("orientation patch differs from the registered line")


def check_arm(run, run_id, sealed):
    rec = run / "record"
    if dry.g1.sealed_text(rec, sealed, "run_id.txt").strip() != run_id:
        raise ValueError("sealed run_id.txt differs from the seal header")
    if dry.g1.sealed_text(rec, sealed, "exit_status.txt").strip() != "0":
        raise ValueError("gated runner exit status is nonzero")
    scripts = dry.g1_dl.read_hashes(dry.g1.sealed_text(rec, sealed, "script.sha256"))
    runner = HERE / "run_gated.sh"
    if not scripts or scripts.get(runner.name) != dry.g1_dl.sha256(runner):
        raise ValueError("sealed runner hash differs from run_gated.sh")
    verify_orientation(rec, sealed)
    dry.g1.sealed_text(rec, sealed, "steps.log")
    rcs = dry.parse_arm_rcs(dry.g1.sealed_text(rec, sealed, "rc.txt"))
    if rcs.keys() != {ARM}:
        raise ValueError(f"expected a single {ARM} arm in rc.txt, found {sorted(rcs)}")
    arm = dry.summarize_arm(rec, ARM, "1.10x", {}, {}, rcs, [])
    _, reasons, archive = dry.verify_arm_for_tt(run, ARM, sealed, {"arms": {ARM: arm}})
    return reasons, archive


def drc_report(run, arm, sealed):
    report = f"arm_{arm}/flow_reports/{FLOW_CASE}/5_route_drc.rpt"
    summary = f"arm_{arm}/flow_logs/{FLOW_CASE}/final_summary.txt"
    result = {"total": None, "hb_layer": None}
    try:
        rec = run / "record"
        scores, _ = dry.g1.final_summary(dry.g1.sealed_text(rec, sealed, summary), "tpu")
        result["total"] = scores["drc_markers"]
        if result["total"] == 0 and f"record/{report}" not in sealed:
            result["hb_layer"] = 0
        else:
            split = dry.parse_drc_report(dry.g1.sealed_text(rec, sealed, report))
            if split["total"] != result["total"]:
                raise ValueError(f"{arm} DRC report count differs from the final summary")
            result["hb_layer"] = split["hb_layer"]
    except (OSError, ValueError) as exc:
        result["error"] = str(exc)
    return result


def valid_period(period):
    return period is not None and math.isfinite(period) and period > 0


def control_delta(p_base, p_derate):
    if valid_period(p_base) and valid_period(p_derate):
        return Decimal(str(p_derate)) - Decimal(str(p_base))
    return None


def score(p_base, p_derate, p_new, reasons=()):
    p_base, p_derate, p_new = (p if valid_period(p) else None for p in (p_base, p_derate, p_new))
    doc = {"verdict": "INVALID", "recovery": None, "p_base_ps": p_base, "p_derate_ps": p_derate,
           "p_new_ps": p_new, "delta_ps": None, "reasons": list(reasons)}
    delta = control_delta(p_base, p_derate)
    if delta is None:
        doc["reasons"].append("missing or invalid pinned TT control period")
        return doc

    doc["delta_ps"] = float(delta)
    if delta <= FLOOR_PS:
        doc["reasons"].append(f"P_derate - P_base must exceed {FLOOR_PS} ps")
    if p_new is None and not doc["reasons"]:
        doc["reasons"].append("missing or invalid swapped TT period at df_up 1.10")
    if not doc["reasons"]:
        recovery = (Decimal(str(p_derate)) - Decimal(str(p_new))) / delta
        doc.update(recovery=float(recovery), verdict="PASS" if recovery >= BAR else "FAIL")
    return doc


def measure_period(stage, out, df_up):
    si = dry._load("_m2n_g4c_sta_ir", dry.ROOT / "gates" / "g4c" / "sta_ir.py")
    state = {"df_bot": 1.0, "df_up": df_up, "wf_bot": 1.0, "wf_up": 1.0, "wf_hb": 1.0}
    tag = f"{stage.name}_df_up_{df_up:g}"
    tcl = out / "sta" / f"{tag}.tcl"
    tcl.parent.mkdir(parents=True, exist_ok=True)
    tcl.write_text(si.render(si.vectorless_activity(), si.state_body(state)), encoding="utf-8", newline="\n")
    text, _, _ = si.docker_runner(stage, tcl, out / "sta" / tag)
    tcl.with_suffix(".log").write_text(text, encoding="utf-8", newline="\n")
    parsed = si.parse_log(text)
    if not parsed["end_marker"] or parsed["errors"] or "timing" not in parsed:
        raise RuntimeError(f"{tag}: incomplete state (marker {parsed['end_marker']}, errors {parsed['errors'][:3]})")
    period = parsed["timing"]["period_min_ps"]
    if not valid_period(period):
        raise ValueError(f"{tag}: invalid minimum period {period}")
    return period


def evaluate(run, out):
    p_base = p_derate = p_new = nominal = None
    run_id = None
    reasons = []
    reported = {"drc_markers": {}, "warnings": []}
    try:
        p_base, p_derate = read_controls()
        delta = control_delta(p_base, p_derate)
        run_id, sealed = verify_gated_seal(run)
        reported["drc_markers"][ARM] = drc_report(run, ARM, sealed)
        arm_reasons, archive = check_arm(run, run_id, sealed)
        reasons.extend(arm_reasons)
        if not reasons and delta is not None and delta > FLOOR_PS:
            stage = dry.build_tpu_stage(archive, out, f"stage_{ARM}", dry.verify_tt_libs())
            p_new = measure_period(stage, out, dry.FACTOR)
            try:
                nominal = measure_period(stage, out, 1.0)
            except (OSError, RuntimeError, ValueError) as exc:
                reported["warnings"].append(f"nominal swapped TT measurement unavailable: {exc}")
    except (OSError, RuntimeError, ValueError, KeyError, tarfile.TarError, EOFError) as exc:
        reasons.append(str(exc))
    try:
        _, dry_sealed = dry.verify_record_seal(DRY_RUN)
        for arm, _ in dry.ARMS:
            reported["drc_markers"][arm] = drc_report(DRY_RUN, arm, dry_sealed)
    except (OSError, ValueError) as exc:
        reported["warnings"].append(f"dry DRC evidence unavailable: {exc}")
    reported["p_new_at_df_up_1p00_ps"] = nominal
    doc = {"run_id": run_id, "bar": float(BAR), "floor_ps": float(FLOOR_PS),
           **score(p_base, p_derate, p_new, reasons), "reported": reported}
    (out / "result.json").write_text(json.dumps(doc, indent=1, allow_nan=False) + "\n",
                                     encoding="utf-8", newline="\n")
    return doc


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run", type=Path, help="Downloaded Kaggle run directory")
    parser.add_argument("out", type=Path, help="New directory for result.json and TT logs")
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=False)
    doc = evaluate(args.run, args.out)
    print(json.dumps({key: doc[key] for key in ("verdict", "recovery", "reasons")}))


if __name__ == "__main__":
    main()
