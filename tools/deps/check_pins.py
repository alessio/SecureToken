#!/usr/bin/env python3
"""Check that the committed tree pins its JS, Solidity and port dependencies (S1.2, #4; S1.2b, #21).

    python3 tools/deps/check_pins.py                            # the committed tree (CI)
    python3 tools/deps/check_pins.py --lockfile <path>          # with another lockfile (the Lockfiles workflow)
    python3 tools/deps/check_pins.py --swift-resolved <path>    # with another Package.resolved (likewise)

Exit codes: 0 clean, 1 problems (one per line), 2 unusable input. See tools/deps/README.md.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from depcheck.cli import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main())
