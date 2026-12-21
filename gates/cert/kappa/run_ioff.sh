#!/usr/bin/env bash
# Off-state current against VDD for ASAP7 TT RVT (kappa for cert-pdn).  Usage: bash gates/cert/kappa/run_ioff.sh <out.txt>
# The kit's level-72 cards are re-typed for ngspice's BSIM-CMG OSDI module (version and coremod are ignored by it).
set -euo pipefail
cd "$(dirname "$0")"
sed -E 's/^\.model (\S+) nmos level = 72/.model \1 bsimcmg type=1/; s/^\.model (\S+) pmos level = 72/.model \1 bsimcmg type=0/' \
  D:/Work/FYP-search/_build/asap7_corners/7nm_TT_160803.pm > tt_osdi.pm
MSYS_NO_PATHCONV=1 docker run --rm -m 512m -v "$(pwd -W):/k:ro" opentsense:g75spice ngspice -b /k/ioff.sp > "$1" 2>&1
rm tt_osdi.pm
