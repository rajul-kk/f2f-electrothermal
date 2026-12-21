"""RQ7 array dry: with total power fixed, how much does mapping jobs onto a 4 x 4 core array per tier move the certified
margin s*, and does a swap search guided by the margin's sensitivity (G4b's z) find a high-margin mapping?
Jobs: the 20 G3 programs plus 12 filler cores, on the a12 probe operators (n16, so each core is 4 x 4 tiles). The
filler is 'gated' (clock-gated: idle's leakage, no dynamic power) or 'idle' (G3's busy-wait idle program).
Usage: python -B gates/rq7/array_map.py <a12 probe run dir> <out.json> <die side um> [workers] [n random] [filler]
       [window]
"""
import json
import sys
from multiprocessing import Pool

import numpy as np
from opentsense.thermal import electrothermal as et
from opentsense.thermal import runaway

import pairing_sweep as ps
from f2fet import _g4 as g4
from f2fet import _g4b as dp
from f2fet.margin import load_leak_curve, load_operator_verified

N, C = 16, 4  # tiles per die side; cores per die side
K = N // C    # tiles per core side
SLOTS = 2 * C * C
SEED, GREEDY_STEPS, START_TRIES = 7, 200, 3


def jobs(maps, filler):
    """Job names: every program once, the filler in the remaining slots."""
    return sorted(maps) + [filler] * (SLOTS - len(maps))


