#!/bin/bash
# a12-heat-stacks: F2F variants that widen the gap between the tiers (the sink sits on the upper die, so the bottom
# die's heat crosses both BEOLs and the bond) for the 16 x 16 tpu array, one PACT operator each, as run_tiled.sh.
# Values: G2's own sensitivity cases (gates/g2/dry_stack.py SENS_SPECS) and a 10x bond resistance stress case.
#   bash gates/a12/heat/run_stacks.sh <out dir>
set -euo pipefail
cd "$(dirname "$0")/../../.."
OUT=${1:?out dir}
SIDE=$(python -c "print(round(16 * 64.789, 3))")
export PYTHONPATH="tools;D:/Work/FYP-search/fyp/opentsense"
mkdir -p "$OUT"
declare -A ARGS=(
    [beolk1]="--beol-k 1.0"
    [beolt2]="--beol-thickness-scale 2.0"
    [bond2p5]="--hybrid-r 2.5"
    [bond12]="--hybrid-r 12"
    [adverse]="--beol-k 1.0 --beol-thickness-scale 2.0 --hybrid-r 12"
)
for s in beolk1 beolt2 bond2p5 bond12 adverse; do
    # shellcheck disable=SC2086  # ARGS values are flag lists
    python -B -m f2fet stack --out "$OUT/stack_f2f_$s" --n 16 --die-side-um "$SIDE" ${ARGS[$s]} > /dev/null
    sha=$(python -B -c "import json,sys;print(json.load(open(sys.argv[1]))['stack_sha256'])" "$OUT/stack_f2f_$s/stack_meta.json")
    bash tools/f2fet/f2fet.sh --out "$OUT/op_f2f_$s" --in "stack=$OUT/stack_f2f_$s" --memory 2g --cpus 2 --timeout 3600 \
        -- operator --stack /in/stack --solver pact --out /out --stack-sha "$sha"
done
echo HEAT_STACKS_OPS_DONE
