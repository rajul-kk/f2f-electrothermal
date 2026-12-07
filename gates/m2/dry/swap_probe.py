"""M2 swap probe: what if the slow tier were the other partition? (dry, no bars)

    python -B gates/m2/dry/swap_probe.py OUT_DIR       -> OUT_DIR/probe.json (+ one Tcl and log per state)

On G1b's finished layout the worst reg-to-reg paths run wholly through upper-tier cells (probe v2's k0 dump: the 46
paths within 10 ps of the worst have 172 upper partition cells and no bottom one). So the first-order question for a
tier-aware partition is the orientation itself: slow the bottom tier by the same factors as M2a slowed the upper,
on the same layout, through G4c's state runner unchanged (`gates/g4c/sta_ir.py`). Same wires and placement, so it
is a fixed-layout sensitivity (not a bound) for a flow that keeps G1b's partition and swaps which side gets the slow process; the flow's own response to
the swap (re-placement, repair) is not in it. States: the un-derated control (must equal G4c's TT reference
exactly, as M2a's), the bottom derate at 1.05 / 1.10 / 1.15, and both tiers at 1.10.
"""
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "gates" / "g4c"))
import dry_probe as dp  # noqa: E402
import sta_ir as si  # noqa: E402

BASE = {"df_bot": 1.0, "df_up": 1.0, "wf_bot": 1.0, "wf_up": 1.0, "wf_hb": 1.0}
STATES = {"control": {}, "df_bot_1.05": {"df_bot": 1.05}, "df_bot_1.1": {"df_bot": 1.10},
          "df_bot_1.15": {"df_bot": 1.15}, "both_1.1": {"df_bot": 1.10, "df_up": 1.10}}
P_M2A_UP_1_10 = 1725.61   # M2a, upper slowed 1.10: gates/m2/record/2026-11-27_derate_v1/probe.json


def main(out):
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    dp.verify_stage()
    rows = []
    for name, change in STATES.items():
        state = {**BASE, **change}
        tcl = out / f"{name}.tcl"
        tcl.write_text(si.render(si.vectorless_activity(), si.state_body(state)), encoding="utf-8", newline="\n")
        print(f"[{time.strftime('%H:%M:%S')}] {name}", flush=True)
        text, wall, peak = si.docker_runner(dp.STAGE_DIR, tcl, out / name)
        (out / f"{name}.log").write_text(text, encoding="utf-8", newline="\n")
        p = si.parse_log(text)
        if not p["end_marker"] or p["errors"] or "timing" not in p:
            raise RuntimeError(f"{name}: incomplete state (marker {p['end_marker']}, errors {p['errors'][:3]})")
        rows.append({"state": name, **state, **p["timing"], "wall_s": wall, "peak_bytes": peak})
    control_ok = all(rows[0][k] == v for k, v in dp.TIMING_REF.items())
    base = rows[0]["period_min_ps"]
    for r in rows:
        # recovery by M2's formula if the swapped orientation replaced M2a's upper-slowed one
        r["recovery_vs_m2a"] = (P_M2A_UP_1_10 - r["period_min_ps"]) / (P_M2A_UP_1_10 - base)
    dp.write_json_atomic(out / "probe.json", {"control_matches_g4c_ref": control_ok, "timing_ref": dp.TIMING_REF,
                                              "rows": rows})
    print(json.dumps([{k: r[k] for k in ("state", "period_min_ps", "recovery_vs_m2a")} for r in rows]))
    sys.exit(0 if control_ok else 1)


if __name__ == "__main__":
    main(sys.argv[1])
