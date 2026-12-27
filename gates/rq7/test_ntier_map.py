import sys
from pathlib import Path

import numpy as np
import pytest

pytest.importorskip("opentsense")
sys.path.insert(0, str(Path(__file__).parent))
import array_map as am
import ntier_map as nm

PROGS = {f"p{k:02d}": None for k in range(20)}
NAMES = ("SLOTS", "TILES", "jobs", "rules", "assemble", "load_operator_verified")


@pytest.fixture(autouse=True)
def restore_array_map():
    saved = {k: getattr(am, k) for k in NAMES}
    yield
    for k, v in saved.items():
        setattr(am, k, v)


def test_two_tiers_reproduce_array_map():
    cores = {f"j{k}": (np.full(am.K * am.K, k + 1.0), np.full(am.K * am.K, 0.5 * k)) for k in range(am.SLOTS)}
    order = list(np.random.default_rng(0).permutation(sorted(cores)))
    tiles, (d0, a0) = am.TILES.copy(), am.assemble(order, cores)
    nm.set_tiers(2)
    d1, a1 = am.assemble(order, cores)
    assert np.array_equal(am.TILES, tiles) and np.array_equal(d0, d1) and np.array_equal(a0, a1)


@pytest.mark.parametrize("n", [2, 3, 4])
def test_busy_share_and_hand_mappings_fill_every_slot(n):
    nm.set_tiers(n)
    js = am.jobs(PROGS, "ignored")
    assert len(js) == am.SLOTS == 16 * n and js.count("gated") == 6 * n
    cores = {j: (np.full(am.K * am.K, float(k)), np.zeros(am.K * am.K)) for k, j in enumerate(sorted(set(js)))}
    for order in am.rules(js, cores).values():
        assert sorted(order) == sorted(js)
    assert am.TILES.size == n * am.N * am.N and sorted(am.TILES.ravel()) == list(range(n * am.N * am.N))
    assert am.assemble(js, cores)[0].size == n * am.N * am.N


def test_window_and_ambient_reach_the_search_and_its_workers(monkeypatch, tmp_path):
    monkeypatch.setattr(am.ps, "T_AMB", am.ps.T_AMB)
    monkeypatch.setattr(am, "_init", am._init)
    monkeypatch.setattr(am.ps, "op_dirs", am.ps.op_dirs)
    calls = []
    monkeypatch.setattr(nm, "operator", lambda probe, work, n: tmp_path)
    monkeypatch.setattr(am, "main", lambda a: calls.append(a))
    nm.main(["probe", str(tmp_path), "--t-amb", "358.15", "4", "120", "3", "--window", "w002"])
    assert calls == [["probe", f"{tmp_path}/n3.json", str(nm.side_um(3)), "4", "120", "busy30of48", "w002"]]
    assert am.ps.T_AMB == 358.15
    monkeypatch.setattr(nm, "_init", lambda op_dir, curve: None)
    am.ps.T_AMB = 300.0
    am._init("op", "curve")
    assert am.ps.T_AMB == 358.15 and am.SLOTS == 3 * am.C * am.C
