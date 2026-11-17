#!/usr/bin/env python3
"""Verify the Secure ERC20 import against tools/import/manifest.json.

    python3 tools/import/verify_import.py                      # targets by recorded SHA-256 (CI)
    python3 tools/import/verify_import.py --source <zip dir>   # also byte for byte against the ZIP

See tools/import/README.md.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from importcheck.cli import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main())
