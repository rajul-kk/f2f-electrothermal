"""M2b evaluator: does the flow, re-run with a 1.10-slower upper-tier Liberty, recover period lost to the slow tier?

    python -B gates/m2/m2b/evaluate.py RUN_DIR OUT      -> OUT/result.json (+ OUT/stage, OUT/sta/)

RUN_DIR is the downloaded Kaggle output of run_m2b.sh (record/, flow_results.tgz, flow_logs.tgz) plus launch.json.
Registration: `gates/m2/m2b/registration.md`. Every period is G4c's state runner at TT 25 C, vectorless, with M2a's
upper-cell derate (`gates/g4c/sta_ir.py`), so P_base, P_m2a and P_new are measured the same way:

    recovery = (P_m2a - P_new) / (P_m2a - P_base)       PASS if recovery >= 0.50, else FAIL

P_base and P_m2a are M2a's df_up 1.00 and 1.10 rows on G1b's layout; P_new is df_up 1.10 on the M2b layout.
Reported, not barred: the same recovery with the 1.10-scaled upper libs, underated, on both layouts (reference
1736.73 ps, `gates/m2/record/2026-11-27_equiv_v2/`): the flow optimised against those libs, which time about 7%
harsher than the derate on G1b's layout.
INVALID (no verdict) when a control fails: the run did not complete and seal, the runner or sidecars differ from
the registration, the upper libs before scaling differ from the pinned clone or after scaling from scale_lib.py's
output, the stage logs do not read lib_upper, or the partition or pre-partition netlist differs from G1b's.
"""
import functools
import hashlib
import importlib.util
import json
import math
import re
import shutil
import subprocess
import sys
import tarfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "gates" / "g4c"))
sys.path.insert(0, str(ROOT / "gates" / "g1"))
import dry_probe as dp
import scale_lib as sl
import sta_ir as si

_spec = importlib.util.spec_from_file_location("g1_evaluate", ROOT / "gates" / "g1" / "evaluate.py")
g1 = importlib.util.module_from_spec(_spec)   # G1's evaluator: same module name as this file, so loaded by path
_spec.loader.exec_module(g1)

FACTOR = 1.10
BAR = 0.50
M2A = ROOT / "gates" / "m2" / "record" / "2026-11-27_derate_v1" / "probe.json"
PIN3D = Path("D:/Work/open3d-thermal-ext/pin3d")
PIN3D_COMMIT = "51a19d6ffa8e4483a1a3357fb69c5038d720b0b8"
UPPER_LIBS = [f"asap7sc7p5t_{n}.upper.lib" for n in ("AO_RVT_FF_nldm_211120", "INVBUF_RVT_FF_nldm_220122",
                                                      "OA_RVT_FF_nldm_211120", "SIMPLE_RVT_FF_nldm_211120",
                                                      "SEQ_RVT_FF_nldm_220123")]
G1B_PARTITION = {"results/asap7_3D/ibex/openroad/partition.txt":
                 "ae0505e40f68d49811122f037f0c4034b07a8b4ac1d813b9bd6825fd5b91cf2d",
                 "results/asap7_3D/ibex/openroad/2_2_floorplan_io.v":
                 "248919607394a0557f215446bb5865b04260ab17afdb1a2a9799fce712afa561"}
SCRIPT_SHA256 = {"run_m2b.sh": "ef292815d138a2f46c0b85b83933aee74c4c8e2c065e23ffacb59ec26b76e446", "rs_lib.sh": g1.SCRIPT_SHA256["rs_lib.sh"],
                 "add_layers.py": g1.SCRIPT_SHA256["add_layers.py"], "scale_lib.py": "796e31a15abf3707cca682102a45752b293eb2240f2d8fcc45333fe4e9b37564"}
FINAL = ("6_final.odb", "6_final.sdc", "6_final.spef")
RESULTS = "results/asap7_3D/ibex/openroad/"
IBEX_LOGS = "flow_logs/asap7_3D/ibex/openroad/"
SUMMARY, REPORT, LG_UPPER = (IBEX_LOGS + n for n in ("final_summary.txt", "6_report.log", "3_5_lg_upper.log"))
READ = ("exit_status.txt", "script.sha256", "upper_libs_before.sha256", "upper_libs_after.sha256",
        "commits.txt", "build_identity.txt", "asap7_3D_config.mk", SUMMARY, REPORT, LG_UPPER)
S8_CONFIG_SHA256 = "e331a03addecde361252cb46d6a0bc4333559a1416270062762eba79bb5f40c5"   # run_g1.sh's own pin
M2A_SHA256 = "f7d05536e9630a09e201165bdebef7e102b44610cc6823c2824a19cac66d8c6f"
EQUIV = ROOT / "gates" / "m2" / "record" / "2026-11-27_equiv_v2" / "equiv.json"
EQUIV_SHA256 = "0c76359f0f0d18c35b6703c9bdd5778c3b6279f04db9a80426f60123f0090e43"


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def hashes(text):
    """sha256sum output -> {name: digest}."""
    return {name.lstrip("*"): digest for digest, name in (line.split(maxsplit=1) for line in text.splitlines())}


