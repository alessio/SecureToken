"""The rule for the `change` reason of a manifest entry whose target differs from its source.

A reason has one or more parts, oldest first, joined by `SEPARATOR` (" | "). Each part starts
with one of two prefixes and goes on with a description:

- `Path fix:`: S1.1's path fixes. Allowed only on configs, docs and run scripts
  (`.toml`, `.md`, `.sh`), and only as part 1, since S1.1 was the first change to any file.
- a spec tag `S<id> (#<issue>): ` (plan 0001), `D<id> (#<issue>): ` (plan 0002) or `P<plan>.<id> (#<issue>): `, for example
  `S1.1b (#19): `, `D1.4b (#87): ` or `P3.A1 (#122): `. Allowed on any file type. `<id>` is digits with optional `.digits` groups and an optional lower-case letter. `P<plan>.<id>` has an optional
  upper-case track letter. A spec
  changes a file once, so its id appears in one part only (S1.2, #4).

A description must not contain the separator, since that would split the part.
"""
import posixpath
import re

PATH_FIX = "Path fix:"
PATH_FIX_EXTENSIONS = frozenset({".toml", ".md", ".sh"})
SEPARATOR = " | "
# `S<id>` and `D<id>` are plans 0001 and 0002; `P<plan>.<id>`, such as P3.A1, is plan 0003 on.
_SPEC_TAG = re.compile(r"([SD]\d+(?:\.\d+)*[a-z]?|P\d+\.[A-Z]?\d+[a-z]?) \(#[1-9]\d*\): ")


def split_reasons(change: str) -> list:
    """The parts of a reason, oldest first."""
    return change.split(SEPARATOR)


def change_reason_problems(target: str, change) -> list:
    """Return why `change` is not a valid reason for changing `target`. An empty list means valid."""
    if not isinstance(change, str) or not change.strip():
        return ["the reason is empty"]
    problems = []
    first_part_of = {}  # spec id -> the number of the part that first cites it
    for number, part in enumerate(split_reasons(change), 1):
        problem = _part_problem(target, part, number, first_part_of)
        if problem:
            problems.append(f"reason {number} ({part!r}) {problem}")
    return problems


def _part_problem(target, part, number, first_part_of):
    if part.startswith(PATH_FIX):
        if number != 1:
            return f"uses {PATH_FIX!r}, which is allowed only as reason 1 (S1.1 changed files first)"
        extension = posixpath.splitext(target)[1]
        if extension not in PATH_FIX_EXTENSIONS:
            allowed = ", ".join(sorted(PATH_FIX_EXTENSIONS))
            return f"uses {PATH_FIX!r}, which is allowed only on {allowed} files"
        description = part[len(PATH_FIX):]
    else:
        tag = _SPEC_TAG.match(part)
        if not tag:
            return f"starts with neither {PATH_FIX!r} nor a spec tag 'S<id> (#<issue>): ', 'D<id> (#<issue>): ' or 'P<plan>.<id> (#<issue>): '"
        spec_id = tag.group(1)
        if spec_id in first_part_of:
            return f"repeats spec {spec_id} from reason {first_part_of[spec_id]}; a spec has one reason per file"
        first_part_of[spec_id] = number
        description = part[tag.end():]
    if not description.strip():
        return "has no description after its prefix"
    return None
