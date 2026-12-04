"""G5: sensors on the folded Ibex stack, and the right-Perron peak as a runaway early warning.

    python -B gates/g5/g5.py fields OUT_DIR dry|gated      thermal fixed points (and, gated, the alarm scales)
    python -B gates/g5/g5.py score  OUT_DIR dry|gated      sensor draws, estimators, faults -> scores.json

Thermal model (G4, unchanged): n16 PACT operator R, G3 TT maps (dyn = internal + switching), leakage = G3 TT leakage
x G92e's RVT curve, scale s. Fields are the fixed points T at s = 1, 300 K ambient, 512 tiles (bottom tier first).
Populations (G84 programs_by_split, 4 windows per program by G3's rule; the vectorless `default` unit never used):
- train: 12 programs, 48 windows: crc32/idle from G3 power v3 (TT), the other 10 from G3 power v5;
- cal: 4 programs, 16 windows (power v5): offsets (G86b) and, in the dry run, the bars' floor;
- test: G3 power v4's 16 sealed windows, read only in `gated` mode.
The field model, the sensor sites and both warning sites come from train only; offsets from cal only (A4, L23).
"""
import json
import sys
import time
import zlib
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT / "gates" / "g4"))
import dry_loop as g4
from opentsense.estimate import fault, placement, sensor
from opentsense.estimate.field_model import GaussianField
from opentsense.power import maps as pmaps
from opentsense.thermal import electrothermal as et
from opentsense.thermal import runaway

G3_REC = ROOT / "gates" / "g3" / "record"
OPS = ROOT / "gates" / "g4" / "record" / "2026-11-22_dry_v1" / "operators"
G92E = Path("D:/Work/FYP-search/fyp/opentsense/gates/g92e/record/asap7/result.json")
G3_V5 = G3_REC / "2026-11-26_power_v5"
G3_V5_MANIFEST_SHA = "08774ef6e293487be9f3b722891fcb22a53c9ae51c5e0e049a514b512713909a"  # its power_manifest.json
TRAIN_V5 = ("aha-mont64", "edn", "huffbench", "nettle-aes", "nettle-sha256", "picojpeg", "sglib-combined",
            "statemate", "tarfind", "ud")
CAL = ("depthconv", "slre", "wikisort", "xgboost")
WINDOWS = ("w000", "w001", "w002", "w003")
N_TILE, H = 512, 256
T_AMB = g4.AMBIENTS_K["nominal"]
T_AMB_REPORTED = g4.AMBIENTS_K["hot"]
MAX_IT, T_CAP, RTOL = 400, 1000.0, 1e-5
M_PER_TIER = 4
PROFILE = "ring_osc"
PROFILES = ("ideal_gauss", "bjt_trimmed", "ring_osc", "dts_1c")
SALT = 5
CHIPS = {"dry": tuple(range(1, 6)), "gated": tuple(range(16, 26))}
ENERGY = 0.9999
ALPHA = 0.01
DELTA_K = 1.0       # alarm: a sensor's rise over its own s = 1 reading
N_GRID = 40         # leakage scales per test window for the rise curves (reported chip-level alarms)
HOTSPOT_SHARE = 0.3  # share of a unit's dynamic power added in its 3x3 hotspot
SLEEP_UNITS = ("idle/w001", "idle/w003")   # idle's wfi sleep windows (probe: 5.4 K rise vs 17-18 K compute)
FYP = Path("D:/Work/FYP-search")
EXTERNAL_TXT = {  # 2D designs' per-instance power (G75) and placements (G52/G53), read only
    "cva6": (FYP / "fyp/opentsense/gates/g75/runs/main/power/cva6_{w}.txt", FYP / "_build/g52/asap7-cva6/inst_loc.csv"),
    "ihp": (FYP / "fyp/opentsense/gates/g75/runs/main/power/ihp_{w}.txt",
            FYP / "_build/g53/ihp-sg13g2-ibex/inst_loc.csv"),
}
TPU_MAPS = FYP / "fyp/opentsense/gates/g100/record/tpu-800/maps.npz"
SCORED = {"dry": "cal", "gated": "test"}   # the split each mode scores (dry: cal 2 / 2, folds())
PATTERN_WINDOWS = {"dry": {"cva6": ("k0", "k1"), "ihp": ("k0", "k1"), "tpu": ("W1",)},
                   # cva6 k3 is refused by pattern_map's 1% unlocated-power rule (1.01%, checked 26 Nov before the run)
                   "gated": {"cva6": ("k2", "k4"), "ihp": ("k2", "k3", "k4"), "tpu": ("W2", "W3")}}


