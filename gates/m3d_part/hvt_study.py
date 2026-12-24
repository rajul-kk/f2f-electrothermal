"""Full-signoff high-Vt cell-swap study: setup, hold, ERC, ranking rules (z*L vs own-leak vs temp), workloads.

Reuses hvt_exact.py's tiered SRAM-Vt stage builder and OpenSTA replace_cell flow on any Pin-3D asap7_3D routed stage
(Ibex D1 or tpu M2n). Compares three ranking rules at matched cell budgets (5% and 10% of the slack >= 100 ps
non-clock pool) plus all slack >= 100 ps, checks hold WNS and max_slew/max_cap/max_fanout ERC violators, and computes
certified s* at 300 K and 358.15 K on default power and optional real workload windows.
Usage: python -B gates/m3d_part/hvt_study.py <timing stage> <power stage> <power dir> <operator dir>
       <pin3d asap7_3D dir> <sram lib dir> <out dir> [--scale 1.0] [--workloads <dir> u1,u2,...]
"""
import json
import re
import sys
from pathlib import Path

import numpy as np
from f2fet import _g4 as g4
from f2fet import _g4b as dp
from f2fet.margin import load_leak_curve, load_operator_verified, load_power_verified
from opentsense.thermal import electrothermal as et
from opentsense.thermal import runaway

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parents[1] / "gates/rq6")]
import hvt_exact as hx
from gradient_check import G92E
from heuristics import leak_model
from power import g3, rect_rows
from vt_margin import SLACK_BODY, SLOW, base_of, ratios, run_tcl, slack_of, upper_tcl

T_AMBS = (300.0, 358.15)
BUDGET_FRACS = (0.05, 0.10)
GUARD_PS = 100.0


def cell_tile(row, side_um, n=16):
    """Map a joined power row (rect_um = [x, y, w, h]) to its flat tile index [0, 2*n*n)."""
    x, y, w, h = row["rect_um"]
    cx, cy = x + 0.5 * w, y + 0.5 * h
    ix = min(n - 1, max(0, int(cx / side_um * n)))
    iy = min(n - 1, max(0, int(cy / side_um * n)))
    offset = 0 if row["tier"] == "bottom" else n * n
    return offset + iy * n + ix


def maps_of_padded(rows, padded_um):
    """(dyn, leak) 16x16 margin vectors from joined rows at the specified padded die side."""
    maps, _ = g3.bin_tier_power_maps(rows, n=g3.BIN_GRID, padded_um=padded_um)
    vec = lambda m: np.concatenate([m[t].reshape(16, 2, 16, 2).sum(axis=(1, 3)).ravel() for t in ("bottom", "upper")])
    return (vec({t: maps[t]["internal"] + maps[t]["switching"] for t in maps}),
            vec({t: maps[t]["leakage"] for t in maps}))


def select_arms(pool, slack, leak_drop, tile_of, z_vec, t_nom):
    """Build matched-budget arms for z_leak, own_leak, and temp rankings plus all_g100."""
    elig = [c for c in pool if slack[c] >= GUARD_PS]
    arms = {"all_g100": sorted(elig)}
    for frac in BUDGET_FRACS:
        k = max(1, round(frac * len(elig)))
        tag = f"p{round(frac * 100):02d}"
        arms[f"z_leak_{tag}"] = sorted(elig, key=lambda c: (-z_vec[tile_of[c]] * leak_drop[c], -leak_drop[c], c))[:k]
        arms[f"own_leak_{tag}"] = sorted(elig, key=lambda c: (-leak_drop[c], c))[:k]
        arms[f"temp_{tag}"] = sorted(elig, key=lambda c: (-t_nom[tile_of[c]], -leak_drop[c], c))[:k]
    return arms


def timing_signoff_tcl(arms, masters, upper):
    """FF session: setup min period, hold WNS, setup clock skew, and max slew/cap/fanout ERC violators per arm."""
    out = [upper_tcl(upper)]
    for name, cells in {"control": [], **arms}.items():
        up = " ".join(sorted(c for c in cells if c in upper))
        out += [
            hx.swap_tcl(cells, masters, True, f"t.{name}"),
            f"der {SLOW:.6f} [get_cells {{{up}}}]" if up else "",
            f'puts "P {name} [sta::find_clk_min_period [sta::find_clock core_clock] 0]"',
            f'puts "HOLD {name} [sta::worst_slack -min]"',
            f'puts "SKEW {name}"',
            "report_clock_skew -setup -digits 3",
            'puts "SKEW_END"',
            f'puts "ERC {name}"',
            "report_check_types -max_slew -max_capacitance -max_fanout -violators",
            'puts "ERC_END"',
            hx.swap_tcl(cells, masters, False, f"t.{name}.back"),
        ]
    return hx.session("\n".join(out) + "\n")


