"""G4 dry slice: two-tier thermal operator R, analytic controls, and placeholder electrothermal margins.

Reuses installed opentsense.thermal.{response,electrothermal,runaway} verbatim (A6/A8).
Every power/leakage output is explicitly marked PLACEHOLDER until G3 power maps and the
corner/VDD decision are registered. Status is REPORTED_ONLY with bars null.
"""

import argparse
import hashlib
import json
import math
import os
import sys
import time
from pathlib import Path

import numpy as np
from opentsense.stack import model
from opentsense.thermal import electrothermal as et
from opentsense.thermal import response, runaway

IMAGE = "sha256:76e2685256694157a3b1937008377de4f8554be7b712776f88dbbde878716e98"
MESH_CASES = ("n16", "n16v2")
DIES = ("bottom", "upper")
PLACEHOLDER_TAG = "PLACEHOLDER"
CONTAINER_MEM_CAP_BYTES = 6 * 1024**3  # 6 GiB container --memory cap
L88_RAM_MULTIPLIER = 1.5  # L88: project RAM at 1.5x node-linear estimate

# Pinned G2 dry v3 bundle files (gates/g2/record/2026-11-22_dry_v3/bundle/).
G2_DRY_V3_PINS = {
    "n16": {
        "stack_sha256": "9dd5b6a708cfc7697f9cc127d486031d744fecf1d2dec4bed1c89c58035ab291",
        "power_sha256": "20421a7c4bcea4c016e8f95a9ab00f7c9242e06fb5ccccf9a1ad85918da9dc36",
    },
    "n16v2": {
        "stack_sha256": "f5621bd0d4fd9768d6dc359e48f7b7fcd568045d561ab8e8c543acf977244082",
        "power_sha256": "20421a7c4bcea4c016e8f95a9ab00f7c9242e06fb5ccccf9a1ad85918da9dc36",
    },
}

# Pinned G92e ASAP7 RVT TT 0.7 V standing record (FYP gates/g92e/record/asap7/result.json).
G92E_ASAP7_RESULT_SHA = "383d07de2689dbbaa07bfe167102f50204ce3570469be54ac9ffade6a6b15919"
TEMPS_C = (25.0, 50.0, 75.0, 100.0, 125.0)
AMBIENTS_K = {"nominal": 300.0, "hot": 358.15}

# Pinned G3 power dry v2 record (gates/g3/record/2026-11-22_power_v2/power_manifest.json).
G3_POWER_V2_MANIFEST_SHA = "ee5945334082ba027dd6b1c7c3ae9700539b07fd45f8ceb1215e2ccfb1623204"
G3_UNITS = (
    "default",
    "crc32/w000", "crc32/w001", "crc32/w002", "crc32/w003",
    "idle/w000", "idle/w001", "idle/w002", "idle/w003",
)
G3_POWER_CATEGORIES = ("internal", "switching", "leakage", "total")
G3_LEAKAGE_CORNER_NOTE = (
    "PLACEHOLDER: G3 OpenSTA leakage from the FF 0.77 V tier Liberties, scaled in T by G92e's "
    "TT 0.7 V RVT relative curve; corner and anchor temperature are an open owner decision"
)
# Pinned G3 power dry v3 record (gates/g3/record/2026-11-23_power_v3/power_manifest.json), TT tier Liberties.
G3_POWER_V3_MANIFEST_SHA = "6c35e75f382090e96f93c101fe6acd1ea6ae8df0bbbe805a1849b1c2223b672e"
# Pinned G3 power gated v4 record (gates/g3/record/2026-11-23_power_v4/power_manifest.json), TT test windows + default.
G3_POWER_V4_MANIFEST_SHA = "bb25013aa2dee34294f772afbd39897d5d777a27f4d28df3823e24de19c32b9b"
G3_TEST_UNITS = (
    "default",
    "matmult-int/w000", "matmult-int/w001", "matmult-int/w002", "matmult-int/w003",
    "md5sum/w000", "md5sum/w001", "md5sum/w002", "md5sum/w003",
    "nsichneu/w000", "nsichneu/w001", "nsichneu/w002", "nsichneu/w003",
    "qrduino/w000", "qrduino/w001", "qrduino/w002", "qrduino/w003",
)
G3_TT_LEAKAGE_CORNER_NOTE = (
    "G3 OpenSTA leakage from the TT 25 C / 0.7 V tier Liberties (G4 tierlib v1), scaled in T by G92e's "
    "TT 0.7 V RVT curve normalised at 25 C, so anchor and curve share one corner (owner decision 22 Nov)"
)
# L90: Power source -> (pinned G3 power manifest sha256, leakage corner note, power label, unit tuple).
G3_POWER_SOURCES = {
    "v2-ff": (
        G3_POWER_V2_MANIFEST_SHA,
        G3_LEAKAGE_CORNER_NOTE,
        "G3 power dry v2 OpenSTA 32x32 maps coarsened 2x2 to 16x16 (dyn = internal + switching)",
        G3_UNITS,
    ),
    "v3-tt": (
        G3_POWER_V3_MANIFEST_SHA,
        G3_TT_LEAKAGE_CORNER_NOTE,
        "G3 power dry v3 (TT) OpenSTA 32x32 maps coarsened 2x2 to 16x16 (dyn = internal + switching)",
        G3_UNITS,
    ),
    "v4-tt-test": (
        G3_POWER_V4_MANIFEST_SHA,
        G3_TT_LEAKAGE_CORNER_NOTE,
        "G3 power gated v4 (TT, 16 test windows + default) OpenSTA 32x32 maps coarsened 2x2 to 16x16 (dyn = internal + switching)",
        G3_TEST_UNITS,
    ),
}
ALL_G3_UNITS = tuple(dict.fromkeys(u for row in G3_POWER_SOURCES.values() for u in row[3]))
RUNAWAY_API_CITATIONS = {
    "operator": "opentsense/thermal/runaway.py:48-55",
    "upper_solution": "opentsense/thermal/runaway.py:58-77",
    "lowest_fixed_point": "opentsense/thermal/runaway.py:80-108",
    "classify": "opentsense/thermal/runaway.py:111-147",
    "critical_scale": "opentsense/thermal/runaway.py:158-183",
}

# Pinned G4 dry v1 operators (gates/g4/record/2026-11-22_dry_v1/operators/{n16,n16v2}/receipt.json).
G4_DRY_V1_OPERATOR_PINS = {
    "n16": {
        "stack_sha256": "9dd5b6a708cfc7697f9cc127d486031d744fecf1d2dec4bed1c89c58035ab291",
        "R_sha256": "e96fa5bc3c1e1e92f1966894ed6d3474c19a176fdba9d75b378608cd6886ab13",
    },
    "n16v2": {
        "stack_sha256": "f5621bd0d4fd9768d6dc359e48f7b7fcd568045d561ab8e8c543acf977244082",
        "R_sha256": "6eca54158eece06e08e9e2a7c2587e40d57cb7b0b33efda48962f763ca758d11",
    },
}

# PACT n16 measured cost from gates/g2/record/2026-11-22_dry_v3/results/comparison.json.
V3_PACT_PRIOR = {
    "source": "gates/g2/record/2026-11-22_dry_v3/results/comparison.json (n16/nominal/pact)",
    "nodes": 76032,
    "peak_bytes": 878411776,
    "wall_s": 19.92,
}

