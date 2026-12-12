"""G6 evaluator: the three solvers with uniform h and with each reference run's own lid-top h_eff map, against that
run's OpenFOAM die peak rise; decision 9's bar as read in decision 27, and the registration's validity rules.

    python -B gates/g6/ref/evaluate.py solve OUT REF_OUT...    (v6 patched solver image) -> OUT/<run name>.npz
    python -B gates/g6/ref/evaluate.py verdict OUT BASE FLOW MESH PARITY REF_OUT...   (host) -> OUT/result.json

REF_OUT is a `run_ref.sh` output folder (ref.json ok, h_eff_n16.npy). BASE, FLOW, MESH are the first-order base, the
second-order and the 2x-mesh runs of the base window (all solved too); PARITY the conduction-parity run; the trailing
REF_OUTs are the windows the verdict covers.
"""
import dataclasses
import hashlib
import json
import math
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "coarse"))
import compare_screen as cs  # noqa: E402
import make_ref as mr  # noqa: E402

ss, pc, g4 = cs.ss, cs.pc, cs.g4
LINE, CLOSE = 0.05, 0.80                      # decision 9
FLOW_PP, MESH_PP, SPREAD_REL = 0.01, 0.01, 0.005  # registration, validity (mesh and spread amended 4 Dec)
CASES = ("uniform", "map")
INPUTS = ("ref.json", "h_eff_n16.npy")          # a solve archive records their sha256 and is read only if they match
BASE_UNIT = ("v3-tt", "crc32/w000")            # registration: the base window of the validity checks
GATED_POWER = "v4-tt-test"


def _sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def load_ref(ref_out):
    """ref.json of a finished run; refuses a run whose post checks failed or whose rise is not finite and positive."""
    doc = json.loads((Path(ref_out) / "ref.json").read_text(encoding="utf-8"))
    if doc.get("ok") is not True:
        raise ValueError(f"{ref_out}: ref.json ok={doc.get('ok')!r}, reasons={doc.get('reasons')}")
    rise = doc.get("peak_rise_K")
    if not (isinstance(rise, (int, float)) and math.isfinite(rise) and rise > 0):
        raise ValueError(f"{ref_out}: peak_rise_K {rise!r} is not finite and positive")
    return doc


def solver_power(st, maps):
    """{die: (ny, nx) W} with each die's 16 x 16 map in the centre third of the solver grid (as scale_screen.power)."""
    nx, ny = st.grid
    n = nx // 3
    out = {}
    for die in g4.DIES:
        m = np.zeros((ny, nx))
        m[n:2 * n, n:2 * n] = maps[die]
        out[die] = m
    return out


def solve_one(out, ref_out):
    """Solve one reference run's window with uniform h and with its h_eff map at the same total conductance."""
    meta = load_ref(ref_out)["meta"]
    npz = Path(out) / f"{Path(ref_out).name}.npz"
    if npz.exists():
        raise ValueError(f"{npz} exists: solve into a fresh OUT")
    st = ss.scaled()
    nx, ny = st.grid
    factor, h_mean, rc = cs.load_h_eff_factor(Path(ref_out) / "h_eff_n16.npy", (ny, nx))
    s_rc = dataclasses.replace(st, htc=ss.htc(rc, st.size_um[0]))
    work = Path(out) / Path(ref_out).name
    work.mkdir(parents=True, exist_ok=True)
    res = pc.solve({"uniform": (s_rc, None), "map": (s_rc, factor)},
                   solver_power(st, mr.die_maps(meta["power"], meta["unit"])), pc.SOLVERS, work, "g6")
    np.savez(npz, **res, h_mean_W_m2K=h_mean, R_c_K_W=rc,
             **{f"sha256:{f}": np.asarray(_sha(Path(ref_out) / f)) for f in INPUTS})


