"""Unit tests for gates/a20_gs3d/gs3d_arch.py."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gs3d_arch as gs


def test_scene_work_scales_with_gaussians():
    w1 = gs.scene_work(gs.SCENES[0])
    w2 = gs.scene_work(gs.SCENES[2])
    assert w2["bytes_total"] > w1["bytes_total"]
    assert w2["n_tiles"] > 3.9 * w1["n_tiles"]


def test_rtl_file_exists():
    rtl = Path(__file__).resolve().parent / "rtl/tile_blend.v"
    assert rtl.is_file() and "module tile_blend" in rtl.read_text(encoding="utf-8")
