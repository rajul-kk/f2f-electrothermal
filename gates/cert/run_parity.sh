#!/usr/bin/env bash
# cert-network parity record.  Usage, under a light slot: with_slot.sh <repo> cert-parity light 1.5 ... bash gates/cert/run_parity.sh <out.json>
set -euo pipefail
cd "$(dirname "$0")/../.."
export PYTHONPATH="tools;D:/Work/FYP-search/fyp/opentsense"
python -u -B gates/cert/parity.py gates/m3d/runs/dry_v2 "$@"
