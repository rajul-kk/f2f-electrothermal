"""M2b dry control: does a 1.10-scaled upper Liberty time like M2a's 1.10 upper-cell derate on the same layout?

    python -B gates/m2/m2b/equiv_check.py OUT      -> OUT/equiv.json (+ OUT/stage, OUT/state.tcl, OUT/state.log)

G4c's pinned v3 stage (G1b's Ibex layout, TT libs) is copied with its five upper libs scaled by 1.10
(`scale_lib.py`), then timed underated through G4c's state runner. M2a's df_up 1.10 row on the unscaled stage
(`gates/m2/record/2026-11-27_derate_v1/probe.json`) is the reference. Pass rule, fixed before the run (27 Nov):
period_min and WNS within 0.05 ps, TNS within 0.1%. A pass means the flow run in M2b sees the slowdown M2a measured.
"""
import json
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "gates" / "g4c"))
import dry_probe as dp
import scale_lib as sl
import sta_ir as si

FACTOR = 1.10
M2A = ROOT / "gates" / "m2" / "record" / "2026-11-27_derate_v1" / "probe.json"
UNIT_STATE = {"df_bot": 1.0, "df_up": 1.0, "wf_bot": 1.0, "wf_up": 1.0, "wf_hb": 1.0}


def main(out):
    out = Path(out)
    if out.exists():
        raise SystemExit(f"{out} exists: use a new directory")
    pins = dp.verify_stage()
    stage = out / "stage"
    (stage / "libs").mkdir(parents=True)
    for name in pins:
        shutil.copyfile(dp.STAGE_DIR / name, stage / name)
    upper = sorted((stage / "libs").glob("*.upper.lib"))
    if len(upper) != 5:
        raise ValueError(f"expected 5 upper libs, found {[p.name for p in upper]}")
    sl.main(FACTOR, upper)
    tcl = out / "state.tcl"
    tcl.write_text(si.render(si.vectorless_activity(), si.state_body(UNIT_STATE)), encoding="utf-8", newline="\n")
    text, wall, peak = si.docker_runner(stage, tcl, out / "state")
    (out / "state.log").write_text(text, encoding="utf-8", newline="\n")
    p = si.parse_log(text)
    if not p["end_marker"] or p["errors"] or "timing" not in p:
        raise RuntimeError(f"incomplete state (marker {p['end_marker']}, errors {p['errors'][:3]})")
    ref = next(r for r in json.loads(M2A.read_text(encoding="utf-8"))["rows"] if r["state"] == "df_up_1.1")
    got = p["timing"]
    doc = {"factor": FACTOR, "scaled": got, "m2a_df_up_1.1": {k: ref[k] for k in ("wns_ps", "tns_ps", "period_min_ps")},
           "d_period_ps": got["period_min_ps"] - ref["period_min_ps"], "d_wns_ps": got["wns_ps"] - ref["wns_ps"],
           "d_tns_rel": (got["tns_ps"] - ref["tns_ps"]) / abs(ref["tns_ps"]), "wall_s": wall, "peak_bytes": peak}
    doc["pass"] = (abs(doc["d_period_ps"]) <= 0.05 and abs(doc["d_wns_ps"]) <= 0.05 and abs(doc["d_tns_rel"]) <= 1e-3)
    (out / "equiv.json").write_text(json.dumps(doc, indent=1) + "\n", encoding="utf-8")
    print(json.dumps(doc, indent=1))
    return 0 if doc["pass"] else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))