def population(mode):
    """[(split, program, unit, record_dir, manifest_sha)] in a fixed order; test only in gated mode."""
    v3_sha = g4.G3_POWER_SOURCES["v3-tt"][0]
    v4_sha = g4.G3_POWER_SOURCES["v4-tt-test"][0]
    rows = [("train", p, f"{p}/{w}", G3_REC / "2026-11-23_power_v3", v3_sha) for p in ("crc32", "idle") for w in WINDOWS]
    rows += [("train", p, f"{p}/{w}", G3_V5, G3_V5_MANIFEST_SHA) for p in TRAIN_V5 for w in WINDOWS]
    rows += [("cal", p, f"{p}/{w}", G3_V5, G3_V5_MANIFEST_SHA) for p in CAL for w in WINDOWS]
    if mode == "gated":
        rows += [("test", u.split("/")[0], u, G3_REC / "2026-11-23_power_v4", v4_sha)
                 for u in g4.G3_TEST_UNITS if u != "default"]
    elif mode != "dry":
        raise ValueError(f"mode must be dry or gated, got {mode!r}")
    return rows


def leak_model(anchor, curve):
    leak_w = anchor[:, None] * curve[None, :]
    return lambda s: et.LeakModel(g4.TEMPS_C, leak_w, np.arange(len(anchor)), len(anchor), s)


def fixed_point(r_op, dyn, lk, t_amb):
    o = runaway.classify(r_op, dyn, lk, t_amb, max_it=MAX_IT, T_cap=T_CAP)
    if o.status != "converged":
        raise RuntimeError(f"fixed point is {o.status}")
    return o.T


def thermal_unit(r_op, dyn, anchor, curve, t_amb):
    """T and total power P at s = 1, the right Perron vector x there, and the certified boundary."""
    mk = leak_model(anchor, curve)
    T = fixed_point(r_op, dyn, mk(1.0), t_amb)
    _, D = et.rho(r_op, mk(1.0), T)
    pr = et.perron(r_op * D[None, :])
    if pr is None or D.min() < 0:
        raise RuntimeError("Perron vector undefined (bracket open or negative leakage slope)")
    b = g4._certified_bracket(r_op, dyn, mk, t_amb, lo=1e-2, hi=1e6, rtol=RTOL, max_it=MAX_IT, t_cap=T_CAP)
    if not (b["s_lo_upper_solution_certified"] and b["s_hi_tarski_runaway_certified"]):
        raise RuntimeError(f"boundary not certified: {b}")
    return {"T": T, "P": dyn + mk(1.0).tiles(T), "x": pr[2] / pr[2].max(), "s_lo": b["s_lo"], "s_star": b["s_star"]}


def alarm_scale(r_op, dyn, anchor, curve, t_amb, site, T1, s_lo, delta=DELTA_K):
    """Smallest leakage scale at which the noise-free rise at `site` over its s = 1 value reaches delta, by
    bisection on [1, s_lo] to RTOL; None if it never does below the boundary."""
    mk = leak_model(anchor, curve)

    def rise(s):
        return fixed_point(r_op, dyn, mk(s), t_amb)[site] - T1[site]

    lo, hi = 1.0, s_lo
    if rise(hi) < delta:
        return None
    while hi / lo - 1 > RTOL:
        mid = np.sqrt(lo * hi)
        lo, hi = (mid, hi) if rise(mid) < delta else (lo, mid)
    return float(hi)


def tier_mask(tier):
    m = np.zeros(N_TILE, bool)
    m[slice(0, H) if tier == "bottom" else slice(H, N_TILE)] = True
    return m


