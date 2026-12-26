import sys
from pathlib import Path

import pytest

pytest.importorskip("opentsense")
sys.path.insert(0, str(Path(__file__).parent))
import gen_dry

PROGS = {f"p{k:02d}": None for k in range(20)}


@pytest.mark.parametrize("mix,busy,gated", [("base", 20, 12), ("busy32", 32, 0), ("half16", 16, 16)])
def test_mix_fills_every_slot(mix, busy, gated):
    js = gen_dry.mix_jobs(PROGS, mix)
    assert len(js) == 32 and js.count("gated") == gated and len(js) - gated == busy
    assert gen_dry.mix_jobs(PROGS, mix) == js  # seeded: the dry and the gate draw the same jobs


def test_unknown_mix_stops():
    with pytest.raises(SystemExit):
        gen_dry.mix_jobs(PROGS, "nope")
