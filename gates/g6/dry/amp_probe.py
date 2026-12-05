"""How large is the tilt signal on patch_check's test stack at each sink-htc scale? (no bars; picks HTC_SCALE)

    python -B gates/g6/dry/amp_probe.py OUT       (in the patched solver image) -> OUT/amp.json

patch_v3 (lid kept) and patch_v4 (lid dropped, native htc) gave tilt signals of about 0.1 mK and 1 mK, too small to
read orientation from 3D-ICE (1 mK print step) or PACT (10 mK). With the lid gone the source sits 50 um under the sink,
so a scale must make the sink a large share of the path without spreading the map over the 52 um die window.
3D-ICE and PACT, plain and tilt, at each scale; per die window: the high- minus low-factor quartile mean of dT
(tilt - plain) and the std of dT. Rule for picking, fixed before the run (27 Nov): the largest scale at which both
solvers give a quartile gap of at least 50 mK on the upper die (50 x 3D-ICE's step, 5 x PACT's).
"""
import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import patch_check as pc

SCALES = (0.003, 0.01, 0.03, 0.1)
SOLVERS = ("ice", "pact")


def main(out):
    out = Path(out)
    rows = []
    for scale in SCALES:
        st, power = pc.inputs(scale, 1.0)
        ny, nx = st.grid[1], st.grid[0]
        n = nx // 3
        win = (slice(n, 2 * n), slice(n, 2 * n))
        f = pc.tilt(ny, nx)[win]
        hi, lo = f > np.quantile(f, 0.75), f < np.quantile(f, 0.25)
        res = pc.solve({"plain": (st, None), "tilt": (st, pc.tilt(ny, nx))}, power, SOLVERS, out, f"s{scale:g}")
        for s in SOLVERS:
            for d in pc.g4.DIES:
                dT = (res[f"tilt/{s}/{d}"] - res[f"plain/{s}/{d}"])[win]
                rows.append({"scale": scale, "solver": s, "die": d, "gap_hi_lo_K": float(dT[lo].mean() - dT[hi].mean()),
                             "std_dT_K": float(dT.std()), "peak_rise_K": float(res[f"plain/{s}/{d}"].max() - 300.0)})
                print(rows[-1], flush=True)
    ok = [sc for sc in SCALES if all(r["gap_hi_lo_K"] >= 0.05 for r in rows if r["scale"] == sc and r["die"] == "upper")]
    doc = {"rows": rows, "chosen_scale": max(ok) if ok else None}
    (out / "amp.json").write_text(json.dumps(doc, indent=1) + "\n", encoding="utf-8")
    print("chosen", doc["chosen_scale"])


if __name__ == "__main__":
    main(sys.argv[1])