def parse_erc_violators(block):
    """Count VIOLATED lines in OpenSTA report_check_types -violators output."""
    return sum(1 for line in block.splitlines() if "VIOLATED" in line)


def cert_bracket(r_op, dyn, mk, t_amb):
    """Certified bracket at rtol 1e-3, shifting initial lo if a probe lands on an exact singularity."""
    for lo in (1e-3, 1.3e-3, 7e-4):
        try:
            return g4._certified_bracket(r_op, dyn, mk, t_amb, lo=lo, hi=1e6, rtol=1e-3, max_it=800, t_cap=dp.T_CAP)
        except RuntimeError as e:
            if "not converged" not in str(e):
                raise
    raise RuntimeError("certified bracket did not converge")


def main(argv):
    t_src, p_src, power_dir, op_dir, pin3d, sram_libs, out_dir = argv[:7]
    rest = argv[7:]
    dyn_scale = 1.0
    t_corner = "FF"
    pad_um = float(g3.dry_stack.PAD_UM)
    wl_dir, wl_units = None, []
    i = 0
    while i < len(rest):
        if rest[i] == "--scale":
            dyn_scale = float(rest[i + 1])
            i += 2
        elif rest[i] == "--timing-corner":
            t_corner = rest[i + 1]
            i += 2
        elif rest[i] == "--pad-um":
            pad_um = float(rest[i + 1])
            i += 2
        elif rest[i] == "--workloads":
            wl_dir = Path(rest[i + 1])
            wl_units = [u for u in rest[i + 2].split(",") if u]
            i += 3
        else:
            raise SystemExit(f"unknown arg: {rest[i]}")

    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    for src, corner, tag in ((t_src, t_corner, "timing"), (p_src, "TT", "power")):
        if not (out / f"stage_{tag}").exists():
            hx.build_stage(Path(src), out / f"stage_{tag}", Path(pin3d), sram_libs, corner)

    log = (Path(power_dir) / "sta.log").read_text(encoding="utf-8")
    rects = rect_rows(log)
    joined, _ = g3.join_power_to_tiers(g3.parse_power_report(log, is_vcd=False)[0], rects)
    masters = dict(re.findall(r"^RECT (\S+) (\S+) ", log, re.MULTILINE))
    upper = {r["name"] for r in joined if r["tier"] == "upper"}
    rat = ratios(sram_libs)
    side_um = pad_um

    r_mat, _, op_meta = load_operator_verified(op_dir)
    r_op = runaway.operator(r_mat)
    _, curve, curve_sha = load_leak_curve(G92E)
    mk_for = leak_model(curve)
    dyn0, anchor0, _, p_meta = load_power_verified(power_dir)
    dyn0_s = dyn0 * dyn_scale

    b0 = cert_bracket(r_op, dyn0_s, mk_for(anchor0), 300.0)
    o0 = runaway.classify(r_op, dyn0_s, mk_for(anchor0)(b0["s_lo"]), 300.0, max_it=800, T_cap=dp.T_CAP)
    _, d_slope = et.rho(r_op, mk_for(anchor0)(b0["s_lo"]), o0.T)
    z_vec = np.asarray(et.perron(r_op.T * d_slope[None, :])[2], dtype=float)
    t_nom = np.asarray(runaway.classify(r_op, dyn0_s, mk_for(anchor0)(1.0), 300.0, max_it=800, T_cap=dp.T_CAP).T) - 300.0

    text, _ = run_tcl(out / "stage_timing", out, "slack", hx.session(upper_tcl(upper) + SLACK_BODY))
    slack = slack_of(text, masters)
    leak_drop = {r["name"]: r["power_W"]["leakage"] * (1.0 - rat[base_of(masters[r["name"]])][1])
                 for r in joined if base_of(masters[r["name"]]) in rat}
    tile_of = {r["name"]: cell_tile(r, side_um) for r in joined}
    pool = [c for c in slack if base_of(masters[c]) in rat and not hx.CLOCK_CELL.search(c) and not hx.CLOCK_CELL.search(masters[c])]
    arms = select_arms(pool, slack, leak_drop, tile_of, z_vec, t_nom)

    t_text, periods = run_tcl(out / "stage_timing", out, "timing", timing_signoff_tcl(arms, masters, upper))
    holds = {k: float(v) for k, v in re.findall(r"^HOLD (\S+) (\S+)$", t_text, re.MULTILINE)}
    skews = dict(re.findall(r"^SKEW (\S+)$(.*?)^SKEW_END$", t_text, re.MULTILINE | re.DOTALL))
    ercs = {k: parse_erc_violators(v) for k, v in re.findall(r"^ERC (\S+)$(.*?)^ERC_END$", t_text, re.MULTILINE | re.DOTALL)}

    p_text, _ = run_tcl(out / "stage_power", out, "power",
                        hx.power_tcl(arms, masters, sorted(f"/stage/libs/{p.name}" for p in (out / "stage_power/libs").glob("*.lib"))))
    head, reports = hx.sections(p_text)
    nsram = {k: int(v) for k, v in re.findall(r"^NSRAM (\S+) (\d+)$", t_text + p_text, re.MULTILINE)}
    for name, cells in {"control": [], **arms}.items():
        want = {f"t.{name}": len(cells), f"p.{name}": len(cells), f"t.{name}.back": 0, f"p.{name}.back": 0}
        if any(nsram.get(k) != v for k, v in want.items()) or name not in reports or name not in holds:
            raise RuntimeError(f"{name}: swaps or reports incomplete ({want})")

    wl_data = {u: load_power_verified(wl_dir / u) for u in wl_units} if wl_dir else {}
    s0_map = {}
    for tamb in T_AMBS:
        s0_map[f"{tamb:g}K"] = cert_bracket(r_op, dyn0_s, mk_for(anchor0), tamb)["s_star"]
    wl_s0 = {u: {f"{t:g}K": cert_bracket(r_op, wd, mk_for(wa), t)["s_star"] for t in T_AMBS}
             for u, (wd, wa, _, _) in wl_data.items()}

    rows = []
    for name, cells in {"control": [], **arms}.items():
        report, zeroed = hx.NOISE.subn("0.0", reports[name])
        inst, _ = g3.parse_power_report(head + report, is_vcd=False)
        d_raw, a_raw = maps_of_padded(g3.join_power_to_tiers(inst, rects)[0], pad_um)
        if name == "control" and not (np.allclose(d_raw, dyn0, rtol=1e-9, atol=1e-15) and np.allclose(a_raw, anchor0, rtol=1e-9, atol=1e-15)):
            raise ValueError("control power maps do not reproduce the power run")
        d_s = d_raw * dyn_scale
        margins = {}
        for tamb in T_AMBS:
            tk = f"{tamb:g}K"
            b = cert_bracket(r_op, d_s, mk_for(a_raw), tamb)
            margins[tk] = {"s_star": b["s_star"], "s_ratio": b["s_star"] / s0_map[tk], "certified": dp.certified(b)}
        wl_out = {}
        if wl_data:
            ratio_tile = np.where(anchor0 > 0, a_raw / np.where(anchor0 > 0, anchor0, 1.0), 1.0)
            for u, (wd, wa, _, _) in wl_data.items():
                wl_out[u] = {}
                for tamb in T_AMBS:
                    tk = f"{tamb:g}K"
                    bw = cert_bracket(r_op, wd, mk_for(wa * ratio_tile), tamb)
                    wl_out[u][tk] = {"s_star": bw["s_star"], "s_ratio": bw["s_star"] / wl_s0[u][tk], "certified": dp.certified(bw)}
        row = {
            "arm": name,
            "swapped": len(cells),
            "period_ps": periods[name],
            "period_change_ps": periods[name] - periods["control"],
            "hold_wns_ps": holds[name],
            "hold_change_ps": holds[name] - holds["control"],
            "erc_violators": ercs[name],
            "skew_as_control": skews[name] == skews["control"],
            "noise_zeroed": zeroed,
            "leak_W": float(a_raw.sum()),
            "dyn_W": float(d_s.sum()),
            "margins": margins,
        }
        if wl_out:
            row["workloads"] = wl_out
        rows.append(row)
        print(json.dumps({k: row[k] for k in ("arm", "swapped", "period_change_ps", "hold_wns_ps", "erc_violators", "margins")}), flush=True)

    doc = {
        "t_ambs_K": list(T_AMBS),
        "slow": SLOW,
        "guard_ps": GUARD_PS,
        "dyn_scale": dyn_scale,
        "pool": len(pool),
        "eligible_g100": len(arms["all_g100"]),
        "operator_sha256": op_meta["R_sha256"],
        "power_sha256": p_meta["power_sha256"],
        "leak_curve_sha256": curve_sha,
        "rows": rows,
        "complete": True,
    }
    (out / "hvt_study.json").write_text(json.dumps(doc, indent=1) + "\n", encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main(sys.argv[1:])