def sites(gf, noise, layout):
    """Sensor sites from the train field model: greedy A-optimal, M_PER_TIER per tier (`both`) or all on one."""
    if layout == "both":
        s = placement.greedy_a(gf, M_PER_TIER, noise, allowed=tier_mask("bottom"))
        return placement.greedy_a(gf, 2 * M_PER_TIER, noise, allowed=tier_mask("upper"), start=s)
    return placement.greedy_a(gf, 2 * M_PER_TIER, noise, allowed=tier_mask(layout))


def read(T_sites, profile, chip, layout):
    """Readings (N, m) of one chip; the generator is keyed by (salt, profile/layout, chip) only."""
    rng = sensor.chip_rng(f"{profile}/{layout}", chip, SALT)
    c = sensor.Chip.draw(profile, T_sites.shape[1], rng)
    return c.read(T_sites, rng), c


def tier_rmse(est, truth):
    """(N, 2) RMSE per case and tier (bottom, upper), K."""
    e2 = (est - truth) ** 2
    return np.sqrt(np.stack([e2[:, :H].mean(1), e2[:, H:].mean(1)], 1))


def fields_main(out, mode):
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    pins = g4.G4_DRY_V1_OPERATOR_PINS["n16"]
    r_mat, _, op_rec = g4.load_verified_operator(OPS, "n16", expected_stack_sha=pins["stack_sha256"],
                                                 expected_r_sha=pins["R_sha256"])
    r_op = runaway.operator(r_mat)
    curve, _, g92e_sha = g4.load_g92e_rvt_curve(G92E)
    rows = population(mode)
    t0 = time.perf_counter()
    rec, arrays = [], {k: [] for k in ("T", "P", "x", "dyn", "anchor")}
    for split, prog, unit, rdir, sha in rows:
        dyn, anchor, meta = g4.load_g3_unit_power(rdir, unit, expected_manifest_sha=sha)
        r = thermal_unit(r_op, dyn, anchor, curve, T_AMB)
        for k in ("T", "P", "x"):
            arrays[k].append(r[k])
        arrays["dyn"].append(dyn)
        arrays["anchor"].append(anchor)
        rec.append({"split": split, "program": prog, "unit": unit, "maps_sha256": meta["maps_sha256"],
                    "power_manifest_sha256": sha, "s_lo": r["s_lo"], "s_star": r["s_star"]})
        print(split, unit, f"s*={r['s_star']:.2f}", flush=True)
    A = {k: np.array(v) for k, v in arrays.items()}
    split = np.array([r["split"] for r in rec])
    warn = warning_sites(A["T"][split == "train"], A["x"][split == "train"])
    scored = SCORED[mode]
    alarms = alarms_for(r_op, curve, rec, A, warn, scored)
    shifts, T_shift, ext_sha = shift_fields(r_op, curve, rec, A, scored, mode)
    np.savez(out / "fields.npz", **{k: A[k] for k in ("T", "P", "x")}, R=r_op, T_shift=T_shift)
    doc = {"mode": mode, "complete": True, "units": rec, "warning_sites": warn, "alarms": alarms,
           "shifts": shifts, "external_sha256": ext_sha,
           "settings": {"T_amb_K": T_AMB, "rtol": RTOL, "delta_K": DELTA_K, "R_sha256": op_rec["R_sha256"],
                        "g92e_result_sha256": g92e_sha},
           "fields_sha256": g4.digest_file(out / "fields.npz"), "wall_s": time.perf_counter() - t0}
    g4.write_json_atomic(out / "fields.json", doc)


def hotspot(dyn, unit, share=HOTSPOT_SHARE):
    """dyn plus `share` of its total in a 3x3 tile cluster, at a place and tier fixed by the unit name."""
    rng = np.random.default_rng(zlib.crc32(unit.encode()))
    tier, r, c = int(rng.integers(2)), int(rng.integers(1, 15)), int(rng.integers(1, 15))
    add = np.zeros((2, 16, 16))
    add[tier, r - 1:r + 2, c - 1:c + 2] = share * dyn.sum() / 9
    return dyn + add.ravel(), {"tier": g4.DIES[tier], "row": r, "col": c}


