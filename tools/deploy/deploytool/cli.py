"""Command line of deploy_tool.py. Exit codes: 0 ok, 1 problems found, 2 unusable input."""
import argparse
import json
import os
import stat
import sys

from deploytool import evidence
from deploytool.artefacts import compile_problems, export_artefacts
from deploytool.links import is_link
from deploytool.networks import NETWORKS
from deploytool.record import build_record, record_problems
from deploytool.repo_check import repo_problems
from deploytool.sums import sums_problems, write_sums

MAX_INPUT_BYTES = 32 * 1024 * 1024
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

    w = rec.add_parser("walkthrough", help="fill the record's walkthrough from the Walkthrough run files")
    w.add_argument("--record", required=True, metavar="PATH", help="deployments/<network>/<Contract>.json")
    w.add_argument("--broadcast", required=True, action="append", metavar="RUN",
                   help="a Walkthrough run-latest.json or run-<ms>.json (repeat for every run that sent transactions)")
    w.add_argument("--replace", action="store_true", help="overwrite a walkthrough that is not empty")
    k = rec.add_parser("checks", help="fill the record's revertChecks from the Checks logs and print the cast commands")
    k.add_argument("--record", required=True, metavar="PATH", help="deployments/<network>/<Contract>.json")
    k.add_argument("--log", required=True, action="append", metavar="LOG",
                   help="a Checks stdout saved with tee (repeat for each run)")
    k.add_argument("--replace", action="store_true", help="overwrite revertChecks that are not empty")

    c = sub.add_parser("check", help="check the root README.md, every committed record and every release")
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


def _read_input(path, what):
    """The bytes of a regular file, never through a link or a pipe, at most MAX_INPUT_BYTES."""
    if is_link(path):
        raise Unusable(f"{what} {path} is a symlink; symlinks are not followed")
    try:
        # O_NONBLOCK so that a FIFO cannot hold the open; O_NOFOLLOW closes the race with the is_link check.
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except OSError as exc:
        raise Unusable(f"cannot read {what} {path}: {exc.strerror}") from None
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            raise Unusable(f"{what} {path} is not a regular file")
        with os.fdopen(fd, "rb", closefd=False) as f:
            data = f.read(MAX_INPUT_BYTES + 1)
    except OSError as exc:
        raise Unusable(f"cannot read {what} {path}: {exc.strerror}") from None
    finally:
        os.close(fd)
    if len(data) > MAX_INPUT_BYTES:
        raise Unusable(f"{what} {path} is larger than {MAX_INPUT_BYTES} bytes")
    return data


def _read_json(path, what):
    try:
        return json.loads(_read_input(path, what).decode("utf-8"))
    except (ValueError, RecursionError):
        raise Unusable(f"{what} {path} is not valid UTF-8 JSON") from None


def _read_lines(path, what):
    try:
        return _read_input(path, what).decode("utf-8").split("\n")
    except UnicodeDecodeError:
        raise Unusable(f"{what} {path} is not valid UTF-8 text") from None


def _record_location(path):
    """(repository root, repo-relative path) of a record at <root>/deployments/<network>/<file>.json."""
    parts = os.path.abspath(path).split(os.sep)
    if len(parts) < 4 or parts[-3] != "deployments":
        raise Unusable(f"--record {path} must be <repository>/deployments/<network>/<Contract>.json")
    return os.sep.join(parts[:-3]) or os.sep, "/".join(parts[-3:])


def _write_record(path, record):
    """Replace the record in one step, so a failure leaves the old file whole."""
    text = json.dumps(record, indent=2) + "\n"
    tmp = os.path.join(os.path.dirname(os.path.abspath(path)), f".{os.path.basename(path)}.tmp{os.getpid()}")
    try:
        with open(tmp, "x", encoding="utf-8", newline="\n") as f:
            f.write(text)
        os.replace(tmp, path)
    except OSError as exc:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise Unusable(f"cannot write {path}: {exc.strerror}") from None


def _fill(a, field, build):
    """Fill `field` of the record from `build(token, chain_id)`, check the result, write it, return the notes.

    Returns (exit code, lines to print). Nothing is written when the result has problems.
    """
    root, rel = _record_location(a.record)
    record = _read_json(a.record, "--record")
    if not isinstance(record, dict):
        raise Unusable(f"--record {a.record} is not a JSON object")
    token, chain_id = record.get("address"), record.get("chainId")
    if not isinstance(token, str) or not isinstance(chain_id, int) or isinstance(chain_id, bool):
        raise Unusable(f"--record {a.record} has no address and chainId")
    if record.get(field) and not a.replace:
        raise Unusable(f"{field} of {a.record} is not empty; pass --replace to overwrite it")
    try:
        entries, notes = build(token, chain_id)
    except ValueError as exc:
        raise Unusable(str(exc)) from None
    updated = {**record, field: entries}
    problems = record_problems(updated, path=rel, repo_root=root, networks=a.networks)
    if problems:
        return 1, problems
    _write_record(a.record, updated)
    return 0, notes


def _print(lines):
    for line in lines:
        print(line)


def _record_walkthrough(a):
    runs = [_read_json(p, "--broadcast") for p in a.broadcast]

    def build(token, chain_id):
        entries = evidence.walkthrough_entries(runs, token, chain_id)
        after = evidence.recovery_execute_after(runs, token, chain_id)
        notes = [f"walkthrough: {len(entries)} steps from {len(runs)} run file(s)"]
        notes += [f"{step} executeAfter {t} (from the RecoveryProposed event in its receipt)" for step, t in after.items()]
        return entries, notes

    code, lines = _fill(a, "walkthrough", build)
    _print(lines)
    return code


def _record_checks(a):
    lines = [x for p in a.log for x in _read_lines(p, "--log")]

    def build(token, chain_id):
        entries = evidence.check_entries(lines, token)
        return entries, [f"revertChecks: {len(entries)} checks from {len(a.log)} log(s)",
                         "repeat each as a literal eth_call (set SEPOLIA_RPC_URL in your shell first):",
                         *evidence.cast_commands(lines, token)]

    code, out = _fill(a, "revertChecks", build)
    _print(out)
    return code


def _report(problems):
    for line in problems:
        print(line)
    return 1 if problems else 0


def _check(a):
    if not os.path.isdir(a.repo):
        raise Unusable(f"{a.repo} is not a directory")
    return _report(repo_problems(a.repo, a.networks))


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


_HANDLERS = {("record", "build"): _record_build, ("record", "walkthrough"): _record_walkthrough,
             ("record", "checks"): _record_checks, ("check", None): _check, ("artefacts", "export"): _export,
             ("artefacts", "verify"): _verify, ("sums", "write"): _sums_write, ("sums", "check"): _sums_check}


def main(argv=None, networks=NETWORKS) -> int:
    """`networks` is for tests only: they pass a test network for the local chain 31337, which real records never use."""
    args = _parser().parse_args(argv)
    args.networks = networks
    try:
        return _HANDLERS[(args.command, getattr(args, "action", None))](args)
    except Unusable as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
