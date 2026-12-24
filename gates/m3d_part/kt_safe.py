"""kt_dry with a safe-side-only bisection: a probe neither certificate settles counts as not proven safe.

s_lo stays a certified safe scale, so s_lo is a certified lower bound on s*; s_hi is certified runaway only when
`s_hi_runaway_certified` says so. For maps whose boundary probes kt.critical_scale cannot classify (D1's M3D map at
300 K). Usage: as gates/cert/kt_dry.py.
"""
import math
import sys
from pathlib import Path

from f2fet import kt

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "cert"))
import kt_dry


def safe_scale(cond, dyn, make_leak, *, lo, hi, rtol, **kw):
    """Bracket with s_lo certified safe; s_hi the lowest probe not certified safe."""
    def status(s):
        return kt.classify(cond, dyn, make_leak(s), **kw)[0]
    st_hi = status(hi)
    if status(lo) != "converged" or st_hi == "converged":
        raise RuntimeError(f"bracket [{lo:g}, {hi:g}] does not contain the boundary")
    hi_runaway, undecided, probes = st_hi == "runaway", int(st_hi == "not_converged"), 2
    while hi / lo - 1 > rtol:
        mid = math.sqrt(lo * hi)
        st = status(mid)
        probes += 1
        if st == "converged":
            lo = mid
        else:
            hi, hi_runaway = mid, st == "runaway"
            undecided += st == "not_converged"
    return {"s_lo": lo, "s_hi": hi, "s_star": math.sqrt(lo * hi), "probes": probes, "bracket_rel_width": hi / lo - 1,
            "s_hi_runaway_certified": hi_runaway, "undecided_probes": undecided}


if __name__ == "__main__":
    kt.critical_scale = safe_scale
    kt_dry.main(sys.argv[1:])
