#!/usr/bin/env python3
"""Run a suite, then check its result against its stated baseline (S1.3a, #22).

    python3 tools/ci/run_suite.py <job-id> [--cwd DIR] [--registry PATH] -- <command> [args...]

Exit codes: 0 MEETS or KNOWN_GAP; 1 MISSED, GAP_CHANGED or GAP_FIXED; 2 unknown job, unusable
registry or --cwd, or no command. See tools/ci/README.md.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from cicheck.run_cli import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main())
