"""M2h evaluator: repeat of M2g (upper tier 1.10 slower, Pin-3D tier orientation inverted) under a new
improve_placement random seed (seed 2 instead of OpenROAD's default 1, opt_lg_design.tcl:57).

    PYTHONPATH=gates/g5/runs/otsnap python -B gates/m2/m2h/evaluate.py RUN_DIR OUT   -> OUT/result.json (+ stages)

RUN_DIR is the downloaded Kaggle output of run_m2h.sh (record/, flow_results.tgz, flow_logs.tgz) plus launch.json.
Design `gates/m2/m2h/draft.md`; decision 15 (goals.md): bar 0.50, one run, M2f's control reused.

    recovery = (P_m2a - P_new) / (P_m2a - P_base)       PASS if recovery >= BAR, else FAIL

P_base and P_m2a are df_up 1.00 and 1.10 on G1b's layout, re-measured and required to equal M2a's pinned 1574.83 and
1725.61 ps and M2f's; P_new is df_up 1.10 on the run's layout (G4c's state runner, TT 25 C, vectorless, as M2g).

INVALID when a control fails: M2g's controls (M2b v2's sealed download controls with scaled upper libs, split
pass-through, TritonPart's own partition equal to G1b's and final, orientation patch line 897, 2_3d_views.log,
2_4_floorplan_io.log and 2_3_floorplan_3d.v inverted tier counts), plus the placement seed patch sealed and exact,
both 3_4_lg_bottom.log and 3_5_lg_upper.log showing improve_placement completing with random seed 2, and the final
layout (6_final.odb and canonical 6_final.def cell placement) differing from M2g's.
"""
import importlib.util
import json
import math
import re
import sys
import tarfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "m2e"))   # diag.py, as M2g
_spec = importlib.util.spec_from_file_location("m2g_evaluate_for_m2h", HERE.parent / "m2g" / "evaluate.py")
m2g = importlib.util.module_from_spec(_spec)   # a private instance, with its own private M2f, M2e and M2b instances
_spec.loader.exec_module(m2g)
m2f, m2e, m2b = m2g.m2f, m2g.m2e, m2g.m2b

BAR = 0.50
SEED = 2
RUNNER_SHA256 = "11da43f20e9c208852b460572f3b46bdc1c3ea1bc7cb056d9046a3bc8a60b775"   # run_m2h.sh
SEED_PATCH = "placement_seed_patch.txt"
SEED_PATCH_LINE = f"57:[catch {{ improve_placement -random_seed {SEED} }} ]\n"
LG_BOTTOM = m2b.IBEX_LOGS + "3_4_lg_bottom.log"
SEED_LOG_LINE = f"[INFO DPL-0401] Setting random seed to {SEED}."
SEED_END_PREFIX = "[INFO DPL-0328] End of random improver;"
IMPROVE_START, IMPROVE_END = "improve_placement", "optimize_mirroring"   # the script's `puts` lines around the call
IMPROVE_RESULTS = "Detailed Improvement Results"
FINAL_ODB = m2b.RESULTS + "6_final.odb"
FINAL_DEF = m2b.RESULTS + "6_final.def"
# M2g m2g-v1-r1 layout digests (gates/m2/m2g/runs/m2g-v1-r1/flow_results.tgz and record/final_outputs.sha256):
M2G_FINAL_ODB_SHA256 = "3334bf4311147fb7138f1794218f81fd9a41e32c89a7991400685acafdc00151"
M2G_PLACEMENT_SHA256 = "0d188ed9bdb3fae67db4ded80aa2bb8bfcf46b1b78163f7c0cef207a804ba2bf"   # 21885 components
M2G = HERE.parent / "record" / "2026-11-30_m2g_v1" / "result.json"
M2G_SHA256 = "ac49a3dabf0559505fe39d903efc740134f766eae3e83b1b4be337c3fb6f6190"

m2b.RUN_ID = {"run": r"m2h-v1-r\d+(-a2)?"}
m2b.SCRIPT_SHA256 = {"run_m2h.sh": RUNNER_SHA256,
                     **{n: d for n, d in m2b.SCRIPT_SHA256.items() if n != "run_m2g.sh"}}
m2b.READ = (*m2b.READ, SEED_PATCH, LG_BOTTOM)   # m2b.LG_UPPER is already in m2b.READ

COMP_BLOCK = re.compile(rb"^COMPONENTS\s+(\d+)\s*;\s*\r?\n(.*?)^END COMPONENTS\s*$", re.M | re.S)
COMP_ITEM = re.compile(
    rb"^\s*-\s+(\S+)\s+(\S+)[^;]*?\+\s+(?:PLACED|FIXED)\s+\(\s*(-?\d+)\s+(-?\d+)\s*\)\s+(\S+)[^;]*;",
    re.M,
)
COMP_RECORD = re.compile(rb"^\s*-\s[^;]*;", re.M)


