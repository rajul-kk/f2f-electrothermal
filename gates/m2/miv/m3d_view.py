"""Write a monolithic-3D (M3D) view of Pin-3D's asap7_3D direct tech LEF: the upper tier face-up on an MIV cut.

    python -B gates/m2/miv/m3d_view.py IN_LEF OUT_LEF [--cut 0.032] [--pitch 0.100]

The F2F view stacks M1..M7, the bond cut `hb_layer`, then the upper tier face-down (M6_m, V5_m, ..., V1_m, M1_m).
The M3D view keeps M1..M7, makes `hb_layer` an MIV (same name, because Pin-3D's scripts and config use it) of width
`--cut` at pitch `--pitch`, and stacks the upper tier face-up: M1_m, V1_m, ..., V5_m, M6_m. The MIV lands on M7 below
and M1_m above. Every anchor must match exactly once, or nothing is written. Prints both files' sha256.
"""
import argparse
import hashlib
import re
from pathlib import Path

UPPER_UP = ("M1_m", "V1_m", "M2_m", "V2_m", "M3_m", "V3_m", "M4_m", "V4_m", "M5_m", "V5_m", "M6_m")


def _block(text, name):
    """The `LAYER name ... END name` block, exactly once."""
    found = re.findall(rf"^LAYER {name}\n.*?^END {name}\n", text, re.MULTILINE | re.DOTALL)
    if len(found) != 1:
        raise ValueError(f"LAYER {name}: {len(found)} blocks")
    return found[0]


def _sub1(pattern, repl, text):
    out, n = re.subn(pattern, repl, text, flags=re.MULTILINE)
    if n != 1:
        raise ValueError(f"{pattern!r}: {n} matches")
    return out


def m3d_view(text, cut=0.032, pitch=0.100):
    """Return the M3D LEF text built from the F2F direct view `text`."""
    spacing = round(pitch - cut, 3)
    h = cut / 2
    blocks = {n: _block(text, n) for n in ("hb_layer",) + UPPER_UP}
    f2f = blocks["hb_layer"] + "\n" + "\n".join(blocks[n] for n in reversed(UPPER_UP))
    if text.count(f2f) != 1:
        raise ValueError("hb_layer and the upper layers are not one contiguous face-down block")
    miv = _sub1(r"^  SPACING \S+ ;$", f"  SPACING {spacing:g} ;", blocks["hb_layer"])
    miv = _sub1(r"^  WIDTH \S+ ;$", f"  WIDTH {cut:g} ;", miv)
    text = text.replace(f2f, miv + "\n" + "\n".join(blocks[n] for n in UPPER_UP))
    # the default MIV via: M7 pad as before, the cut resized, an M1_m pad along M1_m's vertical tracks
    text = _sub1(r"^  LAYER hb_layer ; RECT \S+ \S+ \S+ \S+ ;$",
                 f"  LAYER hb_layer ; RECT {-h:g} {-h:g} {h:g} {h:g} ;", text)
    text = _sub1(r"^  LAYER M6_m ; RECT -0\.027 -0\.016 0\.027 0\.016 ;\nEND hb_layer_0$",
                 f"  LAYER M1_m ; RECT {-h:g} -0.027 {h:g} 0.027 ;\nEND hb_layer_0", text)
    text = _sub1(r"(VIARULE hb_layerArray-0 GENERATE\n  LAYER M7 ;\n    ENCLOSURE 0 0 ;\n  LAYER )M6_m( ;)",
                 r"\1M1_m\2", text)
    text = _sub1(r"^    RECT -0\.016 -0\.016 0\.016 0\.016 ;\n    SPACING 1\.0 BY 1\.0 ;\nEND hb_layerArray-0$",
                 f"    RECT {-h:g} {-h:g} {h:g} {h:g} ;\n    SPACING {pitch:g} BY {pitch:g} ;\nEND hb_layerArray-0",
                 text)
    return _sub1(r"^  SAMENET hb_layer hb_layer \S+ ;$", f"  SAMENET hb_layer hb_layer {spacing:g} ;", text)


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("inp")
    ap.add_argument("out")
    ap.add_argument("--cut", type=float, default=0.032)
    ap.add_argument("--pitch", type=float, default=0.100)
    a = ap.parse_args()
    src = Path(a.inp).read_bytes()
    out = m3d_view(src.decode("utf-8"), a.cut, a.pitch).encode("utf-8")
    Path(a.out).write_bytes(out)
    for name, data in ((a.inp, src), (a.out, out)):
        print(hashlib.sha256(data).hexdigest(), name)


if __name__ == "__main__":
    main()
