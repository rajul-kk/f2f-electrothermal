import hashlib
import importlib.util
import re
from pathlib import Path

import pytest

HERE = Path(__file__).parent
_spec = importlib.util.spec_from_file_location("m3d_view", HERE / "m3d_view.py")
mv = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(mv)
PINNED = HERE / "pin3d_51a19d6" / "lef" / "asap7_tech_1x_2A6M7M.lef"
PINNED_SHA = "d58079d007fbeb64199019f61d2ac093aac1307595230c8d578217fce3519b64"


def layers(text):
    return re.findall(r"^LAYER (\S+)\n", text, re.MULTILINE)


@pytest.fixture(scope="module")
def f2f():
    if not PINNED.exists():  # upstream file, pinned not vendored: see pin3d_51a19d6.sha256
        pytest.skip("fetch Pin-3D 51a19d6 files listed in pin3d_51a19d6.sha256")
    data = PINNED.read_bytes()
    assert hashlib.sha256(data).hexdigest() == PINNED_SHA
    return data.decode()


def test_upper_tier_is_face_up_above_the_miv(f2f):
    order = layers(mv.m3d_view(f2f))
    i = order.index("hb_layer")
    assert order[i - 1] == "M6" and order[i + 1:i + 12] == list(mv.UPPER_UP)
    assert sorted(order) == sorted(set(layers(f2f)) - {"M7", "V6"})


def test_adjacent_routing_layers_alternate_across_the_miv(f2f):
    # OpenROAD's global router refuses two adjacent routing layers with one preferred direction (GRT-0126)
    out = mv.m3d_view(f2f)
    dirs = re.findall(r"^LAYER (\S+)\n  TYPE ROUTING ;\n(?:.*\n)*?  DIRECTION (\S+) ;", out, re.M)
    assert [n for n, _ in dirs][-8:] == ["M5", "M6", "M1_m", "M2_m", "M3_m", "M4_m", "M5_m", "M6_m"]
    assert all(a[1] != b[1] for a, b in zip(dirs, dirs[1:]))
    assert not re.search(r"\b(?:M7|V6)\b", out)


def test_miv_rules_and_landing(f2f):
    out = mv.m3d_view(f2f, cut=0.032, pitch=0.1)
    assert "SAMENET hb_layer hb_layer 0.068 ;" in out
    via = re.search(r"^VIA hb_layer_0 DEFAULT\n(.*?)^END", out, re.M | re.S).group(1)
    assert "LAYER M6 ;" in via and "LAYER M1_m ;" in via and "M6_m" not in via
    rule = re.search(r"^VIARULE hb_layerArray-0 GENERATE\n(.*?)^END", out, re.M | re.S).group(1)
    assert "LAYER M1_m ;" in rule and "SPACING 0.1 BY 0.1 ;" in rule


def test_a_view_that_is_not_face_down_is_refused(f2f):
    with pytest.raises(ValueError):
        mv.m3d_view(mv.m3d_view(f2f))
