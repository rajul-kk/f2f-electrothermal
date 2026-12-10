"""Compare uniform h_eff against OpenFOAM's h_eff_n16.npy in the v6 patched solvers (reuses dry/scale_screen.py).

    python -B gates/g6/coarse/compare_screen.py run OUT H_EFF_NPY    (in the v6 patched solver image)
    python -B gates/g6/coarse/compare_screen.py compare OUT          (host) -> OUT/coarse_screen.json

Loads h_eff_n16.npy (16x16, W/(m^2 K)) over the 15 mm lid top, normalises it to mean 1, sets
R_c = 1 / (mean(h) * 0.015^2) (so uniform htc equals mean(h)), tiles the factor map onto the solvers'
48x48 lid grid (3x3 subcells per 16x16 tile, preserving mean 1 and total conductance), and compares
each solver's die-window peak rise against the uniform baseline under decision 9/20's 5% VOID line.
"""

from __future__ import annotations

import dataclasses
import json
import math
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[3]
DRY_DIR = ROOT / "gates" / "g6" / "dry"
STAGE_PKG = ROOT / "gates" / "g4" / "record" / "2026-11-22_dry_v1" / "stage" / "pkg"
if str(DRY_DIR) not in sys.path:
    sys.path.insert(0, str(DRY_DIR))
if STAGE_PKG.is_dir() and str(STAGE_PKG) not in sys.path:
    sys.path.append(str(STAGE_PKG))

import scale_screen as ss  # noqa: E402

pc = ss.pc
g4 = ss.g4
LID_SIDE_M = 0.015
NEAR_THRESHOLD_LOW = 0.04
NEAR_THRESHOLD_HIGH = 0.06


