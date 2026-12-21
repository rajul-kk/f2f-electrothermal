#!/usr/bin/env bash
# cert-pdn dry: pdn_dry.py on the dry_v2 F2F stack and the pdn export.  Usage, under a light slot:
#   with_slot.sh <repo> cert-pdn-dry light 1 ... bash gates/cert/run_pdn_dry.sh <export dir> <out dir> [kappa,...] [unit ...]
set -euo pipefail
cd "$(dirname "$0")/../.."
export PYTHONPATH="tools;D:/Work/FYP-search/fyp/opentsense"
python -u -B gates/cert/pdn_dry.py gates/m3d/runs/dry_v2 "$@"
