"""ports/kotlin/run-tests.sh (VectorCheck.kt).

Reads the last `passed=P failed=F` line, and every `FAIL <name> <detail>` line. The harness prints
the free-text name and the detail on one line, so the id is the rest of the line, trimmed.

Unparsed when there is no `passed=` line (for example when kotlinc fails), or when F is not the
number of FAIL lines.
"""
import re

from ._common import COUNT, EXIT, FAILING, Result, ids, last, unparsed

SCHEMA = {"exit": EXIT, "passed": COUNT, "failed": COUNT, "failing": FAILING}

_SUMMARY = re.compile(r"^passed=(\d+) failed=(\d+)\s*$")
_FAIL = re.compile(r"^FAIL (.*)$")


def parse(lines, exit_code):
    summary = last(_SUMMARY.match(line) for line in lines)
    fails = [m.group(1).strip() for m in (_FAIL.match(line) for line in lines) if m]
    if summary is None:
        return unparsed(exit_code)
    passed, failed = (int(g) for g in summary.groups())
    if failed != len(fails):
        return unparsed(exit_code)
    return Result({"exit": exit_code, "passed": passed, "failed": failed, "failing": ids(fails)})
