import sys
from pathlib import Path

import numpy as np
from opentsense.stack import model

sys.path.insert(0, str(Path(__file__).parent))
import ntier

ROOT = Path(__file__).resolve().parents[2]
BASE = ROOT / "gates/m3d/runs/dry_v2/stack_m3d_f0/stack.yaml"


def test_two_tiers_is_the_m3d_stack_and_each_tier_adds_beol_film_and_ild():
    base = model.load(BASE)
    assert [lay.name for lay in ntier.ntier(base, 2).layers] == [lay.name for lay in base.layers]
    names = [lay.name for lay in ntier.ntier(base, 4).layers]
    assert names[:5] == ["lid", "tim", "upper_beol4", "upper4", "ild4"] and names[-2:] == ["bottom_beol", "bottom"]
    assert [lay.name for lay in ntier.ntier(base, 4).layers if lay.die] == ["upper4", "upper3", "upper", "bottom"]


def test_tile_operator_matches_the_network_on_two_tiers():
    from f2fet import network as nw
    net = nw.Network(model.load(BASE))
    t = net.tiles()
    r = ntier.tile_operator(net, ntier.dies(2))
    col = np.zeros(net.n)
    col[t[5]] = 1.0
    assert np.allclose(r[:, 5], nw.factor(net.matrix()).solve(col)[t], rtol=1e-10)
