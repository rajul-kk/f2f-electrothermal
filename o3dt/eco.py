"""Post-route high-Vt swap selection by certified runaway margin, with an OpenROAD Tcl writer."""
from __future__ import annotations

import re
from pathlib import Path

import numpy as np
from f2fet import _g4 as g4
from f2fet import _g4b as dp
from opentsense.thermal import electrothermal as et
from opentsense.thermal import runaway

_CELL_RE = re.compile(r"cell\s*\(\s*\"?([A-Za-z0-9_]+)\"?\s*\)\s*\{")
_LEAK_RE = re.compile(r"\bcell_leakage_power\s*:\s*\"?([0-9eE.+-]+)")
_STATE_RE = re.compile(r"\bleakage_power\s*\(\s*\)\s*\{[^}]*?\bvalue\s*:\s*\"?([0-9eE.+-]+)")


def parse_liberty_leakage(text: str) -> dict[str, float]:
    """{cell: leakage in the library's unit}: its cell_leakage_power, else the mean over its leakage_power states."""
    out: dict[str, float] = {}
    matches = list(_CELL_RE.finditer(text))
    for i, m in enumerate(matches):
        body = text[m.end():matches[i + 1].start() if i + 1 < len(matches) else len(text)]
        found = _LEAK_RE.findall(body)[:1] or _STATE_RE.findall(body)
        if found:
            out[m.group(1)] = sum(map(float, found)) / len(found)
    return out


def certify_s_star(r_mat: np.ndarray, dyn: np.ndarray, an: np.ndarray, curve: np.ndarray, t_amb: float):
    """Return Tarski-certified s*, bracket [s_lo, s_hi], cert flag, and left Perron sensitivity z."""
    r_op = runaway.operator(r_mat)
    n = len(dyn)
    mk = lambda s: et.LeakModel(g4.TEMPS_C, an[:, None] * curve[None, :], np.arange(n), n, s)
    b = g4._certified_bracket(r_op, dyn, mk, t_amb, lo=1e-4, hi=1e6, rtol=1e-3, max_it=800, t_cap=dp.T_CAP)
    s_star = float(b["s_star"])
    cert = bool(dp.certified(b))
    crit = runaway.classify(r_op, dyn, mk(s_star * 0.999), t_amb, max_it=800, T_cap=dp.T_CAP)
    _, D = et.rho(r_op, mk(s_star * 0.999), crit.T)
    z = np.asarray(et.perron(r_op.T * D[None, :])[2], dtype=float)
    z = np.abs(z) / max(float(np.sum(np.abs(z))), 1e-30)
    nom = runaway.classify(r_op, dyn, mk(1.0), t_amb, max_it=800, T_cap=dp.T_CAP)
    T_nom = nom.T if nom.status == "converged" else np.full(n, t_amb)
    # Unit-amplitude leakage multiplier phi(T_crit) without re-multiplying by tile base leakage an
    mk_unit = et.LeakModel(g4.TEMPS_C, np.ones((n, 1)) * curve[None, :], np.arange(n), n, 1.0)
    phi_crit = mk_unit.tiles(crit.T)
    return {
        "s_star": s_star, "s_lo": float(b["s_lo"]), "s_hi": float(b["s_hi"]),
        "certified": cert, "z": z, "T_nom": T_nom, "phi_crit": phi_crit,
    }


def run_slack_guarded_eco(
    r_mat: np.ndarray, dyn: np.ndarray, an: np.ndarray, curve: np.ndarray,
    t_amb: float, cells: list[dict], guard_ps: float = 100.0, budget_frac: float = 0.10,
):
    """Certified s* after swapping a share of the slack-guarded cells, chosen by four ranking rules.

    cells: {inst, tile, rvt, hvt, dleak_W (25 C leakage the swap removes), slack_ps}."""
    base = certify_s_star(r_mat, dyn, an, curve, t_amb)
    eligible = [c for c in cells if c["slack_ps"] >= guard_ps]
    if not eligible:
        raise ValueError(f"no cell has slack >= {guard_ps:g} ps")
    k_sel = max(1, round(budget_frac * len(eligible)))
    z, T_nom, phi = base["z"], base["T_nom"], base["phi_crit"]
    ranks = {
        "z_rank": lambda c: z[c["tile"]] * phi[c["tile"]] * c["dleak_W"],
        "temp_rank": lambda c: T_nom[c["tile"]] * c["dleak_W"],
        "leak_rank": lambda c: c["dleak_W"],
        "slack_only": lambda c: c["slack_ps"],
    }
    picks = {name: sorted(eligible, key=lambda c: (-rank(c), c["inst"]))[:k_sel] for name, rank in ranks.items()}

    def _apply(selected: list[dict]):
        drop = np.bincount([c["tile"] for c in selected], [c["dleak_W"] for c in selected], len(an))
        res = certify_s_star(r_mat, dyn, np.maximum(an - drop, 0.0), curve, t_amb)
        return {"s_star": res["s_star"], "s_lo": res["s_lo"], "s_hi": res["s_hi"], "certified": res["certified"],
                "swaps": len(selected), "min_slack_ps": min(c["slack_ps"] for c in selected),
                "gain_vs_base_pct": 100.0 * (res["s_star"] / base["s_star"] - 1.0)}

    arms = {name: _apply(sel) for name, sel in {**picks, "all_eligible": eligible}.items()}
    return {
        "base_s_star": base["s_star"], "base_certified": base["certified"],
        "eligible_cells": len(eligible), "total_cells": len(cells), "arms": arms,
        "z_spread": float(z.max() / z.min()),
        "gain_z_vs_pct": {k: 100.0 * (arms["z_rank"]["s_star"] / arms[k]["s_star"] - 1.0)
                          for k in ("temp_rank", "leak_rank", "slack_only")},
        "selected_z_cells": picks["z_rank"],
    }


def emit_openroad_eco_tcl(selected_cells: list[dict], out_path: Path | str) -> str:
    """Write the OpenROAD replace_cell script for the selected swaps, ending in a timing and power report."""
    lines = [f"# high-Vt swap, {len(selected_cells)} cells ranked by margin sensitivity x leakage saved"]
    lines += [f"replace_cell [get_cells {{{c['inst']}}}] {c['hvt']} ;# tile={c['tile']} slack={c['slack_ps']:.2f}ps"
              for c in selected_cells]
    lines += ["estimate_parasitics -placement", "report_checks -path_delay max", "report_power", ""]
    txt = "\n".join(lines)
    p = Path(out_path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(txt, encoding="utf-8", newline="\n")
    return txt
