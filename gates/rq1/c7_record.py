"""G3-style power record from gates/m3d_part/power.py windows, so C7's frontside/backside runner reads tpu's maps unchanged.
Usage: python -B gates/rq1/c7_record.py <power dir> <vcd dir> <out record dir> W1 [W2 ...]
"""
import importlib.util
import json
import shutil
import sys
from pathlib import Path

_spec = importlib.util.spec_from_file_location("m3d_part_power", Path(__file__).resolve().parents[1] / "m3d_part/power.py")
_power = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_power)
g3, sta = _power.g3, _power.sta


def main(power, vcds, out, *windows):
    power, vcds, out = Path(power), Path(vcds), Path(out)
    units = {}
    for w in windows:
        rec = json.loads((power / w / "receipt.json").read_text(encoding="utf-8"))
        dst = out / "results" / w
        dst.mkdir(parents=True, exist_ok=True)
        shutil.copy2(power / w / "maps_32x32.npz", dst)
        units[w] = {"vcd_sha256": g3.digest_file(vcds / f"{w}.vcd")}
        (dst / "receipt.json").write_text(json.dumps({
            "ok": True, "status": "ok", "unit_id": w, "image": sta.ORFS_IMAGE,
            "liberty_sha256": g3.TT_TIER_LIBERTY_PINS, "vcd_sha256": units[w]["vcd_sha256"],
            "maps_sha256": rec["maps_sha256"]}, indent=1), encoding="utf-8")
    (out / "power_manifest.json").write_text(json.dumps({
        "orfs_image": sta.ORFS_IMAGE, "corner": "tt", "liberty_sha256": g3.TT_TIER_LIBERTY_PINS,
        "vcd_units": units}, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main(*sys.argv[1:])