# G4 dry v1 margin-stage prior (mtime delta n16v2 receipt -> margin.json: 21.53 s on host; RAM prior conservative 0.5 GiB).
V1_MARGIN_PRIOR = {
    "source": "gates/g4/record/2026-11-22_dry_v1 (21.53 s for 1 unit x 2 meshes x 2 ambients; host RAM unmeasured, 0.5 GiB prior)",
    "wall_s_per_unit": 21.53,
    "assumed_peak_bytes": int(0.5 * 1024**3),
}


def digest_file(path):
    h = hashlib.sha256()
    with Path(path).open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def verify_file(path, expected):
    got = digest_file(path)
    if got != expected:
        raise ValueError(f"{path}: SHA-256 mismatch: got {got}, expected {expected}")
    return got


def atomic_bytes(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".partial")
    with tmp.open("wb") as fh:
        fh.write(data)
        fh.flush()
        os.fsync(fh.fileno())
    os.replace(tmp, path)


def write_json_atomic(path, obj):
    atomic_bytes(path, (json.dumps(obj, indent=2, allow_nan=False) + "\n").encode("utf-8"))


def write_npz_atomic(path, **arrays):
    import io

    buf = io.BytesIO()
    np.savez_compressed(buf, **arrays)
    atomic_bytes(path, buf.getvalue())


def cgroup_peak_bytes():
    """Private per-container cgroup v2 memory.peak (never host /proc/meminfo)."""
    loc = Path("/proc/self/cgroup").read_text(encoding="utf-8").strip()
    if loc != "0::/":
        raise ValueError("peak RAM requires a private cgroup v2 namespace")
    return int(Path("/sys/fs/cgroup/memory.peak").read_text(encoding="utf-8").strip())


def project_operator_cost(
    stack,
    *,
    mem_cap_bytes=CONTAINER_MEM_CAP_BYTES,
    ram_multiplier=L88_RAM_MULTIPLIER,
    prior=V3_PACT_PRIOR,
):
    """A10/L88: project PACT operator peak RAM at 1.5x the node-linear v3 estimate."""
    if mem_cap_bytes <= 0 or ram_multiplier <= 0:
        raise ValueError("mem_cap_bytes and ram_multiplier must be positive")
    planes = sum(1 for _ in stack.sublayers())
    solver_nodes = math.prod(stack.grid) * (planes + 1)  # PACT adds 1 NoPackage film
    scale = solver_nodes / prior["nodes"]
    node_linear_bytes = round(prior["peak_bytes"] * scale)
    projected_bytes = round(node_linear_bytes * ram_multiplier)
    projected_wall_s = float(prior["wall_s"] * scale)
    return {
        "basis": prior["source"],
        "solver_grid_nodes": solver_nodes,
        "v3_reference_nodes": prior["nodes"],
        "node_scale": scale,
        "ram_multiplier": float(ram_multiplier),
        "node_linear_peak_bytes": node_linear_bytes,
        "projected_peak_bytes": projected_bytes,
        "projected_peak_gib": projected_bytes / (1024**3),
        "cap_bytes": int(mem_cap_bytes),
        "cap_gib": mem_cap_bytes / (1024**3),
        "projected_wall_s": projected_wall_s,
        "exceeds_cap": projected_bytes > mem_cap_bytes,
    }


def _die_masks(stack):
    n = stack.grid[0] // 3
    ny, nx = stack.grid[1], stack.grid[0]
    mask = np.zeros((ny, nx), dtype=bool)
    mask[n : 2 * n, n : 2 * n] = True
    return {die: mask.copy() for die in DIES}, n


def _build_pact_operator(stack, workdir):
    observe, n = _die_masks(stack)
    ny, nx = stack.grid[1], stack.grid[0]
    basis = []
    for die in DIES:
        for r in range(n, 2 * n):
            for c in range(n, 2 * n):
                pat = {d.name: np.zeros((ny, nx), dtype=float) for d in stack.dies}
                pat[die][r, c] = 1.0
                basis.append(pat)
    # response.build returns (n_basis, n_observed); transpose so R[i, j] = dT_i / dP_j.
    r_raw = response.build(stack, basis, str(workdir), observe=observe, dtype=np.float64)
    return np.asarray(r_raw.T, dtype=np.float64)


def build_operator(
    bundle_dir,
    mesh_case,
    out_dir,
    *,
    expected_stack_sha=None,
    timeout=900.0,
    build_fn=None,
    memory_peak=cgroup_peak_bytes,
    image=None,
    mem_cap_bytes=CONTAINER_MEM_CAP_BYTES,
):
    """Stage `operator`: authenticate G2 stack YAML, check L88 RAM budget, build R via PACT."""
    if mesh_case not in MESH_CASES:
        raise ValueError(f"unsupported mesh_case {mesh_case!r}; expected one of {MESH_CASES}")
    bundle_dir, out_dir = Path(bundle_dir), Path(out_dir)
    stack_path = bundle_dir / mesh_case / "stack.yaml"
    exp_sha = G2_DRY_V3_PINS[mesh_case]["stack_sha256"] if expected_stack_sha is None else expected_stack_sha
    stack_sha = verify_file(stack_path, exp_sha)
    stack = model.load(stack_path)

    receipt_path = out_dir / "receipt.json"
    r_path = out_dir / "R.npz"
    img = os.environ.get("OPENTSENSE_IMAGE") if image is None else image

    # A17: resume only if previous receipt is ok and matches pinned stack, image, and R.npz bytes.
    if receipt_path.is_file():
        prev = json.loads(receipt_path.read_bytes())
        if (
            prev.get("ok") is True
            and prev.get("image") == IMAGE
            and prev.get("mesh_case") == mesh_case
            and prev.get("stack_sha256") == stack_sha
            and r_path.is_file()
            and digest_file(r_path) == prev.get("R_sha256")
        ):
            print(f"RESUME operator/{mesh_case}: verified existing R.npz matches pinned stack", flush=True)
            return True

    proj = project_operator_cost(stack, mem_cap_bytes=mem_cap_bytes)
    print(
        f"EXPECTED_COST operator/{mesh_case}: solver_nodes={proj['solver_grid_nodes']} "
        f"projected_peak_GiB={proj['projected_peak_gib']:.2f} (1.5x node-linear) "
        f"cap_GiB={proj['cap_gib']:.2f} projected_wall_s={proj['projected_wall_s']:.1f}",
        flush=True,
    )
    out_dir.mkdir(parents=True, exist_ok=True)
    record = {
        "stage": "operator",
        "mesh_case": mesh_case,
        "status": "failed",
        "ok": False,
        "image": img,
        "stack_sha256": stack_sha,
        "common_grid": list(stack.grid),
        "thermal_planes": sum(1 for _ in stack.sublayers()),
        "cost_projection": proj,
    }
    start = time.monotonic()
    try:
        if img != IMAGE:
            raise ValueError(f"unpinned image {img!r}; expected {IMAGE!r}")
        if not (math.isfinite(timeout) and timeout > 0):
            raise ValueError("timeout must be positive")
        memory_peak()
        if proj["exceeds_cap"]:
            record["status"] = "refused-by-budget"
            record["refused_by_budget"] = True
            record["refusal_reason"] = (
                f"projected peak {proj['projected_peak_gib']:.2f} GiB exceeds cap {proj['cap_gib']:.2f} GiB"
            )
        else:
            builder = _build_pact_operator if build_fn is None else build_fn
            r_mat = np.asarray(builder(stack, out_dir / "work"), dtype=np.float64)
            n = stack.grid[0] // 3
            n_total = 2 * n * n
            if r_mat.shape != (n_total, n_total) or not np.isfinite(r_mat).all():
                raise ValueError(f"operator R shape {r_mat.shape} differs from ({n_total}, {n_total}) or is nonfinite")
            r_min = float(r_mat.min())
            r_max = float(r_mat.max())
            sym_abs = float(np.abs(r_mat - r_mat.T).max())
            pos_ok = bool(r_min >= -1e-12 * max(abs(r_min), abs(r_max)))
            runaway.operator(r_mat)  # enforce runaway's positivity guard immediately
            write_npz_atomic(r_path, R=r_mat, dies=np.array(DIES), die_n=np.array(n), ambient_K=np.array(stack.ambient_K))
            record.update(
                R_shape=list(r_mat.shape),
                R_min_K_per_W=r_min,
                R_max_K_per_W=r_max,
                symmetry_max_abs_K_per_W=sym_abs,
                symmetry_rel=sym_abs / max(abs(r_max), 1e-30),
                positivity_ok=pos_ok,
                R_sha256=digest_file(r_path),
                status="ok",
                ok=True,
            )
    except Exception as exc:  # noqa: BLE001 - retain failed-unit cost receipt (L86)
        record["error"] = f"{type(exc).__name__}: {exc}"
    finally:
        record["wall_s"] = time.monotonic() - start
        try:
            record["peak_container_bytes"] = memory_peak()
        except (OSError, ValueError) as exc:
            record["peak_container_bytes"] = None
            record["memory_error"] = str(exc)
            record["ok"] = False
            if record["status"] == "ok":
                record["status"] = "failed"
        record["scratch_bytes"] = sum(p.stat().st_size for p in out_dir.rglob("*") if p.is_file())
        write_json_atomic(receipt_path, record)
    return record["ok"]


