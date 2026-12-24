"""Exact local check of the high-Vt what-if: swap the arms' cells to tiered SRAM-Vt masters on D1's layout and re-time.

Tiered SRAM-Vt masters are Pin-3D's tiered RVT LEF macros renamed (ASAP7's SRAM and RVT LEFs differ only in the Vt
implant layers); tiered SRAM-Vt liberty files are ASAP7's own with the library and cell names suffixed as Pin-3D
suffixed the RVT ones. Per arm, one OpenSTA session per corner swaps the cells with replace_cell, measures, and swaps
back: FF for the period (upper tier derated 1.10, early and late, as vt_margin), TT for per-instance power, from
which the margin's maps and certified s* follow. Clock cells (CTS buffers, clock gates) never swap.
Usage: python -B gates/m3d_part/hvt_exact.py <timing stage> <power stage> <power run dir> <operator dir>
       <pin3d asap7_3D platform dir> <SRAM-Vt lib dir (FF and TT)> <out dir>
"""
import gzip
import json
import re
import shutil
import sys
from pathlib import Path

import numpy as np
from f2fet import _g4b as dp
from f2fet.margin import load_leak_curve, load_operator_verified, load_power_verified
from opentsense.thermal import runaway

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parents[1] / "gates/rq6")]
from candidates import maps_of
from gradient_check import G92E, T_AMB
from heuristics import leak_model
from power import g3, rect_rows
from vt_margin import (
    SLACK_BODY,
    SLOW,
    anchor_after,
    base_of,
    ratios,
    run_tcl,
    slack_of,
    upper_tcl,
)

from o3dt import sta

TIERS = ("bottom", "upper")
LEF = "asap7sc7p5t_28_R_1x_220121a.{t}.lef"
CLOCK_CELL = re.compile(r"^(clkbuf|clkload|clone_clk|delaybuf_\d+_\w*clock)|^ICGx")
# ASAP7's SRAM-Vt internal-power tables give some cells -5e-31 W; G3's frozen parser refuses any negative value
NOISE = re.compile(r"(?<!\S)-\d\.\d+e-(?:[2-9]\d|\d{3})(?!\S)")
ARMS = (("leak_g100", 100.0, 1485), ("all_g100", 100.0, None), ("leak_g50", 50.0, 3447))


def tier_lef(text, tier):
    """Pin-3D's tiered RVT LEF with every macro renamed to its SRAM-Vt twin."""
    out, n = re.subn(rf"_ASAP7_75t_R_{tier}\b", f"_ASAP7_75t_SRAM_{tier}", text)
    if not n:
        raise ValueError(f"no _R_{tier} macros in the LEF")
    return out


def tier_liberty(text, tier):
    """ASAP7 SRAM-Vt liberty with the library and cell names suffixed by the tier, as Pin-3D's tiered RVT files."""
    text, n_lib = re.subn(r"^(library\s*\(\s*)([^)\s]+)", rf"\g<1>\g<2>_{tier}", text, count=1, flags=re.MULTILINE)
    text, n_cell = re.subn(r"(\bcell\s*\(\s*)(\w+_SRAM)(\s*\))", rf"\g<1>\g<2>_{tier}\g<3>", text)
    if not (n_lib and n_cell):
        raise ValueError("liberty has no library header or no _SRAM cells")
    return text


def sram_of(master):
    """X_ASAP7_75t_R_upper -> X_ASAP7_75t_SRAM_upper."""
    return f"{base_of(master)}_SRAM_{master.rsplit('_', 1)[1]}"


