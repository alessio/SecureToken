#!/usr/bin/env python3
"""Deployment records and release artefacts (D1.2, #66; walkthrough and revert-check evidence, D1.3c, #72).

    python3 tools/deploy/deploy_tool.py record build --broadcast PATH --artifact PATH --network N --release V --commit SHA
    python3 tools/deploy/deploy_tool.py record walkthrough --record PATH --broadcast RUN [--broadcast RUN ...] [--replace]
    python3 tools/deploy/deploy_tool.py record checks --record PATH --log LOG [--log LOG ...] [--replace]
    python3 tools/deploy/deploy_tool.py check [--repo DIR]
    python3 tools/deploy/deploy_tool.py artefacts export --artifact PATH --project contracts --out DIR
    python3 tools/deploy/deploy_tool.py artefacts verify --dir DIR --solc PATH
    python3 tools/deploy/deploy_tool.py sums write DIR | sums check DIR
    python3 tools/deploy/deploy_tool.py fast-token write|check [--repo DIR]

Exit codes: 0 ok, 1 problems (one per line), 2 unusable input. See tools/deploy/README.md.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from deploytool.cli import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main())
