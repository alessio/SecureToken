"""Command line: check that every known gap names an open `type:bug` issue (spec #22, rule 3).

    audit_gaps.py [--registry PATH] [--api-url URL]

It reads GITHUB_REPOSITORY and GITHUB_TOKEN only when the registry has gaps; with none it sends no
request. Exit codes: 0 when every gap's issue is an open `type:bug`; 1 when it prints problems, one
per line; 2 for an unusable registry or --api-url, a missing or malformed variable while gaps
exist, or an API failure other than a 404. It never prints the token.
"""
import argparse
import os
import sys

from cicheck.audit import AuditError, gap_problems
from cicheck.github_api import check_api_url, check_repository, check_token, issue_fetcher
from cicheck.registry import RegistryError, load
from cicheck.run_cli import DEFAULT_REGISTRY

DEFAULT_API = "https://api.github.com"
USAGE_ERROR = 2


def _parser():
    p = argparse.ArgumentParser(
        prog="audit_gaps.py",
        description="Check that every known gap in tools/ci/baselines.json names an open "
                    "type:bug issue (tools/ci/README.md).")
    p.add_argument("--registry", default=DEFAULT_REGISTRY,
                   help="the registry (default: tools/ci/baselines.json)")
    p.add_argument("--api-url", default=DEFAULT_API,
                   help=f"the GitHub REST API (default: {DEFAULT_API})")
    return p


def main(argv=None) -> int:
    args = _parser().parse_args(argv)
    try:
        registry = load(args.registry)
    except RegistryError as exc:
        print(f"audit_gaps.py: unusable registry: {exc}", file=sys.stderr)
        return USAGE_ERROR
    if not registry.known_gaps:
        print("OK: no known gaps, so there is nothing to audit.")
        return 0

    missing = [name for name in ("GITHUB_REPOSITORY", "GITHUB_TOKEN") if not os.environ.get(name)]
    if missing:
        print(f"audit_gaps.py: {' and '.join(missing)} must be set to audit "
              f"{len(registry.known_gaps)} known gaps", file=sys.stderr)
        return USAGE_ERROR
    try:
        check_api_url(args.api_url)
        check_repository(os.environ["GITHUB_REPOSITORY"])
        check_token(os.environ["GITHUB_TOKEN"])
    except ValueError as exc:
        print(f"audit_gaps.py: {exc}", file=sys.stderr)
        return USAGE_ERROR

    fetch = issue_fetcher(args.api_url, os.environ["GITHUB_REPOSITORY"], os.environ["GITHUB_TOKEN"])
    try:
        problems = gap_problems(registry, fetch)
    except AuditError as exc:
        print(f"audit_gaps.py: {exc}", file=sys.stderr)
        return USAGE_ERROR
    if problems:
        for problem in problems:
            print(problem)
        print(f"FAILED: {len(problems)} of {len(registry.known_gaps)} known gaps")
        return 1
    issues = sorted({gap.issue for gap in registry.known_gaps.values()})
    print(f"OK: {len(registry.known_gaps)} known gaps, each tied to an open type:bug "
          f"({', '.join(f'#{n}' for n in issues)}).")
    return 0
