"""Why does the 1.10-scaled upper Liberty time slower than M2a's 1.10 upper-cell derate (equiv v2: +11.12 ps)?

    python -B gates/m2/m2b/equiv_diag.py EQUIV_OUT [lumped]   -> EQUIV_OUT/diag[_lumped]/{derate,scaled}.log

The worst setup path, fully expanded, from (a) the pinned stage with M2a's df_up 1.10 and (b) equiv_check's
scaled-lib stage underated, so the two can be compared arc by arc (diag v1: same path and arcs, larger slews with
the scaled libs). `lumped` repeats both under OpenSTA's lumped_cap delay calculator, which fits no driver model to
the delay tables. Rule fixed before that run (27 Nov): if period_min agrees within 0.05 ps under lumped_cap, the
gap is the effective-capacitance delay calculator's response to scaled tables and the scaler is exact; otherwise
there is a second cause.
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "gates" / "g4c"))
import dry_probe as dp
import sta_ir as si

REPORT = "report_checks -path_delay max -format full_clock_expanded -fields {slew cap input_pins} -digits 4\n"
TIMING = 'puts "== TIMING"'


def main(equiv_out, mode=""):
    equiv_out = Path(equiv_out)
    out = equiv_out / ("diag_lumped" if mode == "lumped" else "diag")
    out.mkdir(exist_ok=False)
    dp.verify_stage()
    base = {"df_bot": 1.0, "wf_bot": 1.0, "wf_up": 1.0, "wf_hb": 1.0}
    got = {}
    for name, stage, df_up in (("derate", dp.STAGE_DIR, 1.10), ("scaled", equiv_out / "stage", 1.0)):
        body = si.state_body({**base, "df_up": df_up})
        if mode == "lumped":
            if body.count(TIMING) != 1:
                raise ValueError("timing marker not found once in the state body")
            body = body.replace(TIMING, "set_delay_calculator lumped_cap\n" + TIMING)
        tcl = out / f"{name}.tcl"
        tcl.write_text(si.render(si.vectorless_activity(), body + REPORT), encoding="utf-8", newline="\n")
        text, _, _ = si.docker_runner(stage, tcl, out / name)
        (out / f"{name}.log").write_text(text, encoding="utf-8", newline="\n")
        got[name] = si.parse_log(text).get("timing")
        print(name, got[name], flush=True)
    if mode == "lumped":
        d = got["scaled"]["period_min_ps"] - got["derate"]["period_min_ps"]
        print(f"d_period_ps {d:.4f} -> {'AGREE' if abs(d) <= 0.05 else 'DISAGREE'} (rule 0.05 ps)", flush=True)


if __name__ == "__main__":
    main(*sys.argv[1:])
