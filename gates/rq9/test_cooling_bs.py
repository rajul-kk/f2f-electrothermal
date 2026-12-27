import sys
from pathlib import Path

import numpy as np
import pytest

pytest.importorskip("opentsense")
ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(Path(__file__).parent), str(ROOT / "dry" / "c7")]
import cooling_bs
import ntier
from opentsense.stack import model

STACK = ROOT / "gates/m3d/runs/dry_v2/stack_m3d_f0/stack.yaml"


@pytest.fixture(scope="module")
def fs():
    if not STACK.is_file():
        pytest.skip("dry_v2 stack not present")
    return ntier.ntier(model.load(str(STACK)), 3)


def test_backside_thins_the_bottom_tier_and_adds_carrier_and_bspdn(fs):
    bs = cooling_bs.backside(fs, 50, 10)
    names = [layer.name for layer in bs.layers]
    assert names[:4] == ["lid", "tim", "carrier", "bond"] and names[-2:] == ["bottom", "bspdn"]
    assert names[4:-2] == [layer.name for layer in fs.layers[2:-1]]
    bottom = bs.layers[-2]
    assert (bottom.thickness_um, bottom.source_um, bottom.source_side) == (0.5, 0.1, "top")
    assert bs.materials["bspdn"].k == 10 and bs.materials["oxide"].k == 1.4
    assert all(layer.regions[0].rect_um == fs.layers[-1].regions[0].rect_um for layer in bs.layers[2:4])


def test_uniform_factor_leaves_the_network_unchanged(fs):
    plain = cooling_bs.network(fs).matrix()
    flat = cooling_bs.network(fs, np.ones(fs.grid[::-1])).matrix()
    assert abs(plain - flat).max() == 0


def test_factor_lands_on_the_matching_sink_cell(fs):
    nx, ny = fs.grid
    f = np.ones((ny, nx))
    f[0, 1] = 3.0
    net = cooling_bs.network(fs, f)
    scalar = cooling_bs.network(fs).g_sink
    assert net.g_sink[1] == pytest.approx(3 * scalar) and net.g_sink[nx] == pytest.approx(scalar)
    assert net.sink_nodes[1] - net.sink_nodes[0] == 1