@functools.cache
def expected_libs():
    """({lib: sha before}, {lib: sha after}) from the pinned clone's committed (LF) files and scale_lib.py."""
    head = subprocess.run(["git", "-C", str(PIN3D), "rev-parse", "HEAD"], capture_output=True, text=True, check=True)
    if head.stdout.strip() != PIN3D_COMMIT:
        raise ValueError(f"pinned Pin-3D clone is at {head.stdout.strip()}, not {PIN3D_COMMIT}")
    before, after = {}, {}
    for lib in UPPER_LIBS:
        data = subprocess.run(["git", "-C", str(PIN3D), "show", f"HEAD:platforms/asap7_3D/lib_upper/NLDM/{lib}"],
                              capture_output=True, check=True).stdout
        before[lib] = sha256(data)
        after[lib] = sha256(sl.scale(data.decode("utf-8"), FACTOR)[0].encode("utf-8"))
    return before, after


def controls(run):
    """Problems that make the run INVALID (empty list: valid). A missing or unreadable file is a problem too."""
    try:
        return _controls(run)
    except (OSError, ValueError, KeyError, TypeError, AttributeError, tarfile.TarError,
            subprocess.CalledProcessError) as e:
        return [f"evidence missing or unreadable: {type(e).__name__}: {e}"]


def _controls(run):
    rec = run / "record"
    marker = (rec / "complete.txt").read_text(encoding="utf-8").splitlines()
    launch = json.loads((run / "launch.json").read_text(encoding="utf-8"))
    run_id = launch["env"]["G1_RUN_ID"]
    if not marker or marker[0] != f"G1 artifacts complete: {run_id}" or not run_id.startswith("m2b-"):
        return ["record/complete.txt is not sealed for this run id"]
    sealed = hashes("\n".join(marker[1:]))
    needed = ["flow_results.tgz", "flow_logs.tgz"] + [f"record/{n}" for n in READ]
    bad = [f"{n} is not sealed" for n in needed if n not in sealed]
    bad += [f"{n} missing or differs from its seal" for n, d in sealed.items()
            if not (run / n).is_file() or sha256((run / n).read_bytes()) != d]
    if bad:
        return bad
    if not re.fullmatch(r"([^/]+)/open3d-" + re.escape(run_id), launch["kernel"]) or launch["attached"] != [
            launch["kernel"].split("/")[0] + "/open3d-rs-s1-build"]:
        bad.append("launch.json kernel or S1 attachment differs from the registration")
    g1.check_build(rec)   # the S8 source commits and install binaries, as G1b
    if (rec / "exit_status.txt").read_text(encoding="utf-8").strip() != "0":
        bad.append("runner exit status is not zero")
    if launch["sha256"] != SCRIPT_SHA256:
        bad.append("launch.json scripts differ from the registration")
    shipped = {Path(n).name: d for n, d in hashes((rec / "script.sha256").read_text(encoding="utf-8")).items()}
    if shipped != SCRIPT_SHA256:
        bad.append("script.sha256 differs from the registration")
    before, after = expected_libs()
    if hashes((rec / "upper_libs_before.sha256").read_text(encoding="utf-8")) != before:
        bad.append("upper libs before scaling differ from the pinned clone")
    if hashes((rec / "upper_libs_after.sha256").read_text(encoding="utf-8")) != after:
        bad.append("upper libs after scaling differ from scale_lib.py's output")
    if sha256((rec / "asap7_3D_config.mk").read_bytes()) != S8_CONFIG_SHA256:
        bad.append("patched platform config differs from S8's")
    for log in (LG_UPPER, REPORT):   # an upper-tier optimisation stage and the final report
        if "/platforms/asap7_3D/lib_upper/NLDM/" not in (rec / log).read_text(encoding="utf-8"):
            bad.append(f"{log} does not show lib_upper being read")
    g1.final_summary((rec / SUMMARY).read_text(encoding="utf-8"), "ibex")   # raises if malformed: INVALID
    with tarfile.open(run / "flow_results.tgz", "r:gz") as tar:   # recomputed, not taken from the runner
        part = {n: sha256(tar.extractfile(n).read()) for n in G1B_PARTITION}
    if part != G1B_PARTITION:
        bad.append("partition or pre-partition netlist differs from G1b's")
    g1.check_ibex_clock(run)
    return bad


def build_stage(run, out, scaled=False):
    """M2b's final ODB/SDC/SPEF with G4c's pinned TT libs (upper libs scaled by FACTOR if `scaled`), hashed into
    out/<stage>.sha256."""
    pins = dp.verify_stage()
    stage = out / ("stage_scaled" if scaled else "stage")
    (stage / "libs").mkdir(parents=True)
    for name in pins:
        if name.startswith("libs/"):
            shutil.copyfile(dp.STAGE_DIR / name, stage / name)
    if scaled:
        upper = sorted((stage / "libs").glob("*.upper.lib"))
        if len(upper) != 5:
            raise ValueError(f"expected 5 upper libs, found {[p.name for p in upper]}")
        sl.main(FACTOR, upper)
    with tarfile.open(run / "flow_results.tgz", "r:gz") as tar:
        for name in FINAL:
            with tar.extractfile(RESULTS + name) as src, open(stage / name, "wb") as dst:
                shutil.copyfileobj(src, dst)
    listing = "".join(f"{sha256((stage / n).read_bytes())}  {n}\n" for n in sorted(pins))
    (out / f"{stage.name}.sha256").write_text(listing, encoding="utf-8", newline="\n")
    return stage


