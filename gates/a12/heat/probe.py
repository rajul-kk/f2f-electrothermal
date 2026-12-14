"""a12-heat-scale-probe: tier temperatures and delay factors of a uniformly powered die against its size.

For each operator op_<variant>_<side um> (2 x n x n tiles, bottom then upper; rise = R @ power), the rise per W/mm^2
is computed for three power splits, then scaled to the densities below at a 25 C ambient. The output is what a tier
assignment could gain from heat: the upper-minus-bottom difference in cell-delay factor (o3dt.derate).

    python -B gates/a12/heat/probe.py <run_probe.sh out dir>   (prints JSON)
"""
import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
from o3dt import derate  # noqa: E402
from f2fet.margin import load_operator_verified  # noqa: E402  (tools/ on PYTHONPATH, as run_probe.sh sets)

DENSITIES_W_MM2 = (0.5, 2.0, 5.5)     # 2: Ibex programs (C7d); 5.5: M2i x2.5 (gates/m2/record/2026-12-02_m2i_x2.5)
SPLITS = {"even": 0.5, "bottom_only": 1.0, "upper_only": 0.0}   # share of the power on the bottom tier
AMBIENT_C = 25.0
NOISE = 18.1 / 1049.24    # M2n's validity floor over its base period (gates/m2/m2n/gated/registration.md)


def rises_per_density(op_dir, stack_dir, side_um):
    """{split: (bottom tile rises, upper tile rises)} in K per W/mm^2 of uniform die power; the operator must be
    the one computed for this stack (receipt stack sha)."""
    stack_sha = json.loads((Path(stack_dir) / "stack_meta.json").read_text())["stack_sha256"]
    r, die_n, _ = load_operator_verified(op_dir, expected_stack_sha=stack_sha)
    tiles = die_n ** 2
    watts = (side_um * 1e-3) ** 2           # W at 1 W/mm^2
    out = {}
    for name, bot in SPLITS.items():
        p = np.concatenate([np.full(tiles, bot * watts / tiles), np.full(tiles, (1 - bot) * watts / tiles)])
        t = r @ p
        out[name] = (t[:tiles], t[tiles:])
    return out


def row(rises, table):
    rows = {}
    for split, (bot, up) in rises.items():
        per = {"bot_mean_K": float(bot.mean()), "up_mean_K": float(up.mean()), "bot_peak_K": float(bot.max()),
               "up_peak_K": float(up.max())}
        at = {}
        for q in DENSITIES_W_MM2:
            tb, tu = AMBIENT_C + q * per["bot_mean_K"], AMBIENT_C + q * per["up_mean_K"]
            dfb, dfu = derate.delay_factor(tb, table), derate.delay_factor(tu, table)
            at[str(q)] = {"bot_mean_C": tb, "up_mean_C": tu, "df_up_minus_bot": dfu - dfb,
                          "exceeds_noise": abs(dfu - dfb) > NOISE}
        rows[split] = {"per_W_mm2": per, "at_density": at}
    return rows


def main(out):
    table = derate.curve()
    res = {"ambient_C": AMBIENT_C, "noise_fraction": NOISE, "densities_W_mm2": DENSITIES_W_MM2, "stacks": {}}
    for d in sorted(Path(out).glob("op_*")):
        if not (d / "status.txt").read_text().startswith("status=COMPLETE"):
            raise SystemExit(f"{d}: {(d / 'status.txt').read_text().strip()}")
        variant, side = d.name[3:].split("_")
        res["stacks"][d.name[3:]] = {"variant": variant, "die_side_um": float(side),
                                     **row(rises_per_density(d, d.with_name("stack_" + d.name[3:]), float(side)), table)}
    if not res["stacks"]:
        raise SystemExit(f"no operators under {out}")
    return res


if __name__ == "__main__":
    print(json.dumps(main(sys.argv[1]), indent=1))
