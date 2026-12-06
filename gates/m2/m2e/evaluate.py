"""M2e evaluator: with the upper tier 1.10 slower, does moving probe v2's 400 critical upper cells to the bottom tier
(a new partition.txt, then Pin-3D's whole flow) win back the period M2a lost?

    python -B gates/m2/m2e/evaluate.py RUN_DIR OUT     -> OUT/result.json (+ OUT/<stage>, OUT/sta/)

RUN_DIR is a downloaded Kaggle output of run_m2e.sh (record/, flow_results.tgz, flow_logs.tgz) plus launch.json.
Registration: `gates/m2/m2e/registration.md`. Every period is G4c's state runner at TT 25 C, vectorless, with M2a's
upper-cell derate (`gates/g4c/sta_ir.py`):

    recovery = (P_m2a - P_new) / (P_m2a - P_base)       PASS if recovery >= BAR, else FAIL

P_base and P_m2a are df_up 1.00 and 1.10 on G1b's layout (G4c's stage), re-measured here and required to equal M2a's
pinned 1574.83 and 1725.61 ps; P_new is df_up 1.10 on the run's layout. M2b v2's control showed the route flag leaves
G1b's flow byte-identical (`gates/m2/record/2026-11-28_m2b_v2`), so G1b's layout is the flagged flow's own baseline.
Reported, not barred: the run's df_up 1.00 period, the gain over M2b v2's run (the same flow, G1b's partition), the
scaled-lib recovery and the flow's FF metrics.

INVALID when a control fails: M2b v2's download controls (seal, runner and sidecar hashes, libs before and after
scaling, lib_upper read, the route patch line, the pre-partition netlist equal to G1b's), plus: the partition patch is
not the registered line; TritonPart's own result or summary differs from G1b's; the final partition.txt is not the
shipped file; `2_3d_views.log` shows another orientation or tier count; a moved cell is on the upper tier in
6_final.v; the re-measured G1b periods differ from M2a's.
"""
import importlib.util
import json
import math
import re
import sys
import tarfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "m2b"))   # M2b's evaluator imports scale_lib from its own folder
_spec = importlib.util.spec_from_file_location("m2b_evaluate_for_m2e", HERE.parent / "m2b" / "evaluate.py")
m2b = importlib.util.module_from_spec(_spec)   # a private instance: the constants set below are this module's own
_spec.loader.exec_module(m2b)

BAR = 0.50
PARTITION_SHA256 = "3a3ea6dc6daf2a1c20ed7523da9b903f5c65e8501e58f92ef311c57797ff9188"   # make_partition.py output
MOVED = HERE / "record" / "2026-11-28_partition" / "moved_k400.txt"
MOVED_SHA256 = "244f96bebb21b54a7a4506a508e1bb09d4107dfde9c202cb21dc2a87079f7351"
G1B_TRITONPART = {m2b.RESULTS + "partition_sweep/part.ub2.500000.seed1.txt":
                  "ae0505e40f68d49811122f037f0c4034b07a8b4ac1d813b9bd6825fd5b91cf2d",
                  m2b.RESULTS + "partition.result.tcl":
                  "755d9769962fa3c78e049773d221d913579e787a77f68ba1910b71815c641104"}
TP_PATCH = ("193:file copy -force [dict get $best solution_file] $final_sol;"
            " file copy -force /tmp/rs/pin3d/m2e_partition.txt $final_sol\n")
VIEWS = m2b.IBEX_LOGS + "2_3d_views.log"
VIEWS_LINES = ("INFO(PIN3D): Selected swapped partition orientation: pin-heavier cluster moved to bottom tier.",
               ("INFO(PIN3D): Summary: total_instances=19070 replaced=19070 upper=8334 bottom=10736 fallback=19070 "
                "extra_pin_injections=0 ignored_partition_names=264"))
M2B_V2 = HERE.parent / "record" / "2026-11-28_m2b_v2" / "result.json"
M2B_V2_SHA256 = "c39203a89f7728f7303fc6f1e5ca7ef601b9aa502242c5b1421f5715fd45485b"
INSTANCE = re.compile(r"^ (\w+) (\\\S+|\w+) +\(", re.MULTILINE)

m2b.RUN_ID = {"run": r"m2e-v1-r\d+(-a2)?"}
m2b.SCRIPT_SHA256 = {"run_m2e.sh": "34e89caa07d5e75d769598aedebed8cb0ca73c0c3fced14513636b34f2f40453", **{n: m2b.SCRIPT_SHA256[n] for n in
                     ("rs_lib.sh", "add_layers.py", "scale_lib.py")}, "partition_m2e.txt": PARTITION_SHA256}
m2b.G1B_PARTITION = {k: v for k, v in m2b.G1B_PARTITION.items() if k.endswith("2_2_floorplan_io.v")}
m2b.READ = (*m2b.READ, "tier_partition_patch.txt", VIEWS)


