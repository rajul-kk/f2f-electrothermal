"""G4c probe: per-tier timing and static IR at G4's T*, single pass and coupled (P, T, V), on one power source.

    python gates/g4c/dry_probe.py OUT_DIR [--check-inputs] [unit ...]     (dry: v3-tt units only)
    python gates/g4c/run_gated.py OUT_DIR [--check-inputs] [unit ...]     (gated: v4-tt-test, after registration)

Runs on the host (numpy + OpenTSense on PYTHONPATH); each OpenROAD state is one container of the pinned ORFS image
(sta_ir.py). A run reads only its own source's units (the dry entry refuses the sealed v4 windows), and only the
unit's own VCD is mounted. The design-level controls (C2, C3, linearity) always run on the dry control unit with
v3-tt inputs, the path dry v2 exercised. Outputs: results/<unit>/base.json, results/<unit>/<ambient>.json, controls.json, summary.json (written
after every case; `complete` means every expected case and the controls are present under these settings, while
validity is read separately from controls_ok, c0_all_ok, c1_all_ok and each arm's status). Resume skips a case
only if its file carries the same settings hash (A17). Design and lints: gates/g4c/draft.md, "Dry script design".
"""
import argparse
import hashlib
import importlib.util
import json
import os
import shutil
import sys
import time
from dataclasses import dataclass
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent


