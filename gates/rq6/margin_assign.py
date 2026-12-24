"""rq6-margin-assign: per-cell margin gains for lp_cut's margin term, and the certified s* of the partitions it writes.

prep: from tpu's per-instance power (power.py on M2n's 1.10x stage) and a stack's operator, each partition cell's
first-order s* change in % if it sits on the upper tier rather than the bottom (RQ6's model: z / s* per W of dynamic
power, z c(T) per W of leakage anchor, at the start's boundary), and the cells in the top K% of tiles by total |gain|.
eval: exact certified s* of TritonPart's split, M2g's whole swap and each lp_cut partition, cells re-binned.
Dynamic power is scaled by <dyn scale> everywhere (tpu's vectorless 0.2 activity gives 43 W/mm2, far past runaway;
0.2082 matches G72's simulated tpu W1, 8.868 W/mm2, as a12-heat did); leakage is kept.
Usage: python -B gates/rq6/margin_assign.py prep <power dir> <operator dir> <die um> <dyn scale> <out dir> [K]
       python -B gates/rq6/margin_assign.py eval <power dir> <operator dir> <die um> <dyn scale> <TritonPart partition.txt>
              <out.json> <name>=<partition.txt> ...
"""
import json
import sys
from pathlib import Path

import numpy as np
from f2fet import _g4b as dp
from f2fet.margin import load_leak_curve, load_operator_verified, load_power_verified
from opentsense.thermal import runaway

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "gates/m3d_part"), str(ROOT / "gates/rq6"), str(ROOT)]
from gradient_check import G92E, T_AMB
from heuristics import leak_model
from power import g3, rect_rows

from o3dt import partition as P

N = 16


def rows_of(power_dir, scale):
    """Per-instance rows (name, tier, rect, power) of a power.py run, dynamic power scaled."""
    log = (Path(power_dir) / "sta.log").read_text(encoding="utf-8")
    rows = g3.join_power_to_tiers(g3.parse_power_report(log, is_vcd=False)[0], rect_rows(log))[0]
    out = []
    for r in rows:
        pw = {k: v * scale if k in ("internal", "switching") else v for k, v in r["power_W"].items()}
        pw["total"] = pw["internal"] + pw["switching"] + pw["leakage"]
        out.append(dict(r, power_W=pw))
    return out


def tile(row, die):
    """(i, j) of the 16 x 16 tile holding the cell's centre."""
    x, y, w, h = row["rect_um"]
    return min(N - 1, int((y + h / 2) / (die / N))), min(N - 1, int((x + w / 2) / (die / N)))


def maps(rows, die):
    """(dyn, leak) margin vectors, binned as power.py bins them."""
    mp, _ = g3.bin_tier_power_maps(rows, n=g3.BIN_GRID, padded_um=die)
    vec = lambda m: np.concatenate([m[t].reshape(N, 2, N, 2).sum(axis=(1, 3)).ravel() for t in ("bottom", "upper")])
    return vec({t: mp[t]["internal"] + mp[t]["switching"] for t in mp}), vec({t: mp[t]["leakage"] for t in mp})


def margin_model(op_dir, power_dir, scale):
    r_mat, _, meta = load_operator_verified(op_dir)
    r_op, mk_for = runaway.operator(r_mat), leak_model(load_leak_curve(G92E)[1])
    dyn, anchor, _, p_meta = load_power_verified(power_dir)
    return r_op, mk_for, dyn * scale, anchor, {"dyn_scale": scale, "operator_sha256": meta["R_sha256"], "power_sha256": p_meta["power_sha256"]}


def gains(rows, die, z, c_t, s0, zl):
    """{plain cell name: % s* change if on the upper tier rather than the bottom}, first order at the boundary."""
    m = N * N
    kd, kl = z / s0 / zl, z * c_t / zl     # predicted relative drop of s* per W of dynamic power / leakage anchor (gradient_check.predict)
    out = {}
    for r in rows:
        i, j = tile(r, die)
        b, u = i * N + j, m + i * N + j
        pw = r["power_W"]
        drop = (kd[u] - kd[b]) * (pw["internal"] + pw["switching"]) + (kl[u] - kl[b]) * pw["leakage"]
        out[P.plain(r["name"])] = -100.0 * drop
    return out


