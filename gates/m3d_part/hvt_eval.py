"""Evaluator for hvt-gate (post-route high-Vt cell swapping on M3D Ibex and tpu).

Checks B1 (signoff), B2 (all_g100 margin ratio), B3 (z_leak_p10 vs temp_p10 >= +2.0 pp), and invalidity rules.
Usage: python -B gates/m3d_part/hvt_eval.py <ibex.json> <tpu.json> <out.json>
"""
import json
import sys
from pathlib import Path

SCORED_ARMS = ("all_g100", "z_leak_p10", "own_leak_p10", "temp_p10")
IBEX_WLS = ("crc32__w002", "crc32__w003", "idle__w002", "idle__w003")
TPU_WLS = ("W1", "W2", "W3")
AMBS = ("300K", "358.15K")
BARS = {"max_period_delta_ps": 1.0, "min_hold_wns_ps": 0.0, "ibex_all_g100": 1.40, "tpu_all_g100": 1.15, "min_rank_gap": 0.02}


def evaluate(ibex, tpu):
    """Score Ibex and tpu hvt_study JSONs against hvt_registration.md bars."""
    invalid_reasons = []
    checks = {"B1_signoff": True, "B2_all_g100": True, "B3_rank_gap": True}
    details = {}

    for name, doc, wls, b2_bar in (("ibex", ibex, IBEX_WLS, BARS["ibex_all_g100"]), ("tpu", tpu, TPU_WLS, BARS["tpu_all_g100"])):
        if not doc.get("complete"):
            invalid_reasons.append(f"{name}: complete is not True")
        by_arm = {r["arm"]: r for r in doc.get("rows", [])}
        if "control" not in by_arm:
            invalid_reasons.append(f"{name}: missing control arm")
            continue
        ctrl_erc = by_arm["control"]["erc_violators"]
        b1_ok, b2_min, b3_min = True, float("inf"), float("inf")
        for arm in SCORED_ARMS:
            if arm not in by_arm:
                invalid_reasons.append(f"{name}: missing arm {arm}")
                continue
            r = by_arm[arm]
            if r["period_change_ps"] > BARS["max_period_delta_ps"] or r["hold_wns_ps"] <= BARS["min_hold_wns_ps"] or r["erc_violators"] > ctrl_erc:
                b1_ok = False
        wl_all = by_arm.get("all_g100", {}).get("workloads", {})
        wl_z = by_arm.get("z_leak_p10", {}).get("workloads", {})
        wl_t = by_arm.get("temp_p10", {}).get("workloads", {})
        for u in wls:
            for a in AMBS:
                for label, wl in (("all_g100", wl_all), ("z_leak_p10", wl_z), ("temp_p10", wl_t)):
                    cell = wl.get(u, {}).get(a)
                    if not cell or not cell.get("certified"):
                        invalid_reasons.append(f"{name}: uncertified or missing {label}/{u}@{a}")
                if u in wl_all and a in wl_all[u]:
                    b2_min = min(b2_min, wl_all[u][a]["s_ratio"])
                if u in wl_z and a in wl_z[u] and u in wl_t and a in wl_t[u]:
                    b3_min = min(b3_min, wl_z[u][a]["s_ratio"] - wl_t[u][a]["s_ratio"])
        b2_ok = b2_min >= b2_bar
        b3_ok = b3_min >= BARS["min_rank_gap"]
        checks["B1_signoff"] &= b1_ok
        checks["B2_all_g100"] &= b2_ok
        checks["B3_rank_gap"] &= b3_ok
        details[name] = {
            "control_erc": ctrl_erc,
            "b1_ok": b1_ok,
            "b2_min_s_ratio": None if b2_min == float("inf") else round(b2_min, 4),
            "b2_bar": b2_bar,
            "b2_ok": b2_ok,
            "b3_min_gap": None if b3_min == float("inf") else round(b3_min, 4),
            "b3_bar": BARS["min_rank_gap"],
            "b3_ok": b3_ok,
        }

    if invalid_reasons:
        verdict = "INVALID"
    elif all(checks.values()):
        verdict = "PASS"
    else:
        verdict = "FAIL"
    return {"gate": "hvt-gate", "verdict": verdict, "bars": BARS, "checks": checks, "invalid_reasons": invalid_reasons, "designs": details}


def main(argv):
    ibex = json.loads(Path(argv[0]).read_text(encoding="utf-8"))
    tpu = json.loads(Path(argv[1]).read_text(encoding="utf-8"))
    res = evaluate(ibex, tpu)
    out = Path(argv[2])
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(res, indent=1) + "\n", encoding="utf-8", newline="\n")
    print(json.dumps(res, indent=2))


if __name__ == "__main__":
    main(sys.argv[1:])