def die_peak(res, case, solver, t_amb):
    """Max over both dies' die-window cells of one solver result, minus ambient."""
    peaks = []
    for die in g4.DIES:
        T = res[f"{case}/{solver}/{die}"]
        n = T.shape[1] // 3
        w = T[n:2 * n, n:2 * n]
        if not np.isfinite(w).all():
            raise ValueError(f"{case}/{solver}/{die}: non-finite temperature")
        peaks.append(float(w.max()))
    return max(peaks) - t_amb


def window_errors(out, ref_out, t_amb):
    """Per solver: rises, e_uni, e_map, closed; plus OpenFOAM's rise and the solvers' spread on the map."""
    ref = load_ref(ref_out)
    d_of = float(ref["peak_rise_K"])
    res = np.load(Path(out) / f"{Path(ref_out).name}.npz")
    for f in INPUTS:
        if str(res[f"sha256:{f}"]) != _sha(Path(ref_out) / f):
            raise ValueError(f"{out}: solve archive for {Path(ref_out).name} is of another {f}")
    solvers = {}
    for s in pc.SOLVERS:
        rise = {c: die_peak(res, c, s, t_amb) for c in CASES}
        e_uni = abs(rise["uniform"] - d_of) / d_of
        e_map = abs(rise["map"] - d_of) / d_of
        solvers[s] = {"rise_K": rise, "e_uni": e_uni, "e_map": e_map,
                      "closed": (e_uni - e_map) / e_uni if e_uni > LINE else None}
    maps = [v["rise_K"]["map"] for v in solvers.values()]
    return {"unit": ref["meta"]["unit"], "power": ref["meta"]["power"], "dT_OF_K": d_of, "solvers": solvers,
            "map_spread_K": max(maps) - min(maps), "meta": ref["meta"]}


def check_roles(base, flow, mesh, parity_ref, windows):
    """Each input is the run its role names: the registered base window, its second-order and 2x-mesh re-solves, the
    parity run, and exactly the registered gated windows restarted from the base. Raises on a mismatch."""
    def role(name, meta, **want):
        got = {k: meta.get(k, d) for k, (d, _) in want.items()}
        if any(got[k] != v for k, (_, v) in want.items()):
            raise ValueError(f"{name}: expected {({k: v for k, (_, v) in want.items()})}, got {got}")
    full = {"kind": (None, "full"), "power": (None, BASE_UNIT[0]), "unit": (None, BASE_UNIT[1]),
            "restart_from": (None, None)}
    role("base", base["meta"], **full, refine=(1, 1), second_order=(False, False))
    role("flow", flow["meta"], **full, refine=(1, 1), second_order=(False, True))
    role("mesh", mesh["meta"], **full, refine=(1, 2), second_order=(False, False))
    p = load_ref(parity_ref)["meta"]
    role("parity", p, kind=(None, "parity"), power=(None, BASE_UNIT[0]), unit=(None, BASE_UNIT[1]))
    units = sorted(w["unit"] for w in windows.values())
    if units != sorted(g4.G3_TEST_UNITS):
        raise ValueError(f"gated windows {units} are not the registered set {sorted(g4.G3_TEST_UNITS)}")
    for name, w in windows.items():
        role(name, w["meta"], kind=(None, "full"), power=(None, GATED_POWER), frozen_flow=(None, True))
        if Path(w["meta"]["restart_from"]).parent.name != "ref_full_v1":
            raise ValueError(f"{name}: restarted from {w['meta']['restart_from']}, not the registered base")


def parity_errors(parity_ref):
    """The conduction-parity rule, recomputed: |dT_OF - dT_s| / dT_s per solver against the pinned uniform peaks."""
    d_of = float(load_ref(parity_ref)["peak_rise_K"])
    plain = json.loads(mr.PARITY_SCREEN.read_text(encoding="utf-8"))["solvers"]
    return {s: abs(d_of - plain[s]["peak_rise_K"]["plain"]) / plain[s]["peak_rise_K"]["plain"] for s in pc.SOLVERS}


