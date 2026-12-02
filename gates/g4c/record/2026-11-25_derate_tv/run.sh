#!/usr/bin/env bash
set -u
O=/d/Work/open3d-thermal/gates/g4c/runs/derate_tv
MSYS_NO_PATHCONV=1 timeout -k 10 1800 docker run --rm --init -m 2g \
  -v "D:/Work/FYP-search/fyp/opentsense:/work:ro" -v "D:/Work/open3d-thermal/gates/g4c/runs/derate_tv:/out" -w /work \
  sha256:bc6e5483861a03dca64c1d1d85888e91faa30f1d04acb9906a87be772a8642c8 \
  bash -c 's=$(date +%s); python -B gates/stretch_tir/derate_probe.py /out/derate.json && sha256sum /out/derate.json; python -B gates/stretch_tir/derate_probe.py /out/derate_tv.json --vdd 0.63 0.665 0.7 && sha256sum /out/derate_tv.json; echo WALL_S=$(( $(date +%s) - s )); echo PEAK_BYTES=$(cat /sys/fs/cgroup/memory.peak 2>/dev/null)' > "$O/log.txt" 2>&1
echo "rc=$?" >> "$O/log.txt"
