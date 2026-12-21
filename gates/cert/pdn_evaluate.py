"""cert-pdn gate evaluator (pdn_registration.md): PASS when every held-out case moves s* by less than BAR.

Usage: python -B gates/cert/pdn_evaluate.py <gated pdn_dry.json> <result.json>
"""
import json
import sys

UNITS = ("crc32__w001", "crc32__w002", "crc32__w003", "idle__w001", "idle__w002", "idle__w003")
AMBIENTS = ("300K", "358.15K")
GRID, CONTROL = "as_built|kappa0.4", "none|kappa0"
BAR, CONTROL_TOL = 0.005, 1.5e-3


def evaluate(doc):
    """(verdict, rows, invalid reasons) from a pdn_dry.json document."""
    invalid = [] if doc.get("complete") is True else ["no end marker"]
    if doc.get("kappas") != [0.4]:
        invalid.append(f"kappas {doc.get('kappas')} != [0.4]")
    rows = []
    for u in UNITS:
        for a in AMBIENTS:
            cell = doc.get("units", {}).get(u, {}).get(a)
            if cell is None or GRID not in cell or CONTROL not in cell:
                invalid.append(f"{u} {a}: missing")
                continue
            control = cell[CONTROL]["ratio_to_uncoupled"]
            if abs(control - 1) > CONTROL_TOL:
                invalid.append(f"{u} {a}: control ratio {control}")
            r = cell[GRID]["ratio_to_uncoupled"]
            rows.append({"unit": u, "ambient": a, "ratio": r, "control": control, "pass": abs(r - 1) < BAR})
    verdict = "INVALID" if invalid else ("PASS" if all(r["pass"] for r in rows) else "FAIL")
    return verdict, rows, invalid


def main(argv):
    with open(argv[0], encoding="utf-8") as f:
        verdict, rows, invalid = evaluate(json.load(f))
    out = {"verdict": verdict, "bar": BAR, "control_tol": CONTROL_TOL, "rows": rows, "invalid": invalid,
           "worst_abs_change": max((abs(r["ratio"] - 1) for r in rows), default=None)}
    with open(argv[1], "w", encoding="utf-8", newline="\n") as f:
        json.dump(out, f, indent=1)
        f.write("\n")
    print(verdict)


if __name__ == "__main__":
    main(sys.argv[1:])
