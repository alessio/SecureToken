"""Command line: verify an imported tree against its manifest.

Exit codes: 0 verified, 1 verification problems, 2 unusable manifest or arguments.
"""
import argparse
import os
import sys

from importcheck.manifest import ManifestError, load_manifest
from importcheck.verify import verify

_TOOL_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_MANIFEST = os.path.join(_TOOL_DIR, "manifest.json")
DEFAULT_ROOT = os.path.dirname(os.path.dirname(_TOOL_DIR))


def _parser():
    p = argparse.ArgumentParser(
        prog="verify_import.py",
        description="Check imported files against the SHA-256 values in the import manifest, "
                    "and check that no OS junk files (.DS_Store, __MACOSX, ._*) exist.")
    p.add_argument("--manifest", default=DEFAULT_MANIFEST,
                   help="manifest JSON (default: tools/import/manifest.json)")
    p.add_argument("--root", default=DEFAULT_ROOT,
                   help="tree holding the imported targets (default: the repository root)")
    p.add_argument("--source", metavar="DIR",
                   help="also check the extracted archive: each source byte for byte, "
                        "and every archive file imported or dropped")
    return p


def main(argv=None) -> int:
    args = _parser().parse_args(argv)
    for flag, path in (("--root", args.root), ("--source", args.source)):
        if path is not None and not os.path.isdir(path):
            print(f"error: {flag} {path} is not a directory", file=sys.stderr)
            return 2
    try:
        manifest = load_manifest(args.manifest)
    except ManifestError as exc:
        print(f"error: manifest {args.manifest}: {exc}", file=sys.stderr)
        return 2

    problems = verify(manifest, args.root, args.source)
    if problems:
        for problem in problems:
            print(problem)
        print(f"FAILED: {len(problems)} problems")
        return 1
    checked = "targets and sources" if args.source else "targets"
    print(f"OK: {len(manifest.entries)} files match the manifest ({checked} checked); "
          f"no junk files found.")
    return 0
