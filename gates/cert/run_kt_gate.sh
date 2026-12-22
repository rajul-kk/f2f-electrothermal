#!/usr/bin/env bash
# cert-kt gated run (kt_registration.md).  Usage, under a medium slot: bash gates/cert/run_kt_gate.sh <out.json>
set -euo pipefail
cd "$(dirname "$0")/../.."
export PYTHONPATH="tools;D:/Work/FYP-search/fyp/opentsense"
python -u -B gates/cert/kt_dry.py gates/m3d/runs/dry_v2 "$1" --stack=f2f --variant=fixed,a1.3 \
  crc32__w001 crc32__w002 crc32__w003 idle__w001 idle__w002 idle__w003
echo CERT_KT_GATE_DONE
