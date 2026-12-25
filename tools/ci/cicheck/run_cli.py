"""Command line: run a suite, then check its result against the stated baseline (spec #22).

    run_suite.py <job-id> [--cwd DIR] [--registry PATH] [--log PATH] -- <command> [args...]

The command runs without a shell. Its combined stdout and stderr are echoed as they arrive and
captured, then parsed with the job's parser, judged against the registry, and reported: the
BASELINE line, an annotation, and a line in $GITHUB_STEP_SUMMARY when that is set. `--log` also
writes the command's output, byte for byte, to a file as it arrives, so that a job can upload it
without a pipe after `run_suite.py` (#23).

Exit codes: 0 for MEETS or KNOWN_GAP; 1 for MISSED, GAP_CHANGED or GAP_FIXED; 2 for an unknown
job, an unusable registry, --cwd or --log, or no command, and then the command never runs. A
command that cannot start is a result (`exit` 127, unparsed), not a crash.
"""
import argparse
import os
import shlex
import subprocess
import sys

from cicheck import parsers
from cicheck.registry import RegistryError, load
from cicheck.report import annotation, summary_line, verdict_line
from cicheck.verdict import judge

TOOL_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_REGISTRY = os.path.join(TOOL_DIR, "baselines.json")
CANNOT_START = 127
USAGE_ERROR = 2


def _parser():
    p = argparse.ArgumentParser(
        prog="run_suite.py",
        usage="%(prog)s <job-id> [--cwd DIR] [--registry PATH] [--log PATH] -- <command> "
              "[args...]",
        description="Run a suite and check its result against its stated baseline in "
                    "tools/ci/baselines.json (tools/ci/README.md).")
    p.add_argument("job", help="the job id in the registry")
    p.add_argument("--cwd", help="run the command in this directory")
    p.add_argument("--registry", default=DEFAULT_REGISTRY,
                   help="the registry (default: tools/ci/baselines.json)")
    p.add_argument("--log", help="also write the command's output to this file")
    return p


def split_argv(argv):
    """(the options before `--`, the command after it); the command is [] without `--`."""
    if "--" not in argv:
        return argv, []
    i = argv.index("--")
    return argv[:i], argv[i + 1:]


def run(command, cwd, out=None, log=None):
    """Run `command`, writing its combined output to the binary file `log` if given, then echoing
    it to `out`, as it arrives: (exit code, text). The log is first, so that whatever has been
    echoed is already in it (#114)."""
    sinks = ([log] if log is not None else []) + [out if out is not None else sys.stdout.buffer]

    def emit(data):
        for sink in sinks:
            sink.write(data)
            sink.flush()

    try:
        proc = subprocess.Popen(command, cwd=cwd, stdin=subprocess.DEVNULL,
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    except OSError as exc:
        emit(f"run_suite.py: cannot start {command[0]}: {exc.strerror or exc}\n"
             .encode("utf-8", "replace"))
        return CANNOT_START, None
    chunks = []
    fd = proc.stdout.fileno()
    while True:
        chunk = os.read(fd, 65536)
        if not chunk:
            break
        chunks.append(chunk)
        emit(chunk)
    proc.stdout.close()
    return proc.wait(), b"".join(chunks).decode("utf-8", "replace")


def main(argv=None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    options, command = split_argv(argv)
    args = _parser().parse_args(options)
    if not command:
        print("run_suite.py: no command; put it after `--`", file=sys.stderr)
        return USAGE_ERROR
    try:
        registry = load(args.registry)
    except RegistryError as exc:
        print(f"run_suite.py: unusable registry: {exc}", file=sys.stderr)
        return USAGE_ERROR
    if args.job not in registry.jobs:
        print(f"run_suite.py: unknown job {args.job!r}; known: {', '.join(sorted(registry.jobs))}",
              file=sys.stderr)
        return USAGE_ERROR
    if args.cwd is not None and not os.path.isdir(args.cwd):
        print(f"run_suite.py: --cwd {args.cwd} is not a directory", file=sys.stderr)
        return USAGE_ERROR
    log = None
    if args.log is not None:
        try:
            log = open(args.log, "wb")
        except OSError as exc:
            print(f"run_suite.py: cannot write --log {args.log}: {exc.strerror or exc}",
                  file=sys.stderr)
            return USAGE_ERROR

    job = registry.jobs[args.job]
    print(f"run_suite.py: {args.job} ({job.parser}): {shlex.join(command)}", flush=True)
    try:
        exit_code, text = run(command, args.cwd, log=log)
    finally:
        if log is not None:
            log.close()
    if text is None:
        result = parsers.unparsed(exit_code)
    else:
        result = parsers.parse(job.parser, text, exit_code)
    verdict = judge(args.job, result.compared, registry)

    print()
    print(verdict_line(args.job, verdict, job.expect, result.compared, result.info))
    note = annotation(args.job, verdict, registry, result.compared)
    if note is not None:
        print(note)
    sys.stdout.flush()
    _append_summary(summary_line(args.job, verdict, registry))
    return 0 if verdict.passes else 1


def _append_summary(line):
    path = os.environ.get("GITHUB_STEP_SUMMARY")
    if not path:
        return
    try:
        with open(path, "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except OSError as exc:
        print(f"::warning title=Step summary::cannot write $GITHUB_STEP_SUMMARY: {exc.strerror}")
