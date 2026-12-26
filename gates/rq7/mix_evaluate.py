"""rq7-mix-gate verdict (mix_registration.md): evaluate.py's cell test on the mixed array at this gate's bars.

Usage: python -B gates/rq7/mix_evaluate.py <out result.json> <tpu_mix.py json> ...   (one per window w001-w003)
"""
import sys

import evaluate

if __name__ == "__main__":
    evaluate.BEST_RANDOM_GAIN, evaluate.CHECKER_GAIN = 0.05, 0.10  # this process only: evaluate.py's own gate keeps its bars
    evaluate.main(sys.argv[1:])