def core_map(v, scale):
    """A program's n16 whole-core map summed into K x K blocks: one core of the array, power density held."""
    return v.reshape(K, N // K, K, N // K).sum(axis=(1, 3)).ravel() * scale


def slot_tiles(slot):
    """Flat tile indices (bottom tier first, row-major) of a core slot; slots 0..15 bottom, 16..31 upper."""
    t, r, c = slot // (C * C), (slot % (C * C)) // C, slot % C
    rows, cols = np.meshgrid(np.arange(r * K, r * K + K), np.arange(c * K, c * K + K), indexing="ij")
    return (t * N * N + rows * N + cols).ravel()


TILES = np.array([slot_tiles(s) for s in range(SLOTS)])


def assemble(order, cores):
    """Full (dyn, anchor) for a mapping: order[slot] is a job name."""
    dyn, an = np.zeros(2 * N * N), np.zeros(2 * N * N)
    for s, j in enumerate(order):
        dyn[TILES[s]], an[TILES[s]] = cores[j]
    return dyn, an


def _mk(anchor, curve):
    lw = anchor[:, None] * curve[None, :]
    return lambda s: et.LeakModel(g4.TEMPS_C, lw, np.arange(len(anchor)), len(anchor), s)


def bracket(r_op, dyn, an, curve):
    try:
        b = g4._certified_bracket(r_op, dyn, _mk(an, curve), ps.T_AMB, lo=1e-2, hi=1e6, rtol=ps.RTOL,
                                  max_it=dp.MAX_IT, t_cap=dp.T_CAP)
    except RuntimeError as e:  # a probe near the boundary that Newton and Picard both leave unsettled
        return None, False, str(e)
    return b["s_star"], dp.certified(b), None


def swap_gains(z, L, c_T, s0, order, cores):
    """First-order relative s* rise for swapping the jobs of every slot pair (i < j); i, j, gain arrays."""
    names = sorted(set(order))
    zs, zc = z[TILES], (z * c_T)[TILES]  # per slot, per tile in the slot
    g = {j: zs @ cores[j][0] / s0 + zc @ cores[j][1] for j in names}  # g[j][slot]: score of job j in slot
    cur = np.array([g[order[s]][s] for s in range(SLOTS)])
    i, j = np.triu_indices(SLOTS, 1)
    gi = np.array([g[order[b]][a] for a, b in zip(i, j)])  # job of j moved into i
    gj = np.array([g[order[a]][b] for a, b in zip(i, j)])
    return i, j, -(gi + gj - cur[i] - cur[j]) / (z @ L)


def greedy(r_op, cores, curve, order):
    """Swap the pair predicted to raise s* most; keep it only if the boundary confirms; stop when none helps."""
    order, path = list(order), []
    dyn, an = assemble(order, cores)
    try:
        b, o, _, z, _, L = dp.boundary(r_op, dyn, _mk(an, curve), ps.T_AMB)
    except RuntimeError as e:  # the start itself sits on an unsettled probe: report it, keep the batch
        return order, path, False, str(e), "start_error"
    c_T = _mk(np.ones(len(an)), curve)(1.0).tiles(o.T)
    path.append(b["s_star"])
    tried, stop = set(), "cap"
    for _ in range(GREEDY_STEPS):
        i, j, gain = swap_gains(z, L, c_T, b["s_star"], order, cores)
        for k in np.argsort(-gain, kind="stable"):
            if gain[k] <= 1e-5 or order[i[k]] == order[j[k]] or (tuple(order), i[k], j[k]) in tried:
                continue
            break
        else:
            stop = "no_gain"
            break
        tried.add((tuple(order), i[k], j[k]))
        new = list(order)
        new[i[k]], new[j[k]] = new[j[k]], new[i[k]]
        dyn, an = assemble(new, cores)
        try:
            nb, no, _, nz, _, nL = dp.boundary(r_op, dyn, _mk(an, curve), ps.T_AMB)
        except RuntimeError:
            continue
        if nb["s_star"] <= b["s_star"]:
            continue
        order, b, z, L = new, nb, nz, nL
        c_T = _mk(np.ones(len(an)), curve)(1.0).tiles(no.T)
        path.append(b["s_star"])
    return order, path, dp.certified(b), None, stop


def rules(js, cores):
    """Hand mappings: hottest jobs stacked over each other, hot over idle in a checkerboard, hot on bottom."""
    by = sorted(js, key=lambda j: -(cores[j][0].sum() + cores[j][1].sum()))
    stacked = [None] * SLOTS
    for k, j in enumerate(by):  # k-th hottest pairs vertically with (k+1)-th
        stacked[(k // 2) + (k % 2) * C * C] = j
    checker_slots = [s for s in range(C * C) if (s // C + s % C) % 2 == 0]
    checker_slots += [s + C * C for s in range(C * C) if (s // C + s % C) % 2 == 1]
    checker_slots += [s for s in range(SLOTS) if s not in checker_slots]
    checker = [None] * SLOTS
    for s, j in zip(checker_slots, by):
        checker[s] = j
    return {"stack_hot": stacked, "checkerboard": checker, "hot_bottom": by[: C * C] + by[C * C:]}


_W = {}


def _init(op_dir, curve):
    _W["r"], _W["curve"] = runaway.operator(load_operator_verified(op_dir)[0]), curve


def _bracket_job(args):
    cores, order = args
    return bracket(_W["r"], *assemble(order, cores), _W["curve"])


def _greedy_job(args):
    """Greedy search from `order`; a start on an unsettled probe is replaced by the next spare, START_TRIES in all."""
    cores, order, spares = args
    for k, start in enumerate([order] + spares[: START_TRIES - 1]):
        res = greedy(_W["r"], cores, _W["curve"], start)
        if res[4] != "start_error":
            break
    return (*res, k + 1)


def main(argv):
    run, out, side = argv[0], argv[1], argv[2]
    workers = int(argv[3]) if len(argv) > 3 else 6
    n_rand = int(argv[4]) if len(argv) > 4 else 120
    filler = argv[5] if len(argv) > 5 else "gated"
    window = argv[6] if len(argv) > 6 else "w000"
    _, curve, curve_sha = load_leak_curve(ps.G92E)
    maps = ps.core_maps(window)
    scale = (float(side) / C / ps.IBEX_SIDE_UM) ** 2
    cores = {p: (core_map(v[0], scale), core_map(v[1], scale)) for p, v in maps.items()}
    cores["gated"] = (np.zeros_like(cores["idle"][0]), cores["idle"][1])
    js = jobs(maps, filler)
    rng = np.random.default_rng(SEED)
    rand = [list(rng.permutation(js)) for _ in range(n_rand)]
    hand = rules(js, cores)
    starts = rand[:3] + [hand["stack_hot"]]
    spare_rng = np.random.default_rng(SEED + 1)  # replacement starts; the 120 random mappings stay as seeded
    spares = [[list(spare_rng.permutation(js)) for _ in range(START_TRIES - 1)] for _ in starts]
    doc = {"die_side_um": float(side), "core_side_um": float(side) / C, "power_scale": scale,
           "filler": filler, "window": window, "greedy_steps": GREEDY_STEPS, "start_tries": START_TRIES, "jobs": js,
           "total_W": float(sum(cores[j][0].sum() + cores[j][1].sum() for j in js)), "t_amb_K": ps.T_AMB,
           "rtol": ps.RTOL, "seed": SEED, "leak_curve_sha256": curve_sha,
           "maps_sha256": {p: v[2] for p, v in maps.items()}, "stacks": {}}
    for stack, op_dir in ps.op_dirs(run, side).items():
        with Pool(workers, initializer=_init, initargs=(op_dir, curve)) as pool:
            rb = pool.map(_bracket_job, [(cores, o) for o in rand + list(hand.values())], chunksize=2)
            gr = pool.map(_greedy_job, [(cores, o, sp) for o, sp in zip(starts, spares)])
        r_rows = [{"order": o, "s_star": s, "certified": ok, "error": e} for o, (s, ok, e) in zip(rand, rb)]
        h_rows = {k: {"order": o, "s_star": s, "certified": ok, "error": e}
                  for (k, o), (s, ok, e) in zip(hand.items(), rb[n_rand:])}
        g_rows = [{"start": k, "order": o, "path": p, "certified": ok, "error": e, "stop": st, "tries": n}
                  for k, (o, p, ok, e, st, n) in zip(["random0", "random1", "random2", "stack_hot"], gr)]
        good = np.array([r["s_star"] for r in r_rows if r["certified"]])
        doc["stacks"][stack] = {
            "operator_sha256": load_operator_verified(op_dir)[2]["R_sha256"],
            "random": {"n": len(good), "min": float(good.min()), "median": float(np.median(good)),
                       "max": float(good.max())},
            "rules": {k: v["s_star"] for k, v in h_rows.items()},
            "greedy": [{"start": g["start"], "s_first": (g["path"] or [None])[0],
                        "s_last": (g["path"] or [None])[-1], "steps": max(len(g["path"]) - 1, 0),
                        "certified": g["certified"], "error": g["error"], "stop": g["stop"], "tries": g["tries"]}
                       for g in g_rows],
            "random_rows": r_rows, "rule_rows": h_rows, "greedy_rows": g_rows}
        print(stack, json.dumps({k: doc["stacks"][stack][k] for k in ("random", "rules", "greedy")}), flush=True)
    with open(out, "w", encoding="utf-8", newline="\n") as f:
        json.dump(doc, f, indent=1)
        f.write("\n")


if __name__ == "__main__":
    main(sys.argv[1:])