def run_controls(out_dir, *, rtol=1e-4):
    """Stage `control`: verify runaway.critical_scale against exact closed-form analytic margins.

    Closed-form derivations (exponential leakage L(T) = c * exp(a * (T - 273.15)), exact on any
    log-linear table because ln L is linear in T):
    1. 1-tile control (resistance r, dynamic power P_dyn):
       T_c = T_amb + r * P_dyn + 1/a, s*_exact = exp(-a * (T_c - 273.15)) / (r * a * c)
       (implemented in runaway.critical_scale_1tile).
    2. Uncoupled asymmetric two-tier control: R = diag(r_0, r_1), P_dyn = [P_0, P_1], c = [c_0, c_1].
       The two tiers decouple exactly, so:
         s*_bottom = critical_scale_1tile(r_0, P_0, c_0, a, T_amb) / c_0,
         s*_upper  = critical_scale_1tile(r_1, P_1, c_1, a, T_amb) / c_1,
         s*_stack  = min(s*_bottom, s*_upper).
    3. Coupled symmetric two-tier control: R = [[r_s, r_c], [r_c, r_s]] with r_s > r_c > 0,
       equal P_dyn and equal c on both tiers. By symmetry T_0 = T_1 = T at the whole-stack fold,
       so T = T_amb + (r_s + r_c) * (P_dyn + s * L(T)), which reduces identically to a 1-tile
       problem with effective resistance r_eff = r_s + r_c:
         s*_stack = critical_scale_1tile(r_s + r_c, P_dyn, c, a, T_amb) / c.
       For per-tier scaling (one tier scaled by s, the other held at 1x), symmetry gives
       s*_bottom == s*_upper > s*_stack (strictly greater because the unscaled tier injects
       strictly less leakage heat than under uniform scaling).
    """
    out_dir = Path(out_dir)
    temps = np.asarray(TEMPS_C, dtype=float)
    a = 0.04  # K^-1
    t_amb = 300.0
    curve = np.exp(a * temps)

    # 1. 1-tile control.
    r1, p1, c1 = 50.0, 0.2, 1e-4
    s1_exact = float(runaway.critical_scale_1tile(r1, p1, c1, a, t_amb) / c1)
    lo1, hi1, n1 = runaway.critical_scale(
        np.array([[r1]]),
        np.array([p1]),
        lambda s: et.LeakModel(temps, (c1 * curve)[None, :], np.array([0]), 1, s),
        t_amb,
        lo=1e-2,
        hi=1e4,
        rtol=rtol,
    )
    ok1 = bool(lo1 <= s1_exact <= hi1 and (hi1 / lo1 - 1.0) <= rtol + 1e-12)

    # 2. Uncoupled asymmetric two-tier control.
    r_unc = np.diag([60.0, 40.0])
    p_unc = np.array([0.2, 0.15])
    c_unc = np.array([1e-4, 1.2e-4])
    leak_unc = c_unc[:, None] * curve[None, :]
    sb_exact = float(runaway.critical_scale_1tile(60.0, 0.2, 1e-4, a, t_amb) / 1e-4)
    su_exact = float(runaway.critical_scale_1tile(40.0, 0.15, 1.2e-4, a, t_amb) / 1.2e-4)
    ss_exact = min(sb_exact, su_exact)
    unc_res = two_tier_margins(
        r_unc, p_unc, leak_unc, np.array([0, 1]), np.array([True, False]), np.array([False, True]),
        temps, t_amb, lo=1e-2, hi=1e4, rtol=rtol,
    )
    ok_unc = bool(
        unc_res["bottom"]["s_lo"] <= sb_exact <= unc_res["bottom"]["s_hi"]
        and unc_res["upper"]["s_lo"] <= su_exact <= unc_res["upper"]["s_hi"]
        and unc_res["stack"]["s_lo"] <= ss_exact <= unc_res["stack"]["s_hi"]
    )

    # 3. Coupled symmetric two-tier control.
    r_s, r_c, p_sym, c_sym = 40.0, 20.0, 0.2, 1e-4
    r_cpl = np.array([[r_s, r_c], [r_c, r_s]])
    p_cpl = np.array([p_sym, p_sym])
    leak_cpl = np.full((2, len(temps)), c_sym) * curve[None, :]
    sc_exact = float(runaway.critical_scale_1tile(r_s + r_c, p_sym, c_sym, a, t_amb) / c_sym)
    cpl_res = two_tier_margins(
        r_cpl, p_cpl, leak_cpl, np.array([0, 1]), np.array([True, False]), np.array([False, True]),
        temps, t_amb, lo=1e-2, hi=1e4, rtol=rtol,
    )
    ok_cpl = bool(
        cpl_res["stack"]["s_lo"] <= sc_exact <= cpl_res["stack"]["s_hi"]
        and abs(cpl_res["bottom"]["s_star"] - cpl_res["upper"]["s_star"]) <= rtol * cpl_res["bottom"]["s_star"]
        and cpl_res["bottom"]["s_lo"] > cpl_res["stack"]["s_hi"]
    )

    report = {
        "status": "REPORTED_ONLY",
        "bars": None,
        "rtol": rtol,
        "all_controls_pass": bool(ok1 and ok_unc and ok_cpl),
        "one_tile": {"exact_s_star": s1_exact, "s_lo": float(lo1), "s_hi": float(hi1), "probes": int(n1), "pass": ok1},
        "uncoupled_two_tier": {
            "exact": {"stack": ss_exact, "bottom": sb_exact, "upper": su_exact},
            "measured": unc_res,
            "pass": ok_unc,
        },
        "coupled_symmetric_two_tier": {
            "exact_stack_s_star": sc_exact,
            "measured": cpl_res,
            "pass": ok_cpl,
        },
    }
    write_json_atomic(out_dir / "control.json", report)
    if not report["all_controls_pass"]:
        raise RuntimeError("analytic runaway control failed")
    return report


