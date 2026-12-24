import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import kt_safe


def test_undecided_probes_move_the_upper_end_but_never_the_safe_one(monkeypatch):
    def classify(cond, dyn, s, **kw):
        return ("converged" if s < 100 else "not_converged" if s < 110 else "runaway"), None, 0
    monkeypatch.setattr(kt_safe.kt, "classify", classify)
    r = kt_safe.safe_scale(None, None, lambda s: s, lo=50.0, hi=200.0, rtol=1e-3)
    assert r["s_lo"] < 100 <= r["s_hi"] and r["s_hi"] / r["s_lo"] - 1 <= 1e-3
    assert not r["s_hi_runaway_certified"] and r["undecided_probes"] > 0
