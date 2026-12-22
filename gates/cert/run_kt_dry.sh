#!/usr/bin/env bash
# cert-kt dry: kt_dry.py on the dry_v2 stacks.  Usage, under a medium slot: with_slot.sh <repo> cert-kt medium 3 ... bash gates/cert/run_kt_dry.sh
set -euo pipefail
cd "$(dirname "$0")/../.."
export PYTHONPATH="tools;D:/Work/FYP-search/fyp/opentsense"
python -u -B gates/cert/kt_dry.py gates/m3d/runs/dry_v2 gates/cert/runs/kt_dry_v1.json "$@"
echo CERT_KT_DRY_DONE
