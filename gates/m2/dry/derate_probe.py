"""M2a dry probe: a slower upper tier (M3D low-temperature devices) and the inter-tier via's RC, on the F2F Ibex.

    python -B gates/m2/dry/derate_probe.py OUT_DIR       -> OUT_DIR/probe.json (+ one Tcl and log per state)

Seven OpenSTA states through G4c's state runner, unchanged (`gates/g4c/sta_ir.py`): upper-cell derate df_up in
1.00/1.05/1.10/1.15 (both edges), then the hb-net and hb-layer resistance factor wf_hb in 0.5/2/10 at df_up = 1.
Vectorless activity; the v3 stage verified by G4c's `verify_stage`. One container per state (no derate leaks).
Control: the 1.00 state reproduces G4c's un-derated TT WNS, TNS and period exactly (`dry_probe.TIMING_REF`, p8/p10 logs).
No bars: a feasibility and size study (`gates/m2/draft.md`).
"""
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "gates" / "g4c"))
import dry_probe as dp
import sta_ir as si

BASE = {"df_bot": 1.0, "df_up": 1.0, "wf_bot": 1.0, "wf_up": 1.0, "wf_hb": 1.0}
STATES = ([("df_up", f) for f in (1.00, 1.05, 1.10, 1.15)] + [("wf_hb", f) for f in (0.5, 2.0, 10.0)])


def main(out):
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    dp.verify_stage()
    rows = []
    for key, f in STATES:
        state = {**BASE, key: f}
        name = f"{key}_{f:g}"
        tcl = out / f"{name}.tcl"
        tcl.write_text(si.render(si.vectorless_activity(), si.state_body(state)), encoding="utf-8", newline="\n")
        print(f"[{time.strftime('%H:%M:%S')}] {name}", flush=True)
        text, wall, peak = si.docker_runner(dp.STAGE_DIR, tcl, out / name)
        (out / f"{name}.log").write_text(text, encoding="utf-8", newline="\n")
        p = si.parse_log(text)
        if not p["end_marker"] or p["errors"] or "timing" not in p:
            raise RuntimeError(f"{name}: incomplete state (marker {p['end_marker']}, errors {p['errors'][:3]})")
        rows.append({"state": name, **state, **p["timing"], "power_total_W": p["power_total_W"], "wall_s": wall,
                     "peak_bytes": peak})
        dp.write_json_atomic(out / "probe.json", {"complete": False, "rows": rows})
    ref = rows[0]
    control_ok = all(ref[k] == v for k, v in dp.TIMING_REF.items())   # exact, as G4c's own C1 check
    for r in rows:
        r["d_period_ps"] = r["period_min_ps"] - ref["period_min_ps"]
        r["d_period_rel"] = r["d_period_ps"] / ref["period_min_ps"]
        r["d_wns_ps"] = r["wns_ps"] - ref["wns_ps"]
    dp.write_json_atomic(out / "probe.json", {"complete": True, "control_matches_g4c_ref": control_ok,
                                              "timing_ref": dp.TIMING_REF, "rows": rows})
    print(json.dumps([{k: r[k] for k in ("state", "period_min_ps", "d_period_rel", "d_wns_ps")} for r in rows]))
    print("M2A_PROBE_COMPLETE" if control_ok else "M2A_PROBE_CONTROL_FAILED", flush=True)
    if not control_ok:
        sys.exit(1)


if __name__ == "__main__":
    main(sys.argv[1])
