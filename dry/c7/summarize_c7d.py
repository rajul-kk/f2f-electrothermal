"""Summarise a C7d or C7e run: per-config BS/FS ratios (C7d) or pattern-effect table vs uniform (C7e).

    python -B dry/c7/summarize_c7d.py dry/c7/runs/c7d_v1 > dry/c7/runs/c7d_v1/summary.md
    python -B dry/c7/summarize_c7d.py dry/c7/runs/c7d_c7e_v1 > dry/c7/runs/c7d_c7e_v1/summary.md
"""
import json
import re
import sys
from pathlib import Path

NUM = r"(\d+(?:\.\d*)?(?:[eE][+-]?\d+)?)"   # any spelling run_c7d.sh accepts (2, 2.0, 2e0), matched by float()
CLUSTER_DIR_RE = re.compile(rf"^cluster-c{NUM}-f{NUM}_{NUM}$")
UNIFORM_DIR_RE = re.compile(rf"^uniform_{NUM}$")
EFFECT_THRESH = 0.05
EFFECT_TOL = 1e-9   # 0.45 - 0.40 and 0.40 - 0.35 both count as exactly 0.05, not over it
SWEEP_CONTRASTS, SWEEP_F_PCT = (2.0, 5.0, 10.0, 20.0), (5.0, 15.0, 50.0)   # run_c7e.sh's grid, for coverage


def _parse_c7e_dir(name):
    """Parse `uniform_<d>` or `cluster-c<C>-f<F>_<d>` into (contrast, cluster_pct, density) or None."""
    m = UNIFORM_DIR_RE.match(name)
    if m:
        return 1.0, 0.0, float(m.group(1))
    m = CLUSTER_DIR_RE.match(name)
    if m:
        return float(m.group(1)), float(m.group(2)), float(m.group(3))
    return None


