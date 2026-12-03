"""IR ratio vs tier power ratio between two linearity call dirs (explore)."""
import importlib.util
import sys
from pathlib import Path

spec = importlib.util.spec_from_file_location("si", Path(__file__).resolve().parents[2] / "sta_ir.py")
si = importlib.util.module_from_spec(spec)
spec.loader.exec_module(si)
lo, hi = Path(sys.argv[1]), Path(sys.argv[2])
p = [si.parse_tier_power((d / "log.txt").read_text(encoding="utf-8")) for d in (lo, hi)]
ir = [si.read_ir(d)[0] for d in (lo, hi)]
for t in ("bot", "up"):
    rp = p[1][t] / p[0][t]
    ri = (ir[1][t]["vdd_avg"] + ir[1][t]["vss_avg"]) / (ir[0][t]["vdd_avg"] + ir[0][t]["vss_avg"])
    print(t, f"P ratio {rp:.6f} IR ratio {ri:.6f} rel dev {ri / rp - 1:+.2e}")
