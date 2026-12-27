"""Recover the certified bounds kt.critical_scale held when its bisection stopped at an undecided scale.

Usage: python gates/rq9/kt_replay.py <fixed-k s*> <undecided scale from the error text>
"""
import math
import sys

WIDENINGS, RTOL = 4, 1e-3  # split.bracket_kt's attempts and ntier.RTOL


def paths(guess, scale):
    """Every (safe, runaway) pair whose next bisection scale prints as `scale`."""
    found = []

    def walk(lo, hi):
        if hi / lo - 1 <= RTOL:
            return
        mid = math.sqrt(lo * hi)
        if f"{mid:.6g}" == scale:
            found.append((lo, hi))
            return
        walk(mid, hi)
        walk(lo, mid)

    lo, hi = guess / 2, guess * 1.2
    for _ in range(WIDENINGS):
        walk(lo, hi)
        lo, hi = lo / 4, hi * 4
    return found


if __name__ == "__main__":
    hits = paths(float(sys.argv[1]), sys.argv[2])
    if len(hits) != 1:
        raise SystemExit(f"{len(hits)} bisection paths reach {sys.argv[2]}: bounds not recoverable")
    print(f"certified safe {hits[0][0]!r}, certified runaway {hits[0][1]!r}")
