"""Command line: print the packages whose root override the work tree's package-lock.json does not
apply (S1.2c, #52). The Lockfiles workflow's generate job re-resolves exactly these by name, with
`npm update --package-lock-only`, because npm does not apply an override below a workspace on its
own (Adviser decision 1 on #52; tools/deps/README.md, "Overrides").

It reads package.json and package-lock.json as they are in the work tree, not as git tracks them:
the job runs it on the lockfile npm has just written. It prints each package once, sorted, one per
line, and nothing when every override is applied or there are none.

Exit codes: 0 whether or not it prints anything, 2 unusable input or arguments. Never 1.
"""
import argparse
import os
import sys

from depcheck.cli import DEFAULT_ROOT
from depcheck.errors import InputError
from depcheck.npm import unapplied_overrides
from depcheck.tree import LOCKFILE, PACKAGE_JSON, load_json


def _parser():
    p = argparse.ArgumentParser(
        prog="unapplied_overrides.py",
        description=f"Print each package whose override in the root {PACKAGE_JSON} the work tree's "
                    f"{LOCKFILE} does not apply, one per line, so that the Lockfiles workflow can "
                    "re-resolve it by name.")
    p.add_argument("--root", default=DEFAULT_ROOT,
                   help="the directory with package.json and package-lock.json (default: this repository)")
    return p


def main(argv=None) -> int:
    args = _parser().parse_args(argv)  # argparse exits 2 on bad arguments
    if not os.path.isdir(args.root):
        print(f"error: --root {args.root} is not a directory", file=sys.stderr)
        return 2
    try:
        root = load_json(os.path.join(args.root, PACKAGE_JSON), PACKAGE_JSON)
        lock = load_json(os.path.join(args.root, LOCKFILE), LOCKFILE)
        try:
            unapplied = unapplied_overrides(lock, root)
        except InputError as exc:
            raise InputError(f"{PACKAGE_JSON}: {exc}") from exc
    except InputError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    for package in sorted({package for _, package, _ in unapplied}):
        print(package)
    return 0
