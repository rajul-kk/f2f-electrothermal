"""G4c evaluator: verdict of a gated run (run_gated.py) against the bars in registration.md.

    python gates/g4c/evaluate.py RUN_DIR [--out RUN_DIR/verdict.json]

Order (L59/L94): pins and completeness, then controls (C0-C5), then gated-case validity, then the bars B1-B3.
Any failure before the bars gives INCONCLUSIVE (owner, 25 Nov: a control that misbehaves never gives PASS or FAIL).
The bars, C0, C1 and C5 are recomputed from the per-case files (C2, C3 and linearity are read as controls.json
records them); summary.json is checked against the files, not trusted.
"""
import argparse
import hashlib
import importlib.util
import itertools
import json
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]

# ---- registration constants (registration.md, 25 Nov 2026); A9: hard-coded here, checked against the run ----
UNITS = ("default",
         *(f"{p}/w{i:03d}" for p in ("matmult-int", "md5sum", "nsichneu", "qrduino") for i in range(4)))
REPORTED_UNITS = ("default",)          # vectorless activity: reported only, as in G4 and G4b
GATED_UNITS = tuple(u for u in UNITS if u not in REPORTED_UNITS)
AMBIENTS = ("nominal", "hot")          # 300 K and 358.15 K, both gated on the test windows
TIERS = ("bot", "up")
ARMS = {"vcd": ("x1", "x10"), "vectorless": ("x1",)}
V_NOM = 0.70
X10_WORST_NODE_LIMIT_V = 0.070         # 10% of V_NOM: above it a window's 10x arm is reported only
V_GRID_MIN = 0.63                      # lowest supply of the pinned derate table (a test checks it)
B3_MIN_GAP_PS = 0.1
C5_TOL_REL = 1e-9                      # per-tier IR equality (dry v2: exactly 0)
C5_MIN_OTHER_REL = 1e-4                # the other bound must differ, else C5 tests nothing (dry v2: >= 2.0e-3)
LEAK_TABLE_MAX_K = 398.15              # G92e leakage table ends at 125 C
END_MARKER = "G4C_GATED_COMPLETE"
EXPECTED_CASES = 3 * len(UNITS)        # base + 2 ambients per unit
TIMING_REF = {"wns_ps": -374.8321, "tns_ps": -449279.9062, "period_min_ps": 1574.83}  # C1, as dry_probe
C0_TOL_K = 1e-6
DERATE_TV = HERE / "record/2026-11-25_derate_tv150/derate_tv150.json"
REGISTRATION = HERE / "registration.md"
# Settings every case must have been written under (manifest.json "settings"); opentsense_head is provenance only.
# Built with dry_probe.build_settings(build_context(GATED)) under the registered code (registration.md, Pins).
REG_SETTINGS = json.loads("""
{
 "arms": {
  "vcd": [
   1.0,
   10.0
  ],
  "vectorless": [
   1.0
  ],
  "vectorless_units": [
   "default"
  ]
 },
 "c0_dir": "gates/g4/record/2026-11-23_dry_v4/results",
 "code_sha256": {
  "coupled.py": "3a7f273bbbc859ee28e894d64317bfa6fc3dd9c7600492ba053c0a857be6e157",
  "dry_loop.py": "56ad517ce41d19b07562c1643989ae2a4fb037d0e5dcca39eb60ed5eab43cbca",
  "dry_probe.py": "45769cb78a58d523f1e6b3c0658b86079197a4b7485d37f493b176b290b19e18",
  "electrothermal.py": "f695410e31fa2961f5a6cac872bf71afb3b23103c5787c4afc173af17fe21144",
  "run_gated.py": "accfa4f43e7e63c87d356b46faca1b1ff683c5b825c58449509fc77d27265065",
  "runaway.py": "fc939f7328172ee07b202d68d67f4f5e7482feee2a0f3e99b3f39934f3e49759",
  "sta_ir.py": "62110aa31337cb321b95039e5b15b8dd336ac5472772627edcacf68827b12942"
 },
 "control_unit": "crc32/w000",
 "k_max": 10,
 "mesh": "n16",
 "pins": {
  "R_sha256": "e96fa5bc3c1e1e92f1966894ed6d3474c19a176fdba9d75b378608cd6886ab13",
  "control_power_manifest_sha256": "6c35e75f382090e96f93c101fe6acd1ea6ae8df0bbbe805a1849b1c2223b672e",
  "derate_tv_sha256": "3d3ac25a4528d2c72b43fb977e95f04ce6b2ba80aba303f3a63d0ce728f9b4e0",
  "g92e_sha256": "383d07de2689dbbaa07bfe167102f50204ce3570469be54ac9ffade6a6b15919",
  "orfs_image": "openroad/orfs@sha256:55266bc72fd67238407fa0c60da5a7f83c25ea14123829df769437d0dd0649ed",
  "power_manifest_sha256": "bb25013aa2dee34294f772afbd39897d5d777a27f4d28df3823e24de19c32b9b",
  "stack_sha256": "9dd5b6a708cfc7697f9cc127d486031d744fecf1d2dec4bed1c89c58035ab291",
  "stage": {
   "6_final.odb": "f9eca7d7ccd6dfe33bd2a03591c5cda56172344454bf0982a5b331dd192eef0f",
   "6_final.sdc": "aecd2c5e7fdf24977354504f71da8640a661f9f4bcfb9f6190d925daa93eef21",
   "6_final.spef": "f95b1e00457df5c11ba0c34dd73e32c48a37b40faff5c04e4b31bc6697de348f",
   "libs/asap7sc7p5t_AO_RVT_TT_nldm_211120.bottom.lib": "6c6b067f522012b67a00fc426a09d6a61d43c14440ce6367250676ee8b121694",
   "libs/asap7sc7p5t_AO_RVT_TT_nldm_211120.upper.lib": "0a20db65a9ef4710b91b5e59ebfff7bbb3a630ff5269d18f7cef536a1b079df0",
   "libs/asap7sc7p5t_INVBUF_RVT_TT_nldm_220122.bottom.lib": "1067a0280991f53fb78745016b80d4e07bcc434c1e4e99a91162dcda96196e17",
   "libs/asap7sc7p5t_INVBUF_RVT_TT_nldm_220122.upper.lib": "7a2cc992622c9a58ba014a65465d6fc7771364951a42f12657c405c9a744cda9",
   "libs/asap7sc7p5t_OA_RVT_TT_nldm_211120.bottom.lib": "34ed0c4273ea6d33fed8b73e3be39765df230049e74aee92e2fc52ee4b2d42ff",
   "libs/asap7sc7p5t_OA_RVT_TT_nldm_211120.upper.lib": "a1d4ac4b8cd6a7b8dd1e9966495efc60571e89cbe51c3291b8b04843e86ddc0b",
   "libs/asap7sc7p5t_SEQ_RVT_TT_nldm_220123.bottom.lib": "dde8b7c3b833f47051677b819e932753c9c29cc60253a92e862d15a17eeff63c",
   "libs/asap7sc7p5t_SEQ_RVT_TT_nldm_220123.upper.lib": "ce58fdcb54bdeb59260af209426b15e6ecffe26dcc30c2664ab1d72ccef640e2",
   "libs/asap7sc7p5t_SIMPLE_RVT_TT_nldm_211120.bottom.lib": "ed5ab5b4c1d9e4c50644f85caf3a3bb84d6ae8d642ded6a84b94d7cc1e14176f",
   "libs/asap7sc7p5t_SIMPLE_RVT_TT_nldm_211120.upper.lib": "1fdf21da331ea67eba070ef4175b30faaa9ad2d81966f20b8296b28d6ce59400"
  }
 },
 "source": "v4-tt-test",
 "stage": "gated",
 "tcr_per_K": 0.0039,
 "timing_ref": {
  "period_min_ps": 1574.83,
  "tns_ps": -449279.9062,
  "wns_ps": -374.8321
 },
 "tol_T_K": 0.0001,
 "tol_V": 1e-05,
 "v_nom": 0.7
}
""")