def build_stage(src, dst, lef_dir, sram_libs, corner):
    """Copy a stage and add the tiered SRAM-Vt LEF and liberty files of one corner."""
    shutil.copytree(src, dst, ignore=shutil.ignore_patterns("5_route.odb"))
    (dst / "lef").mkdir()
    for t in TIERS:
        lef = (lef_dir / f"lef_{t}" / LEF.format(t=t)).read_text(encoding="utf-8")
        (dst / "lef" / f"sram.{t}.lef").write_text(tier_lef(lef, t), encoding="utf-8", newline="\n")
        for lib in sorted(Path(sram_libs).glob(f"*_SRAM_{corner}_*.lib*")):
            raw = gzip.decompress(lib.read_bytes()) if lib.suffix == ".gz" else lib.read_bytes()
            name = lib.name.removesuffix(".gz").removesuffix(".lib")
            (dst / "libs" / f"{name}.{t}.lib").write_text(tier_liberty(raw.decode(), t), encoding="utf-8", newline="\n")


def session(body):
    """Tcl: the stage's layout, SRAM-Vt masters, every liberty file, constraints and parasitics, then body."""
    return ("read_db /stage/6_final.odb\n"
            "foreach f [lsort [glob /stage/lef/*.lef]] { read_lef -library $f }\n"
            "foreach f [lsort [glob /stage/libs/*.lib]] { read_liberty $f }\n"
            "read_sdc /stage/6_final.sdc\nread_spef /stage/6_final.spef\n" + body + f'puts "{sta.END_MARKER}"\n')


def swap_tcl(cells, masters, to_sram, label):
    """replace_cell lines for the cells, to their SRAM-Vt twins or back, then `NSRAM <label> <SRAM-Vt instances>`."""
    lines = [f"replace_cell [get_cells {{{c}}}] {sram_of(masters[c]) if to_sram else masters[c]}" for c in sorted(cells)]
    lines.append(f'puts "NSRAM {label} [llength [get_cells -filter {{ref_name =~ *_SRAM_*}} *]]"')
    return "\n".join(lines) + "\n"


def timing_tcl(arms, masters, upper):
    """FF session: control and per-arm period and setup clock skew, the arm's upper cells re-derated after the swap."""
    out = [upper_tcl(upper)]
    for name, cells in {"control": [], **arms}.items():
        up = " ".join(sorted(c for c in cells if c in upper))
        out += [swap_tcl(cells, masters, True, f"t.{name}"), f"der {SLOW:.6f} [get_cells {{{up}}}]" if up else "",
                f'puts "P {name} [sta::find_clk_min_period [sta::find_clock core_clock] 0]"',
                f'puts "SKEW {name}"', "report_clock_skew -setup -digits 3", 'puts "SKEW_END"',
                swap_tcl(cells, masters, False, f"t.{name}.back")]
    return session("\n".join(out) + "\n")


def power_tcl(arms, masters, libs):
    """TT session: G3's power script with the SRAM-Vt masters loaded and its report repeated per arm after the swap."""
    tcl = g3.render_opensta_tcl("/stage/6_final.odb", "/stage/6_final.sdc", "/stage/6_final.spef", libs)
    head, report = tcl.split("report_power -digits 8\n")
    head = head.replace("\n", "\nforeach f [lsort [glob /stage/lef/*.lef]] { read_lef -library $f }\n", 1)
    out = [head]
    for name, cells in {"control": [], **arms}.items():
        out += [swap_tcl(cells, masters, True, f"p.{name}"), f'puts "ARM {name}"\n', "report_power -digits 8\n" + report,
                swap_tcl(cells, masters, False, f"p.{name}.back")]
    return "".join(out) + f'puts "{sta.END_MARKER}"\n'


def sections(text):
    """(text before the first `ARM <name>` line, {name: text from it to the next})."""
    parts = re.split(r"^ARM (\S+)$", text, flags=re.MULTILINE)
    return parts[0], dict(zip(parts[1::2], parts[2::2]))


