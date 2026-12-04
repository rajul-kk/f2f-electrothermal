#!/bin/bash
# G5 estimator population: G3's simulation and TT power stages, unchanged, on the 14 G84 train/cal programs G3 did
# not run (gates/g3/smoke.py TRAIN_PROGRAMS + CAL_PROGRAMS; 4 windows each by G3's rule). Never touches the test
# programs. Run from Git Bash under the heavy slot:
#   C:/Users/rajul/.looptools/with_slot.sh D:/Work/open3d-thermal g5-data heavy 2 120 240 \
#     gates/g5/data-v1.log bash gates/g5/run_g5_data.sh v3 v5 D:/Work/FYP-search/fyp/opentsense
# Arguments: G3 dry version, G3 power version, OpenTSense repo (pinned G81b inputs).
# Cost (A10), from measured G3 units: build 547-561 s; simulation about 0.15x G81b's wall time (G3 v2: 96-143 s for
# 668-969 s), i.e. about 2,100 s for these 14 (xgboost 4.98 M cycles the longest); power 10.5-12.9 s per window,
# 57 units; peak 1.45 GiB (build). VCDs about 40 MB per window, 2.3 GB in total.
set -euo pipefail
[[ $# == 3 && $1 =~ ^v[1-9][0-9]*$ && $2 =~ ^v[1-9][0-9]*$ ]] || {
    echo 'usage: run_g5_data.sh <g3-dry-vN> <g3-power-vN> <opentsense-repo>'; exit 2; }
cd "$(dirname "$0")/../.."
PROGS=(aha-mont64 edn huffbench nettle-aes nettle-sha256 picojpeg sglib-combined statemate tarfind ud
       depthconv slre wikisort xgboost)
bash gates/g3/run_g3_dry.sh "$1" "$3" "${PROGS[@]}"
SIM="gates/g3/record/$(date +%F)_dry_$1"
[[ -d $SIM ]] || SIM=$(ls -d gates/g3/record/*_dry_"$1" | tail -1)
grep -q '^status=COMPLETE rc=0$' "$SIM/status.txt" || { echo "simulation record $SIM not complete"; exit 1; }
bash gates/g3/run_g3_power.sh "$2" "$SIM" D:/Work/open3d-thermal-ext/pin3d "$3" tt:gates/g4/record/2026-11-23_tierlib_v1