def bar(windows):
    """Decision 9 as read in decision 27: VOID if every e_uni <= 5%; PASS if every e_map <= 5% and every closure
    where e_uni > 5% is >= 80%; FAIL otherwise."""
    cells = [v for w in windows.values() for v in w["solvers"].values()]
    if all(c["e_uni"] <= LINE for c in cells):
        return "VOID"
    ok = all(c["e_map"] <= LINE for c in cells) and all(c["closed"] >= CLOSE for c in cells if c["closed"] is not None)
    return "PASS" if ok else "FAIL"


def validity(base, flow, mesh, parity_ref, windows):
    """Registration validity rules; each failed rule names itself."""
    reasons = []
    par = parity_errors(parity_ref)
    if max(par.values()) > mr.PARITY_TOL:
        reasons.append(f"parity: {par} (limit {mr.PARITY_TOL})")
    d_flow = abs(flow["dT_OF_K"] - base["dT_OF_K"]) / base["dT_OF_K"]
    e_flow = max(abs(flow["solvers"][s]["e_map"] - base["solvers"][s]["e_map"]) for s in pc.SOLVERS)
    if d_flow > FLOW_PP or e_flow > FLOW_PP:
        reasons.append(f"flow model: dT_OF moved {d_flow:.4f}, e_map moved {e_flow:.4f} (limit {FLOW_PP})")
    d_mesh = abs(mesh["dT_OF_K"] - base["dT_OF_K"]) / base["dT_OF_K"]   # reported (amended 4 Dec: was the rule)
    e_mesh = max(abs(mesh["solvers"][s][e] - base["solvers"][s][e]) for s in pc.SOLVERS for e in ("e_map", "e_uni"))
    if e_mesh > MESH_PP:
        reasons.append(f"mesh: e_map or e_uni moved {e_mesh:.4f} (limit {MESH_PP})")
    for name, w in windows.items():
        if w["map_spread_K"] > SPREAD_REL * w["dT_OF_K"]:
            reasons.append(f"solver agreement: {name} spread {w['map_spread_K']:.3f} K over {SPREAD_REL} x dT_OF")
    return reasons, {"parity_rel": par, "flow_dT_rel": d_flow, "flow_e_map_pp": e_flow, "mesh_dT_rel": d_mesh,
                     "mesh_e_pp": e_mesh}


def verdict(out, base, flow, mesh, parity_ref, refs):
    t_amb = ss.scaled().ambient_K
    runs = {Path(r).name: window_errors(out, r, t_amb) for r in (base, flow, mesh)}
    windows = {Path(r).name: window_errors(out, r, t_amb) for r in refs}
    check_roles(*(runs[Path(r).name] for r in (base, flow, mesh)), parity_ref, windows)
    reasons, checks = validity(*(runs[Path(r).name] for r in (base, flow, mesh)), parity_ref, windows)
    doc = {"verdict": "INVALID" if reasons else bar(windows), "bar_verdict": bar(windows), "invalid_reasons": reasons,
           "validity": checks, "validity_runs": runs, "windows": windows,
           "max_e_uni": max(v["e_uni"] for w in windows.values() for v in w["solvers"].values()),
           "max_e_map": max(v["e_map"] for w in windows.values() for v in w["solvers"].values())}
    if not all(math.isfinite(doc[k]) for k in ("max_e_uni", "max_e_map")):
        raise ValueError("non-finite error")
    g4.write_json_atomic(Path(out) / "result.json", doc)
    print(json.dumps({k: doc[k] for k in ("verdict", "invalid_reasons", "validity", "max_e_uni", "max_e_map")},
                     indent=1))
    return doc


if __name__ == "__main__":
    a = sys.argv[1:]
    if len(a) >= 3 and a[0] == "solve":
        for r in a[2:]:
            solve_one(a[1], r)
    elif len(a) >= 7 and a[0] == "verdict":
        verdict(a[1], a[2], a[3], a[4], a[5], a[6:])
    else:
        print(__doc__, file=sys.stderr)
        raise SystemExit(2)
