"""M2c pitch evaluator: G1b's gcd/ibex flow with the inter-tier cut's three LEF spacing rules at 0.064 um pitch.

    python -B gates/m2/m2c/evaluate.py RUN_DIR OUT     -> OUT/result.json

RUN_DIR is the downloaded Kaggle output of run_m2c.sh (record/, flow_results.tgz, flow_logs.tgz, notebook/) with
launch.json and session.json, as G1b's. Registration: `gates/m2/m2c/registration.md`. Bar set by delegated review
(both reviewers proposed it independently):

    PASS if the run is valid and Ibex's final DRC marker count is 0; FAIL otherwise.

INVALID (no verdict) when any G1 replicate check fails (G1's evaluator, with this gate's run id and scripts: seal,
identity, build, environment, DRC agreement between summary, route log and report), the LEF patch is not the
registered one (diff, both hashes, and the sealed patched LEF's own bytes) or a case's 5_1_grt.log or 6_report.log
does not show it loaded, G1's download checker differs from G1b's, a partition input or output differs from G1b's, Ibex has fewer inter-tier vias than final nets joining
both tiers (its own summary's Upper_Bottom + Upper_Bottom_IO; G1b: 374 + 1), or a split-topology line checks no
nets, does not account for every net it checks (valid + equivalent != total) or reports a violation.
Reported, not barred: every final metric beside G1b's, gcd's DRC, and whether the final files equal G1b's.
"""
import hashlib
import importlib.util
import json
import re
import sys
import tarfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
G1_DIR = ROOT / "gates" / "g1"
G1_EVALUATOR_SHA256 = "23aad95cf885454b1e0a20b71a10d4265243b4750f5928fd1be80e0418ac1d56"   # as G1b's evaluator
G1_CHECKER_SHA256 = "d1712009bd70254f3f6d45891fddaf578cf57298ca6a9cf70bb2d9c11f4a8c1d"     # as G1b's checker
RUN_ID = re.compile(r"(m2c-v1-r1)(?:-a2)?")
SCRIPT_SHA256 = {"run_m2c.sh": "a0121525847cf2a59336d87929b84a0423fc3ea9c5b9d0a7e3c7fc9eb8d5ed9a",
                 "rs_lib.sh": "43bddc33bf472264c177e2295fd810deaa7f908d143f0afb08108cbcb3920522",
                 "add_layers.py": "ee3ca9c1241ed36f9170bd3761009cb7712c344da79d7e5f21f42a4860a9a950"}
LEF_NAME = "asap7_tech_1x_2A6M7M_add.lef"
LEF_CHECKS = {"tech_lef_before_check.txt": f"{LEF_NAME}: OK\n", "tech_lef_after_check.txt": f"{LEF_NAME}: OK\n"}
LEF_DIFF = ("476c476\n<   SPACING 0.968 ;\n---\n>   SPACING 0.032 ;\n"
            "1022c1022\n<     SPACING 1.0 BY 1.0 ;\n---\n>     SPACING 0.064 BY 0.064 ;\n"
            "1080c1080\n<   SAMENET hb_layer hb_layer 0.968 ;\n---\n>   SAMENET hb_layer hb_layer 0.032 ;\n")
G1B_PARTITION = {   # G1b r1-r3 flow_results.tgz, identical in all three
    "results/asap7_3D/gcd/openroad/partition.txt": "b3d165ac0594318d3e4dfcc3810f9f2cf479dfd526f41c8e28f54518c5c1ceee",
    "results/asap7_3D/gcd/openroad/2_2_floorplan_io.v": "3c361e73ac583e955927cdd7d6df42ea0f70108d1fc938933ad8ba113d6ea03f",
    "results/asap7_3D/gcd/openroad/partition.result.tcl": "d5bfc1770c462b1a1b505a417079882886e27df33aad21142576e961e7aee63c",
    "results/asap7_3D/ibex/openroad/partition.txt": "ae0505e40f68d49811122f037f0c4034b07a8b4ac1d813b9bd6825fd5b91cf2d",
    "results/asap7_3D/ibex/openroad/2_2_floorplan_io.v": "248919607394a0557f215446bb5865b04260ab17afdb1a2a9799fce712afa561",
    "results/asap7_3D/ibex/openroad/partition.result.tcl": "755d9769962fa3c78e049773d221d913579e787a77f68ba1910b71815c641104"}
LEF_AFTER = ("tech_lef_after.lef", "1c3f63be136d5d6d17618bca9b33b05cb964107c5a19be399f7de57f28ddd905")
SPLIT = re.compile(r"^INFO\(OR\): split topology \S+ total=([0-9]+) valid=([0-9]+) equivalent=([0-9]+) "
                   r"violated=([0-9]+) ", re.MULTILINE)