def pattern_map(design, window):
    """A 2D design's 16x16 power pattern (sum 1) from the FYP records (read only), and its source files' sha256s."""
    if design == "tpu":
        with np.load(TPU_MAPS, allow_pickle=False) as z:
            m32 = z[window]
        m, _ = g4.coarsen_power_map(m32, n_coarse=16)
        return m / m.sum(), {"maps": g4.digest_file(TPU_MAPS)}
    txt, loc = EXTERNAL_TXT[design]
    path = Path(str(txt).format(w=window))
    box, pos = pmaps.read_locations(str(loc))
    inst, _ = pmaps.read_power(str(path))
    m, _ = pmaps.tile_map(inst, box, pos, (16, 16))
    lost = sum(v[3] for n, v in inst.items() if n not in pos) / sum(v[3] for v in inst.values())
    if lost > 0.01:   # G75 reports a few unplaced instances; refuse a pattern that loses more than 1% of power
        raise ValueError(f"{design} {window}: {lost:.2%} of power on instances without a location")
    return m / m.sum(), {"power": g4.digest_file(path), "locations": g4.digest_file(loc), "unlocated_power_share": lost}


def shift_fields(r_op, curve, rec, A, scored, mode):
    """Manifold-breaking arms. On every scored unit: leakage at 0.5 and 0.9 s_lo, power moved to the upper tier
    (bottom x0.5, upper x2), a localized hotspot. Plus cross-floorplan power-pattern shifts: a 2D design's pattern on
    both tiers at the train-mean tier totals, Ibex train-mean leakage (named as patterns, never as new stacks)."""
    shifts, Ts, ext_sha = [], [], {}
    tr = np.array([u["split"] == "train" for u in rec])
    p_ref = A["P"][tr].mean(0)

    def cos(P):   # how far the total power map leaves the train manifold (1 = the train-mean shape)
        return float(P @ p_ref / np.linalg.norm(P) / np.linalg.norm(p_ref))

    for i, r in enumerate(rec):
        if r["split"] != scored:
            continue
        dyn, anchor = A["dyn"][i], A["anchor"][i]
        mk = leak_model(anchor, curve)
        arms = [("leak50", dyn, 0.5 * r["s_lo"], {}), ("leak90", dyn, 0.9 * r["s_lo"], {}),
                ("tier_shift", np.r_[dyn[:H] * 0.5, dyn[H:] * 2.0], 1.0, {})]
        d_hot, where = hotspot(dyn, r["unit"])
        arms.append(("hotspot", d_hot, 1.0, where))
        for arm, d, s, extra in arms:
            Ts.append(fixed_point(r_op, d, mk(s), T_AMB))
            shifts.append({"arm": arm, "base": i, "unit": r["unit"], "s": s,
                           "cos_power_to_train": cos(d + mk(s).tiles(Ts[-1])), **extra})
    dyn_tr, anchor_tr = A["dyn"][tr].mean(0), A["anchor"][tr].mean(0)
    for design, windows in PATTERN_WINDOWS[mode].items():
        for w in windows:
            pat, sha = pattern_map(design, w)
            ext_sha[f"{design}/{w}"] = sha
            d = np.r_[pat.ravel() * dyn_tr[:H].sum(), pat.ravel() * dyn_tr[H:].sum()]
            lk = leak_model(anchor_tr, curve)(1.0)
            Ts.append(fixed_point(r_op, d, lk, T_AMB))
            shifts.append({"arm": f"pattern/{design}", "base": None, "unit": f"{design}/{w}", "s": 1.0,
                           "cos_power_to_train": cos(d + lk.tiles(Ts[-1]))})
    return shifts, np.array(Ts), ext_sha


AMBIENTS = (("nominal", T_AMB, True), ("hot", T_AMB_REPORTED, False))   # (name, K, bars rest on it)


