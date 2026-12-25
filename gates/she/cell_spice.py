"""she-bsimcmg: device self-heating per cell type from BSIM-CMG's own network (SHMOD=1) with the ASAP7 card's rth0/cth0,
against G3 v5's per-instance program power for Ibex's top cell types.

    python -B gates/she/cell_spice.py stats <out>   host: G3 v5 power per cell type (masters dumped from the stage odb)
    python -B gates/she/cell_spice.py spice <out>   in opentsense:g103: ngspice runs, thermal node per transistor
    python -B gates/she/cell_spice.py table <out>   host: dT per type at G3's p99 and max instance power
"""
import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
G3 = ROOT / "gates/g3/record/2026-11-26_power_v5"
SPICE = Path("/opt/spice")
VDD, T_PS = 0.7, 1200.0            # G3's TT supply and Ibex's SDC clock (stage 6_final.sdc)
C_FO4_F = 2.4e-15                  # load per unit drive, about four INVx1 inputs (assumed)
ALPHAS = (0.1, 0.5, 1.0)           # data-input toggles per clock cycle
SETTLE_PS = 4.8e6                  # thermal nodes settle in about 2 us (time constant a few hundred ns, measured)
# type: {pin: "a" (toggles at alpha) | "clk" (every cycle) | 0 | 1}; every type's other pins are its outputs
TYPES = {
    "DFFASRHQNx1": {"CLK": "clk", "D": "a", "RESETn": 1, "SETn": 1},
    "BUFx24": {"A": "a"}, "BUFx3": {"A": "a"}, "DFFHQNx1": {"CLK": "clk", "D": "a"}, "BUFx16f": {"A": "a"},
    "AO21x1": {"A1": 0, "A2": 0, "B": "a"}, "BUFx6f": {"A": "a"}, "OA21x2": {"A1": "a", "A2": 0, "B": 1},
    "INVx1": {"A": "a"}, "NOR2x1": {"A": "a", "B": 0},
}
DEV = re.compile(r"^(\w+)(\s+\S+\s+\S+\s+\S+\s+)(\S+)(\s+[np]mos_\w+.*)$")


def subckt(lib_text, cell):
    m = re.search(rf"^\.SUBCKT {cell}_ASAP7_75t_R .*?^\.ENDS", lib_text, re.MULTILINE | re.DOTALL)
    if m is None:
        raise ValueError(f"no subckt {cell}")
    return m.group(0)


def with_thermal(sub):
    """Each transistor gets its BSIM-CMG thermal node as a fifth terminal, t_<device>; returns (text, devices)."""
    out, devs = [], []
    for ln in sub.splitlines():
        m = DEV.match(ln)
        if m:
            devs.append(m.group(1).lower())
            ln = f"{m.group(1)}{m.group(2)}{m.group(3)} t_{m.group(1).lower()}{m.group(4)}"
        out.append(ln)
    return "\n".join(out), devs


def deck(cell, sub, pins, alpha, lib, devs):
    head = sub.splitlines()[0].split()[2:]
    per = 2 * T_PS / alpha
    tstop = per * round(SETTLE_PS / per)
    src = []
    for p in head:
        kind = pins.get(p)
        if p == "VDD":
            src.append(f"vdd VDD 0 {VDD}")
        elif kind == "clk":
            src.append(f"v{p} {p} 0 pulse(0 {VDD} {T_PS / 2}p 10p 10p {T_PS / 2 - 10}p {T_PS}p)")
        elif kind == "a":
            src.append(f"v{p} {p} 0 pulse(0 {VDD} {T_PS * 0.25}p 10p 10p {per / 2 - 10}p {per}p)")
        elif kind in (0, 1):
            src.append(f"v{p} {p} 0 {VDD * kind}")
    drive = re.search(r"x(\d+)", cell)
    outs = [p for p in head if p not in pins and p not in ("VDD", "VSS")]
    loads = [f"c{o} {o} 0 {C_FO4_F * float(drive.group(1)):.4g}" for o in outs]
    t0, t1 = tstop - per, tstop    # the last full input period
    h0, h1 = tstop / 2 - per, tstop / 2    # the period ending halfway, for the settling check
    meas = [f"meas tran iavg avg i(vdd) from={t0}p to={t1}p"]
    for d in devs:
        meas += [f"meas tran tavg_{d} avg v(x1.t_{d}) from={t0}p to={t1}p",
                 f"meas tran thalf_{d} avg v(x1.t_{d}) from={h0}p to={h1}p",
                 f"meas tran tmax_{d} max v(x1.t_{d}) from={t0}p to={t1}p"]
    return (f"* {cell} alpha {alpha}\n.include {lib}\n{sub}\n"
            f"x1 {' '.join(head)} {cell}_ASAP7_75t_R\n" + "\n".join(src + loads) +
            f"\nvss VSS 0 0\n.control\nsave i(vdd) {' '.join(f'v(x1.t_{d})' for d in devs)}\n"
            f"tran 2p {tstop}p\n" + "\n".join(meas) + "\n.endc\n.end\n")


