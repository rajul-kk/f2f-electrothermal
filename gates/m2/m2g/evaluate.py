"""M2g evaluator: with the upper tier 1.10 slower and Pin-3D's tier orientation inverted (the slow tier gets the
partition G1b put on the bottom), does the flow win back the period M2a lost?

    PYTHONPATH=gates/g5/runs/otsnap python -B gates/m2/m2g/evaluate.py RUN_DIR OUT   -> OUT/result.json (+ stages)

RUN_DIR is the downloaded Kaggle output of run_m2g.sh (record/, flow_results.tgz, flow_logs.tgz) plus launch.json.
Design `gates/m2/m2g/draft.md`; decision 14 (goals.md): bar 0.50, one run, M2f's control reused. The control's period
is read from M2f's sealed result (pinned by sha256), not re-measured; M2f's evaluator already checked that download.

    recovery = (P_m2a - P_new) / (P_m2a - P_base)       PASS if recovery >= BAR, else FAIL

P_base and P_m2a are df_up 1.00 and 1.10 on G1b's layout, re-measured and required to equal M2a's pinned 1574.83 and
1725.61 ps; P_new is df_up 1.10 on the run's layout (G4c's state runner, TT 25 C, vectorless, as M2f).

INVALID when a control fails: M2f's control checks on the run (M2b v2's download controls with scaled libs, split
pass-through, TritonPart's own result equal to G1b's and final), the orientation patch sealed and exactly the
registered line, 2_3d_views.log showing the chooser's G1b orientation then the inverted tier counts, and
2_4_floorplan_io.log showing the I/O pins mapped by the inverted orientation (246 upper, 18 bottom).
"""
import importlib.util
import json
import math
import re
import sys
import tarfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "m2e"))   # diag.py, as M2f
_spec = importlib.util.spec_from_file_location("m2f_evaluate_for_m2g", HERE.parent / "m2f" / "evaluate.py")
m2f = importlib.util.module_from_spec(_spec)   # a private instance, with its own private M2e and M2b instances
_spec.loader.exec_module(m2f)
m2e, m2b = m2f.m2e, m2f.m2b

BAR = 0.50
RUNNER_SHA256 = "5e4f543042f4f08170d4f36bdef2440c6bfb49e770a05e1868b2225bb4655fe1"   # run_m2g.sh
PATCH = "orientation_patch.txt"
PATCH_LINE = ("897:  set adjusted_part_map [::pin3d::swap_partition_labels [::pin3d::choose_partition_orientation "
              "$part_map $cell_map $norm_to_base $top_pins]]\n")
VIEWS_LINES = (m2f.G1B_VIEWS_LINES[0],   # the chooser still picks G1b's orientation; the patch inverts it after
               ("INFO(PIN3D): Summary: total_instances=19070 replaced=19070 upper=10336 bottom=8734 fallback=19070 "
                "extra_pin_injections=0 ignored_partition_names=264"))
INVERTED_COUNTS = {("0", "upper"): 10336, ("1", "bottom"): 8734}   # G1b: 0 -> bottom 10336, 1 -> upper 8734
IO_LOG = m2b.IBEX_LOGS + "2_4_floorplan_io.log"   # IO placement infers the label-to-tier map from the 3D design
IO_LINES = ("IO-PARTITION: TritonPart label 0 -> upper, label 1 -> bottom",   # G1b: 0 -> bottom, upper=18 bottom=246
            "IO-PARTITION: ports upper=246 bottom=18 total=264 source=./results/asap7_3D/ibex/openroad/partition.txt")
M2F = HERE.parent / "record" / "2026-11-30_m2f_v1" / "result.json"
M2F_SHA256 = "3d846f7aec5267bcb741ba86d99ae06c81c216275bb0f91c98d2551f6f8d014c"
SWAP_PROBE_PS = 1610.96   # fixed-layout estimate, gates/m2/record/2026-11-30_swap_v1/probe.json (bottom x1.10)

m2b.RUN_ID = {"run": r"m2g-v1-r\d+(-a2)?"}
m2b.SCRIPT_SHA256 = {"run_m2g.sh": RUNNER_SHA256,   # M2g ships no partition file
                     **{n: d for n, d in m2b.SCRIPT_SHA256.items() if n not in ("run_m2f.sh", "partition_m2e.txt")}}
m2b.READ = (*m2b.READ, PATCH, IO_LOG, *((m2e.VIEWS,) if m2e.VIEWS not in m2b.READ else ()))


CELL = re.compile(rb"^\s*\S+_(upper|bottom)\s+\\?(\S+)\s*\(", re.M)
VIEW_V = m2b.RESULTS + "2_3_floorplan_3d.v"   # generate_3d_views' netlist, before any repair adds cells


def tier_counts(netlist, partition):
    """{(label, tier): cells} for the partitioned instances of a 3D netlist, as Pin-3D's IO-PARTITION line counts."""
    def norm(name):   # Pin-3D's ::pin3d::normalize_name (generate_3d_views.tcl)
        return name.removeprefix("\\").replace("\\/", "/").replace("\\[", "[").replace("\\]", "]")
    labels = {norm(f[0]): f[1] for f in (line.split() for line in partition.decode().splitlines()) if len(f) >= 2}
    counts = {}
    for tier, name in CELL.findall(netlist):
        label = labels.get(name.decode())
        if label is not None:
            counts[label, tier.decode()] = counts.get((label, tier.decode()), 0) + 1
    return counts