def alarm_row(r_op, curve, unit, dyn, anchor, warn, t_amb):
    """One scored unit at one ambient: the certified boundary, the alarm scale at each warning site, a rise curve."""
    mk = leak_model(anchor, curve)
    T1 = fixed_point(r_op, dyn, mk(1.0), t_amb)
    b = g4._certified_bracket(r_op, dyn, mk, t_amb, lo=1e-2, hi=1e6, rtol=RTOL, max_it=MAX_IT, t_cap=T_CAP)
    s_lo, cert = b["s_lo"], bool(b["s_lo_upper_solution_certified"] and b["s_hi_tarski_runaway_certified"])
    grid = np.geomspace(1.0, s_lo, N_GRID)
    rises = np.array([fixed_point(r_op, dyn, mk(s), t_amb) - T1 for s in grid])
    return {"unit": unit, "s_lo": s_lo, "boundary_certified": cert,
            "alarm_s": {name: alarm_scale(r_op, dyn, anchor, curve, t_amb, site, T1, s_lo) for name, site in warn.items()},
            "grid_s": grid.tolist(), "grid_rise_K": {name: rises[:, site].tolist() for name, site in warn.items()}}


def alarms_for(r_op, curve, rec, A, warn, scored):
    """(b): per scored unit and ambient, the noise-free alarm scale at each warning site and a rise curve. At an
    ambient the bars do not rest on, a failed solve or an uncertified boundary is recorded, not raised."""
    alarms = []
    for i, r in enumerate(rec):
        if r["split"] != scored:
            continue
        for amb, t_amb, required in AMBIENTS:
            try:
                a = alarm_row(r_op, curve, r["unit"], A["dyn"][i], A["anchor"][i], warn, t_amb)
                if required and not a["boundary_certified"]:
                    raise RuntimeError(f"{r['unit']}: boundary not certified at {t_amb} K")
            except RuntimeError as e:
                if required:
                    raise
                a = {"unit": r["unit"], "error": str(e), "boundary_certified": False, "alarm_s": dict.fromkeys(warn)}
            alarms.append({"unit": a.pop("unit"), "ambient": amb, **a})
            print("alarm", r["unit"], amb, a["alarm_s"], flush=True)
    return alarms


def warning_sites(T_train, x_train):
    """Design-time sites from train only: peak of the mean x (right Perron), peak of the mean T, and the min-x control."""
    xm, tm = x_train.mean(0), T_train.mean(0)
    return {"x_peak": int(np.argmax(xm)), "T_peak": int(np.argmax(tm)), "x_min": int(np.argmin(xm))}


def folds(rec, mode):
    """{name: (cal rows, scored rows)}: gated = all cal -> test; dry = the cal programs 2 / 2 both ways."""
    split = np.array([r["split"] for r in rec])
    prog = np.array([r["program"] for r in rec])
    if mode == "gated":
        return {"test": (np.flatnonzero(split == "cal"), np.flatnonzero(split == "test"))}
    a, b = np.isin(prog, CAL[:2]), np.isin(prog, CAL[2:])
    return {"calA->calB": (np.flatnonzero(a), np.flatnonzero(b)), "calB->calA": (np.flatnonzero(b), np.flatnonzero(a))}


def power_posterior(P_train, H, y, noise, shrink=1e-3):
    """Gaussian power prior from train, readings y = H p + noise (rises, K): posterior mean power (N, 512)."""
    mu = P_train.mean(0)
    C = np.cov(P_train, rowvar=False)
    C = C + shrink * np.trace(C) / len(C) * np.eye(len(C))
    HC = H @ C
    K = HC @ H.T + noise ** 2 * np.eye(len(H))
    return mu + np.linalg.solve(K, (y - mu @ H.T).T).T @ HC


def by_program(values, progs):
    """values (N, ...) -> {program: mean over its rows}."""
    return {p: np.asarray(values)[progs == p].mean(0).tolist() for p in dict.fromkeys(progs)}


def tier_sums(p):
    return np.stack([p[:, :H].sum(1), p[:, H:].sum(1)], 1)


