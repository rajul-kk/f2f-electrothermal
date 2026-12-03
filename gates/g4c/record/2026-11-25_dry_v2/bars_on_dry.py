"""Proposed bars B1-B3 evaluated on a dry run (not a verdict: the bars are not registered).
B1 converged within K_max at both ambients; B2 base < 300 K < 358.15 K in period_min and in worst-node IR (max_V) on
both tiers; B3 single pass (k = 0) between the uniform-T_up and uniform-T_bot bounds, on period_min and on raw mean IR
(IR / current scale, so all three are at the same current); B3 also needs a non-zero difference from both bounds.
B2 is checked on the coupled final state and on the single pass, with the slowdown sign derate_probe.py measured. Usage: python bars_on_dry.py <dry dir>"""
import json
import sys
from pathlib import Path

TIERS = ("bot", "up")


def raw_avg(ir_raw, t):
    return ir_raw[t]["vdd_avg"] + ir_raw[t]["vss_avg"]


def main(d):
    d = Path(d)
    rows = []
    for unit_dir in sorted(p for p in (d / "results").rglob("base.json")):
        unit = unit_dir.parent.relative_to(d / "results").as_posix()
        base = json.loads(unit_dir.read_bytes())
        amb = {a: json.loads((unit_dir.parent / f"{a}.json").read_bytes()) for a in ("nominal", "hot")}
        for arm in ("x1", "x10"):
            if arm not in amb["nominal"]["arms"]:
                continue
            fin = {a: amb[a]["arms"][arm]["final"] for a in amb}
            b1 = all(amb[a]["arms"][arm]["status"] == "converged" for a in amb)
            per = [base["timing"]["period_min_ps"]] + [fin[a]["timing"]["period_min_ps"] for a in amb]
            b2_t = per[0] < per[1] < per[2]
            b2_ir = all(
                (base["ir_raw"][t]["vdd_max"] + base["ir_raw"][t]["vss_max"]) * float(arm[1:])
                < fin["nominal"]["ir"][t]["max_V"] < fin["hot"]["ir"][t]["max_V"] for t in TIERS)
            # B2 on the single pass (uncoupled T*) as well as on the coupled final state
            sp_per = [base["timing"]["period_min_ps"]] + [amb[a]["arms"][arm]["single_pass"]["timing"]["period_min_ps"]
                                                          for a in amb]
            b2_sp = sp_per[0] < sp_per[1] < sp_per[2]
            b3 = []
            for a in amb:
                if arm != "x1":
                    break
                sp = amb[a]["arms"]["x1"]["single_pass"]
                bd = amb[a]["bounds"]
                lo, hi = bd["uniform_up"], bd["uniform_bot"]
                p_lo, p_sp, p_hi = (x["timing"]["period_min_ps"] for x in (lo, sp, hi))
                ok_t = p_lo <= p_sp <= p_hi
                ir = {t: (raw_avg(lo["ir_raw"], t), sp["ir"][t]["avg_V"] / sp["current_scale"][t], raw_avg(hi["ir_raw"], t))
                      for t in TIERS}
                ok_ir_weak = all(i[0] <= i[1] <= i[2] for i in ir.values())
                ok_ir_strict = all(i[0] < i[1] < i[2] for i in ir.values())  # "non-zero difference from both bounds"
                print(f"B3 {unit} {a}: T_up<T_bot={lo['T_K'] < hi['T_K']} period lo/sp/hi={p_lo}/{p_sp}/{p_hi} "
                      f"sp-lo={p_sp - p_lo:+.2f} ps ({(p_lo - p_sp) / (p_sp - sp_per[0]) * 100:.4f}% of shift) "
                      f"timing_ok={ok_t} ir_weak_ok={ok_ir_weak} ir_strict_ok={ok_ir_strict}")
                b3.append(ok_t and ok_ir_strict)
            rows.append((unit, arm, b1, b2_t, b2_ir, b2_sp, all(b3) if arm == "x1" else None, per))
    print("unit arm B1 B2_timing_final B2_IR_final B2_timing_single_pass B3 period_min[base,300K,358.15K]")
    for r in rows:
        print(*r)
    print("B1", all(r[2] for r in rows), "B2 timing", all(r[3] for r in rows), "B2 IR", all(r[4] for r in rows),
          "B2 timing single pass", all(r[5] for r in rows), "B3", all(r[6] for r in rows if r[6] is not None))


if __name__ == "__main__":
    main(sys.argv[1])
