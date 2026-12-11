"""Entrypoint for `python -m f2fet`."""

import sys

from .cli import main

if __name__ == "__main__":
    sys.exit(main())