def placed(gf, T_train, profile, layout):
    """Sensor sites on the field model and the told noise there (the profile's datasheet total over train)."""
    prof = sensor.PROFILES[profile]
    S = sites(gf, prof.total_sigma(T_train), layout)
    return S, prof.total_sigma(T_train[:, S])


def estimates(gf, avg, S, Y, off, noise):
    """The three estimators on readings Y (N, m) and the calibrated posterior (its mahal2 is the OOD score)."""
    post = gf.posterior(S, Y - off, noise)
    est = {"average": np.broadcast_to(avg, (len(Y), N_TILE)), "field": gf.posterior(S, Y, noise).mean,
           "field_cal": post.mean}
    return est, post


def score_fold(gf, avg, S, Y_ev, off, noise, T_ev, progs):
    """One chip and fold on the scored rows: every estimator plus the can-fail control, per program."""
    est, post = estimates(gf, avg, S, Y_ev, off, noise)
    est["mirrored"] = gf.posterior(S, 2 * gf.mu[S] - (Y_ev - off), noise).mean   # can-fail control: readings reflected
    out = {"offsets_K": off.tolist(), "rmse_K": {}, "peak_err_K": {},
           # in-distribution reference for the shift arms' OOD score, and the reading error left after calibration
           "ood_mahal2_per_m": by_program(post.mahal2 / len(S), progs),
           "calibrated_error_rms_K": float(np.sqrt(np.mean((Y_ev - off - T_ev[:, S]) ** 2)))}
    for name, e in est.items():
        err = np.abs(e - T_ev)
        out["rmse_K"][name] = by_program(tier_rmse(e, T_ev), progs)
        out["peak_err_K"][name] = by_program(np.stack([err[:, :H].max(1), err[:, H:].max(1)], 1), progs)
    return out


def fault_check(gf, S, Yc, off, noise, T_ev):
    """G86b's check on calibrated readings: healthy drops, then each sensor stuck at ambient or frozen at row 0."""
    z_max = fault.threshold(ALPHA, len(S))
    _, dropped = fault.repair(gf, S, Yc, noise, z_max)
    f = {"z_max": z_max, "healthy_drop_rate": float(np.mean(dropped >= 0)), "stuck": [], "frozen": []}
    for i in range(len(S)):
        for kind, value in (("stuck", T_AMB - off[i]), ("frozen", Yc[0, i])):
            Ys = Yc.copy()
            Ys[:, i] = value
            mean, d = fault.repair(gf, S, Ys, noise, z_max)
            f[kind].append({"sensor": i, "detected": float(np.mean(d == i)),
                            "other_drops": float(np.mean((d >= 0) & (d != i))),
                            "rmse_K": tier_rmse(mean, T_ev).mean(0).tolist()})
    return f


def power_recovery(P_train, R, S, Yc, noise, P_ev, progs):
    """Reported: per-tier total power from the calibrated rises, against the train-mean power."""
    p_hat = power_posterior(P_train, R[S], Yc - T_AMB, noise)
    return {"field": by_program(tier_sums(p_hat) - tier_sums(P_ev), progs),
            "average": by_program(tier_sums(P_train).mean(0) - tier_sums(P_ev), progs)}


def score_shifts(gf, avg, S, Ysh, noise, off, T_shift, shifts, ev_rows):
    """Per arm: RMSE per tier of average / field / field_cal, and the readings' OOD score (mahal2 / m), over the
    shifted fields whose base unit is scored in this fold (pattern arms have no base and count in every fold)."""
    out = {}
    for arm in dict.fromkeys(s["arm"] for s in shifts):
        k = np.array([j for j, s in enumerate(shifts) if s["arm"] == arm and (s["base"] is None or s["base"] in ev_rows)])
        if not len(k):
            continue
        est, post = estimates(gf, avg, S, Ysh[k], off, noise)
        out[arm] = {"n": len(k), "rmse_K": {n: tier_rmse(e, T_shift[k]).mean(0).tolist() for n, e in est.items()},
                    "ood_mahal2_per_m": float(np.mean(post.mahal2) / len(S))}
    return out