def ngspice(text, work):
    (work / "d.cir").write_text(text, encoding="utf-8")
    out = subprocess.run(["ngspice", "-b", "d.cir"], cwd=work, capture_output=True, text=True, check=False).stdout
    vals = dict(re.findall(r"^(\w+)\s*=\s*([-+0-9.eE]+)", out, re.MULTILINE))
    if "iavg" not in vals:
        raise RuntimeError(out[-2000:])
    return {k: float(v) for k, v in vals.items()}


def spice(out):
    out = Path(out)
    stock = (SPICE / "asap7/asap7_tt_osdi.lib").read_text(encoding="utf-8")
    if stock.count("shmod   = 0 ") != 8:
        raise ValueError("expected 8 models with shmod = 0")
    cells = (SPICE / "asap7/cells_R.sp").read_text(encoding="utf-8")
    res = {}
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        (work / ".spiceinit").write_text(f"osdi {SPICE}/osdi/bsimcmg.osdi\n", encoding="utf-8")
        (work / "she.lib").write_text(stock.replace("shmod   = 0 ", "shmod   = 1 "), encoding="utf-8")
        for cell, pins in TYPES.items():
            sub, devs = with_thermal(subckt(cells, cell))
            stock_sub = subckt(cells, cell)
            rows = {}
            for a in ALPHAS:
                v = ngspice(deck(cell, sub, pins, a, "she.lib", devs), work)
                rise = {d: v[f"tavg_{d}"] for d in devs}
                hot = max(rise, key=rise.get)
                p = -v["iavg"] * VDD
                rows[str(a)] = {"cell_W": p, "hot_device": hot, "dT_avg_K": rise[hot], "dT_max_K": v[f"tmax_{hot}"],
                                "settled": v[f"thalf_{hot}"] / rise[hot],
                                "rth_cell_K_per_uW": rise[hot] / (p * 1e6)}
            # SHMOD=0 with thermal ports gives the stock subckt's supply current
            i0 = ngspice(deck(cell, sub, pins, 0.5, f"{SPICE}/asap7/asap7_tt_osdi.lib", devs), work)["iavg"]
            i1 = ngspice(deck(cell, stock_sub, pins, 0.5, f"{SPICE}/asap7/asap7_tt_osdi.lib", []), work)["iavg"]
            res[cell] = {"devices": len(devs), "alpha": rows, "shmod0_rel_diff": abs(i0 - i1) / abs(i1)}
            print(cell, json.dumps(res[cell]), flush=True)
    out.mkdir(parents=True, exist_ok=True)
    (out / "spice.json").write_text(json.dumps(res, indent=1), encoding="utf-8")


def stats(out):
    sys.path.insert(0, str(ROOT))
    import numpy as np

    from o3dt import sta
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    tcl = out / "masters.tcl"
    tcl.write_text('read_db /stage/6_final.odb\nforeach i [[ord::get_db_block] getInsts] '
                   '{ puts "M [$i getName] [[$i getMaster] getName]" }\n', encoding="utf-8", newline="\n")
    log, _, _ = sta.docker_runner(G3 / "stage", tcl, out / "masters")
    master = {p[1]: re.sub(r"_ASAP7_75t_R_(upper|bottom)$", "", p[2])
              for p in (ln.split() for ln in log.splitlines() if ln.startswith("M "))}
    per, units = {}, sorted(p for p in (G3 / "results").glob("*/*/sta.log") if p.parts[-3] != "default")
    for f in units:
        for ln in f.read_text(encoding="utf-8").splitlines():
            p = ln.split()
            if len(p) == 5 and p[4] in master and re.fullmatch(r"[-+0-9.eE]+", p[3]):
                per.setdefault(master[p[4]], []).append(float(p[3]))
    total = sum(sum(v) for v in per.values())
    doc = {"units": len(units), "types": {
        t: {"share": sum(v) / total, "n_per_unit": len(v) / len(units), "median_W": float(np.median(v)),
            "p99_W": float(np.percentile(v, 99)), "max_W": max(v)} for t, v in per.items() if t in TYPES}}
    (out / "stats.json").write_text(json.dumps(doc, indent=1), encoding="utf-8")


def table(out):
    out = Path(out)
    st = json.loads((out / "stats.json").read_text(encoding="utf-8"))["types"]
    sp = json.loads((out / "spice.json").read_text(encoding="utf-8"))
    rows = {}
    for t in TYPES:
        rth = max(r["rth_cell_K_per_uW"] for r in sp[t]["alpha"].values())
        rows[t] = {"share": st[t]["share"], "rth_cell_K_per_uW": rth,
                   **{f"dT_{k}_K": rth * st[t][f"{k}_W"] * 1e6 for k in ("median", "p99", "max")}}
    (out / "table.json").write_text(json.dumps(rows, indent=1), encoding="utf-8")
    print(json.dumps(rows, indent=1))


if __name__ == "__main__":
    {"stats": stats, "spice": spice, "table": table}[sys.argv[1]](*sys.argv[2:])
