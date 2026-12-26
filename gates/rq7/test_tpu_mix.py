"""tpu_mix.py: the job list and the tpu power density."""
import os
from pathlib import Path

import array_map as am
import pairing_sweep as ps
import pytest
import tpu_mix as tm
from f2fet.margin import load_power_verified

POWER = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "rq1", "runs", "tpu_prog_v2", "power")


def test_mix_has_14_ibex_6_tpu_12_gated():
    maps = {f"p{i:02d}": None for i in range(20)} | {f"tpu_{w}": None for w in tm.TPU_WINDOWS}
    js = tm.mix_jobs(maps, "tpu6")
    assert len(js) == am.SLOTS and js.count("gated") == 12
    assert sum(j.startswith("tpu_") for j in js) == 6 and len({j for j in js if j.startswith("p")}) == 14
    assert js == tm.mix_jobs(maps, "tpu6")


@pytest.mark.skipif(not os.path.isdir(POWER), reason="tpu power outputs not present")
def test_tpu_core_keeps_its_own_density():
    side = 3200.0
    scale = (side / am.C / ps.IBEX_SIDE_UM) ** 2
    core_um2 = (side / am.C) ** 2
    for name, (dyn, an, _sha) in tm.tpu_maps(POWER).items():
        d, a, _n, _info = load_power_verified(Path(POWER, name.removeprefix("tpu_")))
        raw = d.sum() + a.sum()  # both tiers, unscaled
        placed = am.core_map(dyn, scale).sum() + am.core_map(an, scale).sum()
        assert placed / core_um2 == pytest.approx(raw / tm.TPU_SIDE_UM**2, rel=1e-12), name