class Invalid(Exception):
    """Validity or control failure: the verdict is INCONCLUSIVE."""


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def settings_hash(settings):
    return hashlib.sha256(json.dumps(settings, sort_keys=True).encode()).hexdigest()


def load_run(run_dir, reg_settings):
    """Pins and completeness: manifest settings equal the registered ones (except opentsense_head), every expected
    file exists under that settings hash with the expected arms, and summary.json agrees and is complete."""
    run_dir = Path(run_dir)
    for name in ("manifest.json", "summary.json", "controls.json"):
        if not (run_dir / name).is_file():
            raise Invalid(f"no {name} (a runner failure before it was written)")
    man = json.loads((run_dir / "manifest.json").read_bytes())
    settings, h = man["settings"], man["settings_hash"]
    if settings_hash(settings) != h:
        raise Invalid("manifest settings_hash does not match its settings")
    diff = sorted(k for k in set(settings) | set(reg_settings)
                  if k != "opentsense_head" and settings.get(k) != reg_settings.get(k))
    if diff:
        raise Invalid(f"settings differ from the registration: {diff}")
    if not REGISTRATION.is_file() or man.get("registration_sha256") != sha256(REGISTRATION):
        raise Invalid("the run's registration_sha256 is not the sha256 of registration.md")
    cases = {}
    for unit in UNITS:
        arms = ARMS["vectorless" if unit in REPORTED_UNITS else "vcd"]
        for name in ("base", *AMBIENTS):
            p = run_dir / "results" / unit / f"{name}.json"
            if not p.is_file():
                raise Invalid(f"missing {unit}|{name}")
            doc = json.loads(p.read_bytes())
            if doc.get("settings_hash") != h:
                raise Invalid(f"{unit}|{name} written under other settings")
            if name != "base" and sorted(doc["arms"]) != sorted(arms):
                raise Invalid(f"{unit}|{name} arms {sorted(doc['arms'])} != {sorted(arms)}")
            cases[(unit, name)] = doc
    controls = json.loads((run_dir / "controls.json").read_bytes())
    if controls.get("settings_hash") != h:
        raise Invalid("controls.json written under other settings")
    summ = json.loads((run_dir / "summary.json").read_bytes())
    if not (summ.get("complete") is True and summ.get("end_marker") == END_MARKER and not summ.get("missing")
            and not summ.get("failures") and summ.get("settings_hash") == h):
        raise Invalid("summary.json is not complete under these settings")
    if summ.get("expected_cases") != EXPECTED_CASES or len(summ["cases"]) != EXPECTED_CASES:
        raise Invalid(f"summary.json covers {len(summ['cases'])} of {EXPECTED_CASES} cases (the last runner call "
                      "must cover every unit)")
    return man, cases, controls