def load_g92e_rvt_curve(g92e_result_path, *, expected_sha=G92E_ASAP7_RESULT_SHA):
    """Load and authenticate G92e's TT 0.7 V ASAP7 RVT 5-point leakage curve and nominal share."""
    sha = verify_file(g92e_result_path, expected_sha)
    rec = json.loads(Path(g92e_result_path).read_bytes())
    leak_by_t = rec["b"]["windows"]["k0"]["design_leak_W"]
    vals = np.array([float(leak_by_t[str(int(t))]) for t in TEMPS_C], dtype=float)
    if not (np.all(np.isfinite(vals) & (vals > 0)) and np.all(np.diff(vals) > 0)):
        raise ValueError("G92e leakage curve must be finite, positive, and strictly increasing")
    rel_curve = vals / vals[0]
    leak_share = float(rec["c"]["cases"]["k0_nominal"]["leak_share"])
    if not (0.0 < leak_share < 1.0):
        raise ValueError(f"invalid G92e leak_share {leak_share!r}")
    return rel_curve, leak_share, sha


def _certified_bracket(r_op, dyn, make_leak, t_amb, *, lo, hi, rtol, max_it=400, t_cap=1000.0):
    """Bisect with runaway.critical_scale (runaway.py:158-183) and audit endpoints with runaway.classify (G95 pattern)."""
    s_lo, s_hi, n_probes = runaway.critical_scale(
        r_op, dyn, make_leak, t_amb, lo=lo, hi=hi, rtol=rtol, max_it=max_it, T_cap=t_cap
    )
    # As in gates/g95/sweep.py:107, classify s_lo and s_hi via the same runaway.classify API (runaway.py:111-147).
    lk_lo = make_leak(s_lo)
    o_lo = runaway.classify(r_op, dyn, lk_lo, t_amb, max_it=max_it, T_cap=t_cap)
    o_hi = runaway.classify(r_op, dyn, make_leak(s_hi), t_amb, max_it=max_it, T_cap=t_cap)
    lo_upper_cert = bool(
        o_lo.status == "converged" and runaway.upper_solution(r_op, dyn, lk_lo, t_amb, o_lo.T, t_cap)
    )
    # runaway.classify returns "runaway" solely via by_fixed_point -> lowest_fixed_point hitting Tn > T_cap
    # (runaway.py:99-100, 117-124), which sets picard_it > 0 as the Tarski monotone runaway certificate.
    hi_tarski_cert = bool(o_hi.status == "runaway" and o_hi.picard_it > 0)
    # critical_scale raises RuntimeError on any not_converged bisection probe (runaway.py:170-171).
    not_conv = int(o_lo.status == "not_converged") + int(o_hi.status == "not_converged")
    return {
        "s_lo": float(s_lo),
        "s_hi": float(s_hi),
        "s_star": float(math.sqrt(s_lo * s_hi)),
        "probes": int(n_probes),
        "bracket_rel_width": float(s_hi / s_lo - 1.0),
        "rho_at_s_lo": float(o_lo.rho),
        "s_lo_status": o_lo.status,
        "s_hi_status": o_hi.status,
        "s_lo_upper_solution_certified": lo_upper_cert,
        "s_hi_tarski_runaway_certified": hi_tarski_cert,
        "not_converged_probes": not_conv,
    }


def two_tier_margins(
    r_mat,
    dyn,
    leak_w,
    tile,
    bottom_mask,
    upper_mask,
    temps_c,
    t_amb,
    *,
    lo=1e-2,
    hi=1e6,
    rtol=1e-4,
    t_cap=1000.0,
):
    """Compute nominal fixed point (with Picard B2 check & certificates) plus certified stack/bottom/upper s*."""
    r_op = runaway.operator(r_mat)
    n_tiles = len(dyn)
    leak_nom = et.LeakModel(temps_c, leak_w, tile, n_tiles, 1.0)
    nominal = runaway.classify(r_op, dyn, leak_nom, t_amb, max_it=400, T_cap=t_cap)
    half = n_tiles // 2

    pic_status, pic_iters, pic_diff_k = None, int(nominal.picard_it), None
    nom_upper_cert, nom_tarski_cert = False, False
    if nominal.status == "converged":
        # B2: compare Newton fixed point against monotone Picard (runaway.lowest_fixed_point, runaway.py:80-108).
        pic_status, pic_t, pic_iters = runaway.lowest_fixed_point(
            r_op, dyn, leak_nom, t_amb, tol=1e-9, max_it=100_000, T_cap=t_cap
        )
        if pic_status == "converged":
            pic_diff_k = float(np.abs(pic_t - nominal.T).max())
        nom_upper_cert = bool(runaway.upper_solution(r_op, dyn, leak_nom, t_amb, nominal.T, t_cap))
    elif nominal.status == "runaway":
        nom_tarski_cert = bool(nominal.picard_it > 0)

    def make_scaled(mask):
        def _mk(s):
            factors = np.where(mask, float(s), 1.0)[:, None]
            return et.LeakModel(temps_c, leak_w * factors, tile, n_tiles, 1.0)
        return _mk

    all_mask = np.ones(len(leak_w), dtype=bool)
    stack_b = _certified_bracket(r_op, dyn, make_scaled(all_mask), t_amb, lo=lo, hi=hi, rtol=rtol, t_cap=t_cap)
    bot_b = _certified_bracket(r_op, dyn, make_scaled(bottom_mask), t_amb, lo=lo, hi=hi, rtol=rtol, t_cap=t_cap)
    up_b = _certified_bracket(r_op, dyn, make_scaled(upper_mask), t_amb, lo=lo, hi=hi, rtol=rtol, t_cap=t_cap)

    nom_summary = {
        "status": nominal.status,
        "rho": float(nominal.rho),
        "iterations": int(nominal.iterations),
        "picard_it": int(nominal.picard_it),
        "monotone": bool(nominal.monotone),
        "bottom_peak_K": float(nominal.T[:half].max()) if half > 0 else float(nominal.T.max()),
        "upper_peak_K": float(nominal.T[half:].max()) if half > 0 else float(nominal.T.max()),
        "bottom_mean_K": float(nominal.T[:half].mean()) if half > 0 else float(nominal.T.mean()),
        "upper_mean_K": float(nominal.T[half:].mean()) if half > 0 else float(nominal.T.mean()),
        "picard_status": pic_status,
        "picard_iterations": int(pic_iters),
        "newton_picard_max_abs_K": pic_diff_k,
        "upper_solution_certified": nom_upper_cert,
        "tarski_runaway_certified": nom_tarski_cert,
    }
    brackets = (stack_b, bot_b, up_b)
    all_conv_cert = (nominal.status != "converged" or nom_upper_cert) and all(
        b["s_lo_upper_solution_certified"] for b in brackets
    )
    all_runaway_cert = (nominal.status != "runaway" or nom_tarski_cert) and all(
        b["s_hi_tarski_runaway_certified"] for b in brackets
    )
    total_not_conv = int(nominal.status == "not_converged") + sum(b["not_converged_probes"] for b in brackets)
    return {
        "T_amb_K": float(t_amb),
        "nominal": nom_summary,
        "stack": stack_b,
        "bottom": bot_b,
        "upper": up_b,
        "certificates": {
            "all_converged_have_upper_solution": bool(all_conv_cert),
            "all_runaway_have_tarski": bool(all_runaway_cert),
            "not_converged_probes": int(total_not_conv),
            "api_citations": RUNAWAY_API_CITATIONS,
        },
    }


