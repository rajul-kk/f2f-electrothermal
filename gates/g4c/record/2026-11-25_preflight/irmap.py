"""Max per-instance IR drop (mV) in 4 um bins over the die, printed as a text grid (y down from the top)."""
import csv
import sys

import numpy as np

path, vnom = sys.argv[1], float(sys.argv[2])
with open(path, encoding="utf-8") as f:
    rows = list(csv.DictReader(f))
d = np.array([abs(vnom - float(r["Voltage"])) for r in rows]) * 1e3
x = np.array([float(r["X location"]) for r in rows])
y = np.array([float(r["Y location"]) for r in rows])
nb = 13
g = np.full((nb, nb), np.nan)
for i in range(nb):
    for j in range(nb):
        m = (x >= 4 * j) & (x < 4 * j + 4) & (y >= 4 * i) & (y < 4 * i + 4)
        if m.any():
            g[i, j] = d[m].max()
print(path.split("/")[-1], "max drop per 4 um bin (rows: y high to low)")
for i in range(nb - 1, -1, -1):
    print(f"y{4 * i:>3} " + " ".join("  .  " if np.isnan(v) else f"{v:5.1f}" for v in g[i]))