def raw_sum(ir_raw, tier, stat):
    return ir_raw[tier][f"vdd_{stat}"] + ir_raw[tier][f"vss_{stat}"]


def c5_case(doc):
    """C5 (can-fail): each tier's single-pass raw IR equals the raw IR of the uniform bound at that tier's own
    temperature (avg sum, worst VDD, worst VSS within C5_TOL_REL) and differs from the other bound."""
    sp, bd = doc["arms"]["x1"]["single_pass"], doc["bounds"]
    out = {}
    for tier, own, other in (("bot", "uniform_bot", "uniform_up"), ("up", "uniform_up", "uniform_bot")):
        s = sp["current_scale"][tier]
        mine = {"avg": sp["ir"][tier]["avg_V"] / s, "vdd_max": sp["ir"][tier]["vdd_max_V"] / s,
                "vss_max": sp["ir"][tier]["vss_max_V"] / s}
        ref = {"avg": raw_sum(bd[own]["ir_raw"], tier, "avg"), "vdd_max": bd[own]["ir_raw"][tier]["vdd_max"],
               "vss_max": bd[own]["ir_raw"][tier]["vss_max"]}
        dev = max(abs(mine[k] / ref[k] - 1.0) for k in mine)
        other_rel = abs(mine["avg"] / raw_sum(bd[other]["ir_raw"], tier, "avg") - 1.0)
        out[tier] = {"max_rel_dev": dev, "other_bound_rel": other_rel,
                     "ok": dev <= C5_TOL_REL and other_rel >= C5_MIN_OTHER_REL}
    return out


def check_controls(cases, controls):
    """C0 (host thermal = G4), C1 (25 C timing), recomputed here; C2, C3, linearity (design-level, dry control unit,
    flags as the runner wrote them from its ratios); C5 per case. C4 is enforced per call (node rows): a call that
    fails it raises in the runner and the case is missing. A reported unit without a single pass (thermal solve
    failed at k = 0) has no C5 and does not void the gate; a gated one does."""
    per_case = {}
    for (unit, name), doc in cases.items():
        if name == "base":
            if any(doc["timing"][k] != v for k, v in TIMING_REF.items()):
                raise Invalid(f"C1 failed on {unit}")
            continue
        c0 = doc["c0"]
        if c0["max_abs_K"] is None or not c0["max_abs_K"] <= C0_TOL_K:
            raise Invalid(f"C0 failed on {unit}|{name}")
        if doc["bounds"] is None:
            if unit in REPORTED_UNITS:
                per_case[f"{unit}|{name}"] = None
                continue
            raise Invalid(f"{unit}|{name} has no single pass (thermal solve failed)")
        c5 = c5_case(doc)
        per_case[f"{unit}|{name}"] = c5
        if not all(t["ok"] for t in c5.values()):
            raise Invalid(f"C5 failed on {unit}|{name}: {c5}")
    if not (controls["c2_ok"] and controls["c3"]["ok"] and controls["linearity"]["ok"]):
        raise Invalid("a design-level control (C2, C3 or linearity) failed")
    return per_case


