import sys
from pathlib import Path

import numpy as np
import pytest

pytest.importorskip("opentsense")
sys.path.insert(0, str(Path(__file__).parent))
import split


@pytest.mark.parametrize("n", [2, 3, 4])
def test_fold_holds_total_power_and_density(n):
    dyn2 = np.arange(512, dtype=float)
    per_tier = split.folded(dyn2, n)
    assert len(per_tier) == 256 * n and per_tier.sum() == pytest.approx(dyn2.sum())
    density = per_tier.sum() / n / split.side_um(n) ** 2
    assert density == pytest.approx(dyn2.sum() / 2 / split.SIDE_UM**2, rel=1e-3)


def test_lid_stays_near_the_two_tier_package():
    lids = [split.lid_widths(split.side_um(n)) * split.side_um(n) for n in (2, 3, 4)]
    assert lids[0] == pytest.approx(157.056) and all(abs(x / lids[0] - 1) < 0.1 for x in lids)