def period(stage, out, df_up):
    state = {"df_bot": 1.0, "df_up": df_up, "wf_bot": 1.0, "wf_up": 1.0, "wf_hb": 1.0}
    name = f"{stage.name}_df_up_{df_up:g}"
    tcl = out / "sta" / f"{name}.tcl"
    tcl.parent.mkdir(parents=True, exist_ok=True)
    tcl.write_text(si.render(si.vectorless_activity(), si.state_body(state)), encoding="utf-8", newline="\n")
    text, wall, peak = si.docker_runner(stage, tcl, out / "sta" / name)
    (out / "sta" / f"{name}.log").write_text(text, encoding="utf-8", newline="\n")
    p = si.parse_log(text)
    if not p["end_marker"] or p["errors"] or "timing" not in p:
        raise RuntimeError(f"{name}: incomplete state (marker {p['end_marker']}, errors {p['errors'][:3]})")
    return {**p["timing"], "power_total_W": p["power_total_W"], "wall_s": wall, "peak_bytes": peak}


def _finite(x):
    """Non-finite floats in reported values become null, so result.json is always written."""
    if isinstance(x, dict):
        return {k: _finite(v) for k, v in x.items()}
    if isinstance(x, list):
        return [_finite(v) for v in x]
    return None if isinstance(x, float) and not math.isfinite(x) else x


def scaled_reference():
    """1.10-scaled upper libs on G1b's layout, underated (equiv control v2)."""
    if sha256(EQUIV.read_bytes()) != EQUIV_SHA256:
        raise SystemExit("equiv.json differs from its pin")
    return json.loads(EQUIV.read_text(encoding="utf-8"))["scaled"]["period_min_ps"]


def main(run, out):
    run, out = Path(run), Path(out)
    if out.exists():
        raise SystemExit(f"{out} exists: use a new directory")
    out.mkdir(parents=True)
    if sha256(M2A.read_bytes()) != M2A_SHA256:
        raise SystemExit("M2a probe.json differs from its pin")
    m2a = json.loads(M2A.read_text(encoding="utf-8"))
    if not (m2a["complete"] and m2a["control_matches_g4c_ref"]):
        raise SystemExit("M2a probe.json is incomplete or its G4c control failed")
    rows = {r["state"]: r for r in m2a["rows"]}
    p_base, p_m2a = rows["df_up_1"]["period_min_ps"], rows["df_up_1.1"]["period_min_ps"]
    if not (math.isfinite(p_base) and math.isfinite(p_m2a) and p_m2a > p_base):
        raise SystemExit("M2a's periods are not finite or its loss is not positive")
    p_ref = scaled_reference()
    doc = {"bar": BAR, "factor": FACTOR, "p_base_ps": p_base, "p_m2a_ps": p_m2a, "problems": controls(run)}
    if doc["problems"]:
        doc["verdict"] = "INVALID"
    else:
        stage = build_stage(run, out)
        new = {f: period(stage, out, f) for f in (FACTOR, 1.0)}
        p_new = new[FACTOR]["period_min_ps"]
        doc.update({"p_new_ps": p_new, "recovery": (p_m2a - p_new) / (p_m2a - p_base),
                    "reported": {"df_up_1.0_on_m2b_layout": new[1.0], "df_up_1.1_on_m2b_layout": new[FACTOR]}})
        scores, _ = g1.final_summary((run / "record" / SUMMARY).read_text(encoding="utf-8"), "ibex")
        doc["reported"]["flow_final_metrics_ff"] = {k: str(v) for k, v in scores.items()}
        # the flow optimised against the scaled libs, which time slower than the derate (equiv record): reported
        p_scaled = period(build_stage(run, out, scaled=True), out, 1.0)["period_min_ps"]
        doc["reported"]["scaled_libs"] = {"p_ref_ps": p_ref, "p_new_ps": p_scaled,
                                          "recovery": (p_ref - p_scaled) / (p_ref - p_base)
                                          if math.isfinite(p_scaled) else None}
        if not math.isfinite(p_new):
            doc["problems"].append("P_new is not finite")
            doc["p_new_ps"] = doc["recovery"] = None
            doc["verdict"] = "INVALID"
        else:
            doc["verdict"] = "PASS" if doc["recovery"] >= BAR else "FAIL"
    (out / "result.json").write_text(json.dumps(_finite(doc), indent=1, allow_nan=False) + "\n", encoding="utf-8")
    print(json.dumps({k: doc[k] for k in ("verdict", "problems")} | {"recovery": doc.get("recovery")}))


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