def check_post_ok(post_dir: str | Path) -> dict[str, object]:
    """Refuse to run unless `post.json` exists in `post_dir` and reports `ok: true`."""
    post_path = Path(post_dir) / "post.json"
    if not post_path.is_file():
        raise ValueError(f"refusing to run: missing {post_path}")
    try:
        doc = json.loads(post_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(f"refusing to run: unreadable {post_path}: {exc}") from exc
    if not isinstance(doc, dict) or doc.get("ok") is not True:
        reasons = doc.get("reasons") if isinstance(doc, dict) else None
        raise ValueError(f"refusing to run: {post_path} has ok={doc.get('ok') if isinstance(doc, dict) else None!r}; reasons={reasons}")
    return doc


def classify_verdict(max_abs_rel: float) -> str:
    """Decision 20 verdict: 'predicted VOID' if <= 5% (stop), else 'not VOID' (> 5%, register G6)."""
    if not math.isfinite(max_abs_rel) or max_abs_rel < 0:
        raise ValueError(f"max_abs_rel must be non-negative finite, got {max_abs_rel}")
    return "predicted VOID" if max_abs_rel <= ss.VOID_LINE else "not VOID"


def load_h_eff_factor(h_eff_path: str | Path, grid_shape: tuple[int, int]) -> tuple[np.ndarray, float, float]:
    """Load h_eff_n16.npy -> (factor_grid of shape grid_shape with mean 1, h_mean, R_c_K_W).

    Refuses to load unless sibling `post.json` exists and reports `ok: true`.
    """
    p = Path(h_eff_path)
    check_post_ok(p.resolve().parent)
    h_map = np.asarray(np.load(p), dtype=np.float64)
    if h_map.ndim != 2 or not np.all(np.isfinite(h_map) & (h_map > 0)):
        raise ValueError(f"{h_eff_path}: expected a 2D array of positive finite h_eff values")
    h_mean = float(h_map.mean())
    rc = 1.0 / (h_mean * LID_SIDE_M ** 2)
    factor = h_map / h_mean

    ny, nx = grid_shape
    hy, hx = factor.shape
    if ny % hy != 0 or nx % hx != 0:
        raise ValueError(f"cannot tile h_eff shape {factor.shape} onto solver grid {grid_shape}")
    factor_grid = np.repeat(np.repeat(factor, ny // hy, axis=0), nx // hx, axis=1)
    return factor_grid, h_mean, rc


def run_main(out: str | Path, h_eff_path: str | Path) -> None:
    check_post_ok(Path(h_eff_path).resolve().parent)
    out_dir = Path(out)
    out_dir.mkdir(parents=True, exist_ok=True)
    st = ss.scaled()
    nx, ny = st.grid
    factor_grid, h_mean, rc = load_h_eff_factor(h_eff_path, (ny, nx))
    s_rc = dataclasses.replace(st, htc=ss.htc(rc, st.size_um[0]))
    cases = {"plain": (s_rc, None), "openfoam": (s_rc, factor_grid)}
    res = pc.solve(cases, ss.power(st), pc.SOLVERS, out_dir, "coarse_screen")
    np.savez(
        out_dir / "coarse_screen.npz",
        **res,
        h_eff_n16=np.asarray(np.load(h_eff_path), dtype=np.float64),
        h_mean_W_m2K=np.asarray(h_mean, dtype=np.float64),
        R_c_K_W=np.asarray(rc, dtype=np.float64),
    )


def summarise(res, t_amb: float) -> dict[str, object]:
    """Compare uniform (`plain`) vs `openfoam` die-window peak rise for every solver."""
    def rise(key: str) -> float:
        T = res[key]
        n = T.shape[1] // 3
        w = T[n:2 * n, n:2 * n]
        if not np.isfinite(w).all():
            raise ValueError(f"{key}: non-finite temperature")
        return float(w.max()) - t_amb

    solvers_doc: dict[str, dict[str, object]] = {}
    for s in pc.SOLVERS:
        peak = {c: max(rise(f"{c}/{s}/{d}") for d in g4.DIES) for c in ("plain", "openfoam")}
        if not peak["plain"] > 0:
            raise ValueError(f"{s}: uniform peak rise {peak['plain']} K is not positive")
        solvers_doc[s] = {
            "peak_rise_K": peak,
            "openfoam_rel": (peak["openfoam"] - peak["plain"]) / peak["plain"],
        }

    pairwise: dict[str, float] = {}
    for case in ("plain", "openfoam"):
        vals = [solvers_doc[s]["peak_rise_K"][case] for s in pc.SOLVERS]
        pairwise[f"{case}_spread_K"] = float(max(vals) - min(vals))

    worst = max(abs(v["openfoam_rel"]) for v in solvers_doc.values())
    verdict = classify_verdict(worst)
    near_threshold = NEAR_THRESHOLD_LOW <= worst <= NEAR_THRESHOLD_HIGH
    doc: dict[str, object] = {
        "solvers": solvers_doc,
        "pairwise": pairwise,
        "max_abs_rel": worst,
        "void_line": ss.VOID_LINE,
        "verdict": verdict,
        "predicted_void": worst <= ss.VOID_LINE,
        "near_threshold": near_threshold,
        "near_threshold_band": [NEAR_THRESHOLD_LOW, NEAR_THRESHOLD_HIGH],
    }
    if "h_mean_W_m2K" in res:
        doc["h_mean_W_m2K"] = float(res["h_mean_W_m2K"])
    if "R_c_K_W" in res:
        doc["R_c_K_W"] = float(res["R_c_K_W"])
    return doc


def compare_main(out: str | Path) -> int:
    out_dir = Path(out)
    check_post_ok(out_dir)
    t_amb = ss.scaled().ambient_K
    doc = summarise(np.load(out_dir / "coarse_screen.npz"), t_amb)
    g4.write_json_atomic(out_dir / "coarse_screen.json", doc)
    print(json.dumps(doc, indent=2))
    return 0


if __name__ == "__main__":
    if len(sys.argv) == 4 and sys.argv[1] == "run":
        run_main(sys.argv[2], sys.argv[3])
    elif len(sys.argv) == 3 and sys.argv[1] == "compare":
        raise SystemExit(compare_main(sys.argv[2]))
    else:
        print("usage: compare_screen.py run OUT H_EFF_NPY | compare OUT", file=sys.stderr)
        raise SystemExit(2)