def holdouts(T, rec, c, chip, profile):
    """Reported (and, dry, the a-bar's floor): the field model and sites refitted without one group of train windows,
    scored on it, offsets from all cal rows; the same chip reads the refitted sites. Groups: idle's two sleep windows
    (an unseen regime) and each train program in turn (leave one program out: levels away from the train mean)."""
    split = np.array([r["split"] for r in rec])
    prog = np.array([r["program"] for r in rec])
    groups = {"sleep": np.array([r["unit"] in SLEEP_UNITS for r in rec])}
    groups.update({f"lopo/{p}": prog == p for p in dict.fromkeys(prog[split == "train"])})
    cal, out = split == "cal", {}
    for name, held in groups.items():
        tr = (split == "train") & ~held
        gf = GaussianField(energy=ENERGY).fit(T[tr])
        S, noise = placed(gf, T[tr], profile, "both")
        Y = c.read(T[:, S], sensor.chip_rng(f"{profile}/both/holdout/{name}", chip, SALT))
        est, _ = estimates(gf, T[tr].mean(0), S, Y[held], fault.offsets(gf, S, Y[cal], noise), noise)
        out[name] = {n: tier_rmse(e, T[held]).mean(0).tolist() for n, e in est.items()}
    return out


def score_main(out, mode):
    out = Path(out)
    doc = json.loads((out / "fields.json").read_bytes())
    if doc.get("complete") is not True or doc.get("mode") != mode:
        raise ValueError("fields.json is not a complete record of this mode")
    if g4.digest_file(out / "fields.npz") != doc["fields_sha256"]:
        raise ValueError("fields.npz does not match fields.json")
    with np.load(out / "fields.npz", allow_pickle=False) as z:
        T, P, R, T_shift = z["T"], z["P"], z["R"], z["T_shift"]
    rec = doc["units"]
    split = np.array([r["split"] for r in rec])
    progs = np.array([r["program"] for r in rec])
    tr = split == "train"
    gf = GaussianField(energy=ENERGY).fit(T[tr])
    avg = T[tr].mean(0)
    res = {"mode": mode, "fields_sha256": doc["fields_sha256"], "rank": gf.r, "energy_kept": gf.energy_kept,
           "chips": list(CHIPS[mode]), "salt": SALT, "runs": [], "holdouts": []}
    t0 = time.perf_counter()
    for profile in PROFILES:
        for layout in ("both", "bottom", "upper"):
            S, noise = placed(gf, T[tr], profile, layout)
            primary = profile == PROFILE and layout == "both"
            for chip in CHIPS[mode]:
                Y, c = read(T[:, S], profile, chip, layout)
                if primary:   # the same chip reads the shifted fields (its own noise stream) and the holdouts
                    Ysh = c.read(T_shift[:, S], sensor.chip_rng(f"{profile}/{layout}/shift", chip, SALT))
                    res["holdouts"].append({"chip": chip, **holdouts(T, rec, c, chip, profile)})
                for fname, (cal, ev) in folds(rec, mode).items():
                    off = fault.offsets(gf, S, Y[cal], noise)
                    r = score_fold(gf, avg, S, Y[ev], off, noise, T[ev], progs[ev])
                    if primary:   # G86b fault check, power, shift arms: the registered profile and layout only
                        r["faults"] = fault_check(gf, S, Y[ev] - off, off, noise, T[ev])
                        r["power_err_W"] = power_recovery(P[tr], R, S, Y[ev] - off, noise, P[ev], progs[ev])
                        r["shifts"] = score_shifts(gf, avg, S, Ysh, noise, off, T_shift, doc["shifts"], set(ev.tolist()))
                    res["runs"].append({"profile": profile, "layout": layout, "chip": chip, "fold": fname,
                                        "sites": S.tolist(), "noise_K": noise, **r})
    res["wall_s"] = time.perf_counter() - t0
    res["complete"] = True
    g4.write_json_atomic(out / "scores.json", res)


if __name__ == "__main__":
    cmd, out, mode = sys.argv[1:4]
    {"fields": fields_main, "score": score_main}[cmd](out, mode)
