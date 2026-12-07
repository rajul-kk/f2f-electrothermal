"""M2f evaluator: with the upper tier 1.10 slower and M2e's partition, does turning off Pin-3D's split buffers
(PIN3D_SPLIT_NET_FLOW=off) win back the period M2a lost?

    python -B gates/m2/m2f/evaluate.py RUN_DIR CONTROL_DIR OUT     -> OUT/result.json (+ OUT/<stage>, OUT/sta/, OUT/diag/)

RUN_DIR and CONTROL_DIR are downloaded Kaggle outputs of run_m2f.sh (record/, flow_results.tgz, flow_logs.tgz) plus
launch.json: the run (m2f-v1-r..., M2e's partition) and its control (m2f-v1-ctl-r..., TritonPart's own partition), both
with the upper libs scaled by 1.10 and split_net passed through. Registration: `gates/m2/m2f/registration.md`.
Every period is G4c's state runner at TT 25 C, vectorless, with M2a's upper-cell derate (`gates/g4c/sta_ir.py`):

    recovery = (P_m2a - P_new) / (P_m2a - P_base)       PASS if recovery >= BAR, else FAIL

P_base and P_m2a are df_up 1.00 and 1.10 on G1b's layout, re-measured and required to equal M2a's pinned 1574.83 and
1725.61 ps; P_new is df_up 1.10 on the run's layout. Reported, not barred: the control's period and recovery, both
layouts at df_up 1.00, the change from M2e's run and M2b v2's run, diag.py's rows for both layouts at df_up 1.00 and
the flow's FF metrics.

INVALID when a control fails: M2e's download controls on the run (M2b v2's, the registered partition patch, TritonPart's
own result equal to G1b's, the shipped partition final, M2e's orientation, no moved cell on the upper tier); on the
control, M2b v2's controls with scaled libs, no partition patch, G1b's orientation, TritonPart's result final; on both,
the split stage's summary and log read pass-through and 6_final.v has no split buffer; the re-measured G1b periods
differ from M2a's.
"""
import importlib.util
import json
import math
import re
import sys
import tarfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "m2e"))   # diag.py
_spec = importlib.util.spec_from_file_location("m2e_evaluate_for_m2f", HERE.parent / "m2e" / "evaluate.py")
m2e = importlib.util.module_from_spec(_spec)   # a private instance, with its own private M2b instance
_spec.loader.exec_module(m2e)
m2b = m2e.m2b
import diag

BAR = 0.50
RUN_ID = {"run": r"m2f-v1-r\d+(-a2)?", "control": r"m2f-v1-ctl-r\d+(-a2)?"}
SPLIT_SUMMARY = m2b.IBEX_LOGS + "split_net.summary.rpt"
SPLIT_LOG = m2b.IBEX_LOGS + "2_4_floorplan_split.log"
SPLIT_SUMMARY_LINES = ("mode disabled_pass_through", "split_nets 0")
SPLIT_LOG_LINE = "INFO(OR): split_net_mode=disabled_pass_through PIN3D_SPLIT_NET_FLOW=off"
G1B_VIEWS_LINES = (m2e.VIEWS_LINES[0],
                   ("INFO(PIN3D): Summary: total_instances=19070 replaced=19070 upper=8734 bottom=10336 fallback=19070 "
                    "extra_pin_injections=0 ignored_partition_names=264"))
G1B_FINAL_PARTITION = m2e.G1B_TRITONPART[m2b.RESULTS + "partition_sweep/part.ub2.500000.seed1.txt"]   # its winner
M2E = HERE.parent / "record" / "2026-11-29_m2e_v1" / "result.json"
M2E_SHA256 = "21d8002ec2d86db25a73a778b519a82bc4becf654e8073cb430ed90987a911eb"

m2b.RUN_ID = {"run": "|".join(RUN_ID.values())}   # both roles use M2b's "run" checks: their upper libs are scaled
m2b.SCRIPT_SHA256 = {"run_m2f.sh": "36199c43f6dd341b40a9f8996e5d897ec1da739bceb16069363cd04962e1efdb",
                     **{n: d for n, d in m2b.SCRIPT_SHA256.items() if n != "run_m2e.sh"}}
m2b.READ = (*(n for n in m2b.READ if n != "tier_partition_patch.txt"), SPLIT_SUMMARY, SPLIT_LOG)


def split_controls(run):
    """Problems if split_net did not pass every net through."""
    rec = run / "record"
    bad = []
    summary = (rec / SPLIT_SUMMARY).read_text(encoding="utf-8").splitlines()
    if not all(line in summary for line in SPLIT_SUMMARY_LINES):
        bad.append("split_net.summary.rpt does not read pass-through with no split nets")
    if SPLIT_LOG_LINE not in (rec / SPLIT_LOG).read_text(encoding="utf-8").splitlines():
        bad.append("2_4_floorplan_split.log does not show PIN3D_SPLIT_NET_FLOW=off")
    with tarfile.open(run / "flow_results.tgz", "r:gz") as tar:
        if b"__SPLITBUF__" in tar.extractfile(m2b.RESULTS + "6_final.v").read():
            bad.append("6_final.v has split buffers")
    return bad


def control_partition(run):
    """Problems if the control's partition is not TritonPart's own, as in G1b."""
    rec = run / "record"
    bad = []
    if not all(line in (rec / m2e.VIEWS).read_text(encoding="utf-8").splitlines() for line in G1B_VIEWS_LINES):
        bad.append("2_3d_views.log shows another orientation or tier count than G1b's")
    with tarfile.open(run / "flow_results.tgz", "r:gz") as tar:
        got = {n: m2b.sha256(tar.extractfile(n).read()) for n in m2e.G1B_TRITONPART}
        final = m2b.sha256(tar.extractfile(m2b.RESULTS + "partition.txt").read())
    if got != m2e.G1B_TRITONPART:
        bad.append("TritonPart's own result or summary differs from G1b's")
    if final != G1B_FINAL_PARTITION:
        bad.append("final partition.txt is not TritonPart's own")
    return bad


