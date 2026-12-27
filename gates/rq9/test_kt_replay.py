"""kt_replay against the real bisection in f2fet.kt."""
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parents[1] / "tools")]
from f2fet import kt

import kt_replay


@pytest.mark.parametrize("boundary", [1.8386, 1.2, 2.5])
def test_replay_recovers_the_bounds_held_at_the_undecided_scale(monkeypatch, boundary):
    guess, seen = 2.195983275980131, []

    def classify(cond, dyn, s):
        seen.append(s)
        st = "not_converged" if len(seen) == 9 else "converged" if s < boundary else "runaway"
        return st, None, 0

    monkeypatch.setattr(kt, "classify", classify)
    with pytest.raises(RuntimeError, match="neither certificate") as e:
        kt.critical_scale(None, None, lambda s: s, lo=guess / 2, hi=guess * 1.2, rtol=kt_replay.RTOL)
    safe = max(s for s in seen[:-1] if s < boundary)
    runaway = min(s for s in seen[:-1] if s >= boundary)
    assert kt_replay.paths(guess, str(e.value).split()[1].rstrip(":")) == [(safe, runaway)]