def pinned(path, digest):
    data = Path(path).read_bytes()
    if m2b.sha256(data) != digest:
        raise SystemExit(f"{path} differs from its pin")
    return data.decode("utf-8")


def tiers(verilog):
    """{instance: "upper" | "bottom"} from 6_final.v's masters (Pin-3D's _upper/_bottom suffixes)."""
    return {name.lstrip("\\"): master.rsplit("_", 1)[1] for master, name in INSTANCE.findall(verilog)
            if master.endswith(("_upper", "_bottom"))}


def m2e_controls(run, moved):
    """Problems specific to M2e (the M2b controls run first); a missing or unreadable file is a problem too."""
    try:
        rec = run / "record"
        bad = []
        if (rec / "tier_partition_patch.txt").read_text(encoding="utf-8") != TP_PATCH:
            bad.append("tier_partition.tcl patch differs from the registered line")
        views = (rec / VIEWS).read_text(encoding="utf-8").splitlines()
        if not all(line in views for line in VIEWS_LINES):
            bad.append("2_3d_views.log shows another orientation or tier count")
        with tarfile.open(run / "flow_results.tgz", "r:gz") as tar:
            got = {n: m2b.sha256(tar.extractfile(n).read()) for n in G1B_TRITONPART}
            final = m2b.sha256(tar.extractfile(m2b.RESULTS + "partition.txt").read())
            placed = tiers(tar.extractfile(m2b.RESULTS + "6_final.v").read().decode("utf-8"))
        if got != G1B_TRITONPART:
            bad.append("TritonPart's own result or summary differs from G1b's")
        if final != PARTITION_SHA256:
            bad.append("final partition.txt is not the shipped partition_m2e.txt")
        up = [c for c in moved if placed.get(c) == "upper"]
        present = sum(c in placed for c in moved)
        if up:
            bad.append(f"{len(up)} moved cells are on the upper tier in 6_final.v, e.g. {up[:3]}")
        if not present:
            bad.append("no moved cell found in 6_final.v: the tier check would test nothing")
        return bad, present
    except (OSError, KeyError, ValueError, IndexError, TypeError, AttributeError, tarfile.TarError) as e:
        return [f"evidence missing or unreadable: {type(e).__name__}: {e}"], None


def main(run, out):
    run, out = Path(run), Path(out)
    if out.exists():
        raise SystemExit(f"{out} exists: use a new directory")
    out.mkdir(parents=True)
    m2a = json.loads(pinned(m2b.M2A, m2b.M2A_SHA256))
    rows = {r["state"]: r for r in m2a["rows"]}
    p_base_m2a, p_m2a_m2a = rows["df_up_1"]["period_min_ps"], rows["df_up_1.1"]["period_min_ps"]
    p_m2b_v2 = json.loads(pinned(M2B_V2, M2B_V2_SHA256))["p_new_ps"]
    moved = pinned(MOVED, MOVED_SHA256).split()
    p_ref = m2b.scaled_reference()
    problems = m2b.controls(run, "run")
    extra, present = m2e_controls(run, moved)
    problems += extra
    doc = {"bar": BAR, "factor": m2b.FACTOR, "problems": problems, "verdict": "INVALID",
           "moved": len(moved), "moved_in_final_netlist": present}
    if not problems:
        g1b = m2b.dp.STAGE_DIR
        m2b.dp.verify_stage()
        base = {f: m2b.period(g1b, out, f) for f in (1.0, m2b.FACTOR)}
        stage = m2b.build_stage(run, out, "run")
        new = {f: m2b.period(stage, out, f) for f in (m2b.FACTOR, 1.0)}
        p_base, p_m2a = base[1.0]["period_min_ps"], base[m2b.FACTOR]["period_min_ps"]
        p_new = new[m2b.FACTOR]["period_min_ps"]
        scores, _ = m2b.g1.final_summary((run / "record" / m2b.SUMMARY).read_text(encoding="utf-8"), "ibex")
        p_new_s = m2b.period(m2b.build_stage(run, out, "run_scaled", scaled=True), out, 1.0)["period_min_ps"]
        doc.update({"p_base_ps": p_base, "p_m2a_ps": p_m2a, "p_new_ps": p_new, "reported": {
            "df_up_1.0_on_m2e_layout": new[1.0], "df_up_1.1_on_m2e_layout": new[m2b.FACTOR],
            "m2b_v2_p_new_ps": p_m2b_v2, "gain_over_m2b_v2_ps": p_m2b_v2 - p_new,
            "flow_final_metrics_ff": {k: str(v) for k, v in scores.items()},
            "scaled_libs": {"p_ref_on_g1b_ps": p_ref, "p_new_ps": p_new_s,
                            "recovery": (p_ref - p_new_s) / (p_ref - p_base) if p_ref != p_base else None}}})
        if (p_base, p_m2a) != (p_base_m2a, p_m2a_m2a):
            doc["problems"].append(f"G1b's periods {p_base}, {p_m2a} differ from M2a's {p_base_m2a}, {p_m2a_m2a}")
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