def coarsen_power_map(fine_map, n_coarse=16):
    """A3: exact 2x2 block-sum coarsening from 32x32 padded die power map to n_coarse x n_coarse."""
    arr = np.asarray(fine_map, dtype=np.float64)
    if (
        arr.ndim != 2
        or arr.shape[0] != arr.shape[1]
        or arr.shape[0] < n_coarse
        or arr.shape[0] % n_coarse != 0
        or not np.isfinite(arr).all()
        or np.any(arr < 0)
    ):
        raise ValueError(f"invalid power map shape {arr.shape} or nonfinite/negative values for n_coarse={n_coarse}")
    factor = arr.shape[0] // n_coarse
    coarse = arr.reshape(n_coarse, factor, n_coarse, factor).sum(axis=(1, 3))
    fine_sum = float(arr.sum())
    coarse_sum = float(coarse.sum())
    rel_err = abs(coarse_sum - fine_sum) / fine_sum if fine_sum > 0 else abs(coarse_sum)
    if rel_err > 1e-12:
        raise ValueError(f"power map coarsening conservation failed: rel_err={rel_err:.3e} > 1e-12")
    return coarse, rel_err


def project_g3_margin_cost(
    *,
    mem_cap_bytes=CONTAINER_MEM_CAP_BYTES,
    ram_multiplier=L88_RAM_MULTIPLIER,
    prior=V1_MARGIN_PRIOR,
):
    """A10/L88: project G3 margin unit wall time and peak RAM at 1.5x v1 margin prior."""
    proj_wall = float(prior["wall_s_per_unit"] * ram_multiplier)
    proj_bytes = round(prior["assumed_peak_bytes"] * ram_multiplier)
    return {
        "basis": prior["source"],
        "ram_multiplier": float(ram_multiplier),
        "projected_wall_s": proj_wall,
        "projected_peak_bytes": proj_bytes,
        "projected_peak_gib": proj_bytes / (1024**3),
        "cap_bytes": int(mem_cap_bytes),
        "cap_gib": mem_cap_bytes / (1024**3),
        "exceeds_cap": proj_bytes > mem_cap_bytes,
    }


def load_verified_operator(operators_dir, mesh_case, *, expected_stack_sha=None, expected_r_sha=None):
    """L85: load and authenticate a prebuilt operator R.npz and receipt.json."""
    op_dir = Path(operators_dir) / mesh_case
    op_rec = json.loads((op_dir / "receipt.json").read_bytes())
    if (
        op_rec.get("ok") is not True
        or op_rec.get("mesh_case") != mesh_case
        or op_rec.get("positivity_ok") is not True
    ):
        raise ValueError(f"operator/{mesh_case}: missing, failed, or non-positive receipt")
    if expected_stack_sha is not None and op_rec.get("stack_sha256") != expected_stack_sha:
        raise ValueError(
            f"operator/{mesh_case}: stack_sha256 mismatch: got {op_rec.get('stack_sha256')}, expected {expected_stack_sha}"
        )
    if expected_r_sha is not None and op_rec.get("R_sha256") != expected_r_sha:
        raise ValueError(
            f"operator/{mesh_case}: R_sha256 mismatch: got {op_rec.get('R_sha256')}, expected {expected_r_sha}"
        )
    verify_file(op_dir / "R.npz", op_rec["R_sha256"])
    with np.load(op_dir / "R.npz", allow_pickle=False) as r_data:
        r_mat = np.asarray(r_data["R"], dtype=np.float64)
        die_n = int(r_data["die_n"])
        dies = tuple(str(d) for d in r_data["dies"])
    if dies != DIES or r_mat.shape != (2 * die_n * die_n, 2 * die_n * die_n):
        raise ValueError(f"operator/{mesh_case}: unexpected R shape {r_mat.shape} or dies {dies}")
    return r_mat, die_n, op_rec