def summarize_c7e(run):
    """Build C7e Markdown: pattern-effect table vs uniform and first |effect| > 0.05 per stack and density."""
    run = Path(run)
    rows = []
    uniform = {}
    for d in sorted(p for p in run.iterdir() if (p / "result.json").is_file()):
        parsed = _parse_c7e_dir(d.name)
        if parsed is None:
            continue
        contrast, f_pct, density = parsed
        r = json.loads((d / "result.json").read_text(encoding="utf-8"))
        for bs, s in sorted(r["per_stack"].items()):
            ratio = s.get("max")
            # The evaluator's verdict covers both stacks of a config; validity here is per stack: its own excluded
            # share within the evaluator's limit, and no problem other than the run-wide exclusion count.
            other = [p for p in r.get("problems", []) if not p.startswith("excluded cells")]
            ok = (not other and r["reproduction"]["ok"]
                  and s["excluded_cells"] <= r["max_excluded_fraction"] * s["total_cells"])
            row = {
                "stack": bs, "density": density, "contrast": contrast, "f_pct": f_pct,
                "ratio": ratio, "sub": s["twin_substituted_cells"], "excl": s["excluded_cells"],
                "verdict": "INVALID" if not ok else r["verdict"] if r["verdict"] != "INVALID" else "valid (this stack)",
                "repro_ok": r["reproduction"]["ok"],
            }
            if contrast == 1.0:
                uniform[(bs, density)] = row
            rows.append(row)
    rows.sort(key=lambda x: (x["stack"], x["density"], x["contrast"], x["f_pct"]))
    lines = [
        "| BS stack | Density (W/mm^2) | Contrast | Cluster (%) | max BS/FS | Uniform BS/FS | Effect (ratio - uniform) | Sub / Excl | Verdict |",
        "|---|---:|---:|---:|---:|---:|---:|---|---|",
    ]
    for row in rows:
        u_row = uniform.get((row["stack"], row["density"]))
        u = u_row["ratio"] if u_row else None
        row["uniform"] = u
        # an INVALID result on either side (too many excluded cells) gives no effect; its maximum is still shown
        comparable = row["verdict"] != "INVALID" and u_row is not None and u_row["verdict"] != "INVALID"
        row["effect"] = (row["ratio"] - u) if (comparable and row["ratio"] is not None and u is not None) else None
        r_s = "-" if row["ratio"] is None else f"{row['ratio']:.3f}"
        u_s = "-" if u is None else f"{u:.3f}"
        e_s = "-" if row["effect"] is None else f"{row['effect']:+.3f}"
        f_s = "-" if row["contrast"] == 1.0 else f"{row['f_pct']:g}"
        v_s = row["verdict"] if row["repro_ok"] else f"{row['verdict']} (repro FAIL)"
        lines.append(
            f"| `{row['stack']}` | {row['density']:g} | {row['contrast']:g} | {f_s} | {r_s} | {u_s} | {e_s} | "
            f"{row['sub']} / {row['excl']} | {v_s} |"
        )

    lines += ["", f"## First |effect| > {EFFECT_THRESH:g} (ascending contrast)", "",
              "Cluster % is the continuous square's area fraction; boundary tiles get area-weighted power. "
              "'observed' means some sweep configs had no valid comparison (count given).", ""]
    groups = sorted({(r["stack"], r["density"]) for r in rows})
    all_valid, all_hits, n_missing = [], [], 0
    for stack, density in groups:
        c_rows = [r for r in rows if r["stack"] == stack and r["density"] == density and r["contrast"] > 1.0]
        valid = [r for r in c_rows if r["effect"] is not None]
        hits = [r for r in valid if abs(r["effect"]) > EFFECT_THRESH + EFFECT_TOL]
        missing = len(SWEEP_CONTRASTS) * len(SWEEP_F_PCT) - len(valid)
        n_missing += max(missing, 0)
        cov = f" observed, {missing} of {len(SWEEP_CONTRASTS) * len(SWEEP_F_PCT)} configs without a comparison" \
            if missing > 0 else ""
        all_valid.extend(valid)
        all_hits.extend(hits)
        if hits:
            min_c = hits[0]["contrast"]
            at_c = ", ".join(f"f={h['f_pct']:g}% ({h['effect']:+.3f})" for h in hits if h["contrast"] == min_c)
            lines.append(f"- `{stack}`, {density:g} W/mm^2: first{cov} at c={min_c:g} ({at_c})")
        elif valid:
            worst = max(valid, key=lambda r: abs(r["effect"]))
            lines.append(f"- `{stack}`, {density:g} W/mm^2: none{cov} (max |effect| = {abs(worst['effect']):.3f} at "
                         f"c={worst['contrast']:g}, f={worst['f_pct']:g}%)")
        else:
            lines.append(f"- `{stack}`, {density:g} W/mm^2: no valid comparison")
    if n_missing:
        lines.append(f"- Coverage: {n_missing} stack/config pairs without a valid comparison; overall claims are as observed")
    if all_hits:
        first = min(all_hits, key=lambda r: (r["contrast"], r["density"], r["f_pct"], r["stack"]))
        peak = max(all_hits, key=lambda r: abs(r["effect"]))
        lines.append(
            f"- Overall: first at c={first['contrast']:g}, f={first['f_pct']:g}%, {first['density']:g} W/mm^2 on "
            f"`{first['stack']}` ({first['effect']:+.3f}); peak |effect| = {abs(peak['effect']):.3f} at "
            f"c={peak['contrast']:g}, f={peak['f_pct']:g}%, {peak['density']:g} W/mm^2 on `{peak['stack']}` "
            f"({peak['effect']:+.3f})"
        )
    elif all_valid:
        lines.append(f"- Overall: |effect| never exceeds {EFFECT_THRESH:g}")
    else:
        lines.append("- Overall: no valid comparison")
    return "\n".join(lines)


def main(run):
    run = Path(run)
    dirs = sorted(p for p in run.iterdir() if (p / "result.json").is_file())
    if any(_parse_c7e_dir(d.name) is not None for d in dirs):
        print(summarize_c7e(run))
        return
    print("| Config | BS stack | max BS/FS | min | substituted / excluded | cells with s_crit < 1: FS, BS (of 192) |")
    print("|---|---|---|---|---|---|")
    for d in dirs:
        r = json.loads((d / "result.json").read_text(encoding="utf-8"))
        cases = json.loads((d / "c7.json").read_text(encoding="utf-8"))["cases"]
        for bs, s in sorted(r["per_stack"].items()):
            def runaway(stack):
                return sum(1 for c in cases if c["stack"] == stack and c.get("s_crit_thermal") is not None
                           and c["s_crit_thermal"] < 1.0)
            print(f"| {d.name} | `{bs}` | {s['max']:.3f} | {s['min']:.3f} | "
                  f"{s['twin_substituted_cells']} / {s['excluded_cells']} | "
                  f"{runaway(s['fs_stack'])}, {runaway(bs)} |")
        print(f"| {d.name} | verdict | {r['kind']} {r['verdict']} | reproduction ok: {r['reproduction']['ok']} | | |")


if __name__ == "__main__":
    main(sys.argv[1])