def delay_sign(derate_path, expected_sha):
    """+1 if the pinned df (the grid the runner used) rises with T at every supply, -1 if it falls at every one."""
    if sha256(derate_path) != expected_sha:
        raise Invalid("derate table does not match its pin")
    grid = _coupled().derate_grid_from_json(json.loads(Path(derate_path).read_bytes()))
    steps = np.diff(grid.ratio, axis=1)
    if np.all(steps > 0):
        return 1
    if np.all(steps < 0):
        return -1
    raise Invalid("derate table has no single delay sign in T")


def _coupled():
    name = "g4c_coupled"
    if name not in sys.modules:
        spec = importlib.util.spec_from_file_location(name, HERE / "coupled.py")
        mod = importlib.util.module_from_spec(spec)
        sys.modules[name] = mod
        spec.loader.exec_module(mod)
    return sys.modules[name]


def x10_iterations(cases, unit):
    """Every iteration of the window's 10x arm at both ambients; an ambient with none is not a run that can be read."""
    its = []
    for amb in AMBIENTS:
        got = cases[(unit, amb)]["arms"]["x10"]["iterations"]
        if not got:
            raise Invalid(f"{unit}|{amb}|x10: no iterations")
        its += got
    return its


def worst_node_x10(cases, unit):
    """Largest worst VDD drop or worst VSS bounce of the window's 10x arm, any tier, ambient or iteration (V)."""
    return max(max(it["ir"][t]["vdd_max_V"], it["ir"][t]["vss_max_V"])
               for it in x10_iterations(cases, unit) for t in TIERS)


def x10_low_supply(cases, unit):
    """The 10x loop's supply fell below the derate grid's lowest V at some tier, iteration or ambient. Other ways
    out of the grid (V above V_NOM, T outside the table) are not a scope matter and stay validity failures."""
    return any(min(it["V"].values()) < V_GRID_MIN for it in x10_iterations(cases, unit))


def gated_arms(cases):
    """(unit, arm) pairs the bars read: x1 on every test window; x10 where it stays in the linear-grid range, i.e.
    its worst node <= the limit and its supply never falls below the grid (else reported only, at both ambients)."""
    worst = {u: worst_node_x10(cases, u) for u in GATED_UNITS}
    excluded = sorted(u for u in GATED_UNITS if worst[u] > X10_WORST_NODE_LIMIT_V or x10_low_supply(cases, u))
    pairs = [(u, "x1") for u in GATED_UNITS] + [(u, "x10") for u in GATED_UNITS if u not in excluded]
    return pairs, worst, excluded


def check_validity(cases, pairs):
    """Gated cases: a converged thermal solve at every iteration (else the runner records thermal_*), df inside the
    derate grid, and every tier peak inside the leakage table."""
    for unit, arm in pairs:
        for amb in AMBIENTS:
            doc = cases[(unit, amb)]
            r = doc["arms"][arm]
            if r["status"].startswith("thermal_"):
                raise Invalid(f"{unit}|{amb}|{arm}: thermal fixed point failed ({r['status']})")
            states = [it["state"] for it in r["iterations"]]
            if arm == "x1":
                states += [b["state"] for b in doc["bounds"].values()]
            if any(s["out_of_grid"] for s in states):
                raise Invalid(f"{unit}|{amb}|{arm}: df outside the derate grid")
            peak = max(max(it["T"]["bot_peak_K"], it["T"]["up_peak_K"]) for it in r["iterations"])
            if peak > LEAK_TABLE_MAX_K:
                raise Invalid(f"{unit}|{amb}|{arm}: tier peak {peak} K above the leakage table")


def b1(cases, pairs):
    """Outer loop converged (both tolerances) within K_max at both ambients; not_converged and diverged_v fail."""
    return {f"{u}|{a}": all(cases[(u, amb)]["arms"][a]["status"] == "converged" for amb in AMBIENTS)
            for u, a in pairs}


