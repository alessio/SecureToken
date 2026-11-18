"""`node --test`, with the TAP reporter (the default when output is piped) or the spec reporter.

Reads the last summary, `# tests N` ... `# todo N` (TAP) or `ℹ tests N` ... `ℹ todo N` (spec), and
every failed test. A summary starts at its `tests` line, and the last one wins, because a test's
own output can print a line that looks like one.

`failing` holds the name on every `not ok N - <name>` line (TAP, nested subtests included) or
`✖ <name> (<duration>)` line (spec reporter). Both reporters list the same tests: cancelled
tests, parents of failed subtests and failing `todo` tests included. TAP escapes `#` and `\\` in
names, and a directive such as `# TODO` follows the name; both are undone here. The spec
reporter's closing `failing tests:` list repeats earlier lines, and counts once.
"""
import re

from ._common import COUNT, EXIT, FAILING, Result, ids, unparsed

SCHEMA = {"exit": EXIT, "tests": COUNT, "pass": COUNT, "fail": COUNT, "cancelled": COUNT,
          "skipped": COUNT, "todo": COUNT, "failing": FAILING}
_COUNTS = ("tests", "pass", "fail", "cancelled", "skipped", "todo")

_SUMMARY_LINE = re.compile(
    r"^(?:# |ℹ )(tests|suites|pass|fail|cancelled|skipped|todo|duration_ms) (\d+(?:\.\d+)?)\s*$")
_TAP_NOT_OK = re.compile(r"^\s*not ok \d+(?: - (.*))?$")
_SPEC_FAILED = re.compile(r"^\s*✖ (.+?) \(\d+(?:\.\d+)?ms\)(?: # .*)?\s*$")


def parse(lines, exit_code):
    summary = None
    failing = []
    for line in lines:
        m = _SUMMARY_LINE.match(line)
        if m:
            key, value = m.groups()
            if key == "tests":
                summary = {}
            if summary is not None and key != "duration_ms":
                summary[key] = value
            continue
        m = _TAP_NOT_OK.match(line)
        if m:
            failing.append(_tap_name(m.group(1) or ""))
            continue
        m = _SPEC_FAILED.match(line)
        if m:
            failing.append(m.group(1))

    if summary is None or any(k not in summary or "." in summary[k] for k in _COUNTS):
        return unparsed(exit_code)
    compared = {"exit": exit_code}
    compared.update((k, int(summary[k])) for k in _COUNTS)
    compared["failing"] = ids(failing)
    info = {"suites": int(summary["suites"])} if summary.get("suites", ".").isdigit() else {}
    return Result(compared, info)


def _tap_name(text):
    """A TAP test name: escapes undone, and any `# DIRECTIVE` after it dropped."""
    out = []
    i = 0
    while i < len(text):
        c = text[i]
        if c == "\\" and i + 1 < len(text) and text[i + 1] in "\\#":
            out.append(text[i + 1])
            i += 2
            continue
        if c == "#":
            break
        out.append(c)
        i += 1
    return "".join(out).strip()
