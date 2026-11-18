#!/usr/bin/env python3
"""Check that every known gap in tools/ci/baselines.json names an open type:bug (S1.3a, #22).

    python3 tools/ci/audit_gaps.py [--registry PATH] [--api-url URL]

Reads GITHUB_REPOSITORY and GITHUB_TOKEN when there are gaps. Exit codes: 0 every gap's issue is
an open type:bug; 1 problems (one per line); 2 unusable registry, a missing variable, or an API
failure other than a 404. See tools/ci/README.md.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from cicheck.audit_cli import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main())