def load_unique_module(mod_name, path):
    """L101: load a gate module by path under a unique name."""
    if mod_name in sys.modules:
        return sys.modules[mod_name]
    spec = importlib.util.spec_from_file_location(mod_name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[mod_name] = mod
    spec.loader.exec_module(mod)
    return mod


cp = load_unique_module("g4c_coupled", HERE / "coupled.py")
si = load_unique_module("g4c_sta_ir", HERE / "sta_ir.py")
g4 = load_unique_module("g4c_g4_dry_loop", ROOT / "gates/g4/dry_loop.py")

from opentsense.thermal import electrothermal as et
from opentsense.thermal import runaway

MESH = "n16"


@dataclass(frozen=True)
class Source:
    """One G3 power source and the records that go with it (A9: units and manifest pin from G4's G3_POWER_SOURCES)."""
    name: str        # key of g4.G3_POWER_SOURCES
    stage: str       # "dry" or "gated"
    g3_dir: Path     # G3 power record: power_manifest.json, results/<unit>/receipt.json and maps
    vcd_dir: Path    # G3 VCDs, <program>/w<NNN>.vcd
    c0_dir: Path     # G4 n16 margins at the same power, <unit>/margin_n16.json (C0 reference)
    end_marker: str

    @property
    def manifest_sha(self):
        return g4.G3_POWER_SOURCES[self.name][0]

    @property
    def units(self):
        return g4.G3_POWER_SOURCES[self.name][3]


DRY = Source("v3-tt", "dry", ROOT / "gates/g3/record/2026-11-23_power_v3",
             ROOT / "gates/g3/record/2026-11-22_dry_v1/results", ROOT / "gates/g4/record/2026-11-23_dry_v3/results",
             "G4C_DRY_COMPLETE")
GATED = Source("v4-tt-test", "gated", ROOT / "gates/g3/record/2026-11-23_power_v4",
               ROOT / "gates/g3/record/2026-11-23_dry_v2/results", ROOT / "gates/g4/record/2026-11-23_dry_v4/results",
               "G4C_GATED_COMPLETE")
# The design files (DB, SDC, SPEF, libs) come from the v3 stage for every source; build_context checks that the
# source's manifest names the same archive, Liberties, image and corner.
G3_DIR = DRY.g3_dir
STAGE_DIR = G3_DIR / "stage"
STAGE_LIST_SHA = "2293648fc2b821060f0a55070604251846a63cc284a4fd9722f5c5edf0ad78a6"
DESIGN_KEYS = ("archive_sha256", "liberty_sha256", "orfs_image", "corner")
OPS_DIR = ROOT / "gates/g4/record/2026-11-22_dry_v1/operators"
G92E = Path("D:/Work/FYP-search/fyp/opentsense/gates/g92e/record/asap7/result.json")
# Owner, 25 Nov ("extend the table"): 0-150 C; equal to the 0-125 C table (7b54fba0) at every shared node.
DERATE_TV = HERE / "record/2026-11-25_derate_tv150/derate_tv150.json"
DERATE_TV_SHA = "3d3ac25a4528d2c72b43fb977e95f04ce6b2ba80aba303f3a63d0ce728f9b4e0"
# Un-derated TT timing of 6_final (activity-independent): pre-flight p8.log / p10.log and smoke base state.
TIMING_REF = {"wns_ps": -374.8321, "tns_ps": -449279.9062, "period_min_ps": 1574.83}
CONTROL_UNIT = "crc32/w000"
# Owner, 25 Nov ("real activity"): the 10x arm runs only on units with a VCD. At 10x the vectorless default's
# upper-tier worst VDD drop (455 mV) plus worst VSS bounce (532 mV) exceeds the 0.7 V supply (dry v1).
VECTORLESS_UNITS = ("default",)
ARMS_VCD = (1.0, 10.0)
ARMS_VECTORLESS = (1.0,)
# C0: host fixed point vs G4 dry v3 (pinned image); both run runaway.classify on the same inputs, so only BLAS
# round-off separates them (L66).
C0_TOL_K = 1e-6
C2_TOL_X2, C2_TOL_X1 = 2e-3, 1e-3  # owner decision 5
LIN_TOL = 1e-3
# Linearity: the clock period stretched 2x halves every global-activity toggle rate; the control must move power by at
# least this much, or it has not tested anything (L29).
LIN_STRETCH = 2.0
LIN_MIN_DROP = 0.25
# L102/N2: PDNSim voltage CSV rows per net (one per instance on that tier's grid), pinned from the pre-flight.
REF_NODE_COUNTS = {"BOT_VDD": 11316, "BOT_VSS": 11316, "TOP_VDD": 10910, "TOP_VSS": 10910}


class GuardError(RuntimeError):
    """A per-call validity guard failed: the case is invalid (INCONCLUSIVE), never scored."""


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def write_json_atomic(path, obj):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        json.dump(obj, f, indent=1, allow_nan=False)
    os.replace(tmp, path)


def verify_stage(stage_dir=STAGE_DIR, list_path=G3_DIR / "stage.sha256", expected=STAGE_LIST_SHA):
    """L85/L100: the stage list is pinned, and every file the Tcl reads (DB, SDC, SPEF, libs) matches it."""
    if sha256(list_path) != expected:
        raise ValueError("stage.sha256 does not match its pin")
    listed = {}
    for line in Path(list_path).read_text(encoding="utf-8").splitlines():
        digest, name = line.split(maxsplit=1)
        listed[name.lstrip("*").removeprefix("./")] = digest
    # The Tcl globs libs/*.lib, so the libs on disk must be exactly the pinned ones (no extra, none missing).
    pinned_libs = sorted(n for n in listed if n.startswith("libs/") and n.endswith(".lib"))
    disk_libs = sorted(p.relative_to(stage_dir).as_posix() for p in Path(stage_dir, "libs").glob("*.lib"))
    if not pinned_libs or disk_libs != pinned_libs:
        raise ValueError(f"stage libs on disk {disk_libs} != pinned libs {pinned_libs}")
    needed = ["6_final.odb", "6_final.sdc", "6_final.spef", *pinned_libs]
    for name in needed:
        if name not in listed:
            raise ValueError(f"stage file {name} is not in the pinned list")
        if sha256(Path(stage_dir) / name) != listed[name]:
            raise ValueError(f"stage file {name} does not match the pinned list")
    return {n: listed[n] for n in needed}


def unit_activity(unit, manifest, vcd_dir):
    """(Tcl activity block, VCD host path or None) for a unit; the VCD is checked against its source's manifest."""
    if unit in VECTORLESS_UNITS:
        return si.vectorless_activity(), None
    entry = manifest["vcd_units"][unit]
    vcd = Path(vcd_dir) / entry["program"] / f"w{entry['window_index']:03d}.vcd"
    if sha256(vcd) != entry["vcd_sha256"]:
        raise ValueError(f"{unit}: VCD does not match the power manifest")
    return si.vcd_activity(), vcd


def arms_for(unit):
    """Current-scale arms a unit runs: 1x always, 10x only with real activity (a VCD)."""
    return ARMS_VECTORLESS if unit in VECTORLESS_UNITS else ARMS_VCD


def load_receipt(unit, g3_dir):
    """G3 receipt; its instance count must equal the pinned node rows of the two VDD grids (N2)."""
    rec = json.loads((Path(g3_dir) / "results" / unit / "receipt.json").read_bytes())
    n_nodes = REF_NODE_COUNTS["BOT_VDD"] + REF_NODE_COUNTS["TOP_VDD"]
    if rec["meta"]["instance_count"] != n_nodes:
        raise ValueError(f"{unit}: receipt instance_count {rec['meta']['instance_count']} != pinned nodes {n_nodes}")
    return rec


def make_evaluator(unit, activity, vcd, ref_power, ref_vcd_pins, calls_dir, runner):
    """evaluate_state for coupled_loop: one container per state, per-call guards, IR from the voltage CSVs."""
    counter = {"n": 0}

    def evaluate(state, tag=None, body=None):
        counter["n"] += 1
        d = Path(calls_dir) / (tag or f"s{counter['n']:03d}")
        if d.exists():
            shutil.rmtree(d)
        d.mkdir(parents=True)
        tcl = d / "state.tcl"
        tcl.write_text(si.render(activity, body or si.state_body(state)), encoding="utf-8", newline="\n")
        text, wall, peak = runner(STAGE_DIR, tcl, d, vcd)
        (d / "log.txt").write_text(text, encoding="utf-8", newline="\n")
        parsed = si.parse_log(text)
        ir_raw, counts = si.read_ir(d)
        for csv_path in d.glob("v_*.csv"):
            csv_path.unlink()  # 4 x ~0.6 MB per call; the parsed values and the log are kept
        issues = si.guard_issues(parsed, ref_power, ref_vcd_pins, counts, REF_NODE_COUNTS)
        if issues:
            raise GuardError(f"{unit} {d.name}: {issues}")
        return {"ir_raw": ir_raw, "timing": parsed.get("timing"), "wall_s": wall, "peak_bytes": peak,
                "call": d.name, "text": text}

    return evaluate


def c0_reference(source, unit, maps_sha):
    """G4's margin_n16.json for this unit, checked to be on the same power manifest and maps (A2)."""
    doc = json.loads((source.c0_dir / unit / "margin_n16.json").read_bytes())
    if doc["power_manifest_sha256"] != source.manifest_sha or doc["maps_sha256"] != maps_sha:
        raise ValueError(f"{unit}: C0 reference in {source.c0_dir.parent.name} is on other power inputs")
    return doc


def c0_check(case, ref_doc, amb_name):
    """Host fixed point at V_nom vs G4's nominal tier peaks and means."""
    ref = ref_doc["ambients"][amb_name]["nominal"]
    t, status = case.solve({tier: cp.V_NOM for tier in cp.TIERS})
    if status != "converged" or not np.all(np.isfinite(t)):
        return {"ok": False, "max_abs_K": None, "status": status}
    stats = cp.tier_stats(t)
    pairs = {"bot_peak_K": "bottom_peak_K", "up_peak_K": "upper_peak_K",
             "bot_mean_K": "bottom_mean_K", "up_mean_K": "upper_mean_K"}
    err = max(abs(stats[k] - ref[v]) for k, v in pairs.items())
    return {"ok": err <= C0_TOL_K, "max_abs_K": err, "status": status}


def bounds(evaluate, single_pass, grid):
    """B3 bounds: both tiers at the single-pass upper mean, and both at the bottom mean (V = V_nom)."""
    v = {tier: cp.V_NOM for tier in cp.TIERS}
    out = {}
    for name, key in (("uniform_up", "up_mean_K"), ("uniform_bot", "bot_mean_K")):
        t = single_pass["T"][key]
        state = cp.state_for({"bot_mean_K": t, "up_mean_K": t}, v, grid)
        res = evaluate(state, tag=name)
        out[name] = {"T_K": t, "state": state, "timing": res["timing"], "ir_raw": res["ir_raw"]}
    return out


def run_unit(unit, ambients, ctx, out_dir, runner, settings_hash):
    """Base state plus, per ambient, C0, the coupled arms (arms_for) and the B3 bounds. One file per case (A16/A17)."""
    src = ctx["source"]
    activity, vcd = unit_activity(unit, ctx["manifest"], src.vcd_dir)
    rec = load_receipt(unit, src.g3_dir)
    ref_power = float(rec["meta"]["design_total_W"]["total"])
    ref_vcd_pins = rec["meta"].get("annotation", {}).get("vcd_pins")
    if vcd is not None and ref_vcd_pins is None:
        raise ValueError(f"{unit}: G3 receipt has no VCD pin count")
    dyn, leak_anchor, meta = g4.load_g3_unit_power(src.g3_dir, unit, expected_manifest_sha=src.manifest_sha)
    c0_ref = c0_reference(src, unit, meta["maps_sha256"])
    calls = out_dir / "calls" / unit.replace("/", "_")
    evaluate = make_evaluator(unit, activity, vcd, ref_power, ref_vcd_pins, calls, runner)

    base_path = out_dir / "results" / unit / "base.json"
    if not _done(base_path, settings_hash):
        st = {"df_bot": 1.0, "df_up": 1.0, "wf_bot": 1.0, "wf_up": 1.0, "wf_hb": 1.0}
        res = evaluate(st, tag="base")
        c1 = {k: res["timing"][k] == TIMING_REF[k] for k in TIMING_REF}
        write_json_atomic(base_path, {"settings_hash": settings_hash, "unit": unit, "timing": res["timing"],
                                      "ir_raw": res["ir_raw"], "c1_timing": c1, "c1_ok": all(c1.values()),
                                      "c1_power_W": ref_power, "wall_s": res["wall_s"], "peak_bytes": res["peak_bytes"]})
    for amb_name in ambients:
        path = out_dir / "results" / unit / f"{amb_name}.json"
        if _done(path, settings_hash):
            continue
        case = cp.ThermalCase(ctx["r_op"], dyn, leak_anchor, ctx["curve"], g4.TEMPS_C, g4.AMBIENTS_K[amb_name],
                              runaway.classify, et.LeakModel)
        t0 = time.monotonic()
        c0 = c0_check(case, c0_ref, amb_name)
        arms = {}
        for arm in arms_for(unit):
            tagged = _tagged(evaluate, f"{amb_name}_x{arm:g}")
            arms[f"x{arm:g}"] = cp.coupled_loop(case, tagged, ctx["grid"], arm=arm)
        single = arms["x1"]["single_pass"]
        # No single pass (thermal solve failed at k = 0): the case is recorded with its status, no bounds.
        bnd = bounds(_tagged(evaluate, amb_name), single, ctx["grid"]) if single else None
        write_json_atomic(path, {"settings_hash": settings_hash, "unit": unit, "ambient": amb_name,
                                 "T_amb_K": g4.AMBIENTS_K[amb_name], "c0": c0, "p0_W": case.p0,
                                 "arms": arms, "bounds": bnd, "wall_s": time.monotonic() - t0,
                                 "g3_power_meta": {"maps_sha256": meta["maps_sha256"]}})


def _tagged(evaluate, prefix):
    """Name each call directory after its case and iteration, so logs map to records."""
    counter = {"n": 0}

    def call(state, tag=None):
        counter["n"] += 1
        name = tag or f"k{counter['n'] - 1}"
        return evaluate(state, tag=f"{prefix}_{name}")

    return call


def _done(path, settings_hash):
    if not Path(path).is_file():
        return False
    doc = json.loads(Path(path).read_bytes())
    if doc.get("settings_hash") != settings_hash:
        raise ValueError(f"{path}: written under other settings; use a new run directory (A14)")
    return True


def run_controls(ctx, out_dir, runner, settings_hash):
    """C2 (per-tier resistance doubling), C3 (per-tier derate on a cross-tier path), linearity in current."""
    path = out_dir / "controls.json"
    if _done(path, settings_hash):
        return json.loads(path.read_bytes())
    activity, vcd = unit_activity(CONTROL_UNIT, ctx["control_manifest"], DRY.vcd_dir)
    rec = load_receipt(CONTROL_UNIT, DRY.g3_dir)
    ev = make_evaluator(CONTROL_UNIT, activity, vcd, float(rec["meta"]["design_total_W"]["total"]),
                        rec["meta"]["annotation"]["vcd_pins"], out_dir / "calls" / "controls", runner)
    one = {"df_bot": 1.0, "df_up": 1.0, "wf_hb": 1.0}
    base = ev({**one, "wf_bot": 1.0, "wf_up": 1.0}, tag="c2_base")["ir_raw"]
    c2 = {}
    for name, wb, wu in (("bot2", 2.0, 1.0), ("up2", 1.0, 2.0), ("both2", 2.0, 2.0)):
        ir = ev({**one, "wf_bot": wb, "wf_up": wu}, tag=f"c2_{name}")["ir_raw"]
        c2[name] = _c2_ratios(base, ir, {"bot": wb, "up": wu})
    # C3 keeps the IR body (unscaled) first so the per-call guards see the same CSVs as every other call.
    c3 = si.c3_check(ev(None, tag="c3", body=si.ir_body(1.0, 1.0, 1.0) + si.c3_body())["text"])
    lin = {f: _linearity_call(out_dir / "calls" / "controls" / f"lin_f{f:g}", f, runner) for f in (1.0, LIN_STRETCH)}
    linearity = _linearity(lin[1.0], lin[LIN_STRETCH])
    doc ={"settings_hash": settings_hash, "unit": CONTROL_UNIT,
           "c2": c2, "c2_ok": all(r["ok"] for r in c2.values()), "c3": c3, "linearity": linearity}
    write_json_atomic(path, doc)
    return doc


def _c2_ratios(base, ir, factors):
    """Each tier's IR ratio (avg and max, VDD+VSS) must equal its own resistance factor: 2 +- 2e-3, 1 +- 1e-3."""
    out, ok = {}, True
    for tier in cp.TIERS:
        for stat in ("avg", "max"):
            r = (ir[tier][f"vdd_{stat}"] + ir[tier][f"vss_{stat}"]) / (base[tier][f"vdd_{stat}"] + base[tier][f"vss_{stat}"])
            tol = C2_TOL_X2 if factors[tier] == 2.0 else C2_TOL_X1
            out[f"{tier}_{stat}"] = r
            ok = ok and abs(r - factors[tier]) <= tol
    out["ok"] = ok
    return out


def _linearity_call(d, f, runner):
    """Global activity with the clock period stretched by f: per-tier instance power and raw IR in one call."""
    if d.exists():
        shutil.rmtree(d)
    d.mkdir(parents=True)
    tcl = d / "state.tcl"
    tcl.write_text(si.render(si.linearity_activity(f), si.ir_body(1.0, 1.0, 1.0) + si.tier_power_body()),
                   encoding="utf-8", newline="\n")
    text, _, _ = runner(STAGE_DIR, tcl, d, None)
    (d / "log.txt").write_text(text, encoding="utf-8", newline="\n")
    parsed = si.parse_log(text)
    ir, counts = si.read_ir(d)
    for csv_path in d.glob("v_*.csv"):
        csv_path.unlink()
    issues = [] if parsed["end_marker"] else ["missing end marker"]
    issues += [f"{len(parsed['errors'])} ERROR lines"] if parsed["errors"] else []
    issues += [] if f"CLOCK_STRETCH {f:.12g} " in text else [f"no CLOCK_STRETCH {f:g} line"]
    issues += [] if counts == REF_NODE_COUNTS else [f"voltage CSV node counts {counts} != {REF_NODE_COUNTS}"]
    if issues:
        raise GuardError(f"linearity f={f:g}: {issues}")
    return {"power": si.parse_tier_power(text), "ir": ir, "total_W": parsed["power_total_W"]}


def _linearity(lo, hi):
    """IR must follow each tier's current: IR ratio / tier power ratio within LIN_TOL (same V, so P ratio = I ratio),
    and the stretch must have cut tier power by at least LIN_MIN_DROP (else the control tested nothing)."""
    ratio_p = {t: hi["power"][t] / lo["power"][t] for t in cp.TIERS}
    ratio_ir = {t: (hi["ir"][t]["vdd_avg"] + hi["ir"][t]["vss_avg"]) / (lo["ir"][t]["vdd_avg"] + lo["ir"][t]["vss_avg"])
                for t in cp.TIERS}
    ok = all(abs(ratio_ir[t] / ratio_p[t] - 1.0) <= LIN_TOL and ratio_p[t] <= 1.0 - LIN_MIN_DROP for t in cp.TIERS)
    return {"power_ratio": ratio_p, "ir_ratio": ratio_ir, "ok": ok}


def _load_manifest(source):
    path = source.g3_dir / "power_manifest.json"
    if sha256(path) != source.manifest_sha:
        raise ValueError(f"G3 {source.name} power manifest does not match its pin")
    return json.loads(path.read_bytes())


def build_context(source=DRY, ops_dir=OPS_DIR, g92e=G92E, derate_path=DERATE_TV):
    """Authenticate every shared input before any compute (A2, L83, L85) and return what the cases need."""
    control_manifest = _load_manifest(DRY)
    manifest = _load_manifest(source)
    if control_manifest["orfs_image"] != si.ORFS_IMAGE:
        raise ValueError("G3 v3 power ran on another ORFS image")
    if any(manifest[k] != control_manifest[k] for k in DESIGN_KEYS):
        raise ValueError(f"G3 {source.name} names another design, Liberty set, image or corner than the v3 stage")
    stage = verify_stage()
    pins = g4.G4_DRY_V1_OPERATOR_PINS[MESH]
    r_mat, _, op_rec = g4.load_verified_operator(ops_dir, MESH, expected_stack_sha=pins["stack_sha256"],
                                                 expected_r_sha=pins["R_sha256"])
    curve, _, g92e_sha = g4.load_g92e_rvt_curve(g92e)
    if sha256(derate_path) != DERATE_TV_SHA:
        raise ValueError(f"{Path(derate_path).name} does not match its pin")
    grid = cp.derate_grid_from_json(json.loads(Path(derate_path).read_bytes()))
    return {"source": source, "manifest": manifest, "control_manifest": control_manifest,
            "r_op": runaway.operator(r_mat), "curve": curve, "grid": grid,
            "pins": {"power_manifest_sha256": source.manifest_sha, "control_power_manifest_sha256": DRY.manifest_sha,
                     "stage": stage, "R_sha256": op_rec["R_sha256"],
                     "stack_sha256": op_rec["stack_sha256"], "g92e_sha256": g92e_sha,
                     "derate_tv_sha256": DERATE_TV_SHA, "orfs_image": si.ORFS_IMAGE}}


def build_settings(ctx):
    """Everything that makes the scores (A17: code, image, models; not the registration or an evaluator)."""
    code = {p.name: sha256(p) for p in (HERE / "coupled.py", HERE / "sta_ir.py", HERE / "dry_probe.py",
                                         HERE / "run_gated.py", ROOT / "gates/g4/dry_loop.py", Path(runaway.__file__), Path(et.__file__))}
    src = ctx["source"]
    return {"source": src.name, "stage": src.stage, "c0_dir": src.c0_dir.relative_to(ROOT).as_posix(),
            "control_unit": CONTROL_UNIT, "mesh": MESH, "arms": {"vcd": list(ARMS_VCD), "vectorless": list(ARMS_VECTORLESS),
                                                    "vectorless_units": list(VECTORLESS_UNITS)}, "tol_T_K": cp.TOL_T_K, "tol_V": cp.TOL_V,
            "k_max": cp.K_MAX, "tcr_per_K": cp.TCR_PER_K, "v_nom": cp.V_NOM, "timing_ref": TIMING_REF,
            "pins": ctx["pins"], "code_sha256": code,
            "opentsense_head": os.environ.get("OPENTSENSE_GIT_HEAD", "unrecorded")}


def _arm_summary(r):
    final = r["final"]
    return {"status": r["status"], "iterations": len(r["iterations"]),
            "out_of_grid": any(it["state"]["out_of_grid"] for it in r["iterations"]),
            "period_min_ps": final["timing"]["period_min_ps"] if final else None,
            "ir_avg_V": {t: final["ir"][t]["avg_V"] for t in cp.TIERS} if final else None,
            # worst VDD drop and worst VSS bounce per tier (their sum, max_V, is a bound): the 10x scope evidence
            "ir_max_V": {t: {k: final["ir"][t][k] for k in ("vdd_max_V", "vss_max_V", "max_V")} for t in cp.TIERS}
            if final else None}


def _all_true(flags):
    """L29: a control over no cases has not held."""
    return bool(flags) and all(flags)


def summarize(out_dir, units, ambients, settings_hash, controls, source=DRY):
    """Inventory every expected case (L29/L34): complete only when all exist under these settings and controls ran."""
    cases, missing = {}, []
    for unit in units:
        for name in ("base", *ambients):
            p = Path(out_dir) / "results" / unit / f"{name}.json"
            doc = json.loads(p.read_bytes()) if p.is_file() else None
            if doc is None or doc.get("settings_hash") != settings_hash:
                missing.append(f"{unit}|{name}")
            elif name == "base":
                cases[f"{unit}|base"] = {"c1_ok": doc["c1_ok"], "period_min_ps": doc["timing"]["period_min_ps"]}
            elif sorted(doc["arms"]) != sorted(f"x{a:g}" for a in arms_for(unit)):
                missing.append(f"{unit}|{name}|arms")  # an arm absent, or one that must not run, is not a case
            else:
                cases[f"{unit}|{name}"] = {"c0_ok": doc["c0"]["ok"],
                                           **{arm: _arm_summary(r) for arm, r in doc["arms"].items()}}
    controls_ok = controls is not None and controls["c2_ok"] and controls["c3"]["ok"] and controls["linearity"]["ok"]
    complete = not missing and controls is not None
    c0 = [c["c0_ok"] for k, c in cases.items() if not k.endswith("|base")]
    c1 = [c["c1_ok"] for k, c in cases.items() if k.endswith("|base")]
    return {"gate": "G4c", "stage": source.stage, "source": source.name, "settings_hash": settings_hash,
            "expected_cases": len(units) * (1 + len(ambients)), "missing": missing, "cases": cases,
            "controls_ok": bool(controls_ok),
            # A flag holds only over every expected case (N7): a missing case is not a pass.
            "c0_all_ok": len(c0) == len(units) * len(ambients) and _all_true(c0),
            "c1_all_ok": len(c1) == len(units) and _all_true(c1),
            "complete": complete, "end_marker": source.end_marker if complete else None}


def check_inputs(ctx, units):
    """Every per-unit input a run reads (VCD, receipt, maps, C0 reference), hashed with no OpenROAD call, so a path
    or pin error shows before a long run starts rather than in its middle."""
    src, out = ctx["source"], {}
    for unit in units:
        _, vcd = unit_activity(unit, ctx["manifest"], src.vcd_dir)
        rec = load_receipt(unit, src.g3_dir)
        if vcd is not None and rec["meta"].get("annotation", {}).get("vcd_pins") is None:
            raise ValueError(f"{unit}: G3 receipt has no VCD pin count")
        _, _, meta = g4.load_g3_unit_power(src.g3_dir, unit, expected_manifest_sha=src.manifest_sha)
        ref = c0_reference(src, unit, meta["maps_sha256"])
        if sorted(ref["ambients"]) != sorted(g4.AMBIENTS_K):
            raise ValueError(f"{unit}: C0 reference ambients {sorted(ref['ambients'])}")
        out[unit] = {"vcd": None if vcd is None else vcd.relative_to(ROOT).as_posix(), "maps_sha256": meta["maps_sha256"]}
    return out


def main(argv=None, source=DRY, run_meta=None):
    """run_meta: extra provenance for manifest.json (not in the settings hash), e.g. the registration's sha256."""
    ap = argparse.ArgumentParser(description=f"G4c {source.stage} run ({source.name} units only)")
    ap.add_argument("out_dir", type=Path)
    ap.add_argument("--check-inputs", action="store_true", help="hash every per-unit input and stop (no OpenROAD)")
    ap.add_argument("units", nargs="*", help=f"subset of the {source.name} units (default: all)")
    args = ap.parse_args(argv)
    units = tuple(args.units) or source.units
    bad = [u for u in units if u not in source.units]
    if bad:
        raise SystemExit(f"not {source.name} units (other sources are refused): {bad}")
    ambients = tuple(g4.AMBIENTS_K)
    ctx = build_context(source)
    if args.check_inputs:
        checked = check_inputs(ctx, units)
        print(json.dumps({"source": source.name, "units": len(checked), "inputs": checked}, indent=1))
        print("G4C_INPUTS_OK", flush=True)
        return 0
    settings = build_settings(ctx)
    settings_hash = hashlib.sha256(json.dumps(settings, sort_keys=True).encode()).hexdigest()
    out = args.out_dir
    out.mkdir(parents=True, exist_ok=True)
    manifest_path = out / "manifest.json"
    manifest = {"settings_hash": settings_hash, "settings": settings, **(run_meta or {})}
    # A resume must match the whole manifest, provenance included (a gated run keeps the registration it began under).
    if manifest_path.is_file() and json.loads(manifest_path.read_bytes()) != json.loads(json.dumps(manifest)):
        raise SystemExit(f"{out} was written under other settings or another registration; use a new run directory (A14)")
    write_json_atomic(manifest_path, manifest)
    controls, failures = None, {}
    for unit in units:
        print(f"[{time.strftime('%H:%M:%S')}] {unit}", flush=True)
        try:
            run_unit(unit, ambients, ctx, out, si.docker_runner, settings_hash)
        except Exception as exc:  # noqa: BLE001 -- A16: any failure in one unit voids that unit only, recorded with its type
            failures[unit] = f"{type(exc).__name__}: {exc}"
            print(f"  FAILED {unit}: {exc}", flush=True)
        write_json_atomic(out / "summary.json",
                          {**summarize(out, units, ambients, settings_hash, controls, source), "failures": failures})
    # The controls run once per directory: in a dry run with their unit, in a gated run always (their unit is a dry one).
    if CONTROL_UNIT in units or source.stage == "gated":
        print(f"[{time.strftime('%H:%M:%S')}] controls", flush=True)
        try:
            controls = run_controls(ctx, out, si.docker_runner, settings_hash)
        except Exception as exc:  # noqa: BLE001 -- A16: a control failure is recorded, the units stand
            failures["controls"] = f"{type(exc).__name__}: {exc}"
    elif _done(out / "controls.json", settings_hash):  # a subset run reuses controls from this directory
        controls = json.loads((out / "controls.json").read_bytes())
    summary = {**summarize(out, units, ambients, settings_hash, controls, source), "failures": failures}
    write_json_atomic(out / "summary.json", summary)
    print(json.dumps({k: summary[k] for k in ("complete", "controls_ok", "c0_all_ok", "c1_all_ok", "missing")}))
    print(source.end_marker if summary["complete"] else f"G4C_{source.stage.upper()}_INCOMPLETE", flush=True)
    return 0 if summary["complete"] else 1


if __name__ == "__main__":
    sys.exit(main())
