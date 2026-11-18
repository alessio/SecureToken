"""Command line: check that the committed tree pins its JS and Solidity dependencies.

Exit codes: 0 clean, 1 problems (printed one per line), 2 unusable input or arguments.
"""
import argparse
import os
import sys

from depcheck.errors import InputError
from depcheck.tree import LOCKFILE, check_tree

_TOOL_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_ROOT = os.path.dirname(os.path.dirname(_TOOL_DIR))


def _parser():
    p = argparse.ArgumentParser(
        prog="check_pins.py",
        description="Check that every tracked package.json uses exact versions, that the root "
                    f"{LOCKFILE} is the only lockfile and pins them all with integrity hashes, and "
                    "that every foundry.toml pins solc and reads the repository-root node_modules.")
    p.add_argument("--root", default=DEFAULT_ROOT,
                   help="the git work tree to check (default: this repository)")
    p.add_argument("--lockfile", metavar="PATH",
                   help=f"check this lockfile instead of the committed {LOCKFILE} "
                        "(the Lockfiles workflow checks a generated one before it commits it)")
    return p


def main(argv=None) -> int:
    args = _parser().parse_args(argv)
    if not os.path.isdir(args.root):
        print(f"error: --root {args.root} is not a directory", file=sys.stderr)
        return 2
    try:
        report = check_tree(args.root, args.lockfile)
    except InputError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    if report.problems:
        for problem in report.problems:
            print(problem)
        print(f"FAILED: {len(report.problems)} problems")
        return 1
    print(f"OK: {len(report.package_files)} package.json files, {report.lockfile} and "
          f"{len(report.foundry_files)} foundry.toml files pin every dependency.")
    return 0