def check(run, role, moved):
    """(problems, moved cells found in 6_final.v or None) for a download in `role` "run" or "control"."""
    bad = m2b.controls(run, "run")
    if bad:
        return bad, None
    try:
        run_id = json.loads((run / "launch.json").read_text(encoding="utf-8"))["env"]["G1_RUN_ID"]
        if not re.fullmatch(RUN_ID[role], run_id):
            return [f"run id {run_id} is not a {role} id"], None
        seal = m2b.hashes("\n".join((run / "record" / "complete.txt").read_text(encoding="utf-8").splitlines()[1:]))
        patched = "record/tier_partition_patch.txt" in seal
        bad = split_controls(run)
        if role == "control":
            if patched:
                bad.append("the control has a partition patch")
            return bad + control_partition(run), None
        if not patched:   # m2e_controls would read it unsealed
            return bad + ["tier_partition_patch.txt is not sealed"], None
        extra, present = m2e.m2e_controls(run, moved)
        return bad + extra, present
    except (OSError, KeyError, ValueError, IndexError, TypeError, AttributeError, tarfile.TarError) as e:
        return [f"evidence missing or unreadable: {type(e).__name__}: {e}"], None


def main(run, control, out):
    run, control, out = Path(run), Path(control), Path(out)
    if out.exists():
        raise SystemExit(f"{out} exists: use a new directory")
    out.mkdir(parents=True)
    m2a = json.loads(m2e.pinned(m2b.M2A, m2b.M2A_SHA256))
    rows = {r["state"]: r for r in m2a["rows"]}
    p_base_m2a, p_m2a_m2a = rows["df_up_1"]["period_min_ps"], rows["df_up_1.1"]["period_min_ps"]
    p_m2e = json.loads(m2e.pinned(M2E, M2E_SHA256))["p_new_ps"]
    p_m2b_v2 = json.loads(m2e.pinned(m2e.M2B_V2, m2e.M2B_V2_SHA256))["p_new_ps"]
    moved = m2e.pinned(m2e.MOVED, m2e.MOVED_SHA256).split()
    problems, present = check(run, "run", moved)
    ctl_problems, _ = check(control, "control", moved)
    problems += [f"control: {p}" for p in ctl_problems]
    doc = {"bar": BAR, "factor": m2b.FACTOR, "problems": problems, "verdict": "INVALID",
           "moved": len(moved), "moved_in_final_netlist": present}
    if not problems:
        m2b.dp.verify_stage()
        base = {f: m2b.period(m2b.dp.STAGE_DIR, out, f) for f in (1.0, m2b.FACTOR)}
        p_base, p_m2a = base[1.0]["period_min_ps"], base[m2b.FACTOR]["period_min_ps"]
        stages = {name: m2b.build_stage(d, out, name) for name, d in (("run", run), ("control", control))}
        new = {name: {f: m2b.period(s, out, f) for f in (m2b.FACTOR, 1.0)} for name, s in stages.items()}
        (out / "diag").mkdir()
        rows_diag = {name: diag.run(name, s, out / "diag") for name, s in stages.items()}
        p_new, p_ctl = new["run"][m2b.FACTOR]["period_min_ps"], new["control"][m2b.FACTOR]["period_min_ps"]
        doc.update({"p_base_ps": p_base, "p_m2a_ps": p_m2a, "p_new_ps": p_new, "reported": {
            **{f"df_up_{f:g}_on_{name}_layout": new[name][f] for name in new for f in new[name]},
            "control_p_ps": p_ctl,
            "m2e_p_new_ps": p_m2e, "gain_over_m2e_ps": p_m2e - p_new,
            "m2b_v2_p_new_ps": p_m2b_v2, "control_gain_over_m2b_v2_ps": p_m2b_v2 - p_ctl,
            "diag_df_up_1.0": rows_diag}})
        for name, d in (("run", run), ("control", control)):
            scores, _ = m2b.g1.final_summary((d / "record" / m2b.SUMMARY).read_text(encoding="utf-8"), "ibex")
            doc["reported"][f"flow_final_metrics_ff_{name}"] = {k: str(v) for k, v in scores.items()}
        if (p_base, p_m2a) != (p_base_m2a, p_m2a_m2a):
            doc["problems"].append(f"G1b's periods {p_base}, {p_m2a} differ from M2a's {p_base_m2a}, {p_m2a_m2a}")
        elif not all(map(math.isfinite, (p_base, p_m2a, p_new, p_ctl))) or p_m2a <= p_base:
            doc["problems"].append("a period is not finite or G1b's layout shows no loss")
        else:
            doc["recovery"] = (p_m2a - p_new) / (p_m2a - p_base)
            doc["reported"]["control_recovery"] = (p_m2a - p_ctl) / (p_m2a - p_base)
            doc["verdict"] = "PASS" if doc["recovery"] >= BAR else "FAIL"
    (out / "result.json").write_text(json.dumps(m2b._finite(doc), indent=1, allow_nan=False) + "\n",
                                     encoding="utf-8", newline="\n")
    print(json.dumps({k: doc[k] for k in ("verdict", "problems")} | {"recovery": doc.get("recovery")}))


if __name__ == "__main__":
    main(*sys.argv[1:4])