def main(t_src, p_src, power_dir, op_dir, pin3d, sram_libs, out):
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    for src, corner in ((t_src, "FF"), (p_src, "TT")):
        if not (out / f"stage_{corner}").exists():
            build_stage(Path(src), out / f"stage_{corner}", Path(pin3d), sram_libs, corner)
    log = (Path(power_dir) / "sta.log").read_text(encoding="utf-8")
    rects = rect_rows(log)
    joined, _ = g3.join_power_to_tiers(g3.parse_power_report(log, is_vcd=False)[0], rects)
    masters = dict(re.findall(r"^RECT (\S+) (\S+) ", log, re.MULTILINE))
    upper = {r["name"] for r in joined if r["tier"] == "upper"}
    rat = ratios(sram_libs)

    text, _ = run_tcl(out / "stage_FF", out, "slack", session(upper_tcl(upper) + SLACK_BODY))
    slack = slack_of(text, masters)
    leak = {r["name"]: r["power_W"]["leakage"] for r in joined}
    pool = [c for c in slack if base_of(masters[c]) in rat and not CLOCK_CELL.search(c) and not CLOCK_CELL.search(masters[c])]
    arms = {}
    for name, guard, count in ARMS:
        ok = [c for c in pool if slack[c] >= guard]
        arms[name] = sorted(ok, key=lambda c: -leak[c])[:count] if count else ok

    t_text, periods = run_tcl(out / "stage_FF", out, "timing", timing_tcl(arms, masters, upper))
    skews = dict(re.findall(r"^SKEW (\S+)$(.*?)^SKEW_END$", t_text, re.MULTILINE | re.DOTALL))
    p_text, _ = run_tcl(out / "stage_TT", out, "power",
                        power_tcl(arms, masters, sorted(f"/stage/libs/{p.name}" for p in (out / "stage_TT/libs").glob("*.lib"))))
    head, reports = sections(p_text)
    n = {k: int(v) for k, v in re.findall(r"^NSRAM (\S+) (\d+)$", t_text + p_text, re.MULTILINE)}
    for name, cells in {"control": [], **arms}.items():
        want = {f"t.{name}": len(cells), f"p.{name}": len(cells), f"t.{name}.back": 0, f"p.{name}.back": 0}
        if any(n.get(k) != v for k, v in want.items()) or name not in reports or name not in skews:
            raise RuntimeError(f"{name}: swaps did not all land or a report is missing (want {want})")

    r_mat, _, op_meta = load_operator_verified(op_dir)
    r_op, mk_for = runaway.operator(r_mat), leak_model(load_leak_curve(G92E)[1])
    dyn, anchor, _, p_meta = load_power_verified(power_dir)
    s0 = dp.boundary(r_op, dyn, mk_for(anchor), T_AMB)[0]["s_star"]
    rows = []
    for name, cells in {"control": [], **arms}.items():
        report, zeroed = NOISE.subn("0.0", reports[name])
        inst, _ = g3.parse_power_report(head + report, is_vcd=False)
        d, a = maps_of(g3.join_power_to_tiers(inst, rects)[0])
        if name == "control" and not (np.allclose(d, dyn, rtol=1e-9, atol=1e-15) and np.allclose(a, anchor, rtol=1e-9, atol=1e-15)):
            raise ValueError("the control's maps do not reproduce the power run's")
        b = dp.boundary(r_op, d, mk_for(a), T_AMB)[0]
        st = dp.boundary(r_op, dyn, mk_for(anchor_after(joined, set(cells), masters, rat)), T_AMB)[0]
        rows.append({"arm": name, "swapped": len(cells), "period_ps": periods[name],
                     "period_change_ps": periods[name] - periods["control"], "skew_as_control": skews[name] == skews["control"],
                     "noise_zeroed": zeroed, "leak_W": float(a.sum()), "dyn_W": float(d.sum()), "s_star": b["s_star"], "s_ratio": b["s_star"] / s0,
                     "certified": dp.certified(b), "s_ratio_static": st["s_star"] / s0})
        print(json.dumps(rows[-1]), flush=True)
    doc = {"t_amb_K": T_AMB, "slow": SLOW, "arms": [list(a) for a in ARMS], "pool": len(pool), "s_star": s0,
           "operator_sha256": op_meta["R_sha256"], "power_sha256": p_meta["power_sha256"], "rows": rows, "complete": True}
    (out / "hvt_exact.json").write_text(json.dumps(doc, indent=1) + "\n", encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main(*sys.argv[1:8])