def compute_mesh_margins(r_mat, dyn, leak_anchor, rel_curve, *, ambients=AMBIENTS_K, temps_c=TEMPS_C, rtol=1e-4):
    """Pure margin core: takes per-mesh bottom-then-upper dyn and leak_anchor arrays, no mode flag."""
    dyn = np.asarray(dyn, dtype=np.float64)
    leak_anchor = np.asarray(leak_anchor, dtype=np.float64)
    rel_curve = np.asarray(rel_curve, dtype=np.float64)
    temps_arr = np.asarray(temps_c, dtype=np.float64)
    n_tiles = len(dyn)
    if (
        dyn.ndim != 1
        or leak_anchor.shape != dyn.shape
        or n_tiles == 0
        or n_tiles % 2 != 0
        or r_mat.shape != (n_tiles, n_tiles)
        or not (np.isfinite(dyn).all() and np.isfinite(leak_anchor).all())
        or np.any(dyn < 0)
        or np.any(leak_anchor < 0)
    ):
        raise ValueError("invalid dyn, leak_anchor, or R shapes/values for compute_mesh_margins")
    leak_w = leak_anchor[:, None] * rel_curve[None, :]
    tile = np.arange(n_tiles)
    bot_mask = tile < (n_tiles // 2)
    up_mask = ~bot_mask
    return {
        amb_name: two_tier_margins(r_mat, dyn, leak_w, tile, bot_mask, up_mask, temps_arr, t_amb, rtol=rtol)
        for amb_name, t_amb in ambients.items()
    }


def load_g2_placeholder_power(bundle_dir, mesh_case, leak_share, *, expected_stack_sha=None, expected_power_sha=None):
    """Loader (a): G2 dry v3 area-weighted placeholder power.npz split by G92e leak_share."""
    bundle_dir = Path(bundle_dir)
    stack_path = bundle_dir / mesh_case / "stack.yaml"
    power_path = bundle_dir / mesh_case / "power.npz"
    stack_sha = verify_file(stack_path, expected_stack_sha) if expected_stack_sha else digest_file(stack_path)
    power_sha = verify_file(power_path, expected_power_sha) if expected_power_sha else digest_file(power_path)
    stack = model.load(stack_path)
    n = stack.grid[0] // 3
    with np.load(power_path, allow_pickle=False) as p_data:
        p_bot = np.asarray(p_data["bottom"][n : 2 * n, n : 2 * n], dtype=np.float64).ravel()
        p_up = np.asarray(p_data["upper"][n : 2 * n, n : 2 * n], dtype=np.float64).ravel()
    p_total = np.concatenate([p_bot, p_up])
    dyn = (1.0 - leak_share) * p_total
    leak_anchor = leak_share * p_total
    return dyn, leak_anchor, {"stack_sha256": stack_sha, "power_sha256": power_sha}


def load_g3_unit_power(g3_record_dir, unit_id, n_coarse=16, *, expected_manifest_sha=G3_POWER_V2_MANIFEST_SHA):
    """Loader (b): authenticate G3 power manifest, unit receipt, and maps_32x32.npz; coarsen 32->16."""
    g3_dir = Path(g3_record_dir)
    manifest_sha = verify_file(g3_dir / "power_manifest.json", expected_manifest_sha)
    unit_dir = g3_dir / "results" / unit_id
    rec_path = unit_dir / "receipt.json"
    if not rec_path.is_file():
        raise ValueError(f"G3 unit {unit_id!r}: missing receipt.json")
    rec = json.loads(rec_path.read_bytes())
    if rec.get("ok") is not True or rec.get("status") != "ok" or rec.get("unit_id") != unit_id:
        raise ValueError(f"G3 unit {unit_id!r}: failed or mismatched receipt (ok={rec.get('ok')}, unit_id={rec.get('unit_id')!r})")
    # The receipt must come from the run the pinned manifest describes (same image, Liberties and VCD).
    manifest = json.loads((g3_dir / "power_manifest.json").read_bytes())
    expected_vcd = None if unit_id == "default" else manifest["vcd_units"][unit_id]["vcd_sha256"]
    if (
        rec.get("image") != manifest["orfs_image"]
        or rec.get("liberty_sha256") != manifest["liberty_sha256"]
        or rec.get("vcd_sha256") != expected_vcd
    ):
        raise ValueError(f"G3 unit {unit_id!r}: receipt does not match the pinned power manifest")
    maps_path = unit_dir / "maps_32x32.npz"
    maps_sha = verify_file(maps_path, rec["maps_sha256"])

    coarsened = {tier: {} for tier in DIES}
    rel_errs = {tier: {} for tier in DIES}
    with np.load(maps_path, allow_pickle=False) as data:
        for tier in DIES:
            for cat in G3_POWER_CATEGORIES:
                key = f"{tier}_{cat}_W"
                if key not in data.files:
                    raise ValueError(f"G3 unit {unit_id!r}: maps_32x32.npz missing key {key!r}")
                coarse, rel_err = coarsen_power_map(data[key], n_coarse=n_coarse)
                coarsened[tier][cat] = coarse
                rel_errs[tier][cat] = rel_err

    dyn = np.concatenate([
        (coarsened["bottom"]["internal"] + coarsened["bottom"]["switching"]).ravel(),
        (coarsened["upper"]["internal"] + coarsened["upper"]["switching"]).ravel(),
    ])
    leak_anchor = np.concatenate([
        coarsened["bottom"]["leakage"].ravel(),
        coarsened["upper"]["leakage"].ravel(),
    ])
    meta = {
        "power_manifest_sha256": manifest_sha,
        "unit_id": unit_id,
        "maps_sha256": maps_sha,
        "coarsening_rel_err": rel_errs,
        "tier_totals_W": rec.get("tier_totals_W", {}),
    }
    return dyn, leak_anchor, meta


def _mesh_shift_summary(m16_amb, mv2_amb, ambients, *, placeholder_tag=None):
    shifts_by_amb = {}
    for amb_name in ambients:
        m16 = m16_amb[amb_name]
        mv2 = mv2_amb[amb_name]
        entry = {}
        if placeholder_tag is not None:
            entry["placeholder"] = placeholder_tag
        for scope in ("stack", "bottom", "upper"):
            s16 = m16[scope]["s_star"]
            sv2 = mv2[scope]["s_star"]
            entry[scope] = {
                "n16_s_star": s16,
                "n16v2_s_star": sv2,
                "signed_diff": sv2 - s16,
                "relative_diff": (sv2 - s16) / s16,
            }
        entry["bottom_peak_shift_K"] = mv2["nominal"]["bottom_peak_K"] - m16["nominal"]["bottom_peak_K"]
        entry["upper_peak_shift_K"] = mv2["nominal"]["upper_peak_K"] - m16["nominal"]["upper_peak_K"]
        shifts_by_amb[amb_name] = entry
    return shifts_by_amb


def run_margin(
    bundle_dir,
    operators_dir,
    g92e_result_path,
    out_dir,
    *,
    meshes=MESH_CASES,
    pins=G2_DRY_V3_PINS,
    g92e_sha=G92E_ASAP7_RESULT_SHA,
    ambients=AMBIENTS_K,
    rtol=1e-4,
):
    """Stage `margin` (G2 placeholder path, v1 behaviour preserved via load_g2_placeholder_power + compute_mesh_margins)."""
    bundle_dir, operators_dir, out_dir = Path(bundle_dir), Path(operators_dir), Path(out_dir)
    rel_curve, leak_share, verified_g92e_sha = load_g92e_rvt_curve(g92e_result_path, expected_sha=g92e_sha)
    by_mesh = {}

    for mesh_case in meshes:
        dyn, leak_anchor, pmeta = load_g2_placeholder_power(
            bundle_dir,
            mesh_case,
            leak_share,
            expected_stack_sha=pins[mesh_case]["stack_sha256"],
            expected_power_sha=pins[mesh_case]["power_sha256"],
        )
        r_mat, _, op_rec = load_verified_operator(
            operators_dir, mesh_case, expected_stack_sha=pmeta["stack_sha256"]
        )
        raw_ambs = compute_mesh_margins(r_mat, dyn, leak_anchor, rel_curve, ambients=ambients, rtol=rtol)
        amb_results = {amb_name: {"placeholder": PLACEHOLDER_TAG, **res} for amb_name, res in raw_ambs.items()}
        mesh_entry = {
            "placeholder": PLACEHOLDER_TAG,
            "power_source": f"{PLACEHOLDER_TAG}: G2 dry v3 area-weighted power.npz split by G92e k0_nominal leak_share",
            "leakage_corner": f"{PLACEHOLDER_TAG}: G92e TT 0.7 V ASAP7 RVT (owner corner decision open)",
            "mesh_case": mesh_case,
            "stack_sha256": pmeta["stack_sha256"],
            "power_sha256": pmeta["power_sha256"],
            "R_sha256": op_rec["R_sha256"],
            "ambients": amb_results,
        }
        write_json_atomic(out_dir / f"margin_{mesh_case}.json", mesh_entry)
        by_mesh[mesh_case] = mesh_entry

    mesh_shifts = (
        _mesh_shift_summary(
            by_mesh["n16"]["ambients"], by_mesh["n16v2"]["ambients"], ambients, placeholder_tag=PLACEHOLDER_TAG
        )
        if "n16" in by_mesh and "n16v2" in by_mesh
        else {}
    )
    summary = {
        "status": "REPORTED_ONLY",
        "bars": None,
        "placeholder": PLACEHOLDER_TAG,
        "placeholder_note": f"{PLACEHOLDER_TAG}: uses G2 area-weighted power and G92e TT 0.7 V RVT leakage; corner/G3 power open",
        "g92e_result_sha256": verified_g92e_sha,
        "leak_share_25C": leak_share,
        "meshes": by_mesh,
        "mesh_shift_n16_to_n16v2": mesh_shifts,
    }
    write_json_atomic(out_dir / "margin.json", summary)
    return summary


def run_g3_unit_margin(
    g3_record_dir,
    operators_dir,
    g92e_result_path,
    unit_id,
    out_dir,
    *,
    meshes=MESH_CASES,
    operator_pins=G4_DRY_V1_OPERATOR_PINS,
    g3_manifest_sha=G3_POWER_V2_MANIFEST_SHA,
    leakage_corner=G3_LEAKAGE_CORNER_NOTE,
    power_label=None,
    g92e_sha=G92E_ASAP7_RESULT_SHA,
    ambients=AMBIENTS_K,
    rtol=1e-4,
    memory_peak=cgroup_peak_bytes,
    image=None,
    mem_cap_bytes=CONTAINER_MEM_CAP_BYTES,
):
    """Stage `margin-g3-unit`: compute margins for one G3 unit across both meshes with resume and cost receipt."""
    out_dir = Path(out_dir)
    receipt_path = out_dir / "receipt.json"
    img = os.environ.get("OPENTSENSE_IMAGE") if image is None else image

    rel_curve, _, verified_g92e_sha = load_g92e_rvt_curve(g92e_result_path, expected_sha=g92e_sha)
    dyn, leak_anchor, g3_meta = load_g3_unit_power(
        g3_record_dir, unit_id, n_coarse=16, expected_manifest_sha=g3_manifest_sha
    )
    op_pins_used = {m: operator_pins[m] for m in meshes}
    leak_table_ok = bool(
        np.all(np.isfinite(rel_curve) & (rel_curve > 0))
        and np.all(np.diff(rel_curve) >= 0)
        and np.all(np.isfinite(leak_anchor) & (leak_anchor >= 0))
        and np.any(leak_anchor > 0)
    )
    src_label = power_label or "G3 OpenSTA 32x32 tier maps coarsened 2x2 to 16x16 (dyn = internal + switching)"

    # A17: resume only if existing receipt is ok and matches image, G3 maps, G92e, operator pins, and outputs.
    if receipt_path.is_file():
        prev = json.loads(receipt_path.read_bytes())
        expected_files = {f"margin_{m}.json": out_dir / f"margin_{m}.json" for m in meshes}
        if (
            prev.get("ok") is True
            and prev.get("image") == IMAGE
            and prev.get("unit_id") == unit_id
            and prev.get("maps_sha256") == g3_meta["maps_sha256"]
            and prev.get("g92e_result_sha256") == verified_g92e_sha
            and prev.get("operator_pins") == op_pins_used
            and all(p.is_file() and digest_file(p) == prev.get("outputs_sha256", {}).get(k) for k, p in expected_files.items())
        ):
            print(f"RESUME margin_g3/{unit_id}: verified existing margin outputs match pins", flush=True)
            return True

    proj = project_g3_margin_cost(mem_cap_bytes=mem_cap_bytes)
    print(
        f"EXPECTED_COST margin_g3/{unit_id}: projected_wall_s={proj['projected_wall_s']:.1f} "
        f"projected_peak_GiB={proj['projected_peak_gib']:.2f} (1.5x margin) cap_GiB={proj['cap_gib']:.2f}",
        flush=True,
    )
    out_dir.mkdir(parents=True, exist_ok=True)
    record = {
        "stage": "margin-g3-unit",
        "unit_id": unit_id,
        "status": "failed",
        "ok": False,
        "image": img,
        "power_manifest_sha256": g3_meta["power_manifest_sha256"],
        "maps_sha256": g3_meta["maps_sha256"],
        "g92e_result_sha256": verified_g92e_sha,
        "operator_pins": op_pins_used,
        "cost_projection": proj,
    }
    start = time.monotonic()
    try:
        if img != IMAGE:
            raise ValueError(f"unpinned image {img!r}; expected {IMAGE!r}")
        memory_peak()
        if proj["exceeds_cap"]:
            record["status"] = "refused-by-budget"
            record["refused_by_budget"] = True
        else:
            outputs_sha = {}
            for mesh_case in meshes:
                r_mat, die_n, op_rec = load_verified_operator(
                    operators_dir,
                    mesh_case,
                    expected_stack_sha=operator_pins[mesh_case]["stack_sha256"],
                    expected_r_sha=operator_pins[mesh_case]["R_sha256"],
                )
                if die_n != 16:
                    raise ValueError(f"operator/{mesh_case}: expected die_n=16, got {die_n}")
                r_proj = runaway.operator(r_mat)
                amb_results = compute_mesh_margins(r_mat, dyn, leak_anchor, rel_curve, ambients=ambients, rtol=rtol)
                mesh_doc = {
                    "status": "REPORTED_ONLY",
                    "bars": None,
                    "unit_id": unit_id,
                    "mesh_case": mesh_case,
                    "power_source": src_label,
                    "leakage_corner": leakage_corner,
                    "power_manifest_sha256": g3_meta["power_manifest_sha256"],
                    "maps_sha256": g3_meta["maps_sha256"],
                    "coarsening_rel_err": g3_meta["coarsening_rel_err"],
                    "stack_sha256": op_rec["stack_sha256"],
                    "R_sha256": op_rec["R_sha256"],
                    "g92e_result_sha256": verified_g92e_sha,
                    "operator_R_min_K_per_W": float(r_mat.min()),
                    "operator_R_projected_min_K_per_W": float(r_proj.min()),
                    "operator_positivity_ok": bool(op_rec["positivity_ok"] and float(r_proj.min()) >= 0.0),
                    "leakage_table_positive_nondecreasing": leak_table_ok,
                    "ambients": amb_results,
                }
                fname = f"margin_{mesh_case}.json"
                write_json_atomic(out_dir / fname, mesh_doc)
                outputs_sha[fname] = digest_file(out_dir / fname)
            record["outputs_sha256"] = outputs_sha
            record["status"] = "ok"
            record["ok"] = True
    except Exception as exc:  # noqa: BLE001 - retain failed-unit cost receipt (L86)
        record["error"] = f"{type(exc).__name__}: {exc}"
    finally:
        record["wall_s"] = time.monotonic() - start
        try:
            record["peak_container_bytes"] = memory_peak()
        except (OSError, ValueError) as exc:
            record["peak_container_bytes"] = None
            record["memory_error"] = str(exc)
            record["ok"] = False
            if record["status"] == "ok":
                record["status"] = "failed"
        record["scratch_bytes"] = sum(p.stat().st_size for p in out_dir.rglob("*") if p.is_file())
        write_json_atomic(receipt_path, record)
    return record["ok"]


def summarize_g3_margins(
    results_dir,
    *,
    units=G3_UNITS,
    meshes=MESH_CASES,
    ambients=AMBIENTS_K,
    g3_manifest_sha=G3_POWER_V2_MANIFEST_SHA,
    leakage_corner=G3_LEAKAGE_CORNER_NOTE,
    power_label=G3_POWER_SOURCES["v2-ff"][2],
    g92e_sha=G92E_ASAP7_RESULT_SHA,
    operator_pins=G4_DRY_V1_OPERATOR_PINS,
):
    """Aggregate verified per-unit G3 margin JSONs: s*, peak K, n16->n16v2 shift, and ratio vs default arm."""
    expected_pins = {m: operator_pins[m] for m in meshes}
    results_dir = Path(results_dir)
    unit_docs = {}
    receipts = {}
    for unit_id in units:
        u_dir = results_dir / unit_id
        rec = json.loads((u_dir / "receipt.json").read_bytes())
        if (
            rec.get("ok") is not True
            or rec.get("status") != "ok"
            or rec.get("image") != IMAGE
            or rec.get("unit_id") != unit_id
            or rec.get("power_manifest_sha256") != g3_manifest_sha
            or rec.get("g92e_result_sha256") != g92e_sha
            or rec.get("operator_pins") != expected_pins
        ):
            raise ValueError(f"margin_g3/{unit_id}: failed, unpinned, or mismatched receipt")
        unit_docs[unit_id] = {}
        for mesh_case in meshes:
            fname = f"margin_{mesh_case}.json"
            verify_file(u_dir / fname, rec["outputs_sha256"][fname])
            unit_docs[unit_id][mesh_case] = json.loads((u_dir / fname).read_bytes())
        receipts[unit_id] = rec

    if "default" not in unit_docs:
        raise ValueError("summarize_g3_margins requires the 'default' arm")

    by_ambient = {}
    for amb_name in ambients:
        rows = {}
        shifts = {}
        vs_default = {}
        for unit_id in units:
            rows[unit_id] = {}
            for mesh_case in meshes:
                a = unit_docs[unit_id][mesh_case]["ambients"][amb_name]
                row = {
                    "s_star_stack": a["stack"]["s_star"],
                    "s_star_bottom": a["bottom"]["s_star"],
                    "s_star_upper": a["upper"]["s_star"],
                    "bottom_peak_K": a["nominal"]["bottom_peak_K"],
                    "upper_peak_K": a["nominal"]["upper_peak_K"],
                    "rho_nominal": a["nominal"]["rho"],
                }
                # Carry B2/B3/certificate fields only when present on per-unit JSONs (keeps v2/v3 A15 identical).
                if "newton_picard_max_abs_K" in a["nominal"] and "rho_at_s_lo" in a["stack"]:
                    certs = a.get("certificates", {})
                    row.update(
                        newton_picard_max_abs_K=a["nominal"]["newton_picard_max_abs_K"],
                        rho_at_s_lo_stack=a["stack"]["rho_at_s_lo"],
                        rho_at_s_lo_bottom=a["bottom"]["rho_at_s_lo"],
                        rho_at_s_lo_upper=a["upper"]["rho_at_s_lo"],
                        not_converged_probes=certs.get("not_converged_probes"),
                        all_converged_have_upper_solution=certs.get("all_converged_have_upper_solution"),
                        all_runaway_have_tarski=certs.get("all_runaway_have_tarski"),
                    )
                rows[unit_id][mesh_case] = row
            if "n16" in meshes and "n16v2" in meshes:
                shifts[unit_id] = _mesh_shift_summary(
                    unit_docs[unit_id]["n16"]["ambients"],
                    unit_docs[unit_id]["n16v2"]["ambients"],
                    {amb_name: ambients[amb_name]},
                )[amb_name]
            vs_default[unit_id] = {}
            for mesh_case in meshes:
                u_a = unit_docs[unit_id][mesh_case]["ambients"][amb_name]
                d_a = unit_docs["default"][mesh_case]["ambients"][amb_name]
                vs_default[unit_id][mesh_case] = {
                    scope: {
                        "ratio_vs_default": u_a[scope]["s_star"] / d_a[scope]["s_star"],
                        "diff_vs_default": u_a[scope]["s_star"] - d_a[scope]["s_star"],
                    }
                    for scope in ("stack", "bottom", "upper")
                }
        by_ambient[amb_name] = {
            "T_amb_K": float(ambients[amb_name]),
            "units": rows,
            "mesh_shift_n16_to_n16v2": shifts,
            "relative_to_default": vs_default,
        }

    summary = {
        "status": "REPORTED_ONLY",
        "bars": None,
        "power_source": power_label,
        "leakage_corner": leakage_corner,
        "power_manifest_sha256": g3_manifest_sha,
        "g92e_result_sha256": g92e_sha,
        "units": list(units),
        "meshes": list(meshes),
        "ambients": by_ambient,
        "receipts": receipts,
    }
    write_json_atomic(results_dir / "margin_g3_summary.json", summary)
    return summary


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    sub = ap.add_subparsers(dest="stage", required=True)

    p_proj = sub.add_parser("project")
    p_proj.add_argument("bundle", type=Path)
    p_proj.add_argument("mesh_case", choices=MESH_CASES)

    p_proj_g3 = sub.add_parser("project-g3")
    p_proj_g3.add_argument("unit_id", choices=ALL_G3_UNITS)

    p_lu = sub.add_parser("list-units")
    p_lu.add_argument("--power-source", choices=sorted(G3_POWER_SOURCES), required=True)

    p_op = sub.add_parser("operator")
    p_op.add_argument("bundle", type=Path)
    p_op.add_argument("mesh_case", choices=MESH_CASES)
    p_op.add_argument("out_dir", type=Path)
    p_op.add_argument("--timeout", type=float, default=900.0)

    p_ctl = sub.add_parser("control")
    p_ctl.add_argument("out_dir", type=Path)

    p_m = sub.add_parser("margin")
    p_m.add_argument("bundle", type=Path)
    p_m.add_argument("operators_dir", type=Path)
    p_m.add_argument("g92e_result", type=Path)
    p_m.add_argument("out_dir", type=Path)

    p_g3u = sub.add_parser("margin-g3-unit")
    p_g3u.add_argument("g3_record", type=Path)
    p_g3u.add_argument("operators_dir", type=Path)
    p_g3u.add_argument("g92e_result", type=Path)
    p_g3u.add_argument("unit_id", choices=ALL_G3_UNITS)
    p_g3u.add_argument("out_dir", type=Path)
    p_g3u.add_argument("--power-source", choices=sorted(G3_POWER_SOURCES), required=True)

    p_g3s = sub.add_parser("summarize-g3")
    p_g3s.add_argument("results_dir", type=Path)
    p_g3s.add_argument("--power-source", choices=sorted(G3_POWER_SOURCES), required=True)

    args = ap.parse_args(argv)
    if args.stage == "project":
        st = model.load(args.bundle / args.mesh_case / "stack.yaml")
        p = project_operator_cost(st)
        print(
            f"EXPECTED_COST operator/{args.mesh_case}: solver_nodes={p['solver_grid_nodes']} "
            f"projected_peak_GiB={p['projected_peak_gib']:.2f} (1.5x node-linear) "
            f"cap_GiB={p['cap_gib']:.2f} projected_wall_s={p['projected_wall_s']:.1f} exceeds_cap={p['exceeds_cap']}"
        )
    elif args.stage == "project-g3":
        p = project_g3_margin_cost()
        print(
            f"EXPECTED_COST margin_g3/{args.unit_id}: projected_wall_s={p['projected_wall_s']:.1f} "
            f"projected_peak_GiB={p['projected_peak_gib']:.2f} (1.5x margin) cap_GiB={p['cap_gib']:.2f}"
        )
    elif args.stage == "list-units":
        for u in G3_POWER_SOURCES[args.power_source][3]:
            print(u)
    elif args.stage == "operator":
        ok = build_operator(args.bundle, args.mesh_case, args.out_dir, timeout=args.timeout)
        if ok:
            return 0
        rec = json.loads((args.out_dir / "receipt.json").read_text(encoding="utf-8"))
        return 2 if rec.get("status") == "refused-by-budget" else 1
    elif args.stage == "control":
        run_controls(args.out_dir)
    elif args.stage == "margin":
        run_margin(args.bundle, args.operators_dir, args.g92e_result, args.out_dir)
    elif args.stage == "margin-g3-unit":
        sha, note, label, row_units = G3_POWER_SOURCES[args.power_source]
        if args.unit_id not in row_units:
            ap.error(f"unit {args.unit_id!r} is not in power source {args.power_source!r}")
        ok = run_g3_unit_margin(
            args.g3_record, args.operators_dir, args.g92e_result, args.unit_id, args.out_dir,
            g3_manifest_sha=sha,
            leakage_corner=note,
            power_label=label,
        )
        return 0 if ok else 1
    else:
        sha, note, label, row_units = G3_POWER_SOURCES[args.power_source]
        summarize_g3_margins(
            args.results_dir, units=row_units, g3_manifest_sha=sha, leakage_corner=note, power_label=label
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
