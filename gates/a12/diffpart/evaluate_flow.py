"""Recovery of the a12 split in the flow (dry, no bar), measured as M2n's gated evaluation measures it.

    python -B gates/a12/diffpart/evaluate_flow.py RUN_DIR OUT     (writes OUT/result.json)

The routed tpu at 1.10x upper-tier derate with partition_a12.txt is re-timed at TT 25 C (G4c's STA, M2n's stage
builder); recovery = (P_derate - P_new) / (P_derate - P_base) against M2n's pinned controls.
"""
import argparse
import hashlib
import importlib.util
import json
import re
import tarfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
_spec = importlib.util.spec_from_file_location("_m2n_gated_eval", ROOT / "gates/m2/m2n/gated/evaluate.py")
m2n = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(m2n)
dry = m2n.dry

ARM = "1p10p"
HEADER = re.compile(r"a12 Flow record complete: (a12-dpf-v1-r[0-9]+)")
PARTITION_SHA = "9a58257f25e1e80355a5b3e2dade21eeaf7c0380f31d3eebe2c2012589fbb304"
PARTITION_REL = "results/asap7_3D/tpu/openroad/partition.txt"


def verify_seal(run):
    """(run_id, {sealed path: sha256}) after every sealed file's hash is checked."""
    header, _, listing = (run / "record/complete.txt").read_text(encoding="utf-8").partition("\n")
    match = HEADER.fullmatch(header)
    if not match:
        raise ValueError(f"invalid record/complete.txt header: {header!r}")
    sealed = dry.g1_dl.read_hashes(listing, base_names=False)
    if not sealed:
        raise ValueError("empty or malformed record/complete.txt hash listing")
    for rel, expected in sealed.items():
        parts = rel.split("/")  # M2n's path rule (gated/evaluate.py verify_gated_seal)
        if parts[0] != "record" or len(parts) < 2 or any(p in ("", ".", "..") or "\\" in p or ":" in p
                                                          for p in parts):
            raise ValueError(f"invalid sealed path: {rel!r}")
        if dry.g1_dl.sha256(run / rel) != expected:
            raise ValueError(f"record seal SHA-256 mismatch for {rel}")
    return match[1], sealed


def check_arm(run, run_id, sealed):
    """Reasons the arm is unusable (empty when clean) and its sealed result archive."""
    rec = run / "record"
    if dry.g1.sealed_text(rec, sealed, "run_id.txt").strip() != run_id:
        raise ValueError("sealed run_id.txt differs from the seal header")
    if dry.g1.sealed_text(rec, sealed, "exit_status.txt").strip() != "0":
        raise ValueError("runner exit status is nonzero")
    scripts = dry.g1_dl.read_hashes(dry.g1.sealed_text(rec, sealed, "script.sha256"))
    if scripts.get("run_flow.sh") != dry.g1_dl.sha256(HERE / "run_flow.sh"):
        raise ValueError("sealed runner hash differs from run_flow.sh")
    parts = dry.g1_dl.read_hashes(dry.g1.sealed_text(rec, sealed, f"arm_{ARM}/partition_inputs.sha256"),
                                  base_names=False)
    if parts.get(PARTITION_REL) != PARTITION_SHA:
        raise ValueError("the flow's partition.txt is not partition_a12.txt")
    rcs = dry.parse_arm_rcs(dry.g1.sealed_text(rec, sealed, "rc.txt"))
    if rcs.keys() != {ARM}:
        raise ValueError(f"expected a single {ARM} arm in rc.txt, found {sorted(rcs)}")
    arm = dry.summarize_arm(rec, ARM, "1.10x", {}, {}, rcs, [])
    _, reasons, archive = dry.verify_arm_for_tt(run, ARM, sealed, {"arms": {ARM: arm}})
    if not reasons:
        with tarfile.open(archive) as tar:  # the archive STA reads must hold the same split
            member = tar.extractfile(PARTITION_REL)
            if member is None or hashlib.sha256(member.read()).hexdigest() != PARTITION_SHA:
                reasons.append(f"{archive.name}'s {PARTITION_REL} is not partition_a12.txt")
    return reasons, archive, arm


def evaluate(run, out):
    p_base, p_derate = m2n.read_controls()
    run_id, sealed = verify_seal(run)
    reasons, archive, arm = check_arm(run, run_id, sealed)
    p_new = nominal = None
    if not reasons:
        stage = dry.build_tpu_stage(archive, out, f"stage_{ARM}", dry.verify_tt_libs())
        p_new = m2n.measure_period(stage, out, dry.FACTOR)
        nominal = m2n.measure_period(stage, out, 1.0)
    doc = m2n.score(p_base, p_derate, p_new, reasons)
    doc.pop("verdict")
    doc.update(run_id=run_id, p_new_at_df_up_1p00_ps=nominal, drc=m2n.drc_report(run, ARM, sealed),
               arm_summary=arm["summary"], m2n_swap_recovery=0.094)
    (out / "result.json").write_text(json.dumps(doc, indent=1, allow_nan=False) + "\n", encoding="utf-8",
                                     newline="\n")
    return doc


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("run", type=Path)
    ap.add_argument("out", type=Path)
    a = ap.parse_args()
    a.out.mkdir(parents=True, exist_ok=False)
    try:
        doc = evaluate(a.run, a.out)
    except (OSError, RuntimeError, ValueError, KeyError, tarfile.TarError) as e:
        raise SystemExit(f"evaluate_flow: {e}")
    print(json.dumps({k: doc[k] for k in ("recovery", "p_new_ps", "reasons")}))


if __name__ == "__main__":
    main()
