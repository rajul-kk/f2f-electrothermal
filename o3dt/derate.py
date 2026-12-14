"""ASAP7 TT cell-delay factor against temperature at the nominal 0.7 V supply, 1 at 25 C.

From G4c's recorded ngspice table (mean of the INVx1 and NAND2x1 delay ratios), linear between its temperatures
and extended linearly past its ends, as gates/g4c/coupled.py's df does at 0.7 V.
"""
import json
from pathlib import Path

import numpy as np

TABLE = Path(__file__).resolve().parents[1] / "gates/g4c/record/2026-11-25_derate_tv150/derate_tv150.json"
V_NOM = 0.7
CELLS = ("INVx1", "NAND2x1")


def curve(path=TABLE):
    """(temps_c, ratio) at V_NOM."""
    doc = json.loads(Path(path).read_text(encoding="utf-8"))
    if doc["corner"] != "TT" or float(doc["vdd_nominal"]) != V_NOM:
        raise ValueError(f"{path}: not a TT table normalised at {V_NOM} V")
    temps = np.array([float(t) for t in doc["temps_c"]])
    ratio = np.zeros(len(temps))
    for cell in CELLS:
        by_v = doc["cells"][cell]
        (vkey,) = [k for k in by_v if float(k) == V_NOM]
        by_t = by_v[vkey]
        ratio += [by_t[next(k for k in by_t if float(k) == t)]["ratio"] / len(CELLS) for t in temps]
    return temps, ratio


def delay_factor(t_c, table=None):
    """Cell-delay factor at t_c (deg C); `table` is a (temps_c, ratio) pair from curve()."""
    temps, ratio = table if table is not None else curve()
    k = int(np.clip(np.searchsorted(temps, t_c) - 1, 0, len(temps) - 2))
    w = (t_c - temps[k]) / (temps[k + 1] - temps[k])
    return float(ratio[k] + w * (ratio[k + 1] - ratio[k]))
