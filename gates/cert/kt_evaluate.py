"""cert-kt gate evaluator (kt_registration.md): PASS when k(T) lowers the F2F s* by at least 1% on every held-out case.

Usage: python -B gates/cert/kt_evaluate.py <gated kt json> <result.json>
"""
import json
import sys

UNITS = ("crc32__w001", "crc32__w002", "crc32__w003", "idle__w001", "idle__w002", "idle__w003")
CASES = (("a1.3", "pact"), ("a1.3@358.15K", "pact@358.15K"))
BAR, CONTROL_TOL = 0.99, 2e-3


def evaluate(doc):
    """(verdict, rows, invalid reasons) from a kt_dry.py document."""
    invalid = [] if doc.get("complete") is True else ["no end marker"]
    units = doc.get("stacks", {}).get("f2f", {}).get("units", {})
    rows = []
    for u in UNITS:
        r = units.get(u, {})
        fixed, pact = r.get("fixed", {}), r.get("pact", {})
        if "s_star" not in fixed or pact.get("certified") is not True:
            invalid.append(f"{u}: control missing or PACT bracket not certified")
        elif abs(fixed["s_star"] / pact["s_star"] - 1) > CONTROL_TOL:
            invalid.append(f"{u}: fixed-k control ratio {fixed['s_star'] / pact['s_star']}")
        for key, ref in CASES:
            if "s_star" not in r.get(key, {}) or r.get(ref, {}).get("certified") is not True:
                invalid.append(f"{u} {key}: missing, failed or uncertified reference")
                continue
            ratio = r[key]["s_star"] / r[ref]["s_star"]
            rows.append({"unit": u, "case": key, "ratio": ratio, "pass": ratio <= BAR})
    verdict = "INVALID" if invalid else ("PASS" if all(x["pass"] for x in rows) else "FAIL")
    return verdict, rows, invalid


def main(argv):
    with open(argv[0], encoding="utf-8") as f:
        verdict, rows, invalid = evaluate(json.load(f))
    out = {"verdict": verdict, "bar": BAR, "control_tol": CONTROL_TOL, "rows": rows, "invalid": invalid,
           "largest_ratio": max((x["ratio"] for x in rows), default=None)}
    with open(argv[1], "w", encoding="utf-8", newline="\n") as f:
        json.dump(out, f, indent=1)
        f.write("\n")
    print(verdict)


if __name__ == "__main__":
    main(sys.argv[1:])
