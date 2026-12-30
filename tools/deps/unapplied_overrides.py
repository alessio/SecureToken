#!/usr/bin/env python3
"""Print each package whose root override the work tree's package-lock.json does not apply, and its
parent (S1.2c, #52; #183).

    python3 tools/deps/unapplied_overrides.py               # this repository's work tree
    python3 tools/deps/unapplied_overrides.py --root <dir>  # another directory

The Lockfiles workflow re-resolves exactly these packages with `npm update --package-lock-only`.
Exit codes: 0 (with or without output), 2 unusable input. Never 1. See tools/deps/README.md.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from depcheck.unapplied import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main())
