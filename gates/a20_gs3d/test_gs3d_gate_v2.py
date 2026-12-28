"""Unit test for a20 gs3d-stack-gate v2 real ASAP7 synth & passive-AR f2fet operator."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gs3d_gate_v2 as gg2


def test_passive_ar_operator_hotter_than_nominal():
    st_f2f = gg2.REPO / "gates/rq6/runs/tpu_v1/stack_f2f/stack.yaml"
    r_ar, h_nom, h_ar = gg2.build_passive_ar_operator(st_f2f, htc_div=20.0)
    assert abs(h_nom / h_ar - 20.0) < 1e-9
    assert r_ar.shape == (512, 512)


def test_pe_runs_at_its_closed_clock_with_measured_blend_energy():
    e_blend, f_hz = gg2.pe_clock(gg2.ASAP7_SYNTH)
    assert abs(e_blend - 29.0793) < 1e-9 and abs(f_hz / 1e6 - 490.83) < 0.01
    assert all(n * 4 * 1e9 == a["peak_tmacs"] * 1e12 for n, a in ((gg2.N_PE[k], a) for k, a in gg2.gg.ARCHS.items()))