def b2(cases, pairs, sign):
    """25 C < 300 K < 358.15 K, on the single pass and on the converged state: period_min in the pinned delay sign,
    and per tier the worst VDD drop + worst VSS bounce sum (max_V, a bound: two nodes, L104) rising."""
    out = {}
    for u, a in pairs:
        base = cases[(u, "base")]
        arm = float(a[1:])
        rows = {}
        for point in ("single_pass", "final"):
            st = [cases[(u, amb)]["arms"][a][point] for amb in AMBIENTS]
            per = [base["timing"]["period_min_ps"]] + [s["timing"]["period_min_ps"] for s in st]
            t_ok = all(sign * (y - x) > 0 for x, y in itertools.pairwise(per))
            ir_ok = all(raw_sum(base["ir_raw"], t, "max") * arm < st[0]["ir"][t]["max_V"] < st[1]["ir"][t]["max_V"]
                        for t in TIERS)
            rows[point] = {"period_min_ps": per, "timing_ok": t_ok, "ir_ok": ir_ok}
        # the final state is the converged one only if the loop converged at both ambients
        converged = all(cases[(u, amb)]["arms"][a]["status"] == "converged" for amb in AMBIENTS)
        out[f"{u}|{a}"] = {**rows, "final_converged": converged,
                           "ok": converged and all(r["timing_ok"] and r["ir_ok"] for r in rows.values())}
    return out


def b3_case(doc):
    """Single pass (x1, k = 0) vs the uniform bound at the hotter tier's mean, both at V_nom (A4)."""
    sp = doc["arms"]["x1"]["single_pass"]
    hot = "uniform_bot" if sp["T"]["bot_mean_K"] >= sp["T"]["up_mean_K"] else "uniform_up"
    p_hot = doc["bounds"][hot]["timing"]["period_min_ps"]
    gap = p_hot - sp["timing"]["period_min_ps"]
    final_gap = p_hot - doc["arms"]["x1"]["final"]["timing"]["period_min_ps"]
    return {"hot_bound": hot, "gap_ps": gap, "final_gap_ps": final_gap, "ok": abs(gap) > B3_MIN_GAP_PS}


def score(cases, controls, sign):
    """Controls, validity and bars on loaded cases; returns the verdict document body."""
    c5 = check_controls(cases, controls)
    pairs, worst, excluded = gated_arms(cases)
    check_validity(cases, pairs)
    r1, r2 = b1(cases, pairs), b2(cases, pairs, sign)
    r3 = {f"{u}|{amb}": b3_case(cases[(u, amb)]) for u in GATED_UNITS for amb in AMBIENTS}
    bars = {"B1": all(r1.values()), "B2": all(r["ok"] for r in r2.values()), "B3": all(r["ok"] for r in r3.values())}
    reported = {}
    for u in REPORTED_UNITS:
        for amb in AMBIENTS:
            doc = cases[(u, amb)]
            fin = doc["arms"]["x1"]["final"]
            reported[f"{u}|{amb}"] = {"status": doc["arms"]["x1"]["status"],
                                      "b3": b3_case(doc) if doc["bounds"] else None,
                                      "period_min_ps_x1_final": fin["timing"]["period_min_ps"] if fin else None}
    return {"verdict": "PASS" if all(bars.values()) else "FAIL", "bars": bars, "delay_sign": sign,
            "gated_arms": [f"{u}|{a}" for u, a in pairs], "x10_reported_only": excluded,
            "x10_worst_node_V": worst, "B1": r1, "B2": r2, "B3": r3, "C5": c5, "reported": reported}


def evaluate(run_dir, reg_settings=REG_SETTINGS):
    body = {"gate": "G4c", "evaluator_sha256": sha256(Path(__file__)), "run_dir": str(run_dir)}
    try:
        if reg_settings is None:
            raise Invalid("registration settings are not filled in")
        man, cases, controls = load_run(run_dir, reg_settings)
        sign = delay_sign(DERATE_TV, reg_settings["pins"]["derate_tv_sha256"])
        body.update({"registration_sha256": man["registration_sha256"], "settings_hash": man["settings_hash"],
                     **score(cases, controls, sign)})
    except Invalid as exc:
        body.update({"verdict": "INCONCLUSIVE", "reason": str(exc)})
    except (OSError, KeyError, TypeError, ValueError, ZeroDivisionError) as exc:  # malformed run: not scored (L59)
        body.update({"verdict": "INCONCLUSIVE", "reason": f"unreadable run: {type(exc).__name__}: {exc}"})
    return body


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("run_dir", type=Path)
    ap.add_argument("--out", type=Path)
    args = ap.parse_args(argv)
    body = evaluate(args.run_dir)
    out = args.out or args.run_dir / "verdict.json"
    out.write_text(json.dumps(body, indent=1, allow_nan=False) + "\n", encoding="utf-8", newline="\n")
    print(json.dumps({k: body.get(k) for k in ("verdict", "reason", "bars", "x10_reported_only")}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