def check(run):
    """Problems that make the run INVALID; empty list: valid."""
    bad = m2b.controls(run, "run")
    if bad:
        return bad
    try:
        rec = run / "record"
        bad = m2f.split_controls(run)
        if (rec / PATCH).read_text(encoding="utf-8") != PATCH_LINE:
            bad.append("orientation patch differs from the registered line")
        views = (rec / m2e.VIEWS).read_text(encoding="utf-8").splitlines()
        if not all(line in views for line in VIEWS_LINES):
            bad.append("2_3d_views.log does not show the inverted orientation")
        io = (rec / IO_LOG).read_text(encoding="utf-8").splitlines()
        if not all(line in io for line in IO_LINES):
            bad.append("2_4_floorplan_io.log does not show the I/O pins following the inverted orientation")
        with tarfile.open(run / "flow_results.tgz", "r:gz") as tar:
            got = {n: m2b.sha256(tar.extractfile(n).read()) for n in m2e.G1B_TRITONPART}
            part = tar.extractfile(m2b.RESULTS + "partition.txt").read()
            final = m2b.sha256(part)
            counts = tier_counts(tar.extractfile(VIEW_V).read(), part)
        if counts != INVERTED_COUNTS:   # the netlist the floorplan used, not only its logs
            bad.append(f"2_3_floorplan_3d.v tiers are not the inverted orientation: {sorted(counts.items())}")
        if got != m2e.G1B_TRITONPART:
            bad.append("TritonPart's own result or summary differs from G1b's")
        if final != m2f.G1B_FINAL_PARTITION:
            bad.append("final partition.txt is not TritonPart's own")
        return bad
    except (OSError, KeyError, ValueError, tarfile.TarError) as e:
        return [f"evidence missing or unreadable: {type(e).__name__}: {e}"]


def main(run, out):
    run, out = Path(run), Path(out)
    if out.exists():
        raise SystemExit(f"{out} exists: use a new directory")
    out.mkdir(parents=True)
    rows = {r["state"]: r for r in json.loads(m2e.pinned(m2b.M2A, m2b.M2A_SHA256))["rows"]}
    p_base_m2a, p_m2a_m2a = rows["df_up_1"]["period_min_ps"], rows["df_up_1.1"]["period_min_ps"]
    ref = json.loads(m2e.pinned(M2F, M2F_SHA256))
    p_ctl = ref["reported"]["control_p_ps"]
    problems = check(run)
    doc = {"bar": BAR, "factor": m2b.FACTOR, "problems": problems, "verdict": "INVALID"}
    if not problems:
        m2b.dp.verify_stage()
        base = {f: m2b.period(m2b.dp.STAGE_DIR, out, f) for f in (1.0, m2b.FACTOR)}
        p_base, p_m2a = base[1.0]["period_min_ps"], base[m2b.FACTOR]["period_min_ps"]
        stage = m2b.build_stage(run, out, "run")
        new = {f: m2b.period(stage, out, f) for f in (m2b.FACTOR, 1.0)}
        (out / "diag").mkdir()
        p_new = new[m2b.FACTOR]["period_min_ps"]
        scores, _ = m2b.g1.final_summary((run / "record" / m2b.SUMMARY).read_text(encoding="utf-8"), "ibex")
        doc.update({"p_base_ps": p_base, "p_m2a_ps": p_m2a, "p_new_ps": p_new, "reported": {
            **{f"df_up_{f:g}_on_run_layout": new[f] for f in new},
            "control_m2f_ctl_p_ps": p_ctl, "control_m2f_ctl_recovery": ref["reported"]["control_recovery"],
            "gain_over_control_ps": p_ctl - p_new, "m2f_p_new_ps": ref["p_new_ps"],
            "swap_probe_fixed_layout_ps": SWAP_PROBE_PS,
            "diag_df_up_1.0": m2f.diag.run("run", stage, out / "diag"),
            "flow_final_metrics_ff_run": {k: str(v) for k, v in scores.items()}}})
        if (p_base, p_m2a) != (p_base_m2a, p_m2a_m2a) or (p_base, p_m2a) != (ref["p_base_ps"], ref["p_m2a_ps"]):
            doc["problems"].append(f"G1b's periods {p_base}, {p_m2a} differ from M2a's or M2f's")
        elif not all(map(math.isfinite, (p_base, p_m2a, p_new))) or p_m2a <= p_base:
            doc["problems"].append("a period is not finite or G1b's layout shows no loss")
        else:
            doc["recovery"] = (p_m2a - p_new) / (p_m2a - p_base)
            doc["verdict"] = "PASS" if doc["recovery"] >= BAR else "FAIL"
    (out / "result.json").write_text(json.dumps(m2b._finite(doc), indent=1, allow_nan=False) + "\n",
                                     encoding="utf-8", newline="\n")
    print(json.dumps({k: doc[k] for k in ("verdict", "problems")} | {"recovery": doc.get("recovery")}))


if __name__ == "__main__":
    main(*sys.argv[1:3])
