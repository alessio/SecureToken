"""The rule for the `change` reason of a manifest entry whose target differs from its source.

A reason has one or more parts, oldest first, joined by `SEPARATOR` (" | "). Each part starts
with one of two prefixes and goes on with a description:

- `Path fix:`: S1.1's path fixes. Allowed only on configs, docs and run scripts
  (`.toml`, `.md`, `.sh`).
- a spec tag `S<id> (#<issue>): `, for example `S1.1b (#19): `. Allowed on any file type.
  `<id>` is digits with optional `.digits` groups and an optional lower-case letter.

A description must not contain the separator, since that would split the part.
"""
import posixpath
import re

PATH_FIX = "Path fix:"
PATH_FIX_EXTENSIONS = frozenset({".toml", ".md", ".sh"})
SEPARATOR = " | "
_SPEC_TAG = re.compile(r"S\d+(?:\.\d+)*[a-z]? \(#[1-9]\d*\): ")


def split_reasons(change: str) -> list:
    """The parts of a reason, oldest first."""
    return change.split(SEPARATOR)


def change_reason_problems(target: str, change) -> list:
    """Return why `change` is not a valid reason for changing `target`. An empty list means valid."""
    if not isinstance(change, str) or not change.strip():
        return ["the reason is empty"]
    problems = []
    for number, part in enumerate(split_reasons(change), 1):
        problem = _part_problem(target, part)
        if problem:
            problems.append(f"reason {number} ({part!r}) {problem}")
    return problems


def _part_problem(target, part):
    if part.startswith(PATH_FIX):
        extension = posixpath.splitext(target)[1]
        if extension not in PATH_FIX_EXTENSIONS:
            allowed = ", ".join(sorted(PATH_FIX_EXTENSIONS))
            return f"uses {PATH_FIX!r}, which is allowed only on {allowed} files"
        description = part[len(PATH_FIX):]
    else:
        tag = _SPEC_TAG.match(part)
        if not tag:
            return f"starts with neither {PATH_FIX!r} nor a spec tag 'S<id> (#<issue>): '"
        description = part[tag.end():]
    if not description.strip():
        return "has no description after its prefix"
    return None