LEF_LOADED = f"[INFO ODB-0227] LEF file: /tmp/rs/pin3d/platforms/asap7_3D/lef/{LEF_NAME}, "   # 5_1_grt.log, 6_report.log
G1B = ROOT / "gates" / "g1b" / "record" / "v1" / "result.json"
G1B_SHA256 = "1f3d1731c8a1bb6e3b7bf65c3787b03722576389d66885de653ae4087b94f700"


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def load_g1():
    """A private instance of G1's evaluator (it imports its sibling checker by name), with this gate's run id and
    scripts, so G1's own entry point is untouched."""
    spec = importlib.util.spec_from_file_location("_m2c_g1_evaluator", G1_DIR / "evaluate.py")
    g1 = importlib.util.module_from_spec(spec)
    sys.path.insert(0, str(G1_DIR))
    try:
        spec.loader.exec_module(g1)
    finally:
        sys.path.pop(0)
    if (g1.EVALUATOR_SHA256, g1.CHECKER_SHA256) != (G1_EVALUATOR_SHA256, G1_CHECKER_SHA256):
        raise SystemExit(f"G1 evaluator or checker changed: {g1.EVALUATOR_SHA256} {g1.CHECKER_SHA256}")
    g1.RUN_ID, g1.SCRIPT_SHA256 = RUN_ID, SCRIPT_SHA256
    return g1


def m2c_controls(run, row, g1):
    """Problems specific to M2c, after G1's replicate checks passed (which verified every sealed file's hash)."""
    rec = run / "record"
    bound = g1.download.read_hashes("\n".join(g1.download.text(rec / "complete.txt").splitlines()[1:]),
                                    base_names=False)
    want = {**{n: (t.encode(), f"{n}: the tech LEF before or after the patch differs from its pin")
               for n, t in LEF_CHECKS.items()},
            "hb_spacing_patch.diff": (LEF_DIFF.encode(), "hb_spacing_patch.diff is not the three registered spacing lines"),
            LEF_AFTER[0]: (LEF_AFTER[1], f"{LEF_AFTER[0]}: the patched tech LEF's bytes differ from the registered hash")}
    bad = []
    for name, (pin, problem) in want.items():
        if f"record/{name}" not in bound:
            bad.append(f"record/{name} is not sealed")
            continue
        data = (rec / name).read_bytes()
        if (sha256(data) if name == LEF_AFTER[0] else data) != pin:
            bad.append(problem)
    with tarfile.open(run / "flow_results.tgz", "r:gz") as tar:   # recomputed, not taken from the runner
        part = {n: sha256(tar.extractfile(n).read()) for n in G1B_PARTITION}
    bad += [f"{n} differs from G1b's" for n in G1B_PARTITION if part[n] != G1B_PARTITION[n]]
    ibex = row["cases"]["ibex"]
    tiers = ibex["reported"]["cross_tier_breakdown"]
    crossing = tiers["Upper_Bottom"] + tiers["Upper_Bottom_IO"]   # final nets joining both tiers
    if not 0 < crossing <= ibex["metrics"]["bond_vias"]:
        bad.append(f"ibex has {ibex['metrics']['bond_vias']} inter-tier vias for {crossing} nets joining both tiers")
    for case in ("gcd", "ibex"):
        logs = {log: g1.download.text(rec / f"flow_logs/asap7_3D/{case}/openroad/{log}") or ""
                for log in ("5_1_grt.log", "5_2_route.log", "6_report.log")}
        for log in ("5_2_route.log", "6_report.log"):
            found = [tuple(map(int, f)) for f in SPLIT.findall(logs[log])]
            if not found or any(t == 0 or v + e != t or x for t, v, e, x in found):
                bad.append(f"{case} {log}: no split-topology line, one checks no nets, misses some, or reports a "
                           "violation")
        for log in ("5_1_grt.log", "6_report.log"):   # the ODB detailed routing reads, and the final report
            if LEF_LOADED not in logs[log]:
                bad.append(f"{case} {log} does not show the patched tech LEF loaded")
    return bad


def main(run, out):
    run, out = Path(run), Path(out)
    if out.exists():
        raise SystemExit(f"{out} exists: use a new directory")
    if sha256(G1B.read_bytes()) != G1B_SHA256:
        raise SystemExit("G1b result.json differs from its pin")
    g1b = json.loads(G1B.read_text(encoding="utf-8"))["replicates"][0]
    g1 = load_g1()
    doc = {"bar": "ibex final DRC markers == 0", "verdict": "INVALID", "problems": []}
    try:
        row = g1.replicate(run)
        doc["problems"] = m2c_controls(run, row, g1)
    except (ValueError, OSError, KeyError, TypeError, AttributeError, ArithmeticError, tarfile.TarError,
            EOFError) as e:
        doc["problems"] = [f"{type(e).__name__}: {e}"]
    if not doc["problems"]:
        cases = row["cases"]
        doc["reported"] = {c: {"m2c": cases[c], "g1b": g1b["cases"][c]} for c in ("gcd", "ibex")}
        doc["reported"]["final_outputs_equal_g1b"] = {
            n: d == g1b["final_outputs_sha256"].get(n) for n, d in row["final_outputs_sha256"].items()}
        doc["ibex_drc_markers"] = cases["ibex"]["metrics"]["drc_markers"]
        doc["verdict"] = "PASS" if doc["ibex_drc_markers"] == 0 else "FAIL"
    out.mkdir(parents=True)
    (out / "result.json").write_text(json.dumps(doc, indent=1, default=g1.json_value, allow_nan=False) + "\n",
                                     encoding="utf-8", newline="\n")
    print(json.dumps({k: doc[k] for k in ("verdict", "problems")} | {"ibex_drc_markers": doc.get("ibex_drc_markers")}))


if __name__ == "__main__":
    main(*sys.argv[1:3])