def placement_digest(def_bytes):
    """(count, sha256) of the canonical sorted (name, master, x, y, orient) table from a DEF COMPONENTS block.
    Enforces full coverage (L136): declared count > 0, every declared component parsed with a unique name."""
    blocks = COMP_BLOCK.findall(def_bytes)
    if len(blocks) != 1:
        raise ValueError(f"expected 1 COMPONENTS block, found {len(blocks)}")
    declared = int(blocks[0][0])
    if declared <= 0:
        raise ValueError(f"COMPONENTS declared count must be positive, got {declared}")
    records = COMP_RECORD.findall(blocks[0][1])   # every record, so a malformed or unplaced extra is counted too
    if len(records) != declared:
        raise ValueError(f"{len(records)} component records against declared {declared}")
    matched = [COMP_ITEM.match(r) for r in records]
    if not all(matched):
        raise ValueError(f"{matched.count(None)} component records are not placed/fixed with a location")
    items = [m.groups() for m in matched]
    if len({row[0] for row in items}) != declared:
        raise ValueError("duplicate component instance names in COMPONENTS block")
    canon = b"\n".join(b" ".join(row) for row in sorted(items))
    return declared, m2b.sha256(canon)


def seed_ran(log, lines):
    """improve_placement's block (its `puts` line up to optimize_mirroring) ran once with SEED, reached the random
    improver's end and its results table, and logged no error: the call is inside `catch` (opt_lg_design.tcl:57)."""
    if lines.count(IMPROVE_START) != 1 or lines.count(IMPROVE_END) != 1:
        return False
    block = lines[lines.index(IMPROVE_START):lines.index(IMPROVE_END)]
    return ([line for line in block if "[INFO DPL-0401]" in line] == [SEED_LOG_LINE]
            and any(SEED_END_PREFIX in line for line in block) and IMPROVE_RESULTS in block
            and not any("[ERROR" in line or "[CRITICAL" in line for line in block))


def check(run):
    """Problems that make the run INVALID; empty list: valid. If M2b's shared download controls fail, those are
    returned alone, as in M2g (they include the seal); otherwise every failed check is reported (L127)."""
    base = m2b.controls(run, "run")
    if base:
        return base
    # Every file in m2b.READ (including M2g's and M2h's) and both archives are sealed.
    bad = list(m2g.check(run))
    rec = run / "record"
    try:
        if (rec / SEED_PATCH).read_text(encoding="utf-8") != SEED_PATCH_LINE:
            bad.append("placement seed patch differs from the registered line")
    except OSError as e:
        bad.append(f"{SEED_PATCH} unreadable: {type(e).__name__}: {e}")
    for log in (LG_BOTTOM, m2b.LG_UPPER):
        try:
            if not seed_ran(log, (rec / log).read_text(encoding="utf-8").splitlines()):
                bad.append(f"{log} does not show improve_placement completing with random seed {SEED}")
        except OSError as e:
            bad.append(f"{log} unreadable: {type(e).__name__}: {e}")
    try:
        with tarfile.open(run / "flow_results.tgz", "r:gz") as tar:
            try:
                if m2b.sha256(tar.extractfile(FINAL_ODB).read()) == M2G_FINAL_ODB_SHA256:
                    bad.append("6_final.odb is identical to M2g's layout")
            except (KeyError, OSError, AttributeError, tarfile.TarError) as e:
                bad.append(f"{FINAL_ODB} unreadable: {type(e).__name__}: {e}")
            try:
                _, digest = placement_digest(tar.extractfile(FINAL_DEF).read())
                if digest == M2G_PLACEMENT_SHA256:
                    bad.append("6_final.def cell placement is identical to M2g's layout")
            except (KeyError, OSError, ValueError, AttributeError, tarfile.TarError) as e:
                bad.append(f"{FINAL_DEF} placement check failed: {type(e).__name__}: {e}")
    except (OSError, tarfile.TarError) as e:
        bad.append(f"flow_results.tgz unreadable: {type(e).__name__}: {e}")
    return bad


def main(run, out):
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
    doc = {"bar": BAR, "factor": m2b.FACTOR, "seed": SEED, "problems": problems, "verdict": "INVALID"}
    if not problems:
        with tarfile.open(run / "flow_results.tgz", "r:gz") as tar:
            odb_sha = m2b.sha256(tar.extractfile(FINAL_ODB).read())
            comp_count, place_sha = placement_digest(tar.extractfile(FINAL_DEF).read())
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
            "control_m2f_ctl_p_ps": p_ctl, "control_m2f_ctl_recovery": ref_m2f["reported"]["control_recovery"],
            "gain_over_control_ps": p_ctl - p_new,
            "m2g_p_new_ps": ref_m2g["p_new_ps"], "m2g_recovery": ref_m2g["recovery"],
            "delta_vs_m2g_ps": p_new - ref_m2g["p_new_ps"],
            "m2f_p_new_ps": ref_m2f["p_new_ps"],
            "swap_probe_fixed_layout_ps": m2g.SWAP_PROBE_PS,
            "final_odb_sha256": odb_sha, "m2g_final_odb_sha256": M2G_FINAL_ODB_SHA256,
            "placement_sha256": place_sha, "m2g_placement_sha256": M2G_PLACEMENT_SHA256,
            "components_count": comp_count,
            "diag_df_up_1.0": m2f.diag.run("run", stage, out / "diag"),
            "flow_final_metrics_ff_run": {k: str(v) for k, v in scores.items()}}})
        if (p_base, p_m2a) != (p_base_m2a, p_m2a_m2a) or (p_base, p_m2a) != (ref_m2f["p_base_ps"], ref_m2f["p_m2a_ps"]):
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