def prep(power_dir, op_dir, die, scale, out, k=0.10):
    die, scale, out = float(die), float(scale), Path(out)
    out.mkdir(parents=True, exist_ok=True)
    rows = rows_of(power_dir, scale)
    r_op, mk_for, dyn, anchor, shas = margin_model(op_dir, power_dir, scale)
    b, o, _, z, _, lv = dp.boundary(r_op, dyn, mk_for(anchor), T_AMB)
    g = gains(rows, die, z, mk_for(np.ones(len(dyn)))(1.0).tiles(o.T), b["s_star"], float(z @ lv))
    per_tile = {}
    for r in rows:
        per_tile[tile(r, die)] = per_tile.get(tile(r, die), 0.0) + abs(g[P.plain(r["name"])])
    top = set(sorted(per_tile, key=per_tile.get, reverse=True)[:max(1, round(float(k) * N * N))])
    free = sorted(P.plain(r["name"]) for r in rows if tile(r, die) in top)
    (out / "gain.json").write_text(json.dumps(g) + "\n", encoding="utf-8", newline="\n")
    (out / "extra_free.txt").write_text("\n".join(free) + "\n", encoding="utf-8", newline="\n")
    doc = {"s_star": b["s_star"], "certified": dp.certified(b), "k": float(k), "extra_free": len(free),
           "gain_pct_sum_abs": float(sum(abs(v) for v in g.values())), "gain_pct_max": float(max(g.values())),
           "gain_pct_min": float(min(g.values())), **shas}
    (out / "prep.json").write_text(json.dumps(doc, indent=1) + "\n", encoding="utf-8", newline="\n")
    print(json.dumps(doc))


def labels_of(path):
    return P.read_partition(Path(path).read_text(encoding="utf-8"))[1]


def evaluate(power_dir, op_dir, die, scale, base_part, out, *named):
    die, scale = float(die), float(scale)
    rows = rows_of(power_dir, scale)
    r_op, mk_for, dyn, anchor, shas = margin_model(op_dir, power_dir, scale)
    base = labels_of(base_part)
    if any(base[P.plain(r["name"])] != str(int(r["tier"] == "upper")) for r in rows if P.plain(r["name"]) in base):
        raise ValueError("TritonPart labels disagree with the layout's tiers (1 = upper)")
    d0, a0 = maps(rows, die)
    if not (np.allclose(d0, dyn, rtol=1e-9, atol=1e-15) and np.allclose(a0, anchor, rtol=1e-9, atol=1e-15)):
        raise ValueError("re-binned rows do not reproduce the power run's maps")
    s0 = dp.boundary(r_op, dyn, mk_for(anchor), T_AMB)[0]
    arms = {"tritonpart": base, "m2g_swap": {c: str(1 - int(v)) for c, v in base.items()}}
    arms |= {n: labels_of(p) for n, p in (a.split("=", 1) for a in named)}
    res = {}
    for name, lab in arms.items():
        moved = [dict(r, tier="upper" if lab[P.plain(r["name"])] == "1" else "bottom") if P.plain(r["name"]) in lab else r
                 for r in rows]
        d, a = maps(moved, die)
        b = dp.boundary(r_op, d, mk_for(a), T_AMB)[0]
        res[name] = {"moved": sum(lab.get(c) != v for c, v in base.items()), "s_star": b["s_star"],
                     "s_ratio": b["s_star"] / s0["s_star"], "certified": dp.certified(b)}
        print(name, json.dumps(res[name]), flush=True)
    doc = {"t_amb_K": T_AMB, "die_um": die, "s_star": s0["s_star"], **shas, "arms": res, "complete": True}
    Path(out).write_text(json.dumps(doc, indent=1) + "\n", encoding="utf-8", newline="\n")


if __name__ == "__main__":
    {"prep": prep, "eval": evaluate}[sys.argv[1]](*sys.argv[2:])
