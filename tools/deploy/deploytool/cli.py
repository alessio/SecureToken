"""Command line of deploy_tool.py. Exit codes: 0 ok, 1 problems found, 2 unusable input."""
import argparse
import json
import os
import sys

from deploytool.artefacts import compile_problems, export_artefacts
from deploytool.links import is_link
from deploytool.record import build_record
from deploytool.repo_check import repo_problems
from deploytool.sums import sums_problems, write_sums

DEFAULT_REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))


class Unusable(Exception):
    """Input the tool cannot use: exit code 2."""


def _load(path, what):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError) as exc:
        raise Unusable(f"cannot read {what} {path}: {exc.__class__.__name__}") from None


def _parser():
    p = argparse.ArgumentParser(prog="deploy_tool.py", description=(
        "Deployment records and release artefacts (D1.2, #66). Reads files only: no network, no keys."))
    sub = p.add_subparsers(dest="command", required=True)

    rec = sub.add_parser("record", help="deployment records").add_subparsers(dest="action", required=True)
    b = rec.add_parser("build", help="build a record from forge's run-latest.json and the build artifact")
    b.add_argument("--broadcast", required=True, metavar="PATH", help="forge's run-latest.json")
    b.add_argument("--artifact", required=True, metavar="PATH", help="contracts/out/TwoFactorToken.sol/TwoFactorToken.json")
    b.add_argument("--network", required=True)
    b.add_argument("--release", required=True, help="the release folder name, e.g. v0.1.0-testnet")
    b.add_argument("--commit", required=True, help="the full 40-digit commit SHA")
    b.add_argument("--out", metavar="PATH", help="write here (never overwrites) instead of printing")

    c = sub.add_parser("check", help="check every committed record and release")
    c.add_argument("--repo", default=DEFAULT_REPO, metavar="DIR", help="repository root (default: this repository)")

    art = sub.add_parser("artefacts", help="release artefacts").add_subparsers(dest="action", required=True)
    e = art.add_parser("export", help="write the four artefacts and SHA256SUMS into an empty folder")
    e.add_argument("--artifact", required=True, metavar="PATH")
    e.add_argument("--project", required=True, metavar="DIR", help="the Foundry project, e.g. contracts")
    e.add_argument("--out", required=True, metavar="DIR")
    e.add_argument("--repo", default=DEFAULT_REPO, metavar="DIR", help="sources must stay inside this folder")
    v = art.add_parser("verify", help="check SHA256SUMS and recompile the standard-JSON input")
    v.add_argument("--dir", required=True, metavar="DIR")
    v.add_argument("--solc", required=True, metavar="PATH", help="solc 0.8.24+commit.e11b9ed9")

    sums = sub.add_parser("sums", help="SHA256SUMS").add_subparsers(dest="action", required=True)
    sums.add_parser("write", help="write SHA256SUMS in DIR").add_argument("dir", metavar="DIR")
    sums.add_parser("check", help="check DIR against its SHA256SUMS").add_argument("dir", metavar="DIR")
    return p


def _record_build(a):
    run, art = _load(a.broadcast, "--broadcast"), _load(a.artifact, "--artifact")
    try:
        text = json.dumps(build_record(run, art, network=a.network, release=a.release, commit=a.commit),
                          indent=2) + "\n"
    except (ValueError, KeyError, TypeError, AttributeError) as exc:
        raise Unusable(str(exc) or f"unexpected input ({exc.__class__.__name__})") from None
    if not a.out:
        sys.stdout.write(text)
        return 0
    try:
        with open(a.out, "x", encoding="utf-8", newline="\n") as f:
            f.write(text)
    except OSError as exc:
        raise Unusable(f"cannot create {a.out}: {exc.strerror}") from None
    return 0


def _report(problems):
    for line in problems:
        print(line)
    return 1 if problems else 0


def _check(a):
    if not os.path.isdir(a.repo):
        raise Unusable(f"{a.repo} is not a directory")
    return _report(repo_problems(a.repo))


def _export(a):
    art = _load(a.artifact, "--artifact")
    try:
        export_artefacts(art, a.project, a.repo, a.out)
    except (ValueError, OSError) as exc:
        raise Unusable(str(exc)) from None
    return 0


def _verify(a):
    if not os.path.isdir(a.dir):
        raise Unusable(f"{a.dir} is not a directory")
    problems = sums_problems(a.dir)
    if is_link(a.dir):
        return _report(problems)
    try:
        problems += compile_problems(a.dir, a.solc)
    except OSError as exc:
        raise Unusable(f"cannot run {a.solc}: {exc.strerror}") from None
    except Exception as exc:  # a timeout or an unreadable file must not look like a pass
        raise Unusable(f"solc check failed: {exc.__class__.__name__}") from None
    if not problems:
        print("both bytecodes matched the standard-JSON input")
    return _report(problems)


def _sums_write(a):
    try:
        write_sums(a.dir)
    except (ValueError, OSError) as exc:
        raise Unusable(str(exc)) from None
    return 0


def _sums_check(a):
    if not os.path.isdir(a.dir):
        raise Unusable(f"{a.dir} is not a directory")
    return _report(sums_problems(a.dir))


_HANDLERS = {("record", "build"): _record_build, ("check", None): _check, ("artefacts", "export"): _export,
             ("artefacts", "verify"): _verify, ("sums", "write"): _sums_write, ("sums", "check"): _sums_check}


def main(argv=None) -> int:
    args = _parser().parse_args(argv)
    try:
        return _HANDLERS[(args.command, getattr(args, "action", None))](args)
    except Unusable as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
